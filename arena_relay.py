"""Small, stateless WSS relay. No game binaries, filesystem uploads or command execution."""

import argparse
import asyncio
import hashlib
import re
import secrets
import ssl
from pathlib import Path

from aiohttp import WSMsgType, web

ID = r"[a-z][a-z0-9-]{1,39}"


async def send(ws, data):
    async with asyncio.timeout(4):
        await ws.send_json(data)


def create(secret):
    if not re.fullmatch("[a-f0-9]{64}", secret):
        raise ValueError("Invalid host key")
    clients = {}
    allowed = {}
    host = None

    async def referee(request):
        nonlocal host
        ws = web.WebSocketResponse(heartbeat=15, max_msg_size=4194304)
        await ws.prepare(request)
        try:
            login = await ws.receive_json(timeout=8)
            if (
                not isinstance(login, dict)
                or not secrets.compare_digest(
                    str(login.get("secret", "")).encode(), secret.encode()
                )
                or host
            ):
                await ws.close(code=1008)
                return ws
            host = ws
            await send(ws, {"ok": True})
            async for evt in ws:
                if evt.type != WSMsgType.TEXT:
                    break
                d = evt.json()
                if "roster" in d:
                    old = allowed.copy()
                    allowed.clear()
                    allowed.update(d["roster"])
                    for k, (peer, _) in list(clients.items()):
                        if old.get(k) != allowed.get(k):
                            await peer.close(code=1008)
                elif d.get("to") in clients:
                    peer, session = clients[d["to"]]
                    if d["session"] == session:
                        try:
                            await send(peer, d["request"])
                        except (ConnectionError, TimeoutError):
                            await peer.close()
        except (TimeoutError, ValueError, TypeError, ConnectionError, RecursionError):
            pass
        finally:
            if host is ws:
                host = None
                allowed.clear()
                for peer, _ in list(clients.values()):
                    await peer.close()
        return ws

    async def client(request):
        ws = web.WebSocketResponse(heartbeat=15, max_msg_size=131072)
        await ws.prepare(request)
        k = None
        try:
            login = await ws.receive_json(timeout=8)
            if not isinstance(login, dict):
                return ws
            k = str(login.get("id", ""))
            session = str(login.get("session", ""))
            target = login.get("against")
            if not re.fullmatch("[a-f0-9]{64}", str(login.get("token", ""))):
                await send(ws, {"ok": False})
                return ws
            token = hashlib.sha256(str(login.get("token", "")).encode()).hexdigest()
            if (
                not host
                or not re.fullmatch(ID, k)
                or not re.fullmatch("[a-f0-9]{32}", session)
                or (
                    target is not None
                    and (
                        not isinstance(target, str)
                        or not re.fullmatch(ID, target)
                        or k == target
                    )
                )
                or not secrets.compare_digest(token, allowed.get(k, ""))
            ):
                await send(ws, {"ok": False})
                return ws
            old = clients.get(k)
            clients[k] = (ws, session)
            if old:
                await old[0].close()
            if not host or clients.get(k) != (ws, session):
                return ws
            await send(ws, {"ok": True})
            await send(host, {"online": k, "session": session, "against": target})
            async for evt in ws:
                if (
                    evt.type != WSMsgType.TEXT
                    or clients.get(k) != (ws, session)
                    or not host
                ):
                    break
                await send(host, {"from": k, "session": session, "reply": evt.json()})
        except (TimeoutError, ValueError, TypeError, ConnectionError, RecursionError):
            pass
        finally:
            if k and clients.get(k, (None,))[0] is ws:
                clients.pop(k)
                if host:
                    await send(host, {"offline": k, "session": session})
        return ws

    async def state(request):
        return web.json_response(
            {"connected": bool(host)},
            headers={"Cache-Control": "no-store"},
        )

    active = 0

    @web.middleware
    async def bounded(request, handler):
        nonlocal active
        if "Origin" in request.headers:
            raise web.HTTPForbidden()
        if active >= (33 if request.path == "/host" else 32):
            raise web.HTTPServiceUnavailable()
        active += 1
        try:
            return await handler(request)
        finally:
            active -= 1

    app = web.Application(client_max_size=131072, middlewares=[bounded])
    app.router.add_get("/host", referee)
    app.router.add_get("/play", client)
    app.router.add_get("/state", state)
    return app


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8795)
    parser.add_argument("--secret", type=Path, required=True)
    parser.add_argument("--cert")
    parser.add_argument("--key")
    args = parser.parse_args()
    tls = None
    if args.cert and args.key:
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(args.cert, args.key)
    elif args.host != "127.0.0.1":
        parser.error("TLS is required off loopback")
    web.run_app(
        create(args.secret.read_text().strip()),
        host=args.host,
        port=args.port,
        ssl_context=tls,
        access_log=None,
    )


if __name__ == "__main__":
    main()
