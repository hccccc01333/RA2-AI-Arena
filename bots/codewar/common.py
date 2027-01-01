"""Optional building blocks. A policy can replace all of them."""

from collections import Counter
from math import dist


def xy(unit):
    return unit["x"], unit["y"]


def enemies(obs):
    return [
        u
        for u in obs["contacts"]
        if u["owner"]
        not in (None, "", "Neutral", "Civilian", "Player", obs["house"]["name"])
    ]


def march(unit, point):
    return {"action": "attack_move", "unit": unit["id"], "x": point[0], "y": point[1]}


def attack(unit, target):
    return {"action": "attack", "unit": unit["id"], "target": target["id"]}


class Army:
    """Basic Iraqi production. Subclasses supply their own field decisions."""

    def __init__(self, home, other):
        self.home, self.other = home, other
        self.previous = {}
        self.sites = sorted(
            (
                (home[0] + x, home[1] + y)
                for x in range(-13, 14)
                for y in range(-13, 14)
            ),
            key=lambda p: abs(dist(home, p) - 5),
        )

    def economy(self, obs, options, preview):
        units = obs["units"]
        count = Counter(u["type_name"] for u in units)
        if not obs["tick"]:
            mcv = next(u for u in units if u["type_name"] == "SMCV")
            yield {"action": "deploy", "unit": mcv["id"]}
        busy = {f["category"] for f in obs["factories"]}
        for f in obs["factories"]:
            if f["state"] != "Done":
                continue
            if f["category"] not in ("Building", "Defense"):
                yield {"action": "place_mobile", "category": f["category"]}
                continue
            name = f["type_name"]
            for x, y in self.sites:
                p = preview(name, x, y)
                if p.get("valid") and p.get("in_build_area"):
                    yield {"action": "place", "type_name": name, "x": x, "y": y}
                    break
        plan = [
            ("NAPOWR", 1),
            ("NAREFN", 1),
            ("NAHAND", 1),
            ("NAWEAP", 1),
            ("NAPOWR", 2),
            ("NAREFN", 2),
        ]
        building = next((k for k, n in plan if count[k] < n), None)
        wanted = [building, "HARV" if count["HARV"] < 2 else "HTNK"]
        if obs["house"]["credits"] > 1300 and count["E2"] < 14:
            wanted.append("E2")
        available = {o["type_name"]: o["category"] for o in options}
        for name in wanted:
            if name in available and available[name] not in busy:
                yield {"action": "build", "type_name": name}
                busy.add(available[name])

    def decide(self, obs, options, preview):
        yield from self.economy(obs, options, preview)
        force = [u for u in obs["units"] if u["type_name"] in ("HTNK", "E2")]
        for order in self.field(obs, force, enemies(obs)):
            actor = order["unit"]
            last, when = self.previous.get(actor, (None, 0))
            if order != last or obs["tick"] - when >= 384:
                self.previous[actor] = order, obs["tick"]
                yield order
