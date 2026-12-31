"""Prepare a separate public worktree. Never push the private repository history."""

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PUBLIC = ROOT / "local/public"


def build():
    paths = (
        subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT)
        .decode()
        .split("\0")
    )
    for name in paths:
        if not name or name.startswith(("docs/matches/", "docs/seasons/", "local/")):
            continue
        src = ROOT / name
        if src.is_symlink() or name.endswith(
            (".pt", ".log", ".gz", ".exe", ".pem", ".vrep", ".env")
        ):
            raise ValueError(name)
        dst = PUBLIC / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        if name == "docs/data.js":
            d = json.loads(
                src.read_text(encoding="utf8")
                .strip()
                .removeprefix("window.ARENA=")
                .removesuffix(";")
            )
            from arena.seasons import completed
            from arena.sync import snapshot, encode
            rows=completed()
            if any(r.get("category") in ("ladder","weekly") for r in rows):
                dst.write_bytes(encode(snapshot(rows)))
                continue
            for game in d["games"]:
                for k in ["file", "orders", "analysis", "sha256", "opening"]:
                    game.pop(k, None)
            for team in [*d["overall"], *d["open"], *d["roster"].values()]:
                team.pop("model", None)
            d.pop("engine", None)
            dst.write_text(
                "window.ARENA=" + json.dumps(d).replace("<", "\\u003c") + ";\n",
                encoding="utf8",
            )
        elif name == "README.md":
            dst.write_text(
                src.read_text(encoding="utf8").replace(
                    "D:\\Projects\\RA2-Evolution", "C:\\Games\\RA2-Evolution"
                ),
                encoding="utf8",
            )
        else:
            dst.write_bytes(src.read_bytes())


if __name__ == "__main__":
    build()
