"""Compile vn_ranker/_wand_cpp.cpp into a CPython extension module using clang++."""

from __future__ import annotations

import platform
import subprocess
import sysconfig
from pathlib import Path


def build_wand_cpp() -> Path:
    here = Path(__file__).resolve().parent
    src = here / "_wand_cpp.cpp"
    ext_suffix = sysconfig.get_config_var("EXT_SUFFIX") or ".so"
    out = here / f"_wand_cpp{ext_suffix}"
    include_dir = sysconfig.get_path("include")

    cmd = [
        "clang++",
        "-O3",
        "-std=c++17",
        "-ffp-contract=off",
        "-fPIC",
        "-Wall",
        "-Wextra",
        f"-I{include_dir}",
    ]
    if platform.system() == "Darwin":
        cmd.extend(["-dynamiclib", "-undefined", "dynamic_lookup"])
    else:
        cmd.append("-shared")
    cmd.extend([str(src), "-o", str(out)])

    print("Running:", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)
    print(f"[build_cpp] built {out} ({out.stat().st_size / 1024:.1f} KB)", flush=True)
    return out


if __name__ == "__main__":
    build_wand_cpp()
