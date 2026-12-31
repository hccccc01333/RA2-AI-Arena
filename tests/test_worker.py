import base64
import json
import unittest
from unittest.mock import patch

from arena import submissions as sub
from arena import sync, worker
from arena.roster import ROOT
from arena.seasons import aggregate


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.bot = json.loads((ROOT / "examples/closed.json").read_text())
        self.item = {
            "path": "participants/iron-wave.json",
            "name": "iron-wave.json",
            "type": "file",
            "sha": "a" * 40,
            "size": 200,
        }
        self.pr = {
            "merged_at": "2026",
            "base": {"ref": "main", "repo": {"full_name": sub.REPO}},
            "head": {"sha": "c" * 40},
            "changed_files": 1,
            "merge_commit_sha": "d" * 40,
        }
        self.file = {
            "filename": self.item["path"],
            "status": "added",
            "sha": self.item["sha"],
        }
        self.vote = {
            "user": {"login": sub.OWNER},
            "state": "APPROVED",
            "commit_id": self.pr["head"]["sha"],
        }

    def test_only_exact_approved_head(self):
        def valid(pr=None, reviews=None, file=None):
            return sub.reviewed(
                pr or self.pr,
                reviews if reviews is not None else [self.vote],
                [file or self.file],
                self.item,
            )

        self.assertTrue(valid())
        self.assertFalse(valid(reviews=[]))
        self.assertFalse(valid(pr=dict(self.pr, merged_at=None)))
        self.assertFalse(valid(pr=dict(self.pr, changed_files=2)))
        self.assertFalse(valid(reviews=[dict(self.vote, commit_id="b" * 40)]))
        self.assertFalse(valid(reviews=[dict(self.vote, user={"login": "somebody"})]))
        self.assertFalse(valid(reviews=[self.vote, dict(self.vote, state="DISMISSED")]))
        self.assertFalse(valid(file=dict(self.file, sha="f" * 40)))
        self.assertFalse(valid(file=dict(self.file, status="removed")))

    def test_api_to_job_and_revocation(self):
        blob = dict(
            self.item,
            encoding="base64",
            content=base64.b64encode(json.dumps(self.bot).encode()).decode(),
        )
        fake = [
            [self.item],
            [{"sha": "d" * 40}],
            [{"number": 4}],
            self.pr,
            [self.file],
            [self.vote],
            blob,
            [],
            [],
            [],
        ]
        box = sub.Inbox()
        with patch.object(sub, "api", side_effect=fake):
            task = box.fetch()[0]
            self.assertEqual(task["pr"], 4)
            self.assertEqual(task["entry"], self.bot)
            self.assertEqual(worker.identity(task), worker.identity(dict(task, pr=6)))
            self.assertEqual(box.fetch(), [])

    def test_approved_without_merge(self):
        pr = dict(self.pr, merged_at=None, state="open", draft=False)
        blob = dict(
            self.item,
            encoding="base64",
            content=base64.b64encode(json.dumps(self.bot).encode()).decode(),
        )
        fake = [[], [{"number": 7}], pr, [self.file], [self.vote], blob]
        with patch.object(sub, "api", side_effect=fake):
            self.assertEqual(sub.Inbox().fetch()[0]["pr"], 7)
        with patch.object(sub, "api", return_value=dict(pr, state="closed")):
            self.assertIsNone(sub.approved_open(7))

    def test_pages_in_flight(self):
        with (
            patch.object(
                sync, "api", side_effect=[{"content": "e30="}, {"status": "building"}]
            ) as api,
            self.assertRaisesRegex(ValueError, "Pages busy"),
        ):
            sync.reconcile({"season": "202612"}, check_pages=True)
        self.assertEqual(api.call_count, 2)

    def test_preflight_lockout(self):
        with (
            patch.object(worker, "pending", return_value=0),
            patch.object(worker.isolation, "space", side_effect=ValueError("low")),
            patch.object(worker, "status") as state,
            patch.object(worker, "play_pair") as run,
        ):
            queue = type("Box", (), {"fetch": lambda self: [{}]})()
            self.assertFalse(worker.cycle(queue))
            state.assert_called_once_with("disk-low")
            run.assert_not_called()

    def test_sanitized_and_idempotent(self):
        left = {
            "id": "evolution",
            "version": "1",
            "author": "Arena",
            "model": "private-model",
            "track": "closed",
        }
        roster = {"evolution": left, "iron-wave": self.bot}
        g = {
            "players": list(roster),
            "map": "X",
            "seed": 10,
            "tick": 34,
            "reason": "victory",
            "opening": "secret",
            "orders": [12, 34],
            "attempt": "private-path",
        }
        h = dict(g, players=g["players"][::-1], reason="defeat")
        row = {
            "roster": roster,
            "category": "ladder",
            "season": "20261231T000000000000Z",
            "seed": 1212,
            "pr": 3,
            "games": [g, h],
        }
        row.update(sync.standings(roster, [g, h]))
        snap = sync.snapshot([row])
        self.assertEqual(snap["overall"][0]["elo"], 1524)
        self.assertFalse(snap["open"])
        self.assertEqual(aggregate([row])["202612"]["overall"][0]["elo"], 1524)
        raw = sync.encode(snap)
        for name in [b"private-", b"orders", b"secret", b"ghcr.io"]:
            self.assertNotIn(name, raw)
        prev = dict(snap, season="20261221T000000000000Z")

        def remote(d):
            return {"content": base64.b64encode(sync.encode(d)).decode(), "sha": "blob"}

        with patch.object(
            sync, "api", side_effect=[remote(prev), {}, remote(snap)]
        ) as api:
            self.assertTrue(sync.reconcile(snap))
            self.assertEqual(api.call_args.args[1]["sha"], "blob")
            self.assertFalse(sync.reconcile(snap))
            self.assertEqual(api.call_count, 3)
        with (
            patch.object(sync, "api", return_value=remote(snap)),
            self.assertRaises(ValueError),
        ):
            sync.reconcile(prev)
