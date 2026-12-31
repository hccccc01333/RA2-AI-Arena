"""Play fitted timing policy on independent seeds against both scripted opponents."""

import argparse
import random
from pathlib import Path

from .league import schedule, write
from .match import digest, match
from .pool import POOL, stamp
from .roster import MAPS, check


def evaluate(policy, seed):
    check(policy.is_file(), "fit the student first")
    learned = {"id": "arena.student", "policy": str(policy.resolve())}
    folder = POOL / ("evaluation-" + stamp())
    folder.mkdir(parents=True)
    games = []
    rng = random.Random(seed)
    for i, m in enumerate(MAPS):
        other = "guard" if i % 2 else "spear"
        for g, players in schedule(
            ["arena.student", other], [m], 1, rng.randrange(2**31)
        ):
            row = match(
                folder / f"{len(games):04}",
                g,
                [learned if k == "arena.student" else {"id": other} for k in players],
            )
            games.append(row)
            write(folder / f"result{len(games) - 1}.json", row)
            print(m, players, row["reason"], flush=True)
    wins = sum(
        g["reason"] == ("victory" if g["players"][0] == "arena.student" else "defeat")
        for g in games
    )
    losses = sum(g["reason"] in ("victory", "defeat") for g in games) - wins
    write(
        folder / "summary.json",
        {
            "wins": wins,
            "losses": losses,
            "seed": seed,
            "policy": digest(policy),
            "games": games,
        },
    )
    print(folder, wins, losses, len(games) - wins - losses)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("policy", type=Path)
    p.add_argument("--seed", type=int, default=390263)
    a = p.parse_args()
    evaluate(a.policy, a.seed)
