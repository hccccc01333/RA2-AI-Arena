import asyncio
import time
import unittest
import zlib

from cryptography.exceptions import InvalidTag

from arena_tunnel import MAX_JSON, Channel, decode, encode, invitation


class Invitations(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.cfg = invitation("guard-test", "broker.emqx.io", 10)
        self.host = Channel(self.cfg, True)
        self.peer = Channel(self.cfg, False)

    def test_direction_and_integrity(self):
        a, b = self.host, self.peer
        frame = encode(a.cipher, a.tx.encode(), {"tick": 32})
        self.assertEqual(decode(b.cipher, b.rx.encode(), frame), {"tick": 32})
        with self.assertRaises(InvalidTag):
            decode(b.cipher, b.tx.encode(), frame)
        with self.assertRaises(InvalidTag):
            decode(b.cipher, b.rx.encode(), frame[:-1] + bytes([frame[-1] ^ 1]))

    def test_bounds(self):
        c = self.host.cipher
        nonce = bytes(12)
        # The decoder must enforce its own limit even for authenticated peers.
        packet = nonce + c.encrypt(nonce, zlib.compress(b" " * (MAX_JSON + 1)), b"test")
        with self.assertRaises(ValueError):
            decode(c, b"test", packet)
        with self.assertRaises(ValueError):
            Channel(dict(self.cfg, expires=int(time.time()) - 1), True)
        with self.assertRaises(ValueError):
            invitation("../unauthorized", "broker.emqx.io", 1)
        with self.assertRaises(ValueError):
            invitation("guard-test", "not-a-broker.invalid", 1)

    async def test_replay_and_gap(self):
        a, b = self.host, self.peer
        b.sid = "fresh"

        def push(session, n):
            b.inbox.put_nowait(
                encode(
                    a.cipher,
                    a.tx.encode(),
                    {"sid": session, "n": n, "kind": "turn", "data": n},
                )
            )

        push("prior", 1)
        push("fresh", 1)
        push("fresh", 1)
        push("fresh", 2)
        push("fresh", 4)
        self.assertEqual(await b.receive(), ("turn", 1))
        self.assertEqual(await b.receive(), ("turn", 2))
        with self.assertRaises(ConnectionError):
            await b.receive()

    async def test_expired_while_waiting(self):
        self.peer.expires = time.time() - 1
        with self.assertRaises(asyncio.TimeoutError):
            await self.peer.read()
