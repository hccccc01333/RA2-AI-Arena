"""Generate a static snapshot. Private logs never enter docs."""

import json
import re
import shutil

from .league import standings
from .match import digest
from .roster import ROOT, check


def build(folder, replays):
    data = json.loads((folder / "league.json").read_text(encoding="utf8"))
    stamp = data["season"]
    check(re.fullmatch(r"[0-9]{8}T[0-9]{12}Z", stamp), "season")
    data.update(standings(data["roster"], data["games"]))
    site = ROOT / "docs"
    for i, g in enumerate(data["games"]):
        check(g["reason"] != "error", "cannot publish incomplete tournament")
        replay = folder / f"{i:04}" / "match.jsonl.gz"
        check(digest(replay) == g["sha256"], "replay checksum")
        if replays:
            target = site / "matches" / stamp / replay.parent.name
            target.mkdir(parents=True, exist_ok=True)
            dst = target / replay.name
            if not dst.exists():
                shutil.copyfile(replay, dst)
            check(digest(dst) == g["sha256"], "existing replay differs")
            g["file"] = dst.relative_to(site).as_posix()
    text = (
        "window.ARENA="
        + json.dumps(data, ensure_ascii=True).replace("<", "\\u003c")
        + ";\n"
    )
    archive = site / "seasons"
    archive.mkdir(exist_ok=True)
    snapshot = archive / (stamp + ("-public" if replays else "") + ".js")
    if snapshot.exists():
        check(snapshot.read_text(encoding="utf8") == text, "snapshot already exists")
    else:
        snapshot.write_text(text, encoding="utf8")
    (site / "data.js").write_text(text, encoding="utf8")
    print(site / "index.html")
