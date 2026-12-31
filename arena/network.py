"""Referee side of the remote track. Synchronous game thread, async WSS transport."""

import asyncio
import json
import queue
import re
import secrets
import threading
import time

import aiohttp
from aiohttp import web

from arena_client import connection
from arena_relay import create

from .roster import check

ORDER_FIELDS = {
    "move": "unit x y",
    "attack_move": "unit x y",
    "attack_cell": "unit x y",
    "guard": "unit x y",
    "attack": "unit target",
    "stop": "unit",
    "deploy": "unit",
    "capture": "unit building",
    "service": "unit building",
    "build": "type_name",
    "cancel_build": "type_name",
    "place": "type_name x y",
    "super_weapon": "type_name x y",
    "place_mobile": "category",
    "sell": "building",
    "repair": "building",
    "unload": "transport",
    "rally": "producers x y",
}


def validate_response(data):
    if set(data) == {"orders"}:
        check(
            isinstance(data["orders"], list) and len(data["orders"]) <= 256,
            "order count",
        )
        for order in data["orders"]:
            check(
                isinstance(order, dict) and order.get("action") in ORDER_FIELDS,
                "unsupported action",
            )
            keys = set(ORDER_FIELDS[order["action"]].split())
            check(set(order) == keys | {"action"}, "unexpected fields")
            validate_fields(order, keys)
    else:
        check(
            data.get("query") in ("build_options", "placement", "cell"), "unknown query"
        )
        validate_fields(data, set(data) - {"query"})
    return data


def validate_fields(obj, keys):
    for k in keys:
        v = obj[k]
        if k in ("type_name", "category"):
            check(
                isinstance(v, str) and re.fullmatch("[A-Za-z0-9_.-]{1,64}", v),
                "type name",
            )
        elif k == "producers":
            check(
                isinstance(v, list)
                and 0 < len(v) <= 256
                and all(type(n) is int for n in v),
                "producers",
            )
        else:
            check(
                type(v) is int and 0 <= v < (4096 if k in ("x", "y") else 2**32),
                "invalid number",
            )


class Seat:
    def __init__(self, link, entry):
        self.link = link
        self.player = entry["id"]
        self.game = secrets.token_hex(16)
        self.seq = 0
        self.deadline = 0
        with link.lock:
            self.session = link.online[self.player]["session"]

    def exchange(self, payload):
        if "protocol" in payload:
            self.deadline = time.monotonic() + (110 if payload["tick"] == 0 else 25)
        request = {"game": self.game, "seq": self.seq, "payload": payload}
        msg = {"to": self.player, "session": self.session, "request": request}
        slot = queue.Queue(maxsize=1)
        with self.link.lock:
            self.link.waiting[self.player] = (msg, slot)
        try:
            self.link.push(msg)
            try:
                result = slot.get(timeout=max(0, self.deadline - time.monotonic()))
            except queue.Empty as exc:
                raise TimeoutError("remote turn expired") from exc
            check(
                isinstance(result, dict)
                and len(
                    json.dumps(result, separators=(",", ":"), allow_nan=False).encode()
                )
                < 65536,
                "invalid response",
            )
            self.seq += 1
            return validate_response(result)
        finally:
            with self.link.lock:
                self.link.waiting.pop(self.player, None)


class Link:
    def __init__(self, config):
        self.config = config
        self.lock = threading.Lock()
        self.online = {}
        self.waiting = {}
        self.allowed = {}
        self.ready = False
        self.loop = None
        self.out = None
        self.last = 0
        self.live = {}

    def start(self):
        threading.Thread(target=lambda: asyncio.run(self.run()), daemon=True).start()

    def seat(self, entry):
        return Seat(self, entry)

    def players(self):
        with self.lock:
            return dict(self.online)

    def roster(self, subs):
        permitted = {k: v["entry"]["token_hash"] for k, v in subs.items()}
        if permitted != self.allowed:
            self.allowed = permitted
            self.push({"roster": permitted})

    def push(self, d):
        out = self.out
        if self.loop and out is not None:
            self.loop.call_soon_threadsafe(out.put_nowait, d)

    def watch(self, views, ids, game):
        if time.monotonic() - self.last < 0.7:
            return
        self.last = time.monotonic()
        sides = [
            {
                "units": [
                    {k: u[k] for k in ("x", "y", "category", "type_name")}
                    for u in v["units"][:1000]
                ],
                "house": {"credits": v["house"]["credits"]},
            }
            for v in views
        ]
        self.live = {
            "players": ids,
            "map": game["map"],
            "tick": views[0]["tick"],
            "sides": sides,
        }

    async def viewer(self, port):
        from .roster import ROOT

        async def serve(request):
            if request.host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
                raise web.HTTPForbidden()
            path = request.path[1:] or "remote.html"
            if path == "state":
                response = web.json_response(
                    {
                        "players": sorted(self.players()),
                        "match": self.live,
                        "ready": self.ready,
                    }
                )
            elif path in ("remote.html", "remote.js", "live.css"):
                response = web.FileResponse(ROOT / "live" / path)
            else:
                raise web.HTTPNotFound()
            response.headers["Cache-Control"] = "no-store"
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'"
            )
            return response

        app = web.Application()
        app.router.add_get("/{resource:.*}", serve)
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", port).start()
        return runner

    def finish(self, ids):
        for k, info in self.players().items():
            if k in ids:
                self.push(
                    {"to": k, "session": info["session"], "request": {"end": True}}
                )
        self.live = {}

    def handle(self, d):
        with self.lock:
            if "online" in d:
                k = d["online"]
                self.online[k] = {"session": d["session"], "against": d.get("against")}
                if k in self.waiting:
                    self.push(self.waiting[k][0])
            elif "offline" in d:
                k = d["offline"]
                if self.online.get(k, {}).get("session") == d["session"]:
                    self.online.pop(k)
            elif d.get("from") in self.waiting:
                msg, slot = self.waiting[d["from"]]
                req = msg["request"]
                reply = d.get("reply")
                if (
                    isinstance(reply, dict)
                    and d["session"] == msg["session"]
                    and reply.get("game") == req["game"]
                    and reply.get("seq") == req["seq"]
                    and slot.empty()
                ):
                    slot.put_nowait(reply.get("payload"))

    async def connect(self, http):
        url = self.config["server"]
        tls = connection(url, self.config.get("pin"))
        async with http.ws_connect(
            url.rstrip("/") + "/host", ssl=tls, heartbeat=12
        ) as ws:
            await ws.send_json({"secret": self.config["secret"]})
            check((await ws.receive_json(timeout=10)).get("ok"), "relay rejected host")
            self.out = asyncio.Queue()
            await ws.send_json({"roster": self.allowed})
            self.ready = True

            async def writer():
                while True:
                    item = await self.out.get()
                    await ws.send_json(item)

            async def reader():
                async for event in ws:
                    if event.type != aiohttp.WSMsgType.TEXT:
                        break
                    self.handle(event.json())

            tasks = [asyncio.create_task(f()) for f in (writer, reader)]
            try:
                await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                with self.lock:
                    self.online.clear()
                    self.ready = False
                    self.out = None

    async def run(self):
        self.loop = asyncio.get_running_loop()
        viewer = (
            await self.viewer(self.config["viewer"])
            if self.config.get("viewer")
            else None
        )
        runner = None
        port = self.config.get("local_port")
        if port:
            runner = web.AppRunner(create(self.config["secret"]), access_log=None)
            await runner.setup()
            await web.TCPSite(runner, "127.0.0.1", port).start()
        try:
            async with aiohttp.ClientSession() as http:
                while True:
                    try:
                        await self.connect(http)
                    except (
                        ValueError,
                        ConnectionError,
                        TimeoutError,
                        aiohttp.ClientError,
                    ) as exc:
                        print("Remote link:", type(exc).__name__, flush=True)
                    await asyncio.sleep(3)
        finally:
            if runner:
                await runner.cleanup()
            if viewer:
                await viewer.cleanup()
