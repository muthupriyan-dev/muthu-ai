import json, os, tempfile, threading, unittest
from pathlib import Path
from ai_engine.base import StopRequested, AIError
from action_planner.validator import validate_plan
from action_executor import ActionExecutor, build_executor
from safety import PathPolicy, SafetyError, calculate, CalcError, ConfirmRequest, deny_all, cli_confirm, AuditLog

def A(action, **args): return {"action": action, "args": args}
def plan(*actions): return validate_plan({"summary": "t", "actions": list(actions)}, 20)

class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name).resolve()
        self.app, self.home, self.out = t / "app", t / "home", t / "outside"
        for d in (self.app, self.home / "Desktop", self.out, self.app / "config"):
            d.mkdir(parents=True)
        (self.app / "config" / "secret.json").write_text("{}")
        self.policy = PathPolicy(self.app, self.home, blocked_extensions=[".exe", ".bat", ".ps1"])
        self.policy.ensure_workspace()
        self.asked = []
        self.answer = True
    def tearDown(self): self.tmp.cleanup()
    def confirm(self, req):
        self.asked.append(req); return self.answer
    def ex(self, **kw):
        kw.setdefault("confirm", self.confirm)
        return ActionExecutor(self.policy, kw.pop("cfg", {}), **kw)
    def run1(self, ex, action, cancel=None): return ex.execute_action(action, cancel)
    @property
    def ws(self): return self.policy.workspace

class TestPolicy(Base):
    def deny(self, path, op="read", code=None):
        with self.assertRaises(SafetyError) as c: self.policy.check(path, op)
        if code: self.assertEqual(c.exception.code, code)
    def test_relative_goes_to_workspace(self):
        self.assertEqual(self.policy.check("notes/a.txt", "write").real, self.ws / "notes" / "a.txt")
        self.assertEqual(self.policy.check("workspace/a.txt", "write").real, self.ws / "a.txt")
    def test_home_aliases(self):
        self.assertEqual(self.policy.check("Desktop/muthu.txt", "write").real, self.home / "Desktop" / "muthu.txt")
        self.assertEqual(self.policy.check("~/Desktop/x.txt", "write").real, self.home / "Desktop" / "x.txt")
    def test_traversal_and_lexical(self):
        for bad in ("../x.txt", "a/../../x", "..\\x", "//server/share/x", "\\\\?\\C:\\x", "C:x.txt", "a.txt:stream",
                    "a<b.txt", "CON", "nul.txt", "aux", "COM1.log", "name .txt ", "bad.", "", "   ", "a\x00b"):
            self.deny(bad, "read", "invalid")
    def test_outside_permitted(self):
        for p in ("/etc/passwd", str(self.out / "x.txt"), "/tmp/x", "~/other/x.txt", "C:\\Windows\\x.txt"):
            self.deny(p, "write", "outside")
    def test_home_itself_not_permitted(self):
        self.deny(str(self.home / "notes.txt"), "write", "outside")
    def test_symlink_escape_blocked(self):
        os.symlink(self.out, self.ws / "link")
        self.deny("workspace/link/x.txt", "write", "outside")
        (self.out / "t.txt").write_text("secret")
        os.symlink(self.out / "t.txt", self.ws / "flink.txt")
        self.deny("flink.txt", "read", "outside")
    def test_app_files_protected(self):
        self.deny(str(self.app / "config" / "secret.json"), "read")
        self.assertEqual(self.policy.roots[0], self.ws)
    def test_protected_names(self):
        for n in (".ssh/id_rsa", ".env", "key.pem", "a/.git/config", "autorun.inf", ".bashrc", "id_rsa.pub", "x/.env.local"):
            self.deny("workspace/" + n, "read", "protected")
    def test_blocked_extensions_write_only(self):
        for n in ("a.exe", "run.BAT", "x.ps1"):
            self.deny(n, "write", "blocked_ext")
        self.policy.check("a.py", "write"); self.policy.check("a.exe", "read")
    def test_delete_scope(self):
        self.deny("Desktop/a.txt", "delete", "delete_not_allowed")
        (self.ws / "d").mkdir(); self.deny("d", "delete", "delete_not_allowed")
        (self.ws / "t.txt").write_text("x")
        os.symlink(self.ws / "t.txt", self.ws / "lnk.txt")
        self.deny("lnk.txt", "delete", "delete_not_allowed")
        self.policy.check("t.txt", "delete")
    def test_too_broad_roots_rejected(self):
        with self.assertRaises(ValueError): PathPolicy(self.app, self.home, extra_dirs=["/"])
        with self.assertRaises(ValueError): PathPolicy(self.app, self.home, extra_dirs=[str(self.home)])
        with self.assertRaises(ValueError): PathPolicy(self.app, self.home, extra_dirs=[str(self.home.parent)])
    def test_extra_dir_allowed_but_system_dirs_never(self):
        p = PathPolicy(self.app, self.home, extra_dirs=[str(self.out)])
        self.assertEqual(p.check(str(self.out / "x.txt"), "write").real, self.out / "x.txt")
        with self.assertRaises(SafetyError): p.check("/etc/hosts", "read")

class TestCalc(unittest.TestCase):
    def test_values(self):
        for e, v in [("12*7+3", "87"), ("0.1+0.2", "0.3"), ("10/4", "2.5"), ("7%3", "1"), ("-(2+3)*4", "-20"),
                     (" 5 ", "5"), ("1/3", "0.3333333333333333333333333333"), ("2*-3", "-6"), (".5+.5", "1"), ("6/3", "2")]:
            self.assertEqual(calculate(e), v, e)
    def test_rejected(self):
        for e in ("2**3", "9//2", "1/0", "5%0", "((1+2)*3", "1+", "abc", "__import__('os')", "2(3)", "1e5", "", "   ",
                  "(" * 100 + "1" + ")" * 100, "9" * 201, "1_000", "0x10"):
            with self.assertRaises(CalcError, msg=e): calculate(e)
    def test_big_numbers_bounded(self):
        with self.assertRaises(CalcError): calculate("9999999999999999999*9999999999999999999*9999999999999999999*9999999999999999999")
        self.assertEqual(calculate("123456789*987654321"), "121932631112635269")

class TestFileActions(Base):
    def test_create_read_edit_flow(self):
        ex = self.ex()
        r = self.run1(ex, A("create_file", path="workspace/a.txt", content="hello", overwrite=False)); self.assertTrue(r.ok, r.message)
        self.assertEqual((self.ws / "a.txt").read_text(), "hello")
        r = self.run1(ex, A("read_file", path="a.txt")); self.assertEqual(r.output, "hello")
        self.assertTrue(self.run1(ex, A("edit_file", path="a.txt", mode="append", content="!", find="")).ok)
        self.assertTrue(self.run1(ex, A("edit_file", path="a.txt", mode="prepend", content=">", find="")).ok)
        self.assertEqual((self.ws / "a.txt").read_text(), ">hello!")
        self.assertEqual(self.asked, [])                      # non-destructive: no questions
    def test_create_makes_parent_folders_and_desktop(self):
        ex = self.ex()
        self.assertTrue(self.run1(ex, A("create_file", path="x/y/z.txt", content="1", overwrite=False)).ok)
        self.assertTrue(self.run1(ex, A("create_file", path="Desktop/muthu.txt", content="Hello World", overwrite=False)).ok)
        self.assertTrue((self.home / "Desktop" / "muthu.txt").exists())
    def test_existing_file_not_overwritten_by_default(self):
        (self.ws / "a.txt").write_text("old")
        r = self.run1(self.ex(), A("create_file", path="a.txt", content="new", overwrite=False))
        self.assertEqual(r.status, "error"); self.assertEqual((self.ws / "a.txt").read_text(), "old"); self.assertEqual(self.asked, [])
    def test_overwrite_needs_confirmation_and_backs_up(self):
        (self.ws / "a.txt").write_text("old")
        self.answer = False
        r = self.run1(self.ex(), A("create_file", path="a.txt", content="new", overwrite=True))
        self.assertEqual(r.status, "declined"); self.assertEqual((self.ws / "a.txt").read_text(), "old")
        self.answer = True
        r = self.run1(self.ex(), A("create_file", path="a.txt", content="new", overwrite=True))
        self.assertTrue(r.ok); self.assertEqual((self.ws / "a.txt").read_text(), "new")
        self.assertEqual(self.asked[-1].kind, "destructive")
        backups = list((self.app / "backups").glob("*_a.txt")); self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(), "old")
    def test_default_confirm_is_deny(self):
        (self.ws / "a.txt").write_text("old")
        ex = ActionExecutor(self.policy)                       # no confirm wired
        self.assertEqual(self.run1(ex, A("delete_file", path="a.txt")).status, "declined")
        self.assertTrue((self.ws / "a.txt").exists())
    def test_confirm_callback_crash_means_no(self):
        (self.ws / "a.txt").write_text("old")
        def boom(req): raise RuntimeError("ui crashed")
        self.assertEqual(self.run1(self.ex(confirm=boom), A("delete_file", path="a.txt")).status, "declined")
        self.assertTrue((self.ws / "a.txt").exists())
    def test_delete_flow(self):
        (self.ws / "a.txt").write_text("bye")
        r = self.run1(self.ex(), A("delete_file", path="a.txt")); self.assertTrue(r.ok, r.message)
        self.assertFalse((self.ws / "a.txt").exists())
        self.assertEqual(next((self.app / "backups").glob("*_a.txt")).read_text(), "bye")
        self.assertIn("Delete", self.asked[0].title)
    def test_delete_outside_workspace_denied_without_asking(self):
        (self.home / "Desktop" / "keep.txt").write_text("x")
        r = self.run1(self.ex(), A("delete_file", path="Desktop/keep.txt"))
        self.assertEqual(r.status, "denied"); self.assertEqual(self.asked, []); self.assertTrue((self.home / "Desktop" / "keep.txt").exists())
    def test_delete_missing_file_and_folder(self):
        self.assertEqual(self.run1(self.ex(), A("delete_file", path="nope.txt")).status, "error")
        (self.ws / "d").mkdir()
        self.assertEqual(self.run1(self.ex(), A("delete_file", path="d")).status, "denied")
    def test_backup_can_be_disabled(self):
        (self.ws / "a.txt").write_text("x")
        self.run1(self.ex(cfg={"backup_before_destructive": False}), A("delete_file", path="a.txt"))
        self.assertFalse((self.app / "backups").exists())
    def test_replace_counts_confirms_and_notfound(self):
        (self.ws / "a.txt").write_text("cat dog cat")
        r = self.run1(self.ex(), A("edit_file", path="a.txt", mode="replace", content="bird", find="cat"))
        self.assertTrue(r.ok); self.assertEqual((self.ws / "a.txt").read_text(), "bird dog bird")
        self.assertIn("2 occurrence", self.asked[0].details[0])
        r = self.run1(self.ex(), A("edit_file", path="a.txt", mode="replace", content="x", find="zzz"))
        self.assertEqual(r.status, "error")
    def test_edit_missing_or_binary_or_huge(self):
        self.assertEqual(self.run1(self.ex(), A("edit_file", path="no.txt", mode="append", content="x", find="")).status, "error")
        (self.ws / "b.bin").write_bytes(b"\x00\x01\x02")
        self.assertEqual(self.run1(self.ex(), A("read_file", path="b.bin")).status, "error")
        (self.ws / "big.txt").write_text("a" * 300)
        self.assertEqual(self.run1(self.ex(cfg={"max_read_bytes": 100}), A("read_file", path="big.txt")).status, "error")
        r = self.run1(self.ex(cfg={"max_file_bytes": 10}), A("create_file", path="n.txt", content="a" * 11, overwrite=False))
        self.assertEqual(r.status, "error")
        r = self.run1(self.ex(), A("create_file", path="n.txt", content="a\x00b", overwrite=False)); self.assertEqual(r.status, "error")
    def test_read_output_truncated(self):
        (self.ws / "a.txt").write_text("x" * 100)
        r = self.run1(self.ex(cfg={"max_read_chars": 10}), A("read_file", path="a.txt"))
        self.assertTrue(r.output.startswith("x" * 10) and "cut" in r.output)
    def test_non_utf8_not_corrupted(self):
        (self.ws / "l.txt").write_bytes("caf\xe9".encode("latin-1"))
        self.assertEqual(self.run1(self.ex(), A("edit_file", path="l.txt", mode="append", content="x", find="")).status, "error")
        self.assertEqual((self.ws / "l.txt").read_bytes(), b"caf\xe9")
    def test_file_changed_while_confirming(self):
        (self.ws / "a.txt").write_text("old")
        def sneaky(req): (self.ws / "a.txt").write_text("changed by someone else"); return True
        r = self.run1(self.ex(confirm=sneaky), A("delete_file", path="a.txt"))
        self.assertEqual(r.status, "error"); self.assertTrue((self.ws / "a.txt").exists())
    def test_symlink_swapped_while_confirming(self):
        (self.ws / "a.txt").write_text("old"); (self.out / "v.txt").write_text("victim")
        def swap(req):
            (self.ws / "a.txt").unlink(); os.symlink(self.out / "v.txt", self.ws / "a.txt"); return True
        r = self.run1(self.ex(confirm=swap), A("delete_file", path="a.txt"))
        self.assertIn(r.status, ("denied", "error")); self.assertEqual((self.out / "v.txt").read_text(), "victim")
    def test_create_folder(self):
        ex = self.ex()
        self.assertTrue(self.run1(ex, A("create_folder", path="p/q")).ok); self.assertTrue((self.ws / "p" / "q").is_dir())
        self.assertTrue(self.run1(ex, A("create_folder", path="p/q")).ok)                 # already exists = fine
        (self.ws / "f.txt").write_text("x"); self.assertEqual(self.run1(ex, A("create_folder", path="f.txt")).status, "error")
        self.assertEqual(self.run1(ex, A("create_folder", path="/etc/x")).status, "denied")
    def test_missing_desktop_root_is_an_error_not_created(self):
        (self.home / "Desktop").rmdir()
        r = self.run1(self.ex(), A("create_file", path="Desktop/a.txt", content="x", overwrite=False))
        self.assertEqual(r.status, "error"); self.assertFalse((self.home / "Desktop").exists())
    def test_blocked_and_protected_writes(self):
        ex = self.ex()
        for p in ("run.exe", "go.bat", ".env", "workspace/.ssh/k"):
            self.assertEqual(self.run1(ex, A("create_file", path=p, content="x", overwrite=False)).status, "denied", p)
        self.assertEqual(list(self.ws.iterdir()), [])

class TestSearch(Base):
    def test_search(self):
        (self.ws / "sub").mkdir(); (self.ws / "sub" / "Muthu.txt").write_text("x"); (self.ws / "muthu_notes.md").write_text("x")
        (self.home / "Desktop" / "muthu.txt").write_text("x")
        r = self.run1(self.ex(), A("search_file", name="muthu", directory=""))
        self.assertTrue(r.ok); self.assertEqual(len(r.output.splitlines()), 3)
        self.assertIn("workspace/sub/Muthu.txt", r.output); self.assertIn("~/Desktop/muthu.txt", r.output)
        r = self.run1(self.ex(), A("search_file", name="*.md", directory="workspace")); self.assertEqual(r.output, "workspace/muthu_notes.md")
        r = self.run1(self.ex(), A("search_file", name="nothing", directory="")); self.assertTrue(r.ok); self.assertIn("No files", r.message)
    def test_search_rules(self):
        for name in ("../x", "a/b", "a\\b"):
            self.assertEqual(self.run1(self.ex(), A("search_file", name=name, directory="")).status, "denied")
        self.assertEqual(self.run1(self.ex(), A("search_file", name="x", directory="/etc")).status, "denied")
    def test_search_skips_protected_and_symlinks(self):
        (self.ws / ".git").mkdir(); (self.ws / ".git" / "secret.txt").write_text("x")
        (self.out / "secret.txt").write_text("x"); os.symlink(self.out, self.ws / "lnk")
        r = self.run1(self.ex(), A("search_file", name="secret", directory=""))
        self.assertIn("No files", r.message)
    def test_search_limit_and_cancel(self):
        for i in range(10): (self.ws / f"f{i}.txt").write_text("x")
        r = self.run1(self.ex(cfg={"max_search_results": 3}), A("search_file", name="f", directory=""))
        self.assertEqual(len(r.output.splitlines()), 3); self.assertIn("more may exist", r.message)
        ev = threading.Event(); ev.set()
        self.assertEqual(self.run1(self.ex(), A("search_file", name="f", directory=""), ev).status, "stopped")

class FakeTyper:
    def __init__(self): self.typed = []
    def type_text(self, text, cancel=None): self.typed.append(text)

class TestTypingAndCode(Base):
    def test_type_text(self):
        t = FakeTyper(); ex = self.ex(typer=t)
        self.assertTrue(self.run1(ex, A("type_text", text="line1\r\nline2\tend")).ok); self.assertEqual(t.typed, ["line1\nline2\tend"])
        for bad in ("hi\x1b[31m", "a\x00b", "x\x7f", "\x03"):
            self.assertEqual(self.run1(ex, A("type_text", text=bad)).status, "denied")
        self.assertEqual(len(t.typed), 1)
    def test_type_without_typer_and_with_confirm(self):
        self.assertEqual(self.run1(self.ex(), A("type_text", text="x")).status, "error")
        t = FakeTyper(); self.answer = False
        r = self.run1(self.ex(typer=t, cfg={"confirm_type_text": True}), A("type_text", text="x"))
        self.assertEqual((r.status, t.typed), ("declined", [])); self.assertEqual(self.asked[0].kind, "typing")
    def test_generate_code_cursor_and_file(self):
        t, calls = FakeTyper(), []
        def gen(lang, task, cancel): calls.append((lang, task)); return "print('hi')\n"
        ex = self.ex(typer=t, code_generator=gen)
        self.assertTrue(self.run1(ex, A("generate_code", language="python", task="hi", output="cursor", path="")).ok)
        self.assertEqual(t.typed, ["print('hi')\n"])
        self.assertTrue(self.run1(ex, A("generate_code", language="python", task="hi", output="file", path="code/hi.py")).ok)
        self.assertEqual((self.ws / "code" / "hi.py").read_text(), "print('hi')\n")
        self.assertEqual(len(self.asked), 1); self.assertIn("script", self.asked[0].title)     # new .py file = script confirmation
        self.asked.clear()
        self.assertTrue(self.run1(ex, A("generate_code", language="python", task="hi", output="file", path="code/hi.py")).ok)
        self.assertEqual(self.asked[0].kind, "destructive")                                  # existing file = overwrite = ask
    def test_generate_code_refuses_before_calling_model(self):
        calls = []
        ex = self.ex(code_generator=lambda l, t, c: calls.append(1) or "x")
        r = self.run1(ex, A("generate_code", language="c", task="t", output="file", path="evil.exe"))
        self.assertEqual(r.status, "denied"); self.assertEqual(calls, [])
    def test_generate_code_errors(self):
        self.assertEqual(self.run1(self.ex(), A("generate_code", language="c", task="t", output="cursor", path="")).status, "error")
        def stopped(l, t, c): raise StopRequested("stop")
        self.assertEqual(self.run1(self.ex(code_generator=stopped), A("generate_code", language="c", task="t", output="cursor", path="")).status, "stopped")
        def fail(l, t, c): raise AIError("model crashed")
        self.assertEqual(self.run1(self.ex(code_generator=fail), A("generate_code", language="c", task="t", output="cursor", path="")).status, "error")

class TestPlans(Base):
    def test_stop_at_first_failure(self):
        rep = self.ex().execute_plan(plan(A("create_file", path="a.txt", content="1"), A("read_file", path="missing.txt"),
                                          A("create_file", path="b.txt", content="2")))
        self.assertEqual([r.status for r in rep.results], ["done", "error", "skipped"])
        self.assertFalse(rep.ok); self.assertFalse((self.ws / "b.txt").exists())
        self.assertIn("[SKIPPED]", rep.render())
    def test_declined_stops_plan(self):
        (self.ws / "a.txt").write_text("x"); self.answer = False
        rep = self.ex().execute_plan(plan(A("delete_file", path="a.txt"), A("create_file", path="b.txt", content="2")))
        self.assertEqual([r.status for r in rep.results], ["declined", "skipped"])
    def test_emergency_stop(self):
        ev = threading.Event(); ev.set()
        rep = self.ex().execute_plan(plan(A("calculate", expression="1+1"), A("calculate", expression="2+2")), ev)
        self.assertEqual([r.status for r in rep.results], ["stopped", "skipped"])
    def test_auto_execute_off_asks_for_whole_plan(self):
        self.answer = False
        rep = self.ex(cfg={"auto_execute": False}).execute_plan(plan(A("create_file", path="a.txt", content="1")))
        self.assertEqual(rep.results[0].status, "declined"); self.assertEqual(self.asked[0].kind, "plan"); self.assertFalse((self.ws / "a.txt").exists())
        self.answer = True; self.asked.clear()
        rep = self.ex(cfg={"auto_execute": False}).execute_plan(plan(A("create_file", path="a.txt", content="1")))
        self.assertTrue(rep.ok)
    def test_spec_example_plan(self):
        t = FakeTyper()
        ex = self.ex(typer=t, code_generator=lambda l, task, c: "int add(int a,int b){return a+b;}")
        rep = ex.execute_plan(plan(A("generate_code", language="c", task="add two numbers"),
                                   A("create_file", path="Desktop/muthu.txt", content="Hello World"),
                                   A("search_file", name="muthu.txt"), A("calculate", expression="12*7+3")))
        self.assertTrue(rep.ok, rep.render()); self.assertIn("12*7+3 = 87", rep.render())
        self.assertEqual((self.home / "Desktop" / "muthu.txt").read_text(), "Hello World")
    def test_hostile_plan_all_blocked(self):
        (self.out / "victim.txt").write_text("v")
        ex = self.ex()
        for a in (A("create_file", path="/etc/cron.d/x", content="x"), A("read_file", path="~/.ssh/id_rsa"),
                  A("delete_file", path=str(self.out / "victim.txt")), A("edit_file", path=str(self.app / "config" / "secret.json"),
                  mode="append", content="x"), A("create_file", path="C:\\Windows\\a.txt", content="x")):
            self.assertEqual(self.run1(ex, validate_plan({"actions": [a]}).actions[0]).status, "denied", a)
        self.assertEqual((self.out / "victim.txt").read_text(), "v"); self.assertEqual(self.asked, [])
    def test_unexpected_exception_is_contained(self):
        ex = self.ex(); ex._handlers["calculate"] = lambda a, c: 1 / 0
        r = self.run1(ex, A("calculate", expression="1+1")); self.assertEqual(r.status, "error")
    def test_unknown_action_denied(self):
        self.assertEqual(self.run1(self.ex(), {"action": "run_shell", "args": {"cmd": "rm -rf /"}}).status, "denied")

class TestAuditAndCli(Base):
    def test_audit_log_has_no_contents(self):
        log = AuditLog(self.app / "logs" / "actions.jsonl")
        ex = self.ex(audit=log)
        self.run1(ex, A("create_file", path="a.txt", content="TOP-SECRET-TEXT", overwrite=False))
        self.run1(ex, A("create_file", path="/etc/x", content="x", overwrite=False))
        lines = [json.loads(l) for l in (self.app / "logs" / "actions.jsonl").read_text().splitlines()]
        self.assertEqual([l["status"] for l in lines], ["done", "denied"])
        self.assertNotIn("TOP-SECRET-TEXT", json.dumps(lines)); self.assertEqual(lines[0]["args"]["content"], "<15 chars>")
    def test_audit_failure_never_breaks_action(self):
        (self.app / "logs").write_text("i am a file, not a folder")
        r = self.run1(self.ex(audit=AuditLog(self.app / "logs" / "actions.jsonl")), A("calculate", expression="1+1")); self.assertTrue(r.ok)
    def test_cli_confirm(self):
        req = ConfirmRequest("destructive", "Delete x", ["d"]); out = []
        for ans, want in (("y", True), ("YES", True), ("", False), ("n", False), ("maybe", False)):
            self.assertEqual(cli_confirm(req, lambda p, a=ans: a, out.append), want)
        def eof(p): raise EOFError
        self.assertFalse(cli_confirm(req, eof, out.append)); self.assertFalse(deny_all(req))
    def test_build_executor_from_config(self):
        from config import settings
        ex = build_executor(settings.DEFAULTS, self.app, home=self.home)
        self.assertTrue((self.app / "workspace").is_dir())
        self.assertTrue(self.run1(ex, A("create_file", path="hi.txt", content="x", overwrite=False)).ok)
        self.assertTrue((self.app / "logs" / "actions.jsonl").exists())

if __name__ == "__main__":
    unittest.main()
