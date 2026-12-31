"""Paired round robin and Elo. Both legs share pre-pair ratings."""

import datetime
import itertools
import json
import random

from .match import ENGINE, digest, match
from .roster import BUILTIN, MAPS, ROOT, check, registry


def schedule(ids, maps, repeat, seed):
    check(len(ids) == len(set(ids)) >= 2 and repeat >= 1, "invalid lineup")
    check(len(maps) == len(set(maps)) >= 1 and set(maps) <= MAPS.keys(), "maps")
    rng = random.Random(seed)
    for _ in range(repeat):
        for m in maps:
            s = rng.randrange(2**31)
            for a, b in itertools.combinations(ids, 2):
                yield {"map": m, "seed": s}, [a, b]
                yield {"map": m, "seed": s}, [b, a]


def standings(roster, games):
    stats = {
        k: dict(**v, elo=1500.0, wins=0, losses=0, stalls=0, errors=0, unrated=0)
        for k, v in roster.items()
    }
    check(len(games) % 2 == 0, "missing leg")
    for g, h in zip(games[::2], games[1::2]):
        check(
            g["players"] == h["players"][::-1]
            and all(g[k] == h[k] for k in ("map", "seed")),
            "pair mismatch",
        )
        a, b = [stats[k] for k in g["players"]]
        if "error" in (g["reason"], h["reason"]):
            for team in (a, b):
                team["errors"] += 1
            continue
        check(g["opening"] == h["opening"], "opening mismatch")
        if any(x["reason"] not in ("victory", "defeat") for x in (g, h)):
            for team in (a, b):
                team["stalls"] += sum(x["reason"] == "stalemate" for x in (g, h))
                team["unrated"] += 2
            continue
        score = int(g["reason"] == "victory") + int(h["reason"] == "defeat")
        delta = 24 * (score - 2 / (1 + 10 ** ((b["elo"] - a["elo"]) / 400)))
        for team, w, d in [(a, score, delta), (b, 2 - score, -delta)]:
            team["wins"] += w
            team["losses"] += 2 - w
            team["elo"] += d
    rows = sorted(stats.values(), key=lambda t: (-t["elo"], t["id"]))
    for r in rows:
        r["elo"] = round(r["elo"], 2)
    return {"overall": rows, "open": [r for r in rows if r["track"] == "open"]}


def write(p, data):
    with p.open("x", encoding="utf8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def run(args, *, observe=None, category="league", week=None):
    r = registry()
    lineup = {k: r[k].copy() for k in args.players}
    jobs = list(schedule(args.players, args.maps, args.repeat, args.seed))
    check(
        all(k in BUILTIN for k in lineup) or args.isolated_worker,
        "external images disabled",
    )
    if "evolution" in lineup:
        from .pool import active

        lineup["evolution"]["model"] = active()
    stamp = datetime.datetime.now(datetime.UTC).strftime("%Y%m%dT%H%M%S%fZ")
    out = ROOT / "local" / stamp
    out.mkdir(parents=True)
    print(out, flush=True)
    meta = {
        "season": stamp,
        "category": category,
        "week": week,
        "engine": digest(ENGINE),
        "seed": args.seed,
        "roster": lineup,
    }
    write(out / "schedule.json", dict(**meta, jobs=jobs))
    games = []
    for i, (game, ids) in enumerate(jobs):
        folder = out / f"{i:04}"
        try:

            def watch(views, game=game, ids=ids, i=i):
                observe(game, ids, i, len(jobs), views)

            row = match(
                folder,
                game,
                [lineup[k] for k in ids],
                args.isolated_worker,
                watch=watch if observe else None,
            )
        except Exception as e:  # noqa: BLE001 - isolate each failed fixture and retain evidence
            row = dict(**game, players=ids, reason="error")
            print(type(e).__name__, str(e)[:400], flush=True)
            write(out / f"error{i}.json", {"details": str(e)})
        games.append(row)
        write(out / f"result{i}.json", row)
        print(i, ids, game, row["reason"], row.get("tick"), flush=True)
    data = dict(**meta, games=games, **standings(lineup, games))
    write(out / "league.json", data)
    check(
        not any(g["reason"] == "error" for g in games),
        "match failure(s), see local logs",
    )
    return out
