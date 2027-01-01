"""Infantry-led attack on the three other two-start arenas."""

from collections import Counter
from math import dist

from .common import Army, attack, enemies, march, xy

# Traversable road samples, from the static round 28 map catalogue.
# First and last entries are the public multiplayer start cells.
ROADS = [
    [(79, 109), (84, 97), (84, 89), (84, 85), (84, 81), (84, 73), (89, 61)],
    [(52, 97), (48, 81), (58, 65), (59, 61), (62, 53), (67, 37), (65, 20)],
    [(36, 77), (47, 67), (54, 59), (57, 55), (61, 53), (69, 46), (77, 36)],
]
PRIORITY = (
    "HTNK",
    "MTNK",
    "NALASR",
    "GAPILL",
    "TESLA",
    "NAHAND",
    "GAPILE",
    "NAWEAP",
    "GAWEAP",
    "NACNST",
    "GACNST",
    "NABNKR",
    "NAPOWR",
    "NAREFN",
)
PLAN = [
    ("NAPOWR", 1),
    ("NAHAND", 1),
    ("NAREFN", 1),
    ("NAHAND", 2),
    ("NAWEAP", 1),
    ("NAPOWR", 2),
    ("NAREFN", 2),
    ("NAWEAP", 2),
]


class Policy(Army):
    stage = 3
    count = 23
    reach = 7
    delay = 0
    floor = 1856
    limit = 2912
    cap = 55

    def __init__(self, home, other):
        super().__init__(home, other)
        for road in ROADS:
            if {home, other} == {road[0], road[-1]}:
                self.road = road if home == road[0] else road[::-1]
                break
        else:
            raise ValueError("Uncatalogued arena")
        if road == ROADS[1]:
            # Longer approach. Wait until the supply column closes the gap.
            self.stage, self.count, self.limit = 4, 32, 3328
            self.delay, self.reach = 96, 8
        elif road == ROADS[2]:
            self.stage, self.count, self.limit = 4, 20, 2400
            self.delay, self.reach = 32, 6
        self.released = None
        self.depart = None
        self.placed = {}

    def position(self, name, extra):
        # Keep the barracks exit facing the field. Place support off the main axis.
        dx, dy = (b - a for a, b in zip(self.home, self.other))
        length = dist(self.home, self.other)
        forward, lateral = {
            "NAPOWR": (-2, 5),
            "NAHAND": (7, -1),
            "NAREFN": (1, -7),
            "NAWEAP": (6, 5),
        }[name]
        if extra:
            forward, lateral = (-5, -3) if name != "NAREFN" else (1, 8)
        return (
            self.home[0] + (forward * dx - lateral * dy) / length,
            self.home[1] + (forward * dy + lateral * dx) / length,
        )

    def production(self, obs, options, preview):
        counts = Counter(u["type_name"] for u in obs["units"])
        now = obs["tick"]
        busy = {f["category"] for f in obs["factories"]}
        for f in obs["factories"]:
            if f["state"] == "Done" and f["category"] == "Building":
                key = f["type_name"], bool(counts[f["type_name"]])
                if key not in self.placed:
                    goal = self.position(*key)
                    self.placed[key] = sorted(
                        self.sites, key=lambda p: (dist(p, goal), p)
                    )
                self.sites = self.placed[key]
        yield from self.economy(obs, [], preview)
        if now and counts["SMCV"] and not counts["NACNST"]:
            mcv = next(u for u in obs["units"] if u["type_name"] == "SMCV")
            yield {"action": "deploy", "unit": mcv["id"]}
        available = {o["type_name"]: o["category"] for o in options}
        plan = PLAN[:4] if now < 4608 and counts["E2"] < 48 else PLAN
        orders = [next((k for k, n in plan if counts[k] < n), None)]
        if counts["E2"] < self.cap:
            orders.append("E2")
            if any(
                f["type_name"] == "E2" and f["state"] == "Building" and not f["queue"]
                for f in obs["factories"]
            ):
                yield {"action": "build", "type_name": "E2"}
        if obs["house"]["credits"] > 500 or not counts["HARV"]:
            orders.append("HTNK" if counts["HARV"] else "HARV")
        for kind in orders:
            if kind in available and available[kind] not in busy:
                for _ in range(5 if kind == "E2" else 1):
                    yield {"action": "build", "type_name": kind}
                busy.add(available[kind])

    def combat(self, obs):
        now = obs["tick"]
        target = self.road[self.stage]
        foes = enemies(obs)
        if self.released is None:
            ready = sum(
                u["type_name"] == "E2" and dist(xy(u), target) <= 9
                for u in obs["units"]
            )
            if now >= self.limit or (now >= self.floor and ready >= self.count):
                self.released = now
                self.depart = now + round(dist(target, self.other) * 8) + self.delay
        for u in obs["units"]:
            if u["type_name"] not in ("HTNK", "E2"):
                continue
            tank = u["type_name"] == "HTNK"
            near = [
                e for e in foes if dist(xy(e), xy(u)) <= (9 if tank else self.reach)
            ]
            if near:

                def score(e, tank=tank, u=u):
                    name = e["type_name"]
                    rank = PRIORITY.index(name) if name in PRIORITY else 20
                    if not tank and e["category"] == "Infantry":
                        rank = -1
                    return rank, e["health"], dist(xy(u), xy(e))

                yield attack(u, min(near, key=score))
            elif self.released is None or (tank and now < self.depart):
                yield {
                    "action": "move",
                    "unit": u["id"],
                    "x": target[0],
                    "y": target[1],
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
