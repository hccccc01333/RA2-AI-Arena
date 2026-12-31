"""Local trusted checkpoints only. Champion selection is arena scoped."""

import argparse
import datetime
import json
import random
import re
import shutil
from collections import Counter

from .league import schedule, write
from .match import EV, digest, match
from .roster import MAPS, ROOT, check

POOL = ROOT / "local" / "pool"
SOURCE = EV / "results/repair_20261230"


def stamp():
    return datetime.datetime.now(datetime.UTC).strftime("%Y%m%dT%H%M%S%fZ")


def resolve(key):
    check(re.fullmatch("[a-f0-9]{64}", key), "checkpoint id")
    p = POOL / (key + ".pt")
    check(p.is_file() and digest(p) == key, "incorrect checkpoint")
    return p


def snapshot(p):
    POOL.mkdir(parents=True, exist_ok=True)
    key = digest(p)
    dest = POOL / (key + ".pt")
    if not dest.exists():
        with p.open("rb") as src, dest.open("xb") as dst:
            shutil.copyfileobj(src, dst)
    resolve(key)
    return key


def history():
    return [json.loads(p.read_text()) for p in sorted(POOL.glob("champion-*.json"))]


def active():
    rows = history()
    if not rows:
        p = SOURCE / "round25/p4.pt"
        check(
            digest(p)
            == json.loads((p.parent / "recommended.json").read_text())["sha256"],
            "unapproved baseline",
        )
        return snapshot(p)
    key = rows[-1]["model"]
    resolve(key)
    return key


def init():
    for n in [23, 24, 25]:
        rec = json.loads((SOURCE / f"round{n}/recommended.json").read_text())
        path = EV / rec["model"]
        check(digest(path) == rec["sha256"], "historical hash mismatch")
        key = snapshot(path)
        dest = POOL / f"champion-000{n}.json"
        if not dest.exists():
            write(dest, {"model": key, "source": f"round{n}"})
    print("champions", len(history()), "active", active())


def model(key):
    return {"id": "evolution", "model": key}


def gate(games):
    check(len(games) >= 8 and len(games) % 2 == 0, "incomplete challenge")
    wins = 0
    maps = Counter()
    seeds = set()
    for a, b in zip(games[::2], games[1::2]):
        check(
            a["opening"] == b["opening"]
            and a["seed"] == b["seed"]
            and a["map"] == b["map"]
            and a["seed"] not in seeds,
            "unpaired starts",
        )
        seeds.add(a["seed"])
        check(
            a["players"] == ["candidate", "champion"]
            and b["players"] == ["champion", "candidate"],
            "seat mismatch",
        )
        if any(x["reason"] not in ("victory", "defeat") for x in (a, b)):
            return False
        n = int(a["reason"] == "victory") + int(b["reason"] == "defeat")
        maps[a["map"]] += n
        wins += n
    return (
        set(maps) == set(MAPS)
        and min(maps.values()) >= 1
        and wins / len(games) >= 0.625
    )


def series(train, checkpoint, seed):
    init()
    old = active()
    path = (SOURCE / checkpoint).resolve()
    check(
        path.is_relative_to(SOURCE.resolve()) and path.suffix == ".pt",
        "use a trusted local checkpoint",
    )
    candidate = snapshot(path)
    check(train or candidate != old, "same checkpoint")
    folder = POOL / stamp()
    folder.mkdir()
    teams = {"candidate": model(candidate), "champion": model(old)}
    rng = random.Random(seed)
    jobs = []
    if train:
        rivals = [("rush", {"id": "spear"}), ("hold", {"id": "guard"})]
        rivals.extend(
            ("history" + str(i), model(h["model"]))
            for i, h in enumerate(history())
            if h["model"] != candidate
        )
        for i, (k, rival) in enumerate(rivals):
            teams[k] = rival
            jobs.extend(
                schedule(["candidate", k], [list(MAPS)[i % 4]], 1, rng.randrange(2**31))
            )
    else:
        jobs = list(schedule(["candidate", "champion"], list(MAPS), 1, seed))
    write(folder / "schedule.json", {"teams": teams, "jobs": jobs, "seed": seed})
    games = []
    for i, (g, pair) in enumerate(jobs):
        row = match(folder / f"{i:04}", g, [teams[k] for k in pair])
        row["players"] = pair
        games.append(row)
        write(folder / f"result{i}.json", row)
        print(i, pair, g, row["reason"], row["analysis"]["flags"], flush=True)
    promoted = not train and gate(games)
    result = {
        "old": old,
        "candidate": candidate,
        "promoted": promoted,
        "games": games,
        "loss_signals": Counter(k for g in games for k in g["analysis"]["flags"]),
    }
    if train:
        from training.fit import fit

        result["policy"] = fit(folder.glob("*/match.jsonl.gz"))
        write(folder / "student.json", result["policy"])
    write(folder / "summary.json", result)
    if promoted:
        check(active() == old, "champion changed, rerun")
        write(
            POOL / ("champion-" + stamp() + ".json"),
            {"model": candidate, "source": folder.name},
        )
    print(folder, "promoted", promoted)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["init", "train", "challenge"])
    ap.add_argument("--checkpoint", default="round26/p4.pt")
    ap.add_argument("--seed", type=int)
    a = ap.parse_args()
    if a.action == "init":
        init()
    else:
        series(
            a.action == "train",
            a.checkpoint,
            a.seed if a.seed is not None else random.SystemRandom().randrange(2**31),
        )
