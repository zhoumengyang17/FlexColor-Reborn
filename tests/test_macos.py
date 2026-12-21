"""macOS 适配路径的单元测试（可在 Windows / macOS / Linux 上运行）。"""
from __future__ import annotations

import hashlib
import json
import os
import plistlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fcr import desktop
from fcr import dialogs
from fcr import server as SRV
from tools import make_checksums
from tools.build_macos import parse_otool_min_versions


class _FakePopen:
    def __init__(self, args, **kwargs):
        self.args = args
        self.kwargs = kwargs
        self.waited = False

    def wait(self, timeout=None):
        self.waited = True
        return 0


class DesktopMacTests(unittest.TestCase):
    def test_app_home_macos_uses_application_support(self):
        with tempfile.TemporaryDirectory() as td, \
                mock.patch.object(desktop.sys, "platform", "darwin"), \
                mock.patch.object(desktop.Path, "home", return_value=Path(td)), \
                mock.patch.object(desktop, "is_portable", return_value=False), \
                mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("FCR_DESKTOP_HOME", None)
            self.assertEqual(desktop.app_home(), Path(td) / "Library" / "Application Support" / "FlexColor Reborn")

    def test_app_home_linux_uses_xdg(self):
        with tempfile.TemporaryDirectory() as td, \
                mock.patch.object(desktop.sys, "platform", "linux"), \
                mock.patch.object(desktop.Path, "home", return_value=Path(td)), \
                mock.patch.object(desktop, "is_portable", return_value=False), \
                mock.patch.dict(os.environ, {"XDG_DATA_HOME": str(Path(td) / "xdg")}, clear=False):
            os.environ.pop("FCR_DESKTOP_HOME", None)
            self.assertEqual(desktop.app_home(), Path(td) / "xdg" / "FlexColor Reborn")

    def test_desktop_home_override_wins(self):
        with tempfile.TemporaryDirectory() as td, \
                mock.patch.dict(os.environ, {"FCR_DESKTOP_HOME": td}, clear=False):
            self.assertEqual(desktop.app_home(), Path(td).resolve())

    def test_mac_browser_candidates_layout(self):
        cands = desktop._mac_browser_candidates()
        self.assertTrue(cands)
        for c in cands:
            self.assertIn("Contents", c.parts)
            self.assertIn("MacOS", c.parts)
            self.assertTrue(str(c).endswith(tuple(["Google Chrome", "Microsoft Edge", "Brave Browser", "Chromium", "Vivaldi"])))

    def test_browser_override_app_bundle_reads_plist(self):
        with tempfile.TemporaryDirectory() as td:
            app = Path(td) / "My Browser.app"
            (app / "Contents" / "MacOS").mkdir(parents=True)
            (app / "Contents" / "Info.plist").write_bytes(plistlib.dumps({"CFBundleExecutable": "MyBin"}))
            binp = app / "Contents" / "MacOS" / "MyBin"
            binp.write_text("#!/bin/sh\n", encoding="utf-8")
            resolved = desktop._resolve_browser_override(str(app))
            self.assertEqual(resolved, binp)
            with mock.patch.dict(os.environ, {"FCR_BROWSER_EXE": str(app)}, clear=False), \
                    mock.patch.object(desktop, "_is_macos", return_value=False), \
                    mock.patch.object(desktop, "_mac_browser_candidates", return_value=[]):
                self.assertEqual(desktop.find_app_browser(), binp)

    def test_open_app_window_mac_launch_flags_and_wait(self):
        with tempfile.TemporaryDirectory() as td:
            fake = Path(td) / "Chrome"
            fake.write_text("", encoding="utf-8")
            fake_p = _FakePopen([])
            calls = []

            def fake_popen(args, **kwargs):
                calls.append((args, kwargs))
                fake_p.args = args
                return fake_p

            with mock.patch.object(desktop, "find_app_browser", return_value=fake), \
                    mock.patch.object(desktop.sys, "platform", "darwin"), \
                    mock.patch.object(desktop.subprocess, "Popen", side_effect=fake_popen):
                ok = desktop.open_app_window("http://127.0.0.1:8765/?desktop=1", Path(td), wait=True)
            self.assertTrue(ok)
            self.assertTrue(fake_p.waited)
            args = calls[0][0]
            self.assertEqual(args[0], str(fake))
            self.assertIn("--app=http://127.0.0.1:8765/?desktop=1", args)
            self.assertTrue(any(a.startswith("--user-data-dir=") for a in args))
            self.assertIn("--use-mock-keychain", args)
            self.assertIn("--password-store=basic", args)
            self.assertIn("--window-size=1600,1000", args)

    def test_open_app_window_mac_default_browser_fallback(self):
        ran = []
        with tempfile.TemporaryDirectory() as td, \
                mock.patch.object(desktop, "find_app_browser", return_value=None), \
                mock.patch.object(desktop.sys, "platform", "darwin"), \
                mock.patch.object(desktop.subprocess, "run", side_effect=lambda args, **kw: ran.append(args)), \
                mock.patch.object(desktop, "_message_box") as mb:
            ok = desktop.open_app_window("http://127.0.0.1:8765/?desktop=1", Path(td), wait=True)
            self.assertFalse(ok)
            self.assertEqual(ran[0], ["open", "http://127.0.0.1:8765/?desktop=1"])
            mb.assert_called_once()
            self.assertEqual(mb.call_args.kwargs.get("error"), False)

    def test_prepare_data_root_seeds_demo_once(self):
        with tempfile.TemporaryDirectory() as td:
            seed = Path(td) / "seed"
            (seed / "examples").mkdir(parents=True)
            (seed / "assets").mkdir(parents=True)
            (seed / "examples" / "demo_848.fff").write_bytes(b"fff")
            (seed / "examples" / "demo_848.scan.json").write_text("{}", encoding="utf-8")
            (seed / "assets" / "demo_scene.jpg").write_bytes(b"jpg")
            home = Path(td) / "home"
            data = desktop.prepare_data_root(seed, home)
            self.assertEqual(data, home / "data")
            self.assertEqual((data / "examples" / "demo_848.fff").read_bytes(), b"fff")
            self.assertTrue((data / "assets" / "demo_scene.jpg").is_file())
            self.assertTrue((data / "out").is_dir())
            # 已有用户文件时不被覆盖
            (data / "examples" / "demo_848.fff").write_bytes(b"user-edited")
            desktop.prepare_data_root(seed, home)
            self.assertEqual((data / "examples" / "demo_848.fff").read_bytes(), b"user-edited")

    def test_single_instance_posix_lock(self):
        if os.name != "posix":
            self.skipTest("POSIX flock test")
        with tempfile.TemporaryDirectory() as td:
            h1, busy1 = desktop._acquire_single_instance(Path(td))
            self.assertFalse(busy1)
            self.assertIsNotNone(h1)
            try:
                h2, busy2 = desktop._acquire_single_instance(Path(td))
                self.assertTrue(busy2)
                self.assertIsNone(h2)
            finally:
                desktop._release_mutex(h1)
            h3, busy3 = desktop._acquire_single_instance(Path(td))
            self.assertFalse(busy3)
            desktop._release_mutex(h3)


class DialogsMacTests(unittest.TestCase):
    def test_pick_macos_multiple_paths(self):
        proc = mock.Mock(returncode=0, stdout="/tmp/a.fff\n/tmp/带空格 b.tif\n")
        with mock.patch.object(dialogs, "_initial_dir_text", return_value="/tmp"), \
                mock.patch.object(dialogs.subprocess, "run", return_value=proc) as run:
            out = dialogs._pick_macos("导入照片", "/tmp", True)
        self.assertEqual(out, [str(Path("/tmp/a.fff")), str(Path("/tmp/带空格 b.tif"))])
        args, kwargs = run.call_args
        self.assertEqual(args[0], ["osascript", "-", "导入照片", "/tmp", "1"])
        self.assertIn("with multiple selections allowed", kwargs["input"])

    def test_pick_macos_cancel(self):
        proc = mock.Mock(returncode=1, stdout="", stderr="User canceled. (-128)")
        with mock.patch.object(dialogs.subprocess, "run", return_value=proc):
            self.assertEqual(dialogs._pick_macos("导入照片", None, False), [])

    def test_pick_macos_dir(self):
        proc = mock.Mock(returncode=0, stdout="/Users/test/Pictures/Film/\n")
        with mock.patch.object(dialogs.subprocess, "run", return_value=proc) as run:
            out = dialogs._pick_macos_dir("选择文件夹", "")
        self.assertEqual(out, str(Path("/Users/test/Pictures/Film")))
        self.assertIn("choose folder", run.call_args.kwargs["input"])

    def test_pick_macos_missing_osascript(self):
        with mock.patch.object(dialogs.subprocess, "run", side_effect=FileNotFoundError("osascript")):
            self.assertEqual(dialogs._pick_macos("导入照片", None, False), [])
            self.assertIsNone(dialogs._pick_macos_dir("选择文件夹", None))


class SystemThemeMacTests(unittest.TestCase):
    def test_dark_and_light(self):
        dark = mock.Mock(returncode=0, stdout="Dark\n")
        light = mock.Mock(returncode=1, stdout="", stderr="does not exist")
        with mock.patch.object(SRV.sys, "platform", "darwin"), \
                mock.patch.object(SRV.subprocess, "run", return_value=dark) as run:
            self.assertIs(SRV.system_prefers_dark(), True)
            self.assertEqual(run.call_args[0][0], ["defaults", "read", "-g", "AppleInterfaceStyle"])
        with mock.patch.object(SRV.sys, "platform", "darwin"), \
                mock.patch.object(SRV.subprocess, "run", return_value=light):
            self.assertIs(SRV.system_prefers_dark(), False)

    def test_timeout_returns_none(self):
        with mock.patch.object(SRV.sys, "platform", "darwin"), \
                mock.patch.object(SRV.subprocess, "run", side_effect=subprocess.TimeoutExpired("defaults", 2)):
            self.assertIsNone(SRV.system_prefers_dark())


class StaticMacUiTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(__file__).resolve().parents[1]
        self.js = (self.root / "fcr" / "web" / "app.js").read_text(encoding="utf-8")
        self.html = (self.root / "fcr" / "web" / "index.html").read_text(encoding="utf-8")

    def test_meta_key_and_labels(self):
        self.assertIn("IS_MAC", self.js)
        self.assertIn("IS_MAC && e.metaKey", self.js)
        self.assertIn("⌘", self.js)
        self.assertIn("localizeShortcutLabels", self.js)
        self.assertIn("replace(/Ctrl\\+/g, '⌘')", self.js)

    def test_macos_build_mentioned_in_help(self):
        self.assertIn("macOS", self.html)
        self.assertNotIn("未提供 macOS 构建", self.html)
        self.assertIn("Apple Silicon", self.html)

    def test_parse_otool_min_versions(self):
        sample = """
Load command 2
      cmd LC_BUILD_VERSION
  cmdsize 32
 platform 1
    minos 14.0
      sdk 15.5
Load command 4
      cmd LC_SOURCE_VERSION
  cmdsize 16
  version 0.0
Load command 5
      cmd LC_VERSION_MIN_MACOSX
  cmdsize 24
  version 10.13
      sdk 26.5
"""
        self.assertEqual(parse_otool_min_versions(sample), ["14.0", "10.13"])

    def test_make_checksums_writes_lf(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "a.bin"
            src.write_bytes(b"hello")
            out = Path(td) / "SHA256SUMS.txt"
            make_checksums.write_checksums(out, [src])
            raw = out.read_bytes()
            self.assertNotIn(b"\r", raw)
            self.assertTrue(raw.endswith(b"\n"))
            self.assertEqual(
                raw.decode("utf-8"),
                f"{hashlib.sha256(b'hello').hexdigest()}  a.bin\n",
            )

    def test_build_macos_script_present(self):
        script = self.root / "tools" / "build_macos.py"
        self.assertTrue(script.is_file())
        text = script.read_text(encoding="utf-8")
        for token in ("ditto", "hdiutil", "iconutil", "codesign", "CFBundleIdentifier",
                      "Info.plist", "pyi_macos_dist", "FlexColor Reborn.app",
                      "verify_bundle_min_macos", "parse_otool_min_versions"):
            self.assertIn(token, text)
        workflow = self.root / ".github" / "workflows" / "build-macos.yml"
        wf = workflow.read_text(encoding="utf-8")
        self.assertIn("macos-latest", wf)
        self.assertIn("macos-15-intel", wf)
        self.assertIn("arm64", wf)
        self.assertIn("x64", wf)
        self.assertIn("numpy_platform", wf)
        self.assertIn("macosx_11_0_arm64", wf)
        self.assertIn("macosx_10_13_x86_64", wf)


if __name__ == "__main__":
    unittest.main()