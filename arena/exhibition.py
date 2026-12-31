"""Publish a replay-verified cross-machine exhibition separately from both ladders."""

import argparse
import base64
import json
from pathlib import Path

from .match import digest, verify
from .roster import MAPS, ROOT, check
from .seasons import aggregate
from .submissions import api
from .sync import fields

TARGET = "contents/docs/remote-check.json"


def summary(folder):
    folder = folder.resolve()
    check(
        folder.parent == (ROOT / "local/checks").resolve()
        and folder.name.startswith("cross-"),
        "not an exhibition",
    )
    marker = json.loads((folder / "verified.json").read_text())
    out = folder / "event"
    data = json.loads((out / "league.json").read_text())
    check(
        data["category"] == "remote"
        and data["kind"] == "auto"
        and len(data["games"]) == 2,
        "invalid event",
    )
    check(
        data["season"] == marker["season"]
        and marker["connection"] in ("ssh-agent", "wss", "tunnel"),
        "invalid marker",
    )
    check(
        set(data["roster"]) == {"linux-guard", "windows-spear"},
        "unexpected demo lineup",
    )
    for game in data["games"]:
        path = (out / game["attempt"] / "match.jsonl.gz").resolve()
        check(
            path.is_relative_to(out) and digest(path) == game["sha256"],
            "replay changed",
        )
        check(
            game["map"] in MAPS and all(game[k] == v for k, v in verify(path).items()),
            "replay failed",
        )
    month = aggregate([data], ("remote",))[data["season"][:6]]
    clean = {
        "category": "exhibition",
        "kind": "auto",
        "connection": marker["connection"],
        "season": data["season"],
        "rows": [
            fields(p, "bot version track elo wins losses stalls")
            for p in month["overall"]
        ],
        "games": [fields(g, "map players tick reason") for g in data["games"]],
    }
    check(clean == marker, "summary mismatch")
    return clean


def publish(data):
    content = (json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n").encode()
    upload = {
        "message": "Sync verified exhibition " + data["season"],
        "branch": "main",
        "content": base64.b64encode(content).decode(),
    }
    if any(x["name"] == "remote-check.json" for x in api("contents/docs?ref=main")):
        previous = api(TARGET + "?ref=main")
        old = base64.b64decode(previous["content"])
        if old == content:
            return False
        check(
            json.loads(old)["season"] < data["season"],
            "newer verification already online",
        )
        upload["sha"] = previous["sha"]
    api(TARGET, upload)
    check(
        base64.b64decode(api(TARGET + "?ref=main")["content"]) == content,
        "remote mismatch",
    )
    return True


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("directory", type=Path)
    p.add_argument("--publish", action="store_true")
    args = p.parse_args()
    result = summary(args.directory)
    print(result)
    if args.publish:
        print("Published" if publish(result) else "Already synchronized")
