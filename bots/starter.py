"""Two deterministic, public starter bots."""

import sys
from math import dist

from sdk import serve


class Starter:
    def reset(self, game):
        self.goal = game["goal"]
        self.wait = 768 if sys.argv[-1] == "guard" else 0

    def act(self, obs):
        now = obs["tick"]
        orders = []
        for u in obs["units"]:
            if u["type_name"] == "SMCV":
                orders.append({"action": "deploy", "unit": u["id"]})
            elif (
                u["type_name"] in ("HTNK", "E2")
                and now >= self.wait
                and (now - self.wait) % 128 == 0
            ):
                targets = [
                    e
                    for e in obs["contacts"]
                    if e["owner"] == "enemy"
                    and dist((u["x"], u["y"]), (e["x"], e["y"])) <= 10
                ]
                if targets:
                    t = min(
                        targets,
                        key=lambda e: (
                            e["type_name"] != "HTNK",
                            e["type_name"] != "NACNST",
                            e["health"],
                            e["id"],
                        ),
                    )
                    orders.append(
                        {"action": "attack", "unit": u["id"], "target": t["id"]}
                    )
                else:
                    orders.append(
                        {
                            "action": "attack_move",
                            "unit": u["id"],
                            "x": self.goal[0],
                            "y": self.goal[1],
                        }
                    )
        return orders


if __name__ == "__main__":
    serve(Starter())
