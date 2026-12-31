"""Opt-in, non-scoring check using the real engine and two SDK network clients."""

import asyncio
import hashlib
import secrets
import ssl
import sys
from pathlib import Path
from unittest.mock import patch

from aiohttp import web

from arena import ladder, worker
from arena.network import Link
from arena.pool import stamp
from arena.roster import ROOT
from arena_client import Bot, play, register
from arena_relay import create


async def check_game():
    root = ROOT / "local" / "checks" / stamp()
    state = root / "worker"
    state.mkdir(parents=True)
    secret = secrets.token_hex(32)
    runner = web.AppRunner(create(secret))
    await runner.setup()
    ctx = None
    pin = None
    if len(sys.argv) > 2:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(sys.argv[1], sys.argv[2])
        pin = hashlib.sha256(
            ssl.PEM_cert_to_DER_cert(Path(sys.argv[1]).read_text())
        ).hexdigest()
    await web.TCPSite(runner, "127.0.0.1", 0, ssl_context=ctx).start()
    url = ("wss" if ctx else "ws") + "://127.0.0.1:" + str(runner.addresses[0][1])
    link = Link({"server": url, "pin": pin, "secret": secret})
    mixed = "--home" in sys.argv
    names = ["away-one"] if mixed else ["away-one", "away-two"]
    subs = {
        k: {"pr": i, "entry": register(k, "example", "1.0.0", state)}
        for i, k in enumerate(names)
    }
    link.roster(subs)
    tasks = [asyncio.create_task(link.run())]
    try:
        async with asyncio.timeout(15):
            while not link.ready:
                await asyncio.sleep(0.1)
        for n, bot in zip(names, ["guard", "spear"][: len(names)], strict=True):
            token = (state / (n + ".key")).read_text()
            tasks.append(
                asyncio.create_task(
                    play(
                        url,
                        pin,
                        n,
                        token,
                        Bot([sys.executable, "-B", "-u", "remote_starter.py", bot]),
                        "evolution" if mixed else names[1 - names.index(n)],
                    )
                )
            )
        async with asyncio.timeout(15):
            while len(link.players()) != len(names):
                await asyncio.sleep(0.1)
        with (
            patch.object(worker, "LINK", link),
            patch.object(worker, "LOCAL", root),
            patch.object(worker, "STATE", state),
            patch.object(worker, "pages", return_value=[]),
            patch.object(worker, "approved_now"),
        ):
            entries = ladder.roster(subs, worker.pool.active() if mixed else "unused")
            ok = await asyncio.to_thread(
                worker.ranked, entries, subs, set(entries), [], {}, link.players()
            )
            assert ok, root
            row = worker.read(next(root.glob("network-*/league.json")))
            assert row["category"] == "remote" and len(row["games"]) == 2
            assert not worker.aggregate([row])
            print("Verified remote pair", root, [g["reason"] for g in row["games"]])
    finally:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(check_game())
