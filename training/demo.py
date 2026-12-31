"""Offline tutorial using synthetic commands. No proprietary maps or recordings."""

import gzip
import json
import subprocess
import sys
from pathlib import Path

from .fit import fit


def demo(folder):
    folder.mkdir(parents=True)
    files = []
    for i, wait in enumerate((32, 64, 320)):
        replay = folder / str(i) / "match.jsonl.gz"
        replay.parent.mkdir()
        files.append(replay)
        with gzip.open(replay, "xt", encoding="utf8") as f:
            rows = [{"game": {"map": "Tutorial"}}]
            for tick in range(0, wait + 32, 32):
                batch = (
                    []
                    if tick != wait
                    else [{"action": "attack_move", "unit": 7, "x": 55, "y": 39}]
                )
                rows.append({"orders": [batch, []], "tick": tick + 32})
            rows.append({"end": {"reason": "victory"}})
            for row in rows:
                f.write(json.dumps(row) + "\n")
    policy = folder / "student.json"
    with policy.open("x", encoding="utf8") as f:
        json.dump(fit(files), f)
    frames = [
        {
            "tick": t,
            "game": {"map": "Tutorial", "goal": [55, 39]},
            "observation": {
                "tick": t,
                "units": [{"id": 7, "type_name": "HTNK", "x": 30, "y": 50}],
                "contacts": [],
            },
        }
        for t in (0, 32, 64)
    ]
    res = subprocess.run(
        [sys.executable, "-B", "-m", "training.play", str(policy)],
        input="".join(json.dumps(v) + "\n" for v in frames),
        text=True,
        capture_output=True,
        timeout=10,
        check=True,
    )
    out = [json.loads(line)["orders"] for line in res.stdout.splitlines()]
    if [len(r) for r in out] != [0, 0, 1] or out[-1][0]["action"] != "attack_move":
        raise RuntimeError(out)
    print("Synthetic tutorial passed. First attack tick 64.", policy)


if __name__ == "__main__":
    demo(Path(sys.argv[1]))
