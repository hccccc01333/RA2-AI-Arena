"""Loopback match host. Browser commands only enter the referee's human seat."""

import asyncio
import json
import secrets
import threading
import time
from datetime import timedelta
from types import SimpleNamespace

from aiohttp import web

from .league import run, write
from .match import match, validate_orders
from .roster import BUILTIN, MAPS, ROOT, check, registry
from .seasons import aggregate, completed, now, rank_pair, recent_week

UI = ROOT / "live"


class Host:
    def __init__(self, external=False):
        self.external = external
        self.teams = registry()
        self.ids = [k for k in self.teams if external or k in BUILTIN]
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.busy = False
        self.event = {}
        self.state = {}
        self.recent = None
        self.pending = []
        self.human_key = None
        self.status = "ready"
        self.history = aggregate(completed())
        self.last_week = None
        self.pause = True
        self.steps = 0
        self.pulse = 0

    def info(self, token):
        if time.monotonic() - getattr(self, "last_refresh", 0) > 5:
            self.history = aggregate(completed())
            self.last_refresh = time.monotonic()
        key = self.human_key
        human = bool(key and secrets.compare_digest(key, token))
        rankings = {
            k: {j: p[j] for j in ("overall", "open", "events")}
            for k, p in self.history.items()
        }
        return {
            "players": self.ids,
            "maps": list(MAPS),
            "state": self.state if not key or human else {},
            "owner": human,
            "paused": self.pause,
            "busy": self.busy,
            "event": self.event,
            "status": self.status,
            "seasons": rankings,
            "recent": self.recent,
            "next": (recent_week(now()) + timedelta(days=7)).isoformat(),
        }

    def human(self, msg, options):
        self.state = {
            "tick": msg["tick"],
            "sides": [msg["observation"]],
            "goal": msg["game"]["goal"],
            "home": msg["game"]["home"],
            "options": options,
        }
        start = time.monotonic()
        while not self.stop.wait(0.04):
            if time.monotonic() - self.pulse > 180:
                raise RuntimeError("player disconnected")
            with self.lock:
                if self.steps or (not self.pause and time.monotonic() - start > 0.65):
                    self.steps = max(0, self.steps - 1)
                    result, self.pending = self.pending, []
                    return result
        raise RuntimeError("challenge cancelled")

    def input(self, key, data):
        check(
            self.human_key
            and secrets.compare_digest(key, self.human_key)
            and self.busy,
            "not the player",
        )
        with self.lock:
            self.pulse = time.monotonic()
            if data.get("cancel"):
                self.stop.set()
            if "pause" in data:
                self.pause = bool(data["pause"])
            if data.get("step"):
                self.steps = 1
            if data.get("orders"):
                check(
                    self.state and self.state["tick"] == data.get("tick"), "stale turn"
                )
                orders = data["orders"]
                check(isinstance(orders, list), "invalid orders")
                for o in orders:
                    check(
                        isinstance(o, dict)
                        and o.get("action")
                        in {
                            "move",
                            "attack_move",
                            "attack",
                            "deploy",
                            "stop",
                            "build",
                            "place_mobile",
                            "place",
                            "repair",
                            "capture",
                        },
                        "unknown action",
                    )
                self.pending = validate_orders(
                    self.pending + orders, self.state["sides"][0]
                )
        return {"queued": len(self.pending)}

    def watch(self, game, ids, i, n, views):
        self.event = {
            "kind": self.event["kind"],
            "players": ids,
            "game": game,
            "index": i + 1,
            "total": n,
        }
        self.state = {
            "tick": views[0]["tick"],
            "sides": [
                {
                    "units": [
                        {
                            k: u[k]
                            for k in ("id", "x", "y", "health", "type_name", "category")
                        }
                        for u in o["units"]
                    ],
                    "house": {"credits": o["house"]["credits"]},
                }
                for o in views
            ],
        }
        if self.event["kind"] == "spectate":
            time.sleep(0.09)

    def begin(self, data):
        check(not self.busy, "busy")
        kind = data["kind"]
        check(kind in ("weekly", "ladder", "spectate", "human"), "event")
        week = None
        m = data.get("map", next(iter(MAPS)))
        check(m in MAPS, "map")
        ids = data.get("players", [])
        check(isinstance(ids, list) and all(i in self.ids for i in ids), "player")
        current = self.history.get(now().strftime("%Y%m"), {})
        if kind == "weekly":
            week = recent_week(now()).date().isoformat()
            check(
                not any(
                    e.get("week") == week
                    for p in self.history.values()
                    for e in p["events"]
                ),
                "weekly tournament already completed",
            )
            ids = self.ids
        elif kind == "ladder":
            rated = [dict(r, id=r["bot"]) for r in reversed(current.get("overall", []))]
            ids = rank_pair(ids or self.ids, rated, current.get("played", []))
        elif kind == "human":
            check(len(ids) == 1, "opponent")
        else:
            check(len(set(ids)) == len(ids) == 2, "two distinct players")
        self.event = {
            "kind": kind,
            "players": ["human", *ids] if kind == "human" else ids,
            "map": m,
        }
        self.busy = True
        self.status = "starting"
        self.state = {}
        self.pending = []
        self.pause = True
        self.steps = 0
        self.pulse = time.monotonic()
        self.stop.clear()
        key = secrets.token_hex(16) if kind == "human" else None
        self.human_key = key
        seed = secrets.randbelow(2**31)
        threading.Thread(
            target=self.play, args=(kind, ids, m, seed, week), daemon=True
        ).start()
        return {"key": key, "players": ids}

    def play(self, kind, ids, m, seed, week):
        try:
            self.status = "playing"
            if kind == "human":
                folder = ROOT / "local" / ("human-" + secrets.token_hex(8))
                folder.parent.mkdir(parents=True, exist_ok=True)
                row = match(
                    folder,
                    {"map": m, "seed": seed},
                    [{"id": "human"}, self.teams[ids[0]]],
                    self.external,
                    human=self.human,
                )
                write(folder / "result.json", row)
                self.recent = {"kind": kind, "games": [row]}
            else:
                args = SimpleNamespace(
                    players=ids,
                    maps=list(MAPS) if kind == "weekly" else [m],
                    repeat=1,
                    seed=seed,
                    isolated_worker=self.external,
                )
                out = run(args, observe=self.watch, category=kind, week=week)
                data = json.loads((out / "league.json").read_text(encoding="utf8"))
                self.history = aggregate(completed())
                self.recent = {
                    "kind": kind,
                    "games": data["games"],
                    "overall": data["overall"],
                }
            self.status = "finished"
        except Exception as e:  # noqa: BLE001 - retain the host after a failed event
            self.status = "cancelled" if self.stop.is_set() else "error"
            print("event", kind, type(e).__name__, str(e)[:240], flush=True)
        finally:
            if kind == "human":
                self.state = {}
            self.human_key = None
            self.busy = False


async def weekly(app):
    host = app["host"]
    while True:
        await asyncio.sleep(30)
        week = recent_week(now())
        if (
            app["auto"]
            and not host.busy
            and week != host.last_week
            and now() - week < timedelta(days=1)
        ):
            host.last_week = week
            try:
                host.begin({"kind": "weekly"})
            except ValueError:
                pass


async def lifecycle(app):
    task = asyncio.create_task(weekly(app))
    yield
    task.cancel()
    app["host"].stop.set()
    await asyncio.gather(task, return_exceptions=True)


def create(port, external=False, auto=True):
    @web.middleware
    async def local(request, handler):
        if request.host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            raise web.HTTPForbidden()
        if request.method == "POST" and (
            request.headers.get("Origin") != "http://" + request.host
            or request.content_type != "application/json"
        ):
            raise web.HTTPForbidden()
        try:
            r = await handler(request)
        except (ValueError, KeyError, TypeError, AttributeError, UnicodeError) as e:
            return web.json_response({"error": str(e)[:100]}, status=400)
        r.headers["Cache-Control"] = "no-store"
        r.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        )
        return r

    app = web.Application(middlewares=[local], client_max_size=65536)
    host = Host(external)
    app["host"] = host
    app["auto"] = auto
    app.cleanup_ctx.append(lifecycle)

    async def asset(request):
        name = request.path[1:] or "index.html"
        if name not in ("index.html", "live.css", "live.js"):
            raise web.HTTPNotFound()
        return web.FileResponse(UI / name)

    async def state(request):
        key = request.headers.get("X-Player", "")
        if key and key == host.human_key:
            host.pulse = time.monotonic()
        return web.json_response(host.info(key))

    async def begin(request):
        return web.json_response(host.begin(await request.json()))

    async def action(request):
        return web.json_response(
            host.input(request.headers.get("X-Player", ""), await request.json())
        )

    app.router.add_get("/state", state)
    app.router.add_post("/begin", begin)
    app.router.add_post("/action", action)
    app.router.add_get("/{resource:.*}", asset)
    return app


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--isolated-worker", action="store_true")
    p.add_argument("--no-weekly", action="store_true")
    a = p.parse_args()
    web.run_app(
        create(a.port, a.isolated_worker, not a.no_weekly),
        host="127.0.0.1",
        port=a.port,
        access_log=None,
    )
