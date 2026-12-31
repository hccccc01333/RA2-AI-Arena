"""One trusted referee per machine. Approved registrations are data only."""

import argparse
import contextlib
import json
import os
import secrets
import sys
import threading
import time

from . import isolation, pool, sync
from .league import schedule, standings, write
from .match import ENGINE, digest, match, verify
from .roster import MAPS, ROOT, check, registry
from .submissions import Inbox, api, approval, approved_open

LOCAL = ROOT / "local"
STATE = LOCAL / "worker"
INTERVAL = 60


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


def status(kind, **kw):
    event = {"at": pool.stamp(), "status": kind, **kw}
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
    approved_now(sub)
    isolation.space()
    job = plan(sub)
    check(
        job["registration"]["entry"] == sub["entry"], "same image with altered metadata"
    )
    check(job["engine"] == digest(ENGINE), "engine changed")
    entry = sub["entry"]
    info = {"pr": sub["pr"], "player": entry["id"], "pair": i + 1}
    status("preparing", **info)
    isolation.pull(entry["image"])
    out = pair_path(sub, i)
    out.mkdir(exist_ok=True, parents=True)
    teams = job["teams"]
    results = []
    for seat, (game, ids) in enumerate(job["jobs"][2 * i : 2 * i + 2]):
        cache = out / f"result{seat}.json"
        if not cache.exists():
            approved_now(sub)
            isolation.space()
            folder = out / (str(seat) + "-" + pool.stamp())
            last = 0

            def observe(views, seat=seat, game=game):
                nonlocal last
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

            row = match(folder, game, [teams[k] for k in ids], True, watch=observe)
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
    approved_now(sub)
    data = dict(
        season=pool.stamp(),
        category="ladder",
        seed=job["seed"],
        engine=job["engine"],
        roster=teams,
        games=results,
        pr=sub["pr"],
        **standings(teams, results),
    )
    once(out / "league.json", data)
    status("scored", **info, results=[g["reason"] for g in results])


def send():
    changed = sync.publish()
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


def cycle(inbox):
    if (STATE / "pause").exists():
        status("paused")
        return False
    jobs = inbox.fetch()
    failed = False
    for sub in jobs:
        i = pending(sub)
        if i is None:
            continue
        try:
            isolation.space()
        except ValueError:
            status("disk-low")
            return False
        out = pair_path(sub, i)
        failures = sorted(out.glob("failure-*.json"))
        if failures and time.time() - failures[-1].stat().st_mtime < min(
            21600, 60 * 2 ** min(9, len(failures))
        ):
            continue
        try:
            play_pair(sub, i)
            return True
        except Exception as e:  # noqa: BLE001 - quarantine this attempt, continue the queue
            out.mkdir(parents=True, exist_ok=True)
            info = {
                "player": sub["entry"]["id"],
                "pair": i + 1,
                "pr": sub["pr"],
                "error": type(e).__name__,
            }
            write(
                out / ("failure-" + pool.stamp() + ".json"),
                dict(info, details=str(e)[:300]),
            )
            failed = True
            status("retry-later", **info)
    if not failed:
        status(
            "waiting",
            approved=len(jobs),
            pending=sum(pending(s) is not None for s in jobs),
        )
    return False


def main():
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
            return send()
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
