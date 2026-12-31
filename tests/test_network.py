import asyncio
import hashlib
import json
import secrets
import sys
import unittest

import aiohttp
from aiohttp import web

from arena import sync, worker
from arena.league import standings
from arena.network import Link, validate_response
from arena.roster import ROOT, validate
from arena_client import Bot, connection, register
from arena_relay import create


class RemoteTests(unittest.TestCase):
    def test_no_upload(self):
        folder = ROOT / "local" / "checks" / secrets.token_hex(10)
        entry = register("own-ai", "tester", "1.0.0", folder)
        self.assertEqual(validate(entry), entry)
        self.assertEqual(register("own-ai", "tester", "1.0.0", folder), entry)
        key = (folder / "own-ai.key").read_text()
        self.assertNotIn(key, json.dumps(entry))
        self.assertEqual(entry["token_hash"], hashlib.sha256(key.encode()).hexdigest())
        for bad in (
            dict(entry, token_hash="bad"),
            dict(entry, image="image"),
            dict(entry, key=key),
        ):
            with self.assertRaises(ValueError):
                validate(bad)

    def test_order_scope(self):
        validate_response({"orders": [{"action": "deploy", "unit": 31}]})
        for order in (
            {"action": "run", "unit": 1},
            {"action": "build", "type_name": "\n"},
            {"action": "deploy", "unit": 2, "other": 1},
        ):
            with self.assertRaises(ValueError):
                validate_response({"orders": [order]})
        with self.assertRaises(ValueError):
            connection("ws://example.org", None)
        self.assertTrue(connection("wss://example.org", None))

    def test_pair_scope(self):
        online = {"one": {"against": "two"}, "two": {"against": None}}
        self.assertTrue(worker.suitable(["two", "one"], online))
        self.assertFalse(worker.suitable(["one", "guard"], online))
        self.assertFalse(worker.suitable(["guard", "spear"], online))

    def test_standings_separate(self):
        roster = {
            k: {"id": k, "track": "open", "version": "1.0.0"}
            for k in ["guard", "spear"]
        }

        def pair(teams, category):
            g = {
                "players": list(teams),
                "opening": "private",
                "seed": 12,
                "map": "BldFeud.MAP",
                "tick": 32,
                "reason": "victory",
            }
            games = [g, dict(g, players=g["players"][::-1], reason="defeat")]
            return dict(
                season="20261210",
                category=category,
                seed=12,
                roster=teams,
                games=games,
                **standings(teams, games),
            )

        remote = {
            "away": {
                "id": "away",
                "track": "remote",
                "version": "1.0.0",
                "token_hash": "secret",
            }
        }
        rows = [
            pair(roster, "ladder"),
            pair(dict(remote, guard=roster["guard"]), "remote"),
        ]
        snap = sync.snapshot(rows, roster, remote)
        self.assertEqual(snap["months"]["202612"]["games"], 2)
        self.assertEqual(snap["remote"]["months"]["202612"]["rows"][0]["bot"], "away")
        self.assertEqual(snap["months"]["202612"]["rows"][0]["bot"], "guard")
        self.assertNotIn(b"secret", sync.encode(snap))
        self.assertNotIn(b"token_hash", sync.encode(snap))


class WireTests(unittest.IsolatedAsyncioTestCase):
    async def test_duplicate_not_reinferred(self):
        bot = Bot(
            [
                sys.executable,
                "-B",
                "-u",
                "-c",
                "import sys;print('{\"orders\":[]}',flush=True)",
            ]
        )
        req = {
            "game": "one",
            "seq": 0,
            "payload": {"protocol": 1, "tick": 0, "game": {"map": "test"}},
        }
        try:
            async with asyncio.timeout(4):
                first = await bot.answer(req)
                self.assertEqual(first, await bot.answer(req))
        finally:
            await bot.stop()

    async def test_reconnect(self):
        secret = secrets.token_hex(32)
        token = secrets.token_hex(32)
        runner = web.AppRunner(create(secret))
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        url = "ws://127.0.0.1:" + str(runner.addresses[0][1])
        link = Link({"server": url, "secret": secret})
        actor = {
            "id": "alpha",
            "track": "remote",
            "token_hash": hashlib.sha256(token.encode()).hexdigest(),
        }
        link.roster({"alpha": {"entry": actor}})
        task = asyncio.create_task(link.run())
        login = {"id": "alpha", "session": secrets.token_hex(16), "token": token}
        try:
            async with asyncio.timeout(8), aiohttp.ClientSession() as http:
                while not link.ready:
                    await asyncio.sleep(0.01)
                async with http.ws_connect(url + "/play") as ws:
                    await ws.send_json(dict(login, token="f" * 64))
                    self.assertFalse((await ws.receive_json())["ok"])
                async with http.ws_connect(url + "/play") as ws:
                    await ws.send_json(login)
                    self.assertTrue((await ws.receive_json())["ok"])
                    while not link.players():
                        await asyncio.sleep(0.01)
                    seat = link.seat(actor)
                    future = asyncio.create_task(
                        asyncio.to_thread(seat.exchange, {"protocol": 1, "tick": 32})
                    )
                    old = await ws.receive_json()
                async with http.ws_connect(url + "/play") as ws:
                    await ws.send_json(login)
                    self.assertTrue((await ws.receive_json())["ok"])
                    retry = await ws.receive_json()
                    self.assertEqual(old, retry)
                    await ws.send_json(dict(old, seq=88, payload={"orders": [{}]}))
                    await ws.send_json(dict(retry, payload={"orders": []}))
                    self.assertEqual(await future, {"orders": []})
                async with http.get(url.replace("ws:", "http:") + "/state") as resp:
                    self.assertEqual(await resp.json(), {"connected": True})
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await runner.cleanup()
