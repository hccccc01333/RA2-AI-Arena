"""Explicit non-scoring acceptance test using a fixed GHCR Python runtime."""

import json
from unittest.mock import patch

from arena import worker
from arena.pool import stamp
from arena.roster import ROOT, command

RUNTIME = "ghcr.io/astral-sh/uv@sha256:3b8dec76873d1b6ad2989acb6d21e66659455f451686d955c5f5875795627b7c"


def starter(entry, name, allow):
    cmd = command(entry, name, allow)
    if entry["id"] != "arena-probe":
        return cmd
    # The runtime is pinned. Only our bundled code is supplied, with no bind mounts.
    source = (
        (ROOT / "sdk.py").read_text()
        + "\n"
        + (ROOT / "bots/starter.py").read_text().replace("from sdk import serve", "")
    )
    return cmd[:-1] + [
        "--entrypoint=python3",
        cmd[-1],
        "-B",
        "-u",
        "-c",
        source,
        "guard",
    ]


def main():
    root = ROOT / "local" / ("acceptance-" + stamp())
    state = root / "worker"
    state.mkdir(parents=True)
    record = {
        "entry": {
            "id": "arena-probe",
            "author": "example",
            "version": "1.0.0",
            "track": "closed",
            "image": RUNTIME,
        },
        "pr": 0,
        "blob": "test",
    }
    with (
        patch.object(worker, "STATE", state),
        patch.object(worker, "LOCAL", root),
        patch.object(worker, "approved_now", lambda _sub: None),
        patch("arena.match.command", starter),
    ):
        worker.play_pair(record, 0)
        assert worker.pending(record) == 1
        folder = worker.pair_path(record, 0)
        expected = worker.read(folder / "league.json")
        data = worker.sync.snapshot([expected])
        assert len(data["games"]) == 2 and "orders" not in json.dumps(data)
        print(folder, [r["elo"] for r in data["overall"]])


if __name__ == "__main__":
    main()
