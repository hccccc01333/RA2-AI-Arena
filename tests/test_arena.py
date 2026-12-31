import json
import unittest
from unittest.mock import patch

from arena.fixtures import fixtures
from arena.league import schedule, standings
from arena.match import Quiet, frame, validate_orders
from arena.roster import MAPS, ROOT, command, docker_args, registry, validate


class ArenaTests(unittest.TestCase):
    def setUp(self):
        self.open = json.loads((ROOT / "examples/open.json").read_text())
        self.closed = json.loads((ROOT / "examples/closed.json").read_text())
        self.r = {k: registry()[k] for k in ("spear", "evolution")}

    def test_registry(self):
        for row in [self.open, self.closed]:
            self.assertEqual(validate(row), row)
        for row in [
            dict(self.open, source="https://bad"),
            dict(self.closed, image="ghcr.io/example/test:latest"),
            dict(self.open, license="private"),
            dict(self.closed, id="evolution"),
            dict(self.open, command="run"),
        ]:
            with self.assertRaises(ValueError):
                validate(row)

    def test_process_isolation(self):
        with self.assertRaises(ValueError):
            command(self.closed, "abc", False)
        with (
            patch("arena.roster.shutil.which", return_value=None),
            self.assertRaises(ValueError),
        ):
            command(self.closed, "abc", True)
        args = docker_args(self.closed["image"], "abc")
        for arg in [
            "--read-only",
            "--network=none",
            "--cap-drop=ALL",
            "--pull=never",
            "--pids-limit=64",
            "--cpus=1",
            "--memory=1g",
            "--user=65534:65534",
        ]:
            self.assertIn(arg, args)
        self.assertFalse(
            any(x.startswith(("-v", "--mount", "--privileged")) for x in args)
        )

    def test_schedule(self):
        jobs = list(schedule(["a", "b", "c"], list(MAPS), 2, 123))
        self.assertEqual(len(jobs), 48)
        for (a, p), (b, q) in zip(jobs[::2], jobs[1::2]):
            self.assertEqual((a, p), (b, q[::-1]))
        self.assertEqual(fixtures(), fixtures())

    def test_elo(self):
        g = {
            "map": "map",
            "seed": 4,
            "opening": "abc",
            "players": list(self.r),
            "reason": "victory",
        }
        h = dict(g, players=g["players"][::-1], reason="defeat")
        result = standings(self.r, [g, h])
        self.assertEqual([r["elo"] for r in result["overall"]], [1524, 1476])
        self.assertEqual([r["id"] for r in result["open"]], ["spear"])
        self.assertEqual(
            standings(self.r, [g, dict(h, reason="victory")])["open"][0]["elo"], 1500
        )
        for reason in ["error", "stalemate", "match_ended"]:
            self.assertEqual(
                standings(self.r, [g, dict(h, reason=reason)])["open"][0]["wins"], 0
            )
        with self.assertRaises(ValueError):
            standings(self.r, [g, dict(h, opening="bad")])

    def test_hidden_info(self):
        obs = {
            "tick": 32,
            "units": [{"id": 1, "owner": "Ann"}],
            "contacts": [{"id": 2, "owner": "Bob"}],
            "house": {"name": "Ann"},
            "state_hash": "sensitive",
        }
        m = frame(
            {"map": next(iter(MAPS)), "seed": 10},
            0,
            [obs, {"house": {"name": "Bob"}, "units": [{"id": 3}]}],
        )
        self.assertNotIn("state_hash", m["observation"])
        self.assertNotIn("Bob", json.dumps(m))
        self.assertEqual(m["observation"]["contacts"][0]["owner"], "enemy")
        validate_orders([{"action": "attack", "unit": 1, "target": 2}], obs)
        for bad in [
            {"action": "deploy", "unit": 2},
            {"action": "attack", "unit": 1, "target": 3},
            {"action": "rally", "producers": [3]},
        ]:
            with self.assertRaises(ValueError):
                validate_orders([bad], obs)

    def test_stalemate_window(self):
        q = Quiet()
        unit = {"id": 5, "health": 100, "type_name": "HTNK", "x": 1, "y": 1}
        self.assertFalse(q.stuck([{"tick": 200000, "units": [unit]}]))
        self.assertFalse(q.stuck([{"tick": 216000, "units": [dict(unit, health=99)]}]))
        self.assertTrue(q.stuck([{"tick": 232384, "units": [dict(unit, health=99)]}]))
