import json
import subprocess
import unittest

from arena import ladder, roster


class CodewarTests(unittest.TestCase):
    def test_open_and_dispatched(self):
        entry = ladder.roster({}, "test-model")["codewar"]
        self.assertEqual(entry["track"], "open")
        self.assertEqual(entry["license"], "MIT")
        self.assertIn("/RA2-AI-Arena/tree/", entry["source"])
        self.assertTrue(entry["source"].endswith("/bots/codewar"))
        cmd = roster.command(entry, "test", False)
        self.assertIn("bots.codewar", cmd)
        for name, starts in roster.MAPS.items():
            for side, home in enumerate(starts):
                with self.subTest(name=name, side=side):
                    units = [
                        {"id": i, "type_name": t, "x": home[0], "y": home[1]}
                        for i, t in enumerate(["SMCV", "HTNK", "E2"], 1)
                    ]
                    frame = {
                        "tick": 0,
                        "game": {"map": name, "home": home, "goal": starts[1 - side]},
                        "observation": {
                            "tick": 0,
                            "units": units,
                            "contacts": [],
                            "factories": [],
                            "house": {"name": "Player", "credits": 10000},
                        },
                    }
                    data = json.dumps(frame) + '\n{"options":[]}\n'
                    output = subprocess.check_output(
                        cmd, cwd=roster.ROOT, input=data, text=True, timeout=10
                    )
                    query, reply = map(json.loads, output.splitlines())
                    self.assertEqual(query, {"query": "build_options"})
                    self.assertIn({"action": "deploy", "unit": 1}, reply["orders"])
