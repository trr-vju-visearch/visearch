"""Unit tests for cross-platform C++17 build helpers in vn_ranker/build_cpp.py."""

from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest.mock import patch

from vn_ranker.build_cpp import _build_compile_command, _find_cxx_compiler, _is_msvc


class TestBuildCpp(unittest.TestCase):
    def setUp(self) -> None:
        self.src = Path("vn_ranker/_wand_cpp.cpp")

    def test_is_msvc_detection(self):
        self.assertTrue(_is_msvc("cl"))
        self.assertTrue(_is_msvc(r"C:\VC\bin\cl.exe"))
        self.assertTrue(_is_msvc("clang-cl"))
        self.assertFalse(_is_msvc("clang++"))
        self.assertFalse(_is_msvc("g++"))
        self.assertFalse(_is_msvc("/usr/bin/g++"))

    def test_find_cxx_compiler_invalid_env_raises(self):
        with patch.dict(os.environ, {"CXX": "nonexistent_compiler_xyz_123"}):
            with self.assertRaises(RuntimeError):
                _find_cxx_compiler(system="Linux")

    def test_compile_command_darwin(self):
        cmd = _build_compile_command(
            "clang++",
            self.src,
            Path("vn_ranker/_wand_cpp.so"),
            "/usr/include/python3.12",
            system="Darwin",
        )
        self.assertIn("-O3", cmd)
        self.assertIn("-std=c++17", cmd)
        self.assertIn("-ffp-contract=off", cmd)
        self.assertIn("-dynamiclib", cmd)
        self.assertIn("dynamic_lookup", cmd)
        self.assertIn("-fPIC", cmd)

    def test_compile_command_linux(self):
        cmd = _build_compile_command(
            "g++",
            self.src,
            Path("vn_ranker/_wand_cpp.so"),
            "/usr/include/python3.12",
            system="Linux",
        )
        self.assertIn("-O3", cmd)
        self.assertIn("-std=c++17", cmd)
        self.assertIn("-ffp-contract=off", cmd)
        self.assertIn("-fPIC", cmd)
        self.assertIn("-shared", cmd)
        self.assertNotIn("-dynamiclib", cmd)

    def test_compile_command_windows_msvc(self):
        out = Path("vn_ranker/_wand_cpp.cp312-win_amd64.pyd")
        cmd = _build_compile_command(
            "cl.exe",
            self.src,
            out,
            r"C:\Python312\Include",
            system="Windows",
            libs_dir=Path(r"C:\Python312\libs"),
            lib_stem="python312",
        )
        self.assertIn("/O2", cmd)
        self.assertIn("/std:c++17", cmd)
        self.assertIn("/fp:precise", cmd)
        self.assertIn("/LD", cmd)
        self.assertIn(f"/Fe:{out}", cmd)
        self.assertIn(r"/LIBPATH:C:\Python312\libs", cmd)
        self.assertIn("python312.lib", cmd)
        self.assertNotIn("-fPIC", cmd)

    def test_compile_command_windows_mingw(self):
        out = Path("vn_ranker/_wand_cpp.cp312-mingw_x86_64.pyd")
        cmd = _build_compile_command(
            "g++",
            self.src,
            out,
            r"C:\Python312\Include",
            system="Windows",
            libs_dir=Path(r"C:\Python312\libs"),
            lib_stem="python312",
        )
        self.assertIn("-shared", cmd)
        self.assertIn(r"-LC:\Python312\libs", cmd)
        self.assertIn("-lpython312", cmd)
        self.assertNotIn("-fPIC", cmd)


if __name__ == "__main__":
    unittest.main()
