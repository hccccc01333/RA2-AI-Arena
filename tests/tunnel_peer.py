"""Integration test only. Only the encrypted enrollment is a public artifact."""

import asyncio
import base64
import json
import os
import secrets
import sys
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from arena_client import Bot
from arena_tunnel import Channel, invitation, player_loop

OAEP = padding.OAEP(
    mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=b"Arena test v1"
)


async def play(cfg, token):
    ch = Channel(cfg, False)
    try:
        await ch.start()
        await player_loop(
            ch,
            token,
            Bot([sys.executable, "-B", "-u", "remote_starter.py", "guard"]),
            rounds=2,
        )
        await asyncio.sleep(2)
    finally:
        await ch.close()


if __name__ == "__main__":
    tmp = Path(os.environ["RUNNER_TEMP"]) / "arena-test.json"
    if sys.argv[1] == "prepare":
        key = serialization.load_der_public_key(
            base64.b64decode(os.environ["TEST_PUBLIC"], validate=True)
        )
        if not isinstance(key, rsa.RSAPublicKey) or key.key_size != 3072:
            raise ValueError("expected one-time RSA-3072 public key")
        payload = json.dumps(
            [invitation("linux-guard", "broker.emqx.io", 16), secrets.token_hex(32)]
        ).encode()
        with os.fdopen(
            os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
        ) as out:
            out.write(payload)
        Path("sealed.bin").write_bytes(key.encrypt(payload, OAEP))
    elif sys.argv[1] == "play":
        asyncio.run(play(*json.loads(tmp.read_bytes())))
