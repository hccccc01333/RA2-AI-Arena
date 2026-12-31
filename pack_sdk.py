"""Produce a reproducible source SDK bundle without private match data."""

import sys
import zipfile
from pathlib import Path

FILES = [
    "LICENSE",
    "sdk.py",
    "REMOTE.md",
    "arena_client.py",
    "arena_tunnel.py",
    "tunnel-requirements.txt",
    "requirements.txt",
    "remote_starter.py",
    "pyproject.toml",
    "CONTRIBUTING.md",
    "TRAINING.md",
    "bots/starter.py",
    "bots/__init__.py",
    "training/fit.py",
    "training/play.py",
    "training/demo.py",
    "training/__init__.py",
    "examples/open.json",
    "examples/closed.json",
    "examples/Dockerfile",
    ".dockerignore",
]


def pack(dst):
    dst.parent.mkdir(exist_ok=True, parents=True)
    with zipfile.ZipFile(dst, "x") as z:
        for name in FILES:
            z.writestr(
                zipfile.ZipInfo(name),
                Path(name).read_bytes(),
                compress_type=zipfile.ZIP_DEFLATED,
            )
    print(dst)


if __name__ == "__main__":
    pack(Path(sys.argv[1]))
