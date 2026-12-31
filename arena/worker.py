"""One trusted referee per machine. Approved registrations are data only."""

import argparse
import contextlib
import json
import os
import secrets
import sys
import threading
import time
from functools import partial

from . import isolation, ladder, pool, sync
from .league import schedule, standings, write
from .match import ENGINE, digest, match, verify
from .roster import MAPS, ROOT, check, registry
from .seasons import aggregate, completed, now
from .submissions import Inbox, api, approval, approved_open, pages

LOCAL = ROOT / "local"
STATE = LOCAL / "worker"
INTERVAL = 60
ACTIVE = None
LINK = None
REMOTE = {}


def read(p):
    return json.loads(p.read_text(encoding="utf8"))


def once(p, data):
    # A hard link exposes only a complete file. All attempts remain available.
    if p.exists():
        return read(p)
    src = p.with_name(p.name + "." + secrets.token_hex(8) + ".saved")
    write(src, data)
    os.link(src, p)
    return data


@contextlib.contextmanager
def singleton():
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / "worker.lock").open("a+b") as lock:
        lock.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def status(state, **kw):
    event = {"at": pool.stamp(), "status": state, **kw}
    print(json.dumps(event), flush=True)
    (STATE / "status.json").write_text(json.dumps(event), encoding="utf8")


def identity(sub):
    # Same entrant and digest cannot farm Elo by editing labels.
    entry = sub["entry"]
    return entry["id"] + "-" + entry["image"].split(":")[-1]


def pair_path(sub, i):
    return LOCAL / ("auto-" + identity(sub) + "-" + str(i))


def pending(sub):
    return next(
        (
            i
            for i in range(len(MAPS))
            if not (pair_path(sub, i) / "league.json").exists()
        ),
        None,
    )


def approved_now(sub):
    if approved_open(sub["pr"]) == sub:
        return
    path = "participants/" + sub["entry"]["id"] + ".json"
    check(approval(api("contents/" + path + "?ref=main")) == sub, "approval changed")


def plan(sub):
    dest = STATE / identity(sub)
    dest.mkdir(exist_ok=True, parents=True)
    p = dest / "plan.json"
    if p.exists():
        return read(p)
    seed = secrets.randbits(31)
    teams = {
        "evolution": dict(registry()["evolution"], model=pool.active()),
        sub["entry"]["id"]: sub["entry"],
    }
    jobs = list(schedule(list(teams), list(MAPS), 1, seed))
    return once(
        p,
        {
            "teams": teams,
            "jobs": jobs,
            "seed": seed,
            "engine": digest(ENGINE),
            "registration": sub,
        },
    )


def play_pair(sub, i):
    isolation.space()
    job = plan(sub)
    check(
        job["registration"]["entry"] == sub["entry"], "same image with altered metadata"
    )
    check(job["engine"] == digest(ENGINE), "engine changed")
    entry = sub["entry"]
    info = {"pr": sub["pr"], "player": entry["id"], "pair": i + 1}
    status("preparing", **info)
    play_verified(
        pair_path(sub, i), job, i, info, lambda: approved_now(sub), {"pr": sub["pr"]}
    )


def play_verified(out, job, i, info, authorize, meta):
    out.mkdir(exist_ok=True, parents=True)
    teams = job["teams"]
    is_remote = any(t["track"] == "remote" for t in teams.values())
    if is_remote:
        check(LINK is not None, "remote service offline")
    check(job["engine"] == digest(ENGINE), "engine changed")
    authorize()
    for team in teams.values():
        if "image" in team:
            isolation.pull(team["image"])
    results = []
    for seat, (game, ids) in enumerate(job["jobs"][2 * i : 2 * i + 2]):
        cache = out / f"result{seat}.json"
        if not cache.exists():
            authorize()
            isolation.space()
            folder = out / (str(seat) + "-" + pool.stamp())
            last = 0

            def observe(views, seat=seat, game=game, ids=ids):
                nonlocal last
                if is_remote:
                    LINK.watch(views, ids, game)
                if time.monotonic() - last >= 5:
                    isolation.space()
                    status(
                        "playing",
                        **info,
                        leg=seat + 1,
                        map=game["map"],
                        tick=views[0]["tick"],
                    )
                    last = time.monotonic()

            opts = {"remote": LINK} if is_remote else {}
            try:
                row = match(
                    folder, game, [teams[k] for k in ids], True, watch=observe, **opts
                )
            finally:
                if is_remote:
                    LINK.finish(ids)
            status("verifying", **info, leg=seat + 1)
            replay = folder / "match.jsonl.gz"
            verified = verify(replay)
            check(all(row[k] == v for k, v in verified.items()), "invalid replay")
            once(cache, dict(row, attempt=folder.name))
        result = read(cache)
        check(
            result["players"] == ids and all(result[k] == v for k, v in game.items()),
            "incorrect cached match",
        )
        check(
            digest(out / result["attempt"] / "match.jsonl.gz") == result["sha256"],
            "replay modified",
        )
        results.append(result)
    authorize()
    data = dict(
        season=pool.stamp(),
        category="remote" if is_remote else "ladder",
        seed=job["seed"],
        engine=job["engine"],
        roster=teams,
        games=results,
        **meta,
        **standings(teams, results),
    )
    once(out / "league.json", data)
    status("scored", **info, results=[g["reason"] for g in results])


def send():
    if ACTIVE is None:
        return False
    changed = sync.publish(ACTIVE, REMOTE)
    if changed:
        print(pool.stamp(), "standings published", flush=True)
    return changed


def publisher():
    while True:
        try:
            changed = send()
            (STATE / "publication.json").write_text(
                json.dumps({"at": pool.stamp(), "updated": changed, "ok": True})
            )
        except Exception as e:  # noqa: BLE001 - retry transient publication failures
            (STATE / "publication.json").write_text(
                json.dumps({"at": pool.stamp(), "ok": False, "error": type(e).__name__})
            )
            print(
                pool.stamp(),
                "sync postponed",
                type(e).__name__,
                str(e)[:90],
                flush=True,
            )
        time.sleep(INTERVAL)


def backoff(out):
    failures = sorted(out.glob("failure-*.json"))
    return bool(
        failures
        and time.time() - failures[-1].stat().st_mtime
        < min(21600, 60 * 2 ** min(9, len(failures)))
    )


def attempt(out, info, run):
    try:
        run()
        return True
    except Exception as e:  # noqa: BLE001 - Keep attempts and let other players proceed.
        out.mkdir(parents=True, exist_ok=True)
        info = dict(info, error=type(e).__name__)
        write(
            out / ("failure-" + pool.stamp() + ".json"),
            dict(info, details=str(e)[:300]),
        )
        status("retry-later", **info)
        return False


def new_fixture(out, req, entries, subs):
    ids = req["players"]
    teams = {k: entries[k] for k in ids}
    seed = secrets.randbits(31)
    game_map = secrets.choice(list(MAPS))
    out.mkdir(exist_ok=True, parents=True)
    return once(
        out / "fixture.json",
        {
            "request": req,
            "teams": teams,
            "registrations": {k: subs[k] for k in ids if k in subs},
            "engine": digest(ENGINE),
            "seed": seed,
            "jobs": list(schedule(ids, [game_map], 1, seed)),
        },
    )


def eligible(job, entries, subs, requests):
    req = job["request"]
    ids = req["players"]
    return (
        len(set(ids)) == len(ids) == 2
        and all(k in entries for k in ids)
        and job["teams"] == {k: entries[k] for k in ids}
        and job["registrations"] == {k: subs[k] for k in ids if k in subs}
        and (req["kind"] == "auto" or req in requests)
    )


def play_ranked(out, job, entries, subs, requests):
    req = job["request"]

    def authorize():
        check(eligible(job, entries, subs, requests), "fixture changed")
        for sub in job["registrations"].values():
            approved_now(sub)
        if req["kind"] == "challenge":
            issue = api("issues/" + str(req["issue"]))
            check(
                ladder.challenge(issue, entries, subs, now()) == req,
                "challenge withdrawn",
            )

    meta = {k: req[k] for k in ("kind", "issue") if k in req}
    play_verified(out, job, 0, req, authorize, meta)


def suitable(players, online):
    if online is None:
        return True
    a, b = players
    return (a in online or b in online) and all(
        online.get(k, {}).get("against") in (None, opp) for k, opp in ((a, b), (b, a))
    )


def ranked(entries, subs, ready, rows, season, online=None):
    prefix = "network-" if online is not None else "ranked-"
    at = now()
    requests = [
        r
        for issue in pages("issues?state=open&sort=created&direction=desc")
        if (r := ladder.challenge(issue, entries, subs, at))
    ]
    played = {r["issue"] for r in rows if r.get("issue")}
    day = at.strftime("%Y%m%d")
    blocked = set()
    # A crash leaves the immutable fixture and any verified legs in place.
    for path in sorted(LOCAL.glob(prefix + "*/fixture.json")):
        out = path.parent
        if (out / "league.json").exists():
            continue
        job = read(path)
        req = job["request"]
        ids = set(req["players"])
        if req.get("issue") in played or not eligible(job, entries, subs, requests):
            continue
        if not ids <= ready or ids & blocked or not suitable(req["players"], online):
            continue
        if req not in ladder.select(entries, season, rows, ids, requests, day):
            continue
        if not backoff(out) and attempt(
            out, req, partial(play_ranked, out, job, entries, subs, requests)
        ):
            return True
        blocked.update(ids)
    for req in ladder.select(entries, season, rows, ready - blocked, requests, day):
        if blocked.intersection(req["players"]) or not suitable(req["players"], online):
            continue
        out = LOCAL / (prefix + pool.stamp() + "-" + secrets.token_hex(4))
        job = new_fixture(out, req, entries, subs)
        if attempt(out, req, partial(play_ranked, out, job, entries, subs, requests)):
            return True
        blocked.update(req["players"])
    if online is not None:
        return False
    status(
        "waiting",
        remote_enabled=bool(LINK and LINK.ready),
        remote_online=len(LINK.players()) if LINK else 0,
        remote_registered=len(REMOTE),
        approved=len(subs),
        pool=len(entries),
        pending=len(entries) - len(ready),
        retrying=len(blocked),
        requests=sum(r["issue"] not in played for r in requests),
    )
    return False


def cycle(inbox):
    global ACTIVE, REMOTE
    if (STATE / "pause").exists():
        status("paused")
        return False
    jobs = inbox.fetch()
    try:
        isolation.space()
    except ValueError:
        status("disk-low")
        return False
    all_subs = ladder.current(jobs)
    network = {k: v for k, v in all_subs.items() if v["entry"]["track"] == "remote"}
    REMOTE = {k: v["entry"] for k, v in network.items()}
    if LINK:
        LINK.roster(network)
    subs = {k: v for k, v in all_subs.items() if k not in network}
    entries = ladder.roster(subs, pool.active())
    ACTIVE = entries
    ready = set(entries) - set(subs)
    for k, sub in subs.items():
        i = pending(sub)
        if i is None:
            ready.add(k)
            continue
        out = pair_path(sub, i)
        info = {"player": k, "pair": i + 1, "pr": sub["pr"]}
        if not backoff(out) and attempt(out, info, partial(play_pair, sub, i)):
            return True
    rows = completed()
    month = now().strftime("%Y%m")
    if LINK and network:
        online = {k: v for k, v in LINK.players().items() if k in network}
        if online:
            remote_entries = ladder.roster(network, entries["evolution"]["model"])
            remote_rows = [r for r in rows if r.get("category") == "remote"]
            remote_season = aggregate(remote_rows, ("remote",)).get(month, {})
            eligible_ids = (set(remote_entries) - set(network)) | set(online)
            if ranked(
                remote_entries,
                network,
                eligible_ids,
                remote_rows,
                remote_season,
                online,
            ):
                return True
    normal = [r for r in rows if r.get("category") != "remote"]
    season = aggregate(normal).get(month, {})
    return ranked(entries, subs, ready, normal, season)


def main():
    global LINK
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--once", action="store_true", help="Check once and run at most one pair"
    )
    ap.add_argument(
        "--sync", action="store_true", help="Only reconcile the public board"
    )
    a = ap.parse_args()
    with singleton():
        if a.sync:
            approved = ladder.current(Inbox().fetch())
            normal = {
                k: v for k, v in approved.items() if v["entry"]["track"] != "remote"
            }
            return sync.publish(
                ladder.roster(normal, pool.active()),
                {k: v["entry"] for k, v in approved.items() if k not in normal},
            )
        if not a.once:
            if sys.stdout is None:
                sys.stdout = sys.stderr = (STATE / "worker.log").open(
                    "a", encoding="utf8", buffering=1
                )
            (STATE / "worker.pid").write_text(str(os.getpid()))
        inbox = Inbox()
        if a.once:
            cycle(inbox)
            return send()
        config = STATE / "network.json"
        if config.is_file():
            from .network import Link

            LINK = Link(read(config))
            LINK.start()
        threading.Thread(target=publisher, daemon=True).start()
        while True:
            try:
                if cycle(inbox):
                    continue
            except Exception as e:  # noqa: BLE001 - fail closed and rescan the approved branch
                status("scan-failed", error=type(e).__name__)
            time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
