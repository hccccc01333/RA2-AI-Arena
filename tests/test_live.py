import unittest
from datetime import UTC, datetime
from unittest.mock import patch

from arena.analysis import Inspector
from arena.fixtures import fixtures
from arena.league import schedule
from arena.live import Host
from arena.pool import gate
from arena.roster import MAPS
from arena.seasons import aggregate, rank_pair, recent_week


class Tests(unittest.TestCase):
    def test_week_rollover(self):
        self.assertEqual(recent_week(datetime(2026, 12, 28, 0, 16, tzinfo=UTC)).day, 21)
        self.assertEqual(recent_week(datetime(2026, 12, 28, 0, 17, tzinfo=UTC)).day, 28)

    def test_style_pairing(self):
        teams = ["a", "b", "c"]
        rated = [
            {"id": k, "elo": n} for k, n in zip(teams, [1500, 1501, 1510], strict=True)
        ]
        self.assertEqual(rank_pair(teams, rated, []), ["a", "b"])
        self.assertEqual(rank_pair(teams, rated, [("a", "b")]), ["b", "c"])

    def test_promotion(self):
        games = [
            dict(g, players=p, opening=str(g["seed"]), reason="victory")
            for g, p in schedule(["candidate", "champion"], list(MAPS), 1, 777)
        ]
        self.assertFalse(gate(games))
        games[1]["reason"] = "defeat"
        self.assertTrue(gate(games))
        games[-2]["reason"] = "stalemate"
        self.assertFalse(gate(games))
        games[1]["seed"] = 2
        with self.assertRaises(ValueError):
            gate(games)

    def test_private_seat(self):
        h = Host()
        h.human_key = "token"
        h.busy = True
        h.state = {"tick": 128, "sides": [{"units": [{"id": 1}], "contacts": []}]}
        self.assertFalse(h.info("")["state"])
        self.assertEqual(h.info("token")["state"]["tick"], 128)
        with self.assertRaises(ValueError):
            h.input("unknown", {"cancel": True})
        with self.assertRaises(ValueError):
            h.input("token", {"tick": 96, "orders": [{"action": "deploy", "unit": 1}]})
        with self.assertRaises(ValueError):
            h.input(
                "token", {"tick": 128, "orders": [{"action": "deploy", "unit": 22}]}
            )
        self.assertEqual(
            h.input(
                "token", {"tick": 128, "orders": [{"action": "deploy", "unit": 1}]}
            )["queued"],
            1,
        )

    def test_monthly(self):
        r = fixtures()["roster"]
        g = {
            "map": "BldFeud.MAP",
            "seed": 3,
            "opening": "abc",
            "players": ["guard", "spear"],
            "reason": "victory",
        }
        h = dict(g, players=["spear", "guard"], reason="defeat")
        a = {
            "season": "20261227",
            "category": "weekly",
            "roster": {k: r[k] for k in g["players"]},
            "overall": [],
            "games": [g, h],
        }
        b = dict(a, season="20270110", category="ladder")
        rows = aggregate([a, b, dict(b, category="spectate")])
        self.assertEqual(len(rows), 2)
        for p in rows.values():
            self.assertEqual(p["overall"][0]["wins"], 2)
            self.assertEqual(len(p["open"]), 2)

    def test_weekly_repeat(self):
        with patch("arena.live.completed", return_value=[]):
            h = Host()
        h.history = {
            "month": {
                "events": [{"week": recent_week(datetime.now(UTC)).date().isoformat()}]
            }
        }
        with self.assertRaises(ValueError):
            h.begin({"kind": "weekly"})

    def test_loss(self):
        analysis = Inspector()
        view = {
            "tick": 0,
            "units": [{"type_name": "HTNK"}, {"type_name": "NACNST"}],
            "house": {"credits": 500},
            "factories": [],
        }
        analysis.observe([view, view])
        analysis.observe([dict(view, tick=2048, units=[]), view])
        result = analysis.finish("defeat")
        self.assertIn("early_tank_loss", result["flags"])
        self.assertIn("construction_yard_lost", result["flags"])
        self.assertEqual(analysis.finish("stalemate")["flags"], [])
