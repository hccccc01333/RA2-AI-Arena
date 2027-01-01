"""New Heights. Continuous infantry production and a synchronized first assault."""

from collections import Counter
from math import dist

from .common import Army, attack, enemies, march, xy

PLACEMENT = {"NAHAND": (7, -2), "NAPOWR": (2, 5), "NAWEAP": (7, 5), "NAREFN": (-2, 9)}
PLAN = [
    ("NAPOWR", 1),
    ("NAHAND", 1),
    ("NAREFN", 1),
    ("NAHAND", 2),
    ("NAWEAP", 1),
    ("NAPOWR", 2),
    ("NAREFN", 2),
    ("NAWEAP", 2),
    ("NAPOWR", 3),
]
PRIORITY = {
    name: i
    for i, name in enumerate(
        (
            "HTNK",
            "NALASR",
            "TESLA",
            "NAHAND",
            "NAWEAP",
            "NACNST",
            "NABNKR",
            "NAPOWR",
            "NAREFN",
        )
    )
}


class Policy(Army):
    def __init__(self, home, other):
        super().__init__(home, other)
        if home == (26, 50):
            self.rally, self.push, self.delay, self.reach = (62, 49), 2112, 224, 7
            self.left = True
        elif home == (89, 52):
            self.rally, self.push, self.delay, self.reach = (59, 49), 2250, 256, 6
            self.left = False
        else:
            raise ValueError("Vanguard is tuned for XNewHghts.MAP")

    def production(self, obs, options, preview):
        units, factories = obs["units"], obs["factories"]
        counts = Counter(u["type_name"] for u in units)
        # Front barracks, refinery near ore, space behind for additional facilities.
        for factory in factories:
            if factory["category"] == "Building" and factory["state"] == "Done":
                name = factory["type_name"]
                dx, dy = PLACEMENT[name]
                if counts[name]:
                    dx, dy = (4, -8) if name == "NAREFN" else (-4, -4)
                goal = self.home[0] + (dx if self.left else -dx), self.home[1] + dy
                self.sites.sort(key=lambda p: (dist(p, goal), p))
        yield from self.economy(obs, [], preview)
        if obs["tick"] and counts["SMCV"] and not counts["NACNST"]:
            mcv = next(u for u in units if u["type_name"] == "SMCV")
            yield {"action": "deploy", "unit": mcv["id"]}

        available = {o["type_name"]: o["category"] for o in options}
        busy = {f["category"] for f in factories}
        plan = PLAN
        if self.left and obs["tick"] < 4800 and counts["E2"] < 48:
            plan = plan[:4]
        wanted = [next((k for k, n in plan if counts[k] < n), None)]
        if counts["E2"] < 55:
            wanted.append("E2")
        if obs["house"]["credits"] > 500 or not counts["HARV"]:
            wanted.append("HTNK" if counts["HARV"] else "HARV")
        for name in wanted:
            if name in available and available[name] not in busy:
                for _ in range(5 if name == "E2" else 1):
                    yield {"action": "build", "type_name": name}
                busy.add(available[name])
        # Refill the active line before an idle production cycle.
        if counts["E2"] < 55 and any(
            f["type_name"] == "E2" and f["state"] == "Building" and not f["queue"]
            for f in factories
        ):
            yield {"action": "build", "type_name": "E2"}

    def combat(self, obs):
        foes = enemies(obs)
        now = obs["tick"]
        for u in obs["units"]:
            if u["type_name"] not in ("HTNK", "E2"):
                continue
            tank = u["type_name"] == "HTNK"
            radius = 9 if tank else self.reach
            targets = [t for t in foes if dist(xy(u), xy(t)) <= radius]
            if targets:

                def cost(t, tank=tank, u=u):
                    rank = PRIORITY.get(t["type_name"], 10)
                    if not tank and t["category"] == "Infantry":
                        rank = -1
                    return rank, t["health"], dist(xy(u), xy(t))

                yield attack(u, min(targets, key=cost))
            elif now < self.push + (self.delay if tank else 0):
                yield {
                    "action": "move",
                    "unit": u["id"],
                    "x": self.rally[0],
                    "y": self.rally[1],
                }
            else:
                yield march(u, self.other)

    def decide(self, obs, options, preview):
        for group in (self.production(obs, options, preview), self.combat(obs)):
            for order in group:
                actor = order.get("unit")
                if actor is not None:
                    last, when = self.previous.get(actor, (None, 0))
                    if last == order and obs["tick"] - when < 256:
                        continue
                    self.previous[actor] = order, obs["tick"]
                yield order
