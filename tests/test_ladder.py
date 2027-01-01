import secrets
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from arena import ladder, sync, worker
from arena.roster import ROOT
from arena.seasons import aggregate
from arena.submissions import OWNER


class OpenLadder(unittest.TestCase):
    def setUp(self):
        self.subs = {}
        for i, k in enumerate(["alice", "bob"], 1):
            entry = {
                "id": k,
                "track": "closed" if i == 1 else "open",
                "version": "1.0.0",
                "author": "display",
                "image": "ghcr.io/test/" + k + "@sha256:" + str(i) * 64,
            }
            self.subs[k] = {
                "pr": i,
                "entry": entry,
                "user_id": i + 30,
                "blob": "private",
            }
        self.entries = ladder.roster(self.subs, "private-model")
        self.at = datetime(2026, 12, 20, 14, tzinfo=UTC)
        self.issue = {
            "number": 25,
            "title": "[challenge] alice vs bob",
            "state": "open",
            "user": {"id": 31, "login": "realuser"},
            "created_at": self.at.isoformat(),
        }
        self.req = ladder.challenge(self.issue, self.entries, self.subs, self.at)

    def test_authority(self):
        self.assertEqual(
            self.req, {"players": ["alice", "bob"], "issue": 25, "kind": "challenge"}
        )
        for change in [
            {"user": {"login": "display", "id": 99}},
            {"user": None},
            {"title": "[challenge] alice vs alice"},
            {"title": "[challenge] alice vs ghost"},
            {"state": "closed"},
            {"pull_request": {}},
            {"created_at": (self.at - timedelta(days=7)).isoformat()},
        ]:
            self.assertIsNone(
                ladder.challenge(
                    dict(self.issue, **change), self.entries, self.subs, self.at
                )
            )
        admin = dict(
            self.issue, title="[challenge] guard vs alice", user={"login": OWNER}
        )
        self.assertTrue(ladder.challenge(admin, self.entries, self.subs, self.at))

    def test_versioned_ratings(self):
        season = {
            "overall": [
                {"id": "alice@1.0.0-" + "1" * 12, "elo": 1666},
                {"id": "alice@1.0.0-" + "2" * 12, "elo": 1030},
            ]
        }
        points = ladder.ratings(self.entries, season)
        self.assertEqual(points["alice"], 1666)
        self.assertEqual(points["bob"], 1500)
        current = ladder.current([dict(self.subs["alice"], pr=8), *self.subs.values()])
        self.assertEqual(current["alice"]["pr"], 8)

    def test_daily_and_repeat(self):
        ready = {"alice", "bob", "guard"}
        season = {"overall": [{"id": "guard@1.0.0", "elo": 1520}]}

        def pick(rows=(), requests=()):
            return list(
                ladder.select(self.entries, season, rows, ready, requests, "20261220")
            )

        self.assertEqual(pick()[0]["players"], ["alice", "bob"])
        season["played"] = [("alice", "bob")]
        self.assertIn("guard", pick()[0]["players"])
        row = {
            "season": "20261220T010000Z",
            "kind": "auto",
            "games": [{"players": ["guard", "alice"]}],
        }
        self.assertFalse(pick([row]))
        self.assertIn("bob", pick([dict(row, season="20261219")])[0]["players"])
        self.assertEqual(pick([row], [self.req]), [self.req])
        challenge = dict(
            row, kind="challenge", issue=25, games=[{"players": ["alice", "bob"]}]
        )
        again = dict(self.req, issue=26, players=["alice", "guard"])
        reverse = dict(self.req, issue=27, players=["bob", "alice"])
        self.assertFalse(pick([row, challenge], [self.req, again, reverse]))
        self.assertEqual(
            pick([row, dict(challenge, season="20261219")], [self.req, again]), [again]
        )

    def test_review_recheck(self):
        job = {
            "request": self.req,
            "teams": {k: self.entries[k] for k in self.subs},
            "registrations": self.subs,
            "engine": "fake",
        }
        self.assertFalse(worker.eligible(job, self.entries, self.subs, []))
        self.assertFalse(worker.eligible(job, self.entries, {}, [self.req]))

        def play(*args):
            args[4]()

        with (
            patch.object(worker, "play_verified", side_effect=play),
            patch.object(
                worker, "approved_now", side_effect=[None, ValueError("revoked")]
            ),
            self.assertRaisesRegex(ValueError, "revoked"),
        ):
            worker.play_ranked(None, job, self.entries, self.subs, [self.req])

    def test_resume_isolated_challenge(self):
        # Nested under a test-only path, never included in local/*/league.json.
        root = ROOT / "local" / "checks" / secrets.token_hex(10)
        root.mkdir(parents=True)
        calls = []

        def simulate(folder, game, teams, allow, watch):
            self.assertTrue(allow)
            self.assertTrue(all("image" in t for t in teams))
            calls.append([t["id"] for t in teams])
            if len(calls) == 2:
                raise RuntimeError("interrupted")
            return dict(
                game,
                players=calls[-1],
                opening="private",
                reason="victory",
                tick=10,
                sha256="hash",
            )

        with (
            patch.object(worker, "LOCAL", root),
            patch.object(worker, "digest", return_value="hash"),
            patch.object(worker, "pages", return_value=[self.issue]),
            patch.object(worker, "api", return_value=self.issue),
            patch.object(worker, "now", return_value=self.at),
            patch.object(worker, "approved_now") as approval,
            patch.object(worker, "match", side_effect=simulate),
            patch.object(worker, "verify", return_value={"tick": 10}),
            patch.object(worker.isolation, "space"),
            patch.object(worker.isolation, "pull") as pull,
            patch.object(worker, "status"),
            patch.object(worker, "backoff", return_value=False),
        ):

            def play(rows):
                return worker.ranked(self.entries, self.subs, set(self.subs), rows, {})

            self.assertFalse(play([]))
            self.assertFalse(list(root.glob("*/league.json")))
            self.assertTrue(play([]))
            self.assertEqual(
                calls, [["alice", "bob"], ["bob", "alice"], ["bob", "alice"]]
            )
            self.assertGreaterEqual(approval.call_count, 8)
            self.assertEqual(pull.call_count, 4)
            row = worker.read(next(root.glob("*/league.json")))
            self.assertEqual(row["issue"], 25)
            self.assertEqual(len(aggregate([row])[row["season"][:6]]["games"]), 2)
            snap = sync.snapshot([row], self.entries)
            self.assertEqual(snap["rounds"][0]["issue"], 25)
            self.assertEqual({r["id"] for r in snap["pool"]}, set(self.entries))
            for token in [b"private", b"ghcr.io", b"user_id", b"sha256", b"attempt"]:
                self.assertNotIn(token, sync.encode(snap))
