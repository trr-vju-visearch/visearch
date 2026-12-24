"""Compile vn_ranker/_wand_cpp.cpp into a CPython extension module (macOS/Linux/WSL/Windows)."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path


def _is_msvc(compiler: str) -> bool:
    return Path(compiler.replace("\\", "/")).stem.lower() in ("cl", "clang-cl")


def _find_cxx_compiler(system: str | None = None) -> str:
    env_cxx = os.environ.get("CXX")
    if env_cxx:
        resolved = shutil.which(env_cxx)
        if resolved:
            return resolved
        if Path(env_cxx).is_file():
            return env_cxx
        raise RuntimeError(
            f"Biến môi trường CXX='{env_cxx}' không trỏ tới trình biên dịch hợp lệ."
        )
    target_sys = system or platform.system()
    candidates = ("cl", "clang++", "g++") if target_sys == "Windows" else ("clang++", "g++")
    for candidate in candidates:
        resolved = shutil.which(candidate)
        if resolved:
            return resolved
    hint = "cl (MSVC Build Tools), clang++ hoặc g++" if target_sys == "Windows" else "clang++ hoặc g++"
    raise RuntimeError(
        f"Không tìm thấy trình biên dịch C++17 ({hint}). "
        "Lưu ý: không bắt buộc biên dịch C++ vì wand_search tự động fallback sang Python thuần."
    )


def _find_windows_python_lib() -> tuple[Path, str]:
    lib_stem = f"python{sys.version_info.major}{sys.version_info.minor}"
    candidates: list[Path] = [
        Path(sys.base_prefix) / "libs",
        Path(sys.prefix) / "libs",
    ]
    cfg_libdir = sysconfig.get_config_var("LIBDIR")
    if cfg_libdir:
        candidates.append(Path(cfg_libdir))
    for libs_dir in candidates:
        if (libs_dir / f"{lib_stem}.lib").is_file() or libs_dir.is_dir():
            return libs_dir, lib_stem
    return candidates[0], lib_stem


def _build_compile_command(
    compiler: str,
    src: Path,
    out: Path,
    include_dir: str,
    *,
    system: str | None = None,
    libs_dir: Path | None = None,
    lib_stem: str | None = None,
) -> list[str]:
    target_sys = system or platform.system()
    if target_sys == "Windows":
        if libs_dir is None or lib_stem is None:
            libs_dir, lib_stem = _find_windows_python_lib()
        if _is_msvc(compiler):
            return [
                compiler,
                "/nologo",
                "/O2",
                "/std:c++17",
                "/fp:precise",
                "/EHsc",
                "/MD",
                "/W4",
                "/LD",
                f"/I{include_dir}",
                str(src),
                f"/Fe:{out}",
                f"/Fo:{out.with_suffix('.obj')}",
                "/link",
                f"/LIBPATH:{libs_dir}",
                f"{lib_stem}.lib",
            ]
        return [
            compiler,
            "-O3",
            "-std=c++17",
            "-ffp-contract=off",
            "-Wall",
            "-Wextra",
            f"-I{include_dir}",
            "-shared",
            str(src),
            f"-L{libs_dir}",
            f"-l{lib_stem}",
            "-o",
            str(out),
        ]

    cmd = [
        compiler,
        "-O3",
        "-std=c++17",
        "-ffp-contract=off",
        "-fPIC",
        "-Wall",
        "-Wextra",
        f"-I{include_dir}",
    ]
    if target_sys == "Darwin":
        cmd.extend(["-dynamiclib", "-undefined", "dynamic_lookup"])
    else:
        cmd.append("-shared")
    cmd.extend([str(src), "-o", str(out)])
    return cmd


def build_wand_cpp() -> Path:
    here = Path(__file__).resolve().parent
    src = here / "_wand_cpp.cpp"
    target_sys = platform.system()
    default_suffix = ".pyd" if target_sys == "Windows" else ".so"
    ext_suffix = sysconfig.get_config_var("EXT_SUFFIX") or default_suffix
    out = here / f"_wand_cpp{ext_suffix}"
    include_dir = sysconfig.get_path("include")
    compiler = _find_cxx_compiler(system=target_sys)
    cmd = _build_compile_command(compiler, src, out, include_dir, system=target_sys)

    print("Running:", " ".join(cmd), flush=True)
    try:
        subprocess.run(cmd, check=True)
    finally:
        if _is_msvc(compiler):
            for tmp_suffix in (".obj", ".exp", ".lib"):
                try:
                    out.with_suffix(tmp_suffix).unlink()
                except FileNotFoundError:
                    pass
    print(f"[build_cpp] built {out} ({out.stat().st_size / 1024:.1f} KB)", flush=True)
    return out


if __name__ == "__main__":
    build_wand_cpp()
