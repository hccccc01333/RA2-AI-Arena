"""Fit a first-wave delay policy from paired, engine-settled demonstrations."""

import argparse
import gzip
import json
from collections import defaultdict
from pathlib import Path
from statistics import median_low


def sample(file):
    with gzip.open(file, "rt", encoding="utf8") as f:
        head = json.loads(next(f))
        starts = [None, None]
        tick = 0
        for line in f:
            d = json.loads(line)
            if "end" in d:
                r = d["end"]["reason"]
                if r not in ("victory", "defeat"):
                    return
                seat = int(r == "defeat")
                if starts[seat] is not None:
                    return head["game"]["map"], starts[seat]
                return
            for i, orders in enumerate(d["orders"]):
                if starts[i] is None and any(
                    o["action"] == "attack_move" for o in orders
                ):
                    starts[i] = tick
            tick = d["tick"]
    raise ValueError("unsettled file")


def fit(files):
    rows = defaultdict(list)
    for file in files:
        s = sample(file)
        if s:
            rows[s[0]].append(s[1])
    if not rows:
        raise ValueError("no settled demonstrations with an attack move")
    return {m: median_low(t) for m, t in sorted(rows.items())}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    data = fit(a.folder.rglob("match.jsonl.gz"))
    a.output.parent.mkdir(parents=True, exist_ok=True)
    with a.output.open("x", encoding="utf8") as f:
        json.dump(data, f)
    print(data)
