"""Observable loss indicators. These flags are hypotheses, not causal labels."""

from collections import Counter


class Inspector:
    def __init__(self):
        self.sides = [
            {
                "peak_tanks": 0,
                "first_wipe": None,
                "first_factory": None,
                "lost_base": None,
                "peak_cash": 0,
                "idle_cash_ticks": 0,
                "held_base": False,
            }
            for _ in range(2)
        ]

    def observe(self, views):
        for s, v in zip(self.sides, views, strict=True):
            now = v["tick"]
            c = Counter(u["type_name"] for u in v["units"])
            tanks = c["HTNK"]
            s["peak_tanks"] = max(s["peak_tanks"], tanks)
            if not tanks and s["peak_tanks"] and s["first_wipe"] is None:
                s["first_wipe"] = now
            if c["NAWEAP"] and s["first_factory"] is None:
                s["first_factory"] = now
            if c["NACNST"]:
                s["held_base"] = True
            if (
                s["held_base"]
                and not (c["NACNST"] or c["SMCV"])
                and s["lost_base"] is None
            ):
                s["lost_base"] = now
            money = v["house"]["credits"]
            s["peak_cash"] = max(s["peak_cash"], money)
            if (
                now >= 4096
                and money >= 3000
                and c["NAWEAP"]
                and not any(f["category"].lower() == "vehicle" for f in v["factories"])
            ):
                s["idle_cash_ticks"] += 32

    def finish(self, reason):
        flags = []
        loser = {"victory": 1, "defeat": 0}.get(reason)
        if loser is not None:
            s = self.sides[loser]
            if s["first_wipe"] is not None and s["first_wipe"] <= 4096:
                flags.append("early_tank_loss")
            if s["first_factory"] is None:
                flags.append("no_factory_observed")
            if s["lost_base"] is not None:
                flags.append("construction_yard_lost")
            if s["idle_cash_ticks"] >= 1024:
                flags.append("production_idle")
            if not flags:
                flags.append("review_engagement")
        return {"loser": loser, "flags": flags, "seats": self.sides}
