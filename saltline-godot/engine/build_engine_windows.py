#!/usr/bin/env python3
"""Rebuild the Saltline Godot 4.7.2 engine for Windows x86_64.

Designed for CI (GitHub Actions windows-latest) but works on any Windows host
with Python 3.11+, Visual Studio Build Tools (MSVC), git, and internet access.

Differences from the Linux build_engine.py:
  - Uses source-manifest-windows.json; its patch has the 6 Linux-only
    Portal/X11/Wayland reduced-motion blocks removed.
  - Applies the patch with `git apply` (git ships on GitHub Windows runners),
    so no Unix `patch` executable is required.
  - Builds with platform=windows and emits the .exe template.
"""
import argparse
import hashlib
import json
import os
import subprocess
import tarfile
import urllib.request
import venv
from pathlib import Path

from apply_patch_py import apply_patch

root = Path(__file__).resolve().parent
manifest = json.loads((root / "source-manifest-windows.json").read_text(encoding="utf-8"))

parser = argparse.ArgumentParser()
parser.add_argument("--jobs", type=int, default=int(os.environ.get("NUMBER_OF_PROCESSORS", 8)))
args = parser.parse_args()
if args.jobs < 1:
    raise SystemExit("--jobs must be positive")

work = root / ".build-windows"
work.mkdir(exist_ok=True)
archive = work / "godot-source.tar.gz"

# --- Download + verify pinned Godot source ---------------------------------
if not archive.exists():
    print(f"Downloading pinned Godot source {manifest['source_commit'][:12]} ...", flush=True)
    urllib.request.urlretrieve(manifest["source_archive_url"], archive)
if hashlib.sha256(archive.read_bytes()).hexdigest() != manifest["source_archive_sha256"]:
    raise SystemExit("Source archive checksum mismatch")

with tarfile.open(archive) as tar:
    directory = work / tar.getnames()[0].split("/")[0]
    if not directory.exists():
        print("Extracting source ...", flush=True)
        tar.extractall(work, filter="data")

# --- Apply patch via git apply ---------------------------------------------
patch_path = root / manifest["patch_file"]
if hashlib.sha256(patch_path.read_bytes()).hexdigest() != manifest["patch_sha256"]:
    raise SystemExit("Patch checksum mismatch")

def patched() -> bool:
    return all(
        hashlib.sha256((directory / name).read_bytes()).hexdigest() == expected
        for name, expected in manifest["patched_file_sha256"].items()
    )

if not patched():
    print("Applying Windows rendering patch ...", flush=True)
    apply_patch(directory, patch_path.read_text(encoding="utf-8"))
    if not patched():
        raise SystemExit("Patched source checksums mismatch - patch did not apply cleanly")

# --- venv + SCons ----------------------------------------------------------
environment = root / ".venv-windows"
if not environment.exists():
    print("Creating venv ...", flush=True)
    venv.create(environment, with_pip=True)
python = environment / "Scripts" / "python.exe" if os.name == "nt" else environment / "bin" / "python"
scons = environment / "Scripts" / "scons.exe" if os.name == "nt" else environment / "bin" / "scons"
subprocess.run(
    [str(python), "-m", "pip", "install", "--disable-pip-version-check",
     *[f"{name}=={version}" for name, version in manifest["build_dependencies"].items()]],
    check=True,
)

env = os.environ.copy()
env["CCACHE_DIR"] = str(work / "ccache")
command = [str(scons), *manifest["build_command"][1:], "-j" + str(args.jobs)]
print("Building:", " ".join(command), flush=True)
subprocess.run(command, cwd=directory, env=env, check=True)

binary = directory / "bin" / "godot.windows.template_debug.x86_64.exe"
if not binary.exists():
    raise SystemExit(f"Expected binary not found: {binary}")

with binary.open("rb") as handle:
    digest = hashlib.file_digest(handle, "sha256").hexdigest()
(root / "build-result-windows.json").write_text(
    json.dumps({
        "binary": str(binary),
        "sha256": digest,
        "bytes": binary.stat().st_size,
        "source_commit": manifest["source_commit"],
        "patch_sha256": manifest["patch_sha256"],
        "build_command": command,
    }, indent=2) + "\n",
    encoding="utf-8",
)
print(f"DONE: {binary} ({binary.stat().st_size} bytes)", flush=True)
