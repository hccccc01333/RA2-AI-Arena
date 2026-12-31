"""Outbound-only Arena/1 invitation tunnel. No inbound listener or general proxy."""

import argparse
import asyncio
import hashlib
import json
import os
import re
import secrets
import ssl
import sys
import time
import zlib
from pathlib import Path

import aiohttp
import paho.mqtt.client as mqtt
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from arena_client import HOME, ID, Bot

MAX_WIRE = 512 * 1024
MAX_JSON = 4 * 1024 * 1024
BROKERS = {"broker.emqx.io": 8883, "test.mosquitto.org": 8886}


def invitation(player, broker, minutes):
    if (
        not re.fullmatch(ID, player)
        or broker not in BROKERS
        or not 1 <= minutes <= 1440
    ):
        raise ValueError("invalid invitation")
    return {
        "player": player,
        "broker": broker,
        "expires": int(time.time()) + 60 * minutes,
        "key": secrets.token_hex(32),
    }


def encode(cipher, aad, msg):
    plain = json.dumps(msg, allow_nan=False, separators=(",", ":")).encode()
    if len(plain) > MAX_JSON:
        raise ValueError("oversized message")
    nonce = os.urandom(12)
    packet = nonce + cipher.encrypt(nonce, zlib.compress(plain, 3), aad)
    if len(packet) > MAX_WIRE:
        raise ValueError("oversized packet")
    return packet


def decode(cipher, aad, packet):
    if not 28 <= len(packet) <= MAX_WIRE:
        raise ValueError("packet size")
    raw = cipher.decrypt(packet[:12], packet[12:], aad)
    stream = zlib.decompressobj()
    msg = stream.decompress(raw, MAX_JSON + 1)
    if len(msg) > MAX_JSON or not stream.eof or stream.unused_data:
        raise ValueError("bad compression")
    value = json.loads(msg)
    if not isinstance(value, dict):
        raise TypeError("bad message")
    return value


class Channel:
    def __init__(self, cfg, host):
        self.player = cfg["player"]
        if not re.fullmatch(ID, self.player):
            raise ValueError("player")
        key = bytes.fromhex(cfg["key"])
        if (
            len(key) != 32
            or type(cfg["expires"]) is not int
            or not time.time() < cfg["expires"] <= time.time() + 86460
        ):
            raise ValueError("invalid or expired invitation")
        self.cipher = AESGCM(key)
        self.expires = cfg["expires"]
        self.addr = cfg["broker"]
        self.port = BROKERS[self.addr]
        namespace = "arena1/" + hashlib.sha256(key).hexdigest()[:40] + "/"
        self.tx = namespace + ("game" if host else "bot")
        self.rx = namespace + ("bot" if host else "game")
        self.host = host
        self.seq = self.last = 0
        self.counters = [0, 0]
        self.inbox = asyncio.Queue(16)
        self.ready = asyncio.Event()
        self.finished = asyncio.Event()
        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2, reconnect_on_failure=False
        )
        self.client.tls_set_context(ssl.create_default_context())
        self.client.max_queued_messages_set(8)

    async def start(self):
        loop = asyncio.get_running_loop()

        def put(packet):
            if not self.inbox.full():
                self.inbox.put_nowait(packet)

        def incoming(c, u, m):
            if m.topic == self.rx and not m.retain and len(m.payload) <= MAX_WIRE:
                loop.call_soon_threadsafe(put, m.payload)

        def subscribed(c, u, mid, codes, props):
            if codes and not codes[0].is_failure:
                loop.call_soon_threadsafe(self.ready.set)

        self.client.on_connect = lambda c, u, f, r, p: (
            c.subscribe(self.rx, 1) if not r.is_failure else None
        )
        self.client.on_subscribe = subscribed
        self.client.on_message = incoming
        self.client.on_disconnect = lambda *a: loop.call_soon_threadsafe(put, None)
        self.client.connect_async(self.addr, self.port, keepalive=30)
        self.client.loop_start()
        await asyncio.wait_for(self.ready.wait(), 20)
        print("Subscribed", self.addr, flush=True)
        mine = secrets.token_hex(16)
        if self.host:
            while True:
                self.publish({"challenge": mine})
                try:
                    msg = await asyncio.wait_for(self.read(), 3)
                except TimeoutError:
                    continue
                if msg.get("echo") == mine and re.fullmatch(
                    "[0-9a-f]{32}", str(msg.get("peer", ""))
                ):
                    self.sid = mine + msg["peer"]
                    self.publish({"accept": self.sid})
                    break
        else:
            while True:
                msg = await self.read()
                if re.fullmatch("[0-9a-f]{32}", str(msg.get("challenge", ""))):
                    self.sid = msg["challenge"] + mine
                    self.publish({"echo": msg["challenge"], "peer": mine})
                elif hasattr(self, "sid") and msg.get("accept") == self.sid:
                    break
        print("Encrypted session ready", flush=True)

    def publish(self, msg):
        if time.time() >= self.expires:
            raise TimeoutError("expired")
        packet = encode(self.cipher, self.tx.encode(), msg)
        result = self.client.publish(self.tx, packet, qos=1, retain=False)
        if result.rc != mqtt.MQTT_ERR_SUCCESS:
            raise ConnectionError("publish failed")
        self.counters[0] += len(packet)

    async def read(self):
        while True:
            if time.time() >= self.expires:
                raise TimeoutError("expired")
            packet = await asyncio.wait_for(
                self.inbox.get(), max(0, self.expires - time.time())
            )
            if packet is None:
                raise ConnectionError("broker disconnected")
            self.counters[1] += len(packet)
            try:
                return decode(self.cipher, self.rx.encode(), packet)
            except (InvalidTag, ValueError, TypeError, zlib.error, RecursionError):
                continue

    def send(self, kind, data):
        self.seq += 1
        self.publish({"sid": self.sid, "n": self.seq, "kind": kind, "data": data})

    async def receive(self):
        while True:
            msg = await self.read()
            if (
                msg.get("sid") != self.sid
                or type(msg.get("n")) is not int
                or msg["n"] <= self.last
            ):
                continue
            if msg["n"] != self.last + 1:
                raise ConnectionError("sequence gap")
            self.last = msg["n"]
            return msg["kind"], msg["data"]

    async def close(self):
        self.client.disconnect()
        await asyncio.to_thread(self.client.loop_stop)
        print("Encrypted payload bytes sent/received", *self.counters, flush=True)


async def host_loop(ch, port, samples):
    for i in range(10):
        start = time.perf_counter()
        ch.send("ping", i)
        if await asyncio.wait_for(ch.receive(), 12) != ("pong", i):
            raise ValueError("ping mismatch")
        samples.append(round((time.perf_counter() - start) * 1000, 1))
    print("RTT ms", samples, flush=True)
    ch.send("ready", True)
    kind, login = await asyncio.wait_for(ch.receive(), 15)
    if kind != "login" or login.get("id") != ch.player:
        raise ValueError("invitation mismatch")
    async with (
        aiohttp.ClientSession() as http,
        http.ws_connect(
            f"ws://127.0.0.1:{port}/play", heartbeat=15, max_msg_size=MAX_JSON
        ) as ws,
    ):
        await ws.send_json(login)
        ack = await ws.receive_json(timeout=10)
        ch.send("login", ack)
        if not ack.get("ok"):
            raise PermissionError("not approved")
        print("Registered", ch.player, flush=True)

        async def forward():
            async for event in ws:
                if event.type != aiohttp.WSMsgType.TEXT:
                    break
                ch.send("turn", event.json())
            raise ConnectionError("referee offline")

        async def reverse():
            while True:
                kind, msg = await asyncio.wait_for(ch.receive(), 45)
                if kind == "reply" and isinstance(msg, dict):
                    await ws.send_json(msg)
                elif kind == "finished":
                    ch.finished.set()
                elif kind == "heartbeat":
                    ch.send("heartbeat", True)
                else:
                    raise ValueError("bad client response")

        async with asyncio.TaskGroup() as g:
            g.create_task(forward())
            g.create_task(reverse())


async def player_loop(ch, token, bot, against=None, rounds=None):
    if not re.fullmatch("[a-f0-9]{64}", token):
        raise ValueError("bad token")

    async def heartbeat():
        while True:
            await asyncio.sleep(12)
            ch.send("heartbeat", True)

    task = None
    try:
        while True:
            kind, data = await asyncio.wait_for(ch.receive(), 45)
            if kind == "ping":
                ch.send("pong", data)
            elif kind == "ready":
                ch.send(
                    "login",
                    {
                        "id": ch.player,
                        "token": token,
                        "session": secrets.token_hex(16),
                        "against": against,
                    },
                )
            elif kind == "login":
                if not data.get("ok") or task:
                    raise PermissionError("registration rejected")
                print("Online", ch.player, flush=True)
                task = asyncio.create_task(heartbeat())
            elif kind == "turn" and task:
                if data.get("end"):
                    await bot.stop()
                    print("Round finished", flush=True)
                    if rounds is not None:
                        rounds -= 1
                        if rounds == 0:
                            ch.send("finished", True)
                            return
                else:
                    limit = 90 if data["payload"].get("tick") == 0 else 10
                    ch.send("reply", await asyncio.wait_for(bot.answer(data), limit))
            elif kind != "heartbeat":
                raise ValueError("unexpected message")
    finally:
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        await bot.stop()


async def run(args):
    cfg = json.loads(args.file.read_text())
    if args.mode == "join" and (
        args.id != cfg["player"] or not args.bot or not args.bot.is_file()
    ):
        raise ValueError("check player ID and local bot")
    ch = Channel(cfg, args.mode == "host")
    try:
        await ch.start()
        if ch.host:
            await host_loop(ch, 8795, [])
        else:
            token = (HOME / (args.id + ".key")).read_text().strip()
            extra = args.extra[1:] if args.extra[:1] == ["--"] else args.extra
            await player_loop(
                ch,
                token,
                Bot([sys.executable, "-B", "-u", str(args.bot.resolve()), *extra]),
                args.against,
            )
    finally:
        await ch.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["invite", "host", "join"])
    p.add_argument("--file", type=Path, required=True)
    p.add_argument("--id")
    p.add_argument("--broker", choices=list(BROKERS), default="broker.emqx.io")
    p.add_argument("--minutes", type=int, default=60)
    p.add_argument("--bot", type=Path)
    p.add_argument("--against")
    args, extra = p.parse_known_args()
    if extra and extra[0] != "--":
        p.error("use -- before bot arguments")
    args.extra = extra
    if args.mode == "invite" and not args.id:
        p.error("invite requires --id")
    if args.mode == "invite":
        cfg = invitation(args.id, args.broker, args.minutes)
        with os.fdopen(
            os.open(args.file, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w"
        ) as out:
            json.dump(cfg, out)
    else:
        asyncio.run(run(args))
