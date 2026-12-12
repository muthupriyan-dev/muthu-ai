"""Phase 13 tests - USB builder logic (no network, no Windows needed)."""
import argparse
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import setup_usb as su  # noqa: E402


def make_ctx(tmp: Path, **over):
    project = tmp / "proj"
    project.mkdir(exist_ok=True)
    target = tmp / "usb"
    target.mkdir(exist_ok=True)
    args = su.build_parser().parse_args([])
    for k, v in over.items():
        setattr(args, k, v)
    return su.Ctx(project=project, target=target, cache=tmp / "cache", args=args)


class TestHelpers(unittest.TestCase):
    def test_normalize_target_drive_letter(self):
        self.assertEqual(str(su.normalize_target("E:")), "E:\\")
        self.assertEqual(str(su.normalize_target('"E:\\"')), "E:\\")

    def test_requirement_names(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "r.txt"
            f.write_text("# c\nPySide6>=6.6\nopencv-python==4.9 # x\n-r other.txt\n\npytesseract\n")
            self.assertEqual(su.requirement_names(f), ["PySide6", "opencv-python", "pytesseract"])
            self.assertEqual(su.requirement_names(Path(d) / "none.txt"), [])

    def test_patch_pth(self):
        with tempfile.TemporaryDirectory() as d:
            py = Path(d)
            (py / "python311._pth").write_text("python311.zip\n.\n# import site\n")
            (py / "python311.zip").write_bytes(b"")
            pth = su.patch_pth(py)
            txt = pth.read_text()
            self.assertIn("import site", txt)
            self.assertNotIn("# import site", txt)
            self.assertIn(r"..\..\app", txt)
            self.assertIn(r"Lib\site-packages", txt)
            self.assertIn("python311.zip", txt)

    def test_flatten(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "inner").mkdir()
            (root / "inner" / "llama-server.exe").write_bytes(b"x")
            (root / "inner" / "a.dll").write_bytes(b"x")
            su.flatten_single_subdir(root, "llama-server.exe")
            self.assertTrue((root / "llama-server.exe").exists())
            self.assertTrue((root / "a.dll").exists())

    def test_zip_slip_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            z = Path(d) / "bad.zip"
            with zipfile.ZipFile(z, "w") as zf:
                zf.writestr("../evil.txt", "x")
            with self.assertRaises(su.StepError):
                su.extract_zip(z, Path(d) / "out")

    def test_download_file_url_and_cache(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "src.bin"
            src.write_bytes(b"hello" * 1000)
            dest = Path(d) / "cache" / "got.bin"
            got = su.download(src.as_uri(), dest, "t")
            self.assertEqual(got.read_bytes(), src.read_bytes())
            src.unlink()  # second call must use cache, not the (now missing) source
            self.assertEqual(su.download(src.as_uri(), dest, "t").stat().st_size, 5000)

    def test_download_failure_message(self):
        with tempfile.TemporaryDirectory() as d:
            orig = su.time.sleep
            su.time.sleep = lambda *_: None
            try:
                with self.assertRaises(su.StepError) as cm:
                    su.download((Path(d) / "missing").as_uri(), Path(d) / "x.bin", "lbl", retries=2)
            finally:
                su.time.sleep = orig
            self.assertIn("x.bin", str(cm.exception))  # tells where to drop the file manually
            self.assertIn("browser", str(cm.exception))


class TestSteps(unittest.TestCase):
    def test_step_app_copies_and_ignores(self):
        with tempfile.TemporaryDirectory() as d:
            c = make_ctx(Path(d))
            (c.project / "main.py").write_text("print(1)")
            (c.project / "requirements.txt").write_text("x")
            (c.project / ".git").mkdir()
            (c.project / ".git" / "cfg").write_text("x")
            (c.project / "__pycache__").mkdir()
            (c.project / "__pycache__" / "a.pyc").write_bytes(b"x")
            (c.project / "big.gguf").write_bytes(b"x")
            (c.project / "MUTHU_AI_phase12.zip").write_bytes(b"x")
            (c.project / "usb_downloads").mkdir()
            (c.project / "usb_downloads" / "f").write_bytes(b"x")
            (c.project / "pkg").mkdir()
            (c.project / "pkg" / "m.py").write_text("x")
            su.step_app(c)
            self.assertTrue((c.app / "main.py").exists())
            self.assertTrue((c.app / "pkg" / "m.py").exists())
            for bad in (".git", "__pycache__", "big.gguf", "MUTHU_AI_phase12.zip", "usb_downloads"):
                self.assertFalse((c.app / bad).exists(), bad)
            su.step_app(c)  # idempotent re-run
            self.assertTrue((c.app / "main.py").exists())

    def test_launchers_crlf_ascii_and_paths(self):
        with tempfile.TemporaryDirectory() as d:
            c = make_ctx(Path(d))
            su.step_launchers(c)
            for n in ("Start_MUTHU_AI_Silent.bat", "Check_USB.bat"):
                raw = (c.target / n).read_bytes()
                raw.decode("ascii")
                self.assertNotIn(b"\n", raw.replace(b"\r\n", b""))
            start = (c.target / "Start_MUTHU_AI_Silent.bat").read_text()
            self.assertIn(r"%RT%\python;", start)
            self.assertIn("TESSDATA_PREFIX", start)
            self.assertIn("Start_MUTHU_AI_Silent.bat", start)
            self.assertNotIn("exit /b %errorlevel%", start)
            check = (c.target / "Check_USB.bat").read_text()
            self.assertIn('%USB:~0,-1%', check)  # avoids the trailing-backslash quote bug

    def test_model_file_and_skip(self):
        with tempfile.TemporaryDirectory() as d:
            own = Path(d) / "my.gguf"
            own.write_bytes(b"gguf")
            c = make_ctx(Path(d), model_file=str(own))
            su.step_model(c)
            self.assertTrue((c.models / "my.gguf").exists())
        with tempfile.TemporaryDirectory() as d2:
            c2 = make_ctx(Path(d2), model="skip")
            self.assertIn("skipped", su.step_model(c2))

    def test_model_existing_kept(self):
        with tempfile.TemporaryDirectory() as d:
            c = make_ctx(Path(d))
            c.models.mkdir(parents=True)
            (c.models / "a.gguf").write_bytes(b"x")
            self.assertIn("already present", su.step_model(c))

    def test_verify_reports_failures(self):
        with tempfile.TemporaryDirectory() as d:
            c = make_ctx(Path(d))
            lines = su.verify(c)
            self.assertTrue(any("FAIL" in l for l in lines))
            self.assertTrue(lines[-1].startswith("RESULT: SOME CHECKS FAILED"))
            self.assertTrue((c.mroot / "verify_report.txt").exists())

    def test_dry_run_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            usb = Path(d) / "usb"
            usb.mkdir()
            rc = su.main(["--target", str(usb), "--dry-run", "--model", "1"])
            su.DRY = False
            self.assertEqual(rc, 0)
            self.assertEqual(list(usb.iterdir()), [])

    def test_app_only_run(self):
        with tempfile.TemporaryDirectory() as d:
            usb = Path(d) / "usb"
            usb.mkdir()
            rc = su.main(["--target", str(usb), "--app-only", "--yes"])
            self.assertEqual(rc, 0)
            self.assertTrue((usb / "Start_MUTHU_AI_Silent.bat").exists())
            self.assertTrue((usb / "MUTHU_AI" / "app" / "setup_usb.py").exists())

    def test_missing_target_exits(self):
        with self.assertRaises(SystemExit):
            su.main(["--target", "/definitely/not/here", "--yes"])


if __name__ == "__main__":
    unittest.main()
