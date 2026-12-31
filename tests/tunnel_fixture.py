"""Non-scoring production-engine test. Run on the referee PC with --dispatch."""

import argparse
import asyncio
import hashlib
import io
import json
import secrets
import subprocess
import sys
import time
import zipfile
from base64 import b64encode
from pathlib import Path

from aiohttp import web
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from arena import ladder, sync, worker
from arena.network import Link
from arena.pool import stamp
from arena.roster import ROOT, check, validate
from arena.seasons import now
from arena_client import Bot, play, register
from arena_relay import create
from arena_tunnel import Channel, host_loop
from tests.tunnel_peer import OAEP


def dispatch(repo):
    def gh(*args):
        return subprocess.check_output(["gh", *args], timeout=30)

    key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    pub = key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )

    def runs():
        return json.loads(
            gh(
                "run",
                "list",
                "-R",
                repo,
                "-w",
                "tunnel-test.yml",
                "--json",
                "databaseId,headSha,status",
                "-L",
                "10",
            )
        )

    old = {r["databaseId"] for r in runs()}
    sha = json.loads(gh("api", f"repos/{repo}/commits/main"))["sha"]
    gh(
        "workflow",
        "run",
        "tunnel-test.yml",
        "-R",
        repo,
        "--ref",
        "main",
        "-f",
        "public_key=" + b64encode(pub).decode(),
    )
    for _ in range(36):
        time.sleep(5)
        candidates = [
            r for r in runs() if r["databaseId"] not in old and r["headSha"] == sha
        ]
        if not candidates:
            continue
        r = candidates[-1]
        run = r["databaseId"]
        items = json.loads(gh("api", f"repos/{repo}/actions/runs/{run}/artifacts"))[
            "artifacts"
        ]
        for item in items:
            if item["name"] != "sealed-test-enrollment":
                continue
            print("CI run", run, sha, flush=True)
            blob = gh("api", f"repos/{repo}/actions/artifacts/{item['id']}/zip")
            with zipfile.ZipFile(io.BytesIO(blob)) as z:
                check(z.getinfo("sealed.bin").file_size == 384, "bad artifact")
                return json.loads(key.decrypt(z.read("sealed.bin"), OAEP))
        if r["status"] == "completed":
            raise RuntimeError("check CI job")
    raise TimeoutError("CI enrollment")


async def trial(cfg, token):
    root = ROOT / "local" / "checks" / ("cross-" + stamp())
    state = root / "state"
    state.mkdir(parents=True)
    worker.STATE = state
    worker.LOCAL = root
    print(root, flush=True)

    secret = secrets.token_hex(32)
    runner = web.AppRunner(create(secret), access_log=None)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 0).start()
    port = runner.addresses[0][1]
    url = f"ws://127.0.0.1:{port}"
    link = Link({"server": url, "secret": secret})
    worker.LINK = link
    ids = ["linux-guard", "windows-spear"]
    check(cfg["player"] == ids[0], "wrong peer")
    entries = {
        ids[1]: validate(register(ids[1], "Arena", "1.0.0", state)),
        ids[0]: validate(
            {
                "id": ids[0],
                "track": "remote",
                "author": "Arena",
                "version": "1.0.0",
                "token_hash": hashlib.sha256(token.encode()).hexdigest(),
            }
        ),
    }
    link.roster({k: {"entry": v} for k, v in entries.items()})
    tasks = [asyncio.create_task(link.run())]
    ch = Channel(cfg, True)
    samples = []
    try:
        async with asyncio.timeout(18):
            while not link.ready:
                await asyncio.sleep(0.2)
        bot = Bot([sys.executable, "-B", "-u", "remote_starter.py", "spear"])
        tasks.append(
            asyncio.create_task(
                play(url, None, ids[1], (state / (ids[1] + ".key")).read_text(), bot)
            )
        )
        async with asyncio.timeout(150):
            await ch.start()
            tasks.append(asyncio.create_task(host_loop(ch, port, samples)))
            while len(link.players()) < 2:
                for t in tasks:
                    if t.done():
                        t.result()
                await asyncio.sleep(0.2)
        print("Auto queue", list(link.players()), flush=True)
        req = next(
            ladder.select(
                entries, {}, [], set(link.players()), [], now().strftime("%Y%m%d")
            )
        )
        check(req["kind"] == "auto" and set(req["players"]) == set(ids), "pairing")
        out = root / "event"
        # Keep the exhibition comparable to the earlier two-machine reference.
        from unittest.mock import patch

        with patch.object(worker, "MAPS", {"XMP29U2.MAP": worker.MAPS["XMP29U2.MAP"]}):
            job = worker.new_fixture(out, req, entries, {})

        def authorize():
            check(
                job["teams"] == entries and set(entries) == set(ids),
                "wrong demo roster",
            )

        await asyncio.to_thread(
            worker.play_verified, out, job, 0, req, authorize, {"kind": "auto"}
        )
        await asyncio.wait_for(ch.finished.wait(), 20)
        row = worker.read(out / "league.json")
        check(row["category"] == "remote" and not worker.aggregate([row]), "ranking")
        check(
            all(
                g["reason"] in ("victory", "defeat", "stalemate") for g in row["games"]
            ),
            "unfinished",
        )
        month = worker.aggregate([row], ("remote",))[row["season"][:6]]
        remote = {
            "rows": [
                sync.fields(p, "bot version track elo wins losses stalls")
                for p in month["overall"]
            ]
        }
        check(len(remote["rows"]) == 2 and len(month["games"]) == 2, "ranking")
        result = {
            "season": row["season"],
            "connection": "tunnel",
            "category": "exhibition",
            "kind": "auto",
            "rows": remote["rows"],
            "games": [sync.fields(g, "map players tick reason") for g in row["games"]],
        }
        worker.write(root / "verified.json", result)
        print(json.dumps(result), flush=True)
        return root
    finally:
        worker.write(
            root / "network-stats.json",
            {"rtt_ms": samples, "bytes": ch.counters, "broker": cfg["broker"]},
        )
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await ch.close()
        await runner.cleanup()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--dispatch")
    group.add_argument("--local-config", type=Path)
    a = p.parse_args()
    params = (
        dispatch(a.dispatch) if a.dispatch else json.loads(a.local_config.read_text())
    )
    asyncio.run(trial(*params))
