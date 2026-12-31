"""Explicit local acceptance run. Uses two isolated SDK examples and a simulated issue.
The private test tree is nested outside the season discovery glob. Nothing is published.
"""

from unittest.mock import patch

from arena import ladder, worker
from arena.pool import stamp
from arena.roster import ROOT
from arena.seasons import now
from tests.isolated_pair import RUNTIME, starter


def example(entry, name, allow):
    cmd = starter(dict(entry, id="arena-probe"), name, allow)
    return [*cmd[:-1], "guard" if entry["id"] == "example-a" else "spear"]


def main():
    root = ROOT / "local" / "checks" / stamp()
    state = root / "worker"
    state.mkdir(parents=True)
    subs = {
        k: {
            "pr": i,
            "user_id": i,
            "blob": "local",
            "entry": {
                "id": k,
                "author": "example",
                "version": "1.0.0",
                "track": track,
                "image": RUNTIME,
            },
        }
        for i, (k, track) in enumerate(
            [("example-a", "open"), ("example-b", "closed")], 1
        )
    }
    issue = {
        "number": 1,
        "title": "[challenge] example-a vs example-b",
        "state": "open",
        "user": {"id": 1},
        "created_at": now().isoformat(),
    }
    entries = ladder.roster(subs, "unused")
    with (
        patch.object(worker, "STATE", state),
        patch.object(worker, "LOCAL", root),
        patch.object(worker, "pages", return_value=[issue]),
        patch.object(worker, "api", return_value=issue),
        patch.object(worker, "approved_now"),
        patch("arena.match.command", example),
    ):
        assert worker.ranked(entries, subs, set(subs), [], {}), root
        row = worker.read(next(root.glob("ranked-*/league.json")))
        assert row["kind"] == "challenge" and row["issue"] == 1
        snap = worker.sync.snapshot([row], entries)
        assert len(snap["games"]) == 2 and len(snap["open"]) == 1
        print(root, snap["rounds"])


if __name__ == "__main__":
    main()
