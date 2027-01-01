"""Only publish an allow-listed summary to docs/data.js, using GitHub compare-and-set."""

import base64
import json

from .ladder import public_pool
from .league import standings
from .roster import CODEWAR_SOURCE, check
from .seasons import aggregate, completed, now
from .submissions import api

FILE = "contents/docs/data.js"


def fields(row, keys):
    return {k: row[k] for k in keys.split() if k in row}


def snapshot(rows, entries=None, remote=None):
    official = [r for r in rows if r.get("category") in ("weekly", "ladder")]
    check(official, "no scored season")
    latest = official[-1]
    if latest.get("pr"):
        series = [
            r
            for r in official
            if r.get("pr") == latest["pr"] and r["roster"] == latest["roster"]
        ]
        games = [g for r in series for g in r["games"]]
        latest = dict(latest, games=games, **standings(latest["roster"], games))
    months = {}
    seasons = aggregate(official)
    for m, season in seasons.items():
        months[m] = {
            "events": len(season["events"]),
            "games": len(season["games"]),
            "rows": [
                fields(p, "bot version track elo wins losses stalls")
                for p in season["overall"]
            ],
        }
    board = [
        fields(
            p,
            "id author version track source license wins losses elo stalls unrated errors",
        )
        for p in latest["overall"]
    ]
    # Old score records retain the original release URL. Only adjust the public link.
    for player in board:
        if player["id"] == "codewar" and player["version"] == "1.0.0":
            player["source"] = CODEWAR_SOURCE
    data = fields(latest, "season category seed week pr kind issue")
    if entries is not None:
        month = now().strftime("%Y%m")
        data["pool"] = public_pool(entries, seasons.get(month, {}))
        data["poolMonth"] = month
        data["rounds"] = [
            dict(
                fields(r, "season kind issue"),
                games=[fields(g, "map players reason") for g in r["games"]],
            )
            for r in reversed(
                [r for r in official if r.get("kind") in ("auto", "challenge")][-50:]
            )
        ]
    if remote is not None:
        data["remote"] = {
            "players": [fields(v, "id version") for v in remote.values()],
            "months": {},
        }
        for key, part in aggregate(rows, ("remote",)).items():
            data["remote"]["months"][key] = {
                "games": len(part["games"]),
                "rows": [
                    fields(p, "bot version track elo wins losses stalls")
                    for p in part["overall"]
                ],
            }
    data.update(
        months=months,
        overall=board,
        open=[p for p in board if p["track"] == "open"],
        games=[fields(g, "map seed players reason tick") for g in latest["games"]],
    )
    return data


def encode(data):
    return (
        "window.ARENA="
        + json.dumps(
            data, ensure_ascii=True, separators=(",", ":"), sort_keys=True
        ).replace("<", "\\u003c")
        + ";\n"
    ).encode()


def reconcile(data, *, check_pages=False):
    remote = api(FILE + "?ref=main")
    raw = base64.b64decode(remote["content"])
    if raw == encode(data):
        return False
    if check_pages:
        # Coalesce all fresh scores while the previous site build owns the queue.
        status = api("pages/builds/latest")["status"]
        check(
            status not in {"building", "queued", "pending"},
            "Pages busy; retry on next poll",
        )
    prev = json.loads(
        raw.decode().strip().removeprefix("window.ARENA=").removesuffix(";")
    )
    for month, v in prev.get("months", {}).items():
        check(
            data["months"].get(month, {}).get("games", 0) >= v["games"],
            "refusing stale standings",
        )
    for month, v in prev.get("remote", {}).get("months", {}).items():
        check(
            data.get("remote", {}).get("months", {}).get(month, {}).get("games", 0)
            >= v["games"],
            "refusing stale remote scores",
        )
    check(prev["season"] <= data["season"], "refusing older event")
    api(
        FILE,
        {
            "message": "Arena: sync verified scores " + data["season"],
            "sha": remote["sha"],
            "branch": "main",
            "content": base64.b64encode(encode(data)).decode(),
        },
    )
    return True


def publish(entries=None, remote=None):
    data = snapshot(completed(), entries, remote)
    return reconcile(data, check_pages=True)
