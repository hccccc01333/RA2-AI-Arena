"""On hosted Linux CI only. No participant image or game data."""

import json
import subprocess
import uuid

from arena.roster import docker_args


def main():
    cmd = docker_args(
        "ghcr.io/example/starter@sha256:" + "a" * 64, "arena-ci-" + uuid.uuid4().hex
    )
    cmd[-1] = "arena-starter:ci"
    payload = {
        "tick": 0,
        "game": {"goal": [89, 52]},
        "observation": {"tick": 0, "units": [{"type_name": "SMCV", "id": 10}]},
    }
    result = subprocess.run(
        cmd,
        input=json.dumps(payload) + "\n",
        text=True,
        capture_output=True,
        check=True,
        timeout=30,
    )
    if json.loads(result.stdout) != {"orders": [{"action": "deploy", "unit": 10}]}:
        raise ValueError("unexpected container response")


if __name__ == "__main__":
    main()
