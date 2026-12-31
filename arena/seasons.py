"""Season aggregation, rating-based pairings and weekly scheduling."""

import json
from datetime import UTC, datetime, timedelta
from itertools import combinations

from .league import standings
from .roster import ROOT, check


def now():
    return datetime.now(UTC)


def recent_week(dt):
    monday = dt.replace(hour=0, minute=17, second=0, microsecond=0) - timedelta(
        days=dt.weekday()
    )
    return monday if dt >= monday else monday - timedelta(days=7)


def rank_pair(ids, ranked, played):
    check(len(set(ids)) >= 2, "two distinct players required")
    rating = {r["id"]: r["elo"] for r in ranked}

    def priority(pair):
        a, b = pair
        games = played.count(tuple(sorted(pair)))
        return (abs(rating.get(a, 1500) - rating.get(b, 1500)) + games * 70, a, b)

    return list(min(combinations(sorted(set(ids)), 2), key=priority))


def version_id(name, entry):
    ident = name + "@" + entry["version"]
    if "model" in entry:
        ident += "-" + entry["model"][:12]
    if "image" in entry:
        ident += "-" + entry["image"][-12:]
    if "token_hash" in entry:
        ident += "-" + entry["token_hash"][:12]
    return ident


def aggregate(rows, categories=("weekly", "ladder")):
    seasons = {}
    for data in rows:
        if data.get("category") not in categories:
            continue
        key = data["season"][:6]
        part = seasons.setdefault(
            key, {"roster": {}, "games": [], "played": [], "events": []}
        )
        # A new model version starts with a fresh rating.
        ids = {}
        for name, entry in data["roster"].items():
            ident = version_id(name, entry)
            ids[name] = ident
            part["roster"][ident] = dict(entry, id=ident, bot=name)
        for g in data["games"]:
            part["games"].append(dict(g, players=[ids[k] for k in g["players"]]))
        part["played"].extend(tuple(sorted(g["players"])) for g in data["games"][::2])
        part["events"].append(
            {
                "id": data["season"],
                "category": data["category"],
                "week": data.get("week"),
                "games": len(data["games"]),
                "winner": data["overall"][0]["id"]
                if data["overall"] and data["overall"][0]["wins"]
                else None,
            }
        )
    for part in seasons.values():
        part.update(standings(part["roster"], part["games"]))
    return seasons


def completed():
    rows = []
    for p in sorted((ROOT / "local").glob("*/league.json")):
        try:
            d = json.loads(p.read_text(encoding="utf8"))
        except json.JSONDecodeError:
            continue
        if not any(g["reason"] == "error" for g in d["games"]):
            rows.append(d)
    return sorted(rows, key=lambda r: r["season"])
