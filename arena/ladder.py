"""Scheduling only. A request can name IDs, never supply a command or image."""

import re
from collections import Counter
from datetime import datetime, timedelta
from itertools import combinations

from .roster import BUILTIN, registry
from .seasons import version_id
from .submissions import OWNER

TITLE = re.compile(r"\[challenge\] ([a-z][a-z0-9-]{1,39}) vs ([a-z][a-z0-9-]{1,39})")


def current(records):
    """Only the newest approved registration for each ID is active."""
    by_id = {}
    for sub in sorted(records, key=lambda s: s["pr"]):
        by_id[sub["entry"]["id"]] = sub
    return by_id


def roster(subs, model):
    local = registry()
    entries = {k: local[k] for k in BUILTIN}
    entries["evolution"] = dict(entries["evolution"], model=model)
    entries.update({k: s["entry"] for k, s in subs.items()})
    return entries


def ratings(entries, season):
    points = {p["id"]: p["elo"] for p in season.get("overall", [])}
    return {k: points.get(version_id(k, v), 1500.0) for k, v in entries.items()}


def challenge(issue, entries, subs, at):
    """Use the PR creator's numeric GitHub ID; author in the manifest is display only."""
    if "pull_request" in issue or issue.get("state") != "open":
        return None
    match = TITLE.fullmatch(issue.get("title", "").strip())
    if not match:
        return None
    a, b = match.groups()
    if a == b or a not in entries or b not in entries:
        return None
    author = issue.get("user") or {}
    creator = subs.get(a, {}).get("user_id")
    if author.get("login") != OWNER and not (creator and creator == author.get("id")):
        return None
    try:
        age = at - datetime.fromisoformat(issue["created_at"])
        if not timedelta(0) <= age < timedelta(days=7):
            return None
        n = int(issue["number"])
    except (ValueError, TypeError, KeyError):
        return None
    if n <= 0:
        return None
    return {"kind": "challenge", "players": [a, b], "issue": n}


def select(entries, season, rows, ready, requests, day):
    """One automatic round daily. Prefer rested players, similar Elo and new opponents."""
    today = [
        r
        for r in rows
        if r.get("kind") in ("auto", "challenge") and r["season"][:8] == day
    ]
    issued = {r["issue"] for r in rows if r.get("issue")}
    named = [r["games"][0]["players"] for r in today if r["kind"] == "challenge"]
    for req in sorted(requests, key=lambda r: r["issue"]):
        a, b = req["players"]
        if req["issue"] in issued or not {a, b} <= ready:
            continue
        if any(x == a or {x, y} == {a, b} for x, y in named):
            continue
        yield req
    last = {}
    for r in rows:
        if r.get("kind") == "auto":
            for k in r["games"][0]["players"]:
                last[k] = r["season"][:8]
    available = sorted(k for k in ready if last.get(k) != day)
    points = ratings(entries, season)
    played = Counter(season.get("played", []))

    def cost(pair):
        a, b = pair
        # After an odd round the player who sat out gets first choice.
        return (
            min(last.get(a, ""), last.get(b, "")),
            abs(points[a] - points[b]) + 70 * played[pair],
            a,
            b,
        )

    for a, b in sorted(combinations(available, 2), key=cost):
        yield {"kind": "auto", "players": [a, b]}


def public_pool(entries, season):
    points = ratings(entries, season)
    return [
        {"id": k, "version": v["version"], "track": v["track"], "elo": points[k]}
        for k, v in sorted(
            entries.items(), key=lambda pair: (-points[pair[0]], pair[0])
        )
    ]
