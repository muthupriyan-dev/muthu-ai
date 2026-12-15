import os, re, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

import usb_prepare
from config import settings
from core import launcher as L
from safety import PathPolicy, SafetyError

ROOT = Path(__file__).resolve().parent.parent
ALL_OK = lambda name: True

class Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name).resolve()
    def tearDown(self): self.tmp.cleanup()
    def ready(self, **kw):
        kw.setdefault("probe", ALL_OK); kw.setdefault("ram_gb", 8.0); kw.setdefault("backends", {"server": "/x/llama-server", "python": False})
        kw.setdefault("tesseract", "/usr/bin/tesseract"); kw.setdefault("filesystem", "exfat"); kw.setdefault("display", "x11")
        return L.readiness(self.root, kw.pop("cfg", {}), **kw)
    def by(self, checks): return {c.name: c for c in checks}
    def with_model(self):
        (self.root / "models").mkdir(exist_ok=True)
        (self.root / "models" / "qwen2.5-coder-3b-instruct-q4_k_m.gguf").write_bytes(b"x")

class TestPaths(Tmp):
    def test_platform_key(self):
        self.assertEqual(L.platform_key("Windows", "AMD64", (3, 12)), "windows-py312")
        self.assertEqual(L.platform_key("Linux", "x86_64", (3, 11)), "linux-py311")
        self.assertEqual(L.platform_key("Darwin", "arm64", (3, 12)), "macos-arm64-py312")
        self.assertEqual(L.platform_key("Darwin", "x86_64", (3, 12)), "macos-x86_64-py312")
    def test_add_site_packages(self):
        self.assertIsNone(L.add_site_packages(self.root, addsitedir=lambda p: 1 / 0))       # missing folder: untouched
        sp = L.site_packages_dir(self.root); sp.mkdir(parents=True); used = []
        self.assertEqual(L.add_site_packages(self.root, addsitedir=used.append), sp); self.assertEqual(used, [str(sp)])
        self.assertEqual(L.available_site_packages(self.root), [sp.name])
    def test_prepare_environment(self):
        env = {"PATH": "/usr/bin"}
        ch = L.prepare_environment(self.root, env)
        self.assertEqual(env["PATH"], "/usr/bin"); self.assertEqual(env["MUTHU_PORTABLE"], "1")
        self.assertEqual((env["PYTHONDONTWRITEBYTECODE"], env["PYTHONUTF8"]), ("1", "1")); self.assertNotIn("TESSDATA_PREFIX", ch)
        (self.root / "tools" / "tesseract" / "tessdata").mkdir(parents=True); (self.root / "tools" / "llama.cpp").mkdir(parents=True)
        L.prepare_environment(self.root, env)
        parts = env["PATH"].split(os.pathsep)
        self.assertEqual(parts[:2], [str(self.root / "tools" / "tesseract"), str(self.root / "tools" / "llama.cpp")]); self.assertIn("/usr/bin", parts)
        self.assertEqual(env["TESSDATA_PREFIX"], str(self.root / "tools" / "tesseract" / "tessdata"))
        env2 = {}; L.prepare_environment(self.root, env2, portable=False); self.assertNotIn("MUTHU_PORTABLE", env2)

class TestChecks(Tmp):
    def test_writable_ok_and_failing(self):
        self.assertTrue(L.check_writable(self.root).ok)
        (self.root / "bad").write_text("i am a file")                                   # mkdir bad/ must fail
        c = L.check_writable(self.root, folders=("workspace", "bad"))
        self.assertFalse(c.ok); self.assertIn("bad/", c.detail); self.assertIn("write-protected", c.fix)
        self.assertFalse((self.root / "bad" / ".write_test").exists())
    def test_all_ready(self):
        self.with_model()
        checks = self.ready()
        self.assertEqual([c.name for c in checks if not c.ok and c.level == "required"], [])
        self.assertEqual(L.blockers(checks, "ui"), []); self.assertEqual(L.blockers(checks, "service"), [])
    def test_missing_pieces_have_fixes(self):
        checks = self.by(self.ready(probe=lambda m: m not in ("PySide6", "pynput"), tesseract="", backends={"server": None, "python": False}))
        for name in ("pyside6", "pynput", "tesseract", "ai backend", "model"):
            self.assertFalse(checks[name].ok, name); self.assertTrue(checks[name].fix, name)
        self.assertIn("usb_prepare.py", checks["pyside6"].fix); self.assertIn("PySide6-Essentials", checks["pyside6"].fix)
        self.assertIn("models/", checks["model"].fix)
    def test_ui_vs_service_blockers(self):
        self.with_model()
        checks = self.ready(probe=lambda m: m != "pynput")
        self.assertEqual(L.blockers(checks, "ui"), []); self.assertEqual([c.name for c in L.blockers(checks, "service")], ["pynput"])
        checks = self.ready(probe=lambda m: m != "PySide6")
        self.assertEqual([c.name for c in L.blockers(checks, "ui")], ["pyside6"]); self.assertEqual(L.blockers(checks, "service"), [])
    def test_wrong_python_folder_hint(self):
        (L.site_packages_dir(self.root, "windows-py311")).mkdir(parents=True)
        c = self.by(self.ready(probe=lambda m: m != "mss"))["mss"]
        self.assertIn("windows-py311", c.fix); self.assertIn(L.platform_key(), c.fix)
    def test_python_too_old_and_fat32_and_wayland(self):
        c = self.by(self.ready(version=(3, 8, 0)))
        self.assertFalse(c["python"].ok); self.assertIn("3.9", c["python"].fix)
        c = self.by(self.ready(filesystem="vfat")); self.assertFalse(c["usb filesystem"].ok); self.assertEqual(c["usb filesystem"].level, "optional")
        if sys.platform.startswith("linux"):
            self.assertFalse(self.by(self.ready(display="wayland"))["desktop session"].ok)
    def test_host_folder_line_follows_mode(self):
        with mock.patch.dict(os.environ, {"MUTHU_PORTABLE": "1"}):
            self.assertIn("OFF", self.by(self.ready())["host folders"].detail)
            self.assertIn("ON", self.by(self.ready(cfg={"portable_allow_host_folders": True}))["host folders"].detail)
        with mock.patch.dict(os.environ):
            os.environ.pop("MUTHU_PORTABLE", None); self.assertIn("ON", self.by(self.ready())["host folders"].detail)
    def test_render(self):
        text = L.render([L.Check("a", True, "fine"), L.Check("b", False, "gone", "do this"), L.Check("c", False, "meh", "", "optional")])
        self.assertIn("[OK ] a", text); self.assertIn("[!! ] b", text); self.assertIn("fix: do this", text); self.assertIn("[-- ] c", text)

class TestPortableSettings(Tmp):
    def load(self, env, user=None):
        p = self.root / "user.json"
        if user is not None: p.write_text(user)
        with mock.patch.dict(os.environ):
            os.environ.pop("MUTHU_PORTABLE", None); os.environ.update(env)
            return settings.load(p)
    def test_portable_turns_host_folders_off(self):
        self.assertEqual(self.load({"MUTHU_PORTABLE": "1"})["home_folders"], [])
        self.assertEqual(self.load({})["home_folders"], ["Desktop", "Documents", "Downloads"])
    def test_user_can_opt_in(self):
        cfg = self.load({"MUTHU_PORTABLE": "1"}, '{"portable_allow_host_folders": true}')
        self.assertEqual(cfg["home_folders"], ["Desktop", "Documents", "Downloads"])
        cfg = self.load({"MUTHU_PORTABLE": "1"}, '{"home_folders": ["Documents"]}')       # custom list is also ignored unless opted in
        self.assertEqual(cfg["home_folders"], [])
    def test_policy_denies_host_desktop_in_portable_mode(self):
        app, home = self.root / "app", self.root / "home"; (home / "Desktop").mkdir(parents=True); app.mkdir()
        cfg = self.load({"MUTHU_PORTABLE": "1"})
        policy = PathPolicy.from_config(cfg, app, home); policy.ensure_workspace()
        with self.assertRaises(SafetyError): policy.check("Desktop/x.txt", "write")
        policy.check("workspace/x.txt", "write")                                           # the USB workspace still works

class TestMain(Tmp):
    def run_main(self, argv, inputs=(), root=None):
        calls, out, it = [], [], iter(inputs)
        def inp(prompt=""):
            try: return next(it)
            except StopIteration: raise EOFError
        with mock.patch.dict(os.environ):
            code = L.main(argv, root or self.root, inp, out.append, lambda a: calls.append(a) or 0)
            portable = os.environ.get("MUTHU_PORTABLE")
        return code, calls, "\n".join(out), portable
    def test_passthrough_and_environment(self):
        code, calls, _, portable = self.run_main(["--check"]); self.assertEqual((code, calls, portable), (0, [["--check"]], "1"))
        code, calls, *_ = self.run_main(["--run-plan", "p.json"]); self.assertEqual(calls, [["--run-plan", "p.json"]])
    def test_usb_check_exit_code(self):
        code, calls, out, _ = self.run_main(["--usb-check"])
        self.assertEqual(calls, []); self.assertIn("model", out); self.assertEqual(code, 1)      # empty temp root: model/backend missing
    def test_direct_ui_blocked_when_not_ready(self):
        code, calls, out, _ = self.run_main(["--ui"])
        self.assertEqual((code, calls), (2, [])); self.assertIn("Not ready", out); self.assertIn("fix:", out)
    def test_menu_exit_and_eof_and_bad_choice(self):
        self.assertEqual(self.run_main([], ["0"])[0], 0); self.assertEqual(self.run_main([], [])[0], 0)
        _, calls, out, _ = self.run_main([], ["9", "0"]); self.assertIn("Please type", out); self.assertEqual(calls, [])
    def test_menu_check_then_exit(self):
        _, calls, out, _ = self.run_main([], ["3", "0"]); self.assertIn("usb writable", out); self.assertEqual(calls, [])
    def test_menu_start_anyway_decision(self):
        code, calls, out, _ = self.run_main([], ["1", "n"]); self.assertEqual((code, calls), (2, [])); self.assertIn("Not ready", out)
        code, calls, *_ = self.run_main([], ["1", "y"]); self.assertEqual((code, calls), (0, [["--ui"]]))
        code, calls, *_ = self.run_main([], ["2", "yes"]); self.assertEqual(calls, [["--service"]])
        code, calls, *_ = self.run_main([], ["1", ""]); self.assertEqual((code, calls), (2, []))         # Enter = no
    def test_ready_system_starts_without_asking(self):
        with mock.patch.object(L, "readiness", return_value=[L.Check(n, True, "ok") for n in L.NEEDS["ui"]]):
            code, calls, out, _ = self.run_main([], ["1"]); self.assertEqual(calls, [["--ui"]]); self.assertNotIn("Start anyway", out)

class TestLaunchers(unittest.TestCase):
    def read(self, name): return (ROOT / name).read_bytes()
    def test_bat_format(self):
        b = self.read("Start_MUTHU_AI.bat"); self.assertTrue(b.isascii())
        self.assertEqual(b.count(b"\n"), b.count(b"\r\n")); self.assertGreater(b.count(b"\r\n"), 20)         # CRLF only
        t = b.decode()
        for needle in ('cd /d "%~dp0"', "launch.py %*", "tools\\python\\python.exe", "MUTHU_PORTABLE", "pause", "exit /b"):
            self.assertIn(needle, t)
        labels = set(re.findall(r"^:(\w+)", t, re.M))
        for g in re.findall(r"goto :(\w+)", t): self.assertIn(g, labels, g)                               # every goto has a target
    def test_unix_scripts_format_and_syntax(self):
        for name in ("start_muthu_ai.sh", "Start_MUTHU_AI.command"):
            b = self.read(name); self.assertNotIn(b"\r", b); self.assertTrue(b.startswith(b"#!/usr/bin/env bash")); self.assertTrue(b.isascii())
            if shutil.which("bash"): self.assertEqual(subprocess.run(["bash", "-n", str(ROOT / name)]).returncode, 0)
        self.assertIn(b"launch.py", self.read("start_muthu_ai.sh")); self.assertIn(b"start_muthu_ai.sh", self.read("Start_MUTHU_AI.command"))
    @unittest.skipUnless(shutil.which("bash"), "bash not available")
    def test_sh_really_runs_menu(self):
        r = subprocess.run(["bash", str(ROOT / "start_muthu_ai.sh")], input="0\n", capture_output=True, text=True, timeout=60, cwd="/")
        self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("portable launcher", r.stdout)
    @unittest.skipUnless(shutil.which("bash"), "bash not available")
    def test_sh_without_python_gives_clear_message(self):
        d = tempfile.mkdtemp(); shutil.copy(ROOT / "start_muthu_ai.sh", d)
        r = subprocess.run([shutil.which("bash"), str(Path(d) / "start_muthu_ai.sh")], capture_output=True, text=True, timeout=30,
                           env={"PATH": "/nonexistent"}, stdin=subprocess.DEVNULL)
        shutil.rmtree(d); self.assertEqual(r.returncode, 1); self.assertIn("Python 3.9 or newer was not found", r.stdout)
    def test_launch_py_usb_check_runs(self):
        r = subprocess.run([sys.executable, str(ROOT / "launch.py"), "--usb-check"], capture_output=True, text=True, timeout=60, cwd="/")
        self.assertIn(r.returncode, (0, 1)); self.assertIn("usb writable", r.stdout)
    def test_gitattributes_protect_line_endings(self):
        t = (ROOT / ".gitattributes").read_text()
        self.assertIn("*.bat", t); self.assertIn("eol=crlf", t); self.assertIn("*.sh", t); self.assertIn("eol=lf", t)

class TestUsbPrepare(Tmp):
    def test_parse_python(self):
        self.assertEqual(usb_prepare.parse_python("3.12"), (3, 12))
        for bad in ("3", "x.y", "2.7", "3.8", "3.12.1", ""):
            with self.assertRaises(ValueError, msg=bad): usb_prepare.parse_python(bad)
    def test_command(self):
        cmd = usb_prepare.build_command(self.root, "windows", (3, 12), python_exe="py")
        self.assertEqual(cmd[:4], ["py", "-m", "pip", "install"]); self.assertIn("--only-binary=:all:", cmd)
        self.assertEqual(cmd[cmd.index("--target") + 1], str(self.root / "tools" / "site-packages" / "windows-py312"))
        self.assertEqual(cmd[cmd.index("--abi") + 1], "cp312"); self.assertIn("win_amd64", cmd)
        lin = usb_prepare.build_command(self.root, "linux", (3, 11)); self.assertGreaterEqual(lin.count("--platform"), 2)
        with self.assertRaises(ValueError): usb_prepare.build_command(self.root, "amiga", (3, 12))
    def test_target_dir_matches_launcher_lookup(self):
        for plat, sysname, mach in (("windows", "Windows", "AMD64"), ("linux", "Linux", "x86_64"), ("macos-arm64", "Darwin", "arm64")):
            self.assertEqual(usb_prepare.target_dir(self.root, plat, (3, 12)).name, L.platform_key(sysname, mach, (3, 12)))
    def test_dry_run_runs_nothing(self):
        out, ran = [], []
        code = usb_prepare.main(["--python", "3.12", "--platforms", "windows", "linux", "--dry-run"], self.root, lambda c: ran.append(c) or 0, out.append)
        self.assertEqual((code, ran), (0, [])); self.assertEqual(sum("pip install" in o for o in out), 2)
    def test_one_platform_failing_does_not_stop_others(self):
        out, ran = [], []
        def runner(cmd): ran.append(cmd); return 1 if "manylinux2014_x86_64" in cmd else 0
        code = usb_prepare.main(["--python", "3.12", "--platforms", "linux", "windows"], self.root, runner, out.append)
        self.assertEqual(code, 1); self.assertEqual(len(ran), 2); self.assertIn("Failed: linux", "\n".join(out))
    def test_bad_arguments(self):
        out = []
        self.assertEqual(usb_prepare.main(["--python", "banana"], self.root, None, out.append), 2)
        self.assertEqual(usb_prepare.main(["--platforms", "amiga"], self.root, None, out.append), 2)
    def test_requirements_cover_every_checked_package(self):
        reqs = (ROOT / "requirements-usb.txt").read_text().lower()
        for _, module, pip_name in L._PKGS:
            self.assertIn(pip_name.lower(), reqs, pip_name)

if __name__ == "__main__":
    unittest.main()
