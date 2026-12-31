"""Local Arena/1 adapter. Never loads a model or accepts a command from the network."""

import argparse
import asyncio
import hashlib
import json
import os
import re
import secrets
import sys
from pathlib import Path
from urllib.parse import urlsplit

import aiohttp

HOME = Path.home() / ".ra2-arena"
ID = r"[a-z][a-z0-9-]{1,39}"


def connection(url, pin):
    parts = urlsplit(url)
    if (
        parts.scheme == "ws"
        and parts.hostname in ("localhost", "127.0.0.1", "::1")
        and not pin
    ):
        return True
    if parts.scheme != "wss" or parts.username or parts.query or parts.fragment:
        raise ValueError("Use wss:// for remote connections")
    if pin:
        if not re.fullmatch("[a-f0-9]{64}", pin):
            raise ValueError("Invalid certificate fingerprint")
        return aiohttp.Fingerprint(bytes.fromhex(pin))
    return True


def register(player, author, version, directory=HOME):
    if not re.fullmatch(ID, player) or player in {"evolution", "guard", "spear"}:
        raise ValueError("Choose a unique lowercase ID")
    if (
        not author
        or not re.fullmatch("[a-zA-Z0-9-]{1,39}", author)
        or not re.fullmatch(r"[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}", version)
    ):
        raise ValueError("Provide --author and a numeric x.y.z version")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    private = directory / (player + ".key")
    if not private.exists():
        with os.fdopen(
            os.open(private, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w"
        ) as f:
            f.write(secrets.token_hex(32))
    token = private.read_text().strip()
    if not re.fullmatch("[0-9a-f]{64}", token):
        raise ValueError("Invalid local token")
    return {
        "id": player,
        "author": author,
        "track": "remote",
        "version": version,
        "token_hash": hashlib.sha256(token.encode()).hexdigest(),
    }


class Bot:
    def __init__(self, command):
        self.command = command
        self.process = None
        self.game = None
        self.last = None
        self.reply = None

    async def stop(self):
        if self.process:
            if self.process.returncode is None:
                try:
                    self.process.kill()
                except ProcessLookupError:
                    pass
            await self.process.wait()
            self.process = None

    async def answer(self, request):
        game, seq, payload = request["game"], request["seq"], request["payload"]
        if (game, seq) == self.last:
            return self.reply
        if game != self.game:
            if seq != 0 or payload.get("tick") != 0 or payload.get("protocol") != 1:
                raise ValueError("Cannot resume without previous bot state")
            await self.stop()
            self.process = await asyncio.create_subprocess_exec(
                *self.command, stdin=-1, stdout=-1, limit=65536
            )
            self.game = game
            print("Playing", payload["game"]["map"], flush=True)
        elif self.last is None or seq != self.last[1] + 1:
            raise ValueError("Unexpected sequence")
        p = self.process
        p.stdin.write(json.dumps(payload, separators=(",", ":")).encode() + b"\n")
        await p.stdin.drain()
        line = await p.stdout.readline()
        if len(line) > 65536 or not line.endswith(b"\n"):
            raise ValueError("Invalid local bot response")
        result = json.loads(line)
        if not isinstance(result, dict) or not (
            "query" in result or set(result) == {"orders"}
        ):
            raise ValueError("Expected Arena/1 response")
        self.last = (game, seq)
        self.reply = {"game": game, "seq": seq, "payload": result}
        return self.reply


async def play(url, pin, player, token, bot, against=None):
    tls = connection(url, pin)
    session = secrets.token_hex(16)
    try:
        async with aiohttp.ClientSession() as http:
            while True:
                try:
                    async with http.ws_connect(
                        url.rstrip("/") + "/play",
                        ssl=tls,
                        heartbeat=15,
                        max_msg_size=4194304,
                    ) as ws:
                        await ws.send_json(
                            {
                                "id": player,
                                "token": token,
                                "session": session,
                                "against": against,
                            }
                        )
                        ack = await ws.receive_json(timeout=12)
                        if not ack.get("ok"):
                            print("Waiting for approval or referee", flush=True)
                        else:
                            print("Online", player, flush=True)
                            async for event in ws:
                                if event.type != aiohttp.WSMsgType.TEXT:
                                    break
                                req = event.json()
                                if req.get("end"):
                                    await bot.stop()
                                    print("Round finished", flush=True)
                                    continue
                                async with asyncio.timeout(
                                    90 if req["payload"].get("tick") == 0 else 10
                                ):
                                    reply = await bot.answer(req)
                                await ws.send_json(reply)
                except (
                    aiohttp.ClientError,
                    ConnectionError,
                    TimeoutError,
                    aiohttp.WSServerHandshakeError,
                ) as exc:
                    print("Reconnecting", type(exc).__name__, flush=True)
                await asyncio.sleep(3)
    finally:
        await bot.stop()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--id", required=True)
    parser.add_argument("--register", action="store_true")
    parser.add_argument("--author")
    parser.add_argument("--version", default="1.0.0")
    parser.add_argument("--server", default="ws://127.0.0.1:8795")
    parser.add_argument("--pin")
    parser.add_argument("--against")
    parser.add_argument("--bot", type=Path)
    parser.add_argument("args", nargs=argparse.REMAINDER)
    a = parser.parse_args()
    if not re.fullmatch(ID, a.id):
        parser.error("Invalid id")
    if a.register:
        print(json.dumps(register(a.id, a.author, a.version), indent=2))
        return
    if not a.bot or not a.bot.is_file():
        parser.error("--bot must be your own Python Arena/1 entrypoint")
    args = a.args[1:] if a.args[:1] == ["--"] else a.args
    bot = Bot([sys.executable, "-B", "-u", str(a.bot.resolve()), *args])
    token = (HOME / (a.id + ".key")).read_text().strip()
    asyncio.run(play(a.server, a.pin, a.id, token, bot, a.against))


if __name__ == "__main__":
    main()
