"""Opt-in HTTP integration check with a real local arbiter and no model access."""

import json
import time
from urllib.request import Request, urlopen

URL = "http://127.0.0.1:8765"


def api(path, data=None, key=""):
    body = json.dumps(data).encode() if data is not None else None
    req = Request(
        URL + "/" + path,
        data=body,
        headers={"Content-Type": "application/json", "Origin": URL, "X-Player": key},
    )
    with urlopen(req, timeout=10) as f:
        return json.load(f)


def human():
    k = api("begin", {"kind": "human", "players": ["guard"], "map": "XHailMary.MAP"})[
        "key"
    ]
    last = -1
    while True:
        status = api("state", key=k)
        if not status["busy"]:
            assert status["status"] == "finished", status["status"]
            print("human", status["recent"]["games"][0]["reason"], last)
            break
        v = status["state"]
        if not v or v["tick"] == last:
            time.sleep(0.05)
            continue
        last = v["tick"]
        if not last:
            assert not api("state")["state"]
        assert len(v["sides"]) == 1
        if last == 32:
            assert any(u["type_name"] == "NACNST" for u in v["sides"][0]["units"])
        orders = []
        for u in v["sides"][0]["units"]:
            if u["type_name"] == "SMCV":
                orders.append({"action": "deploy", "unit": u["id"]})
            elif u["type_name"] in ("E2", "HTNK") and last % 128 == 0:
                orders.append(
                    {
                        "action": "attack_move",
                        "unit": u["id"],
                        "x": v["goal"][0],
                        "y": v["goal"][1],
                    }
                )
        api("action", {"tick": last, "orders": orders, "step": True}, k)
        time.sleep(0.045)


def ladder():
    print(
        "ladder",
        api(
            "begin",
            {"kind": "ladder", "players": ["spear", "guard"], "map": "XHailMary.MAP"},
        ),
    )
    ticks = set()
    while True:
        r = api("state")
        if not r["busy"]:
            assert r["status"] == "finished" and len(ticks) > 1 and r["seasons"]
            print(len(ticks), "observations", list(r["seasons"]))
            return
        if r["state"]:
            assert len(r["state"]["sides"]) == 2
            ticks.add(r["state"]["tick"])
        time.sleep(0.15)


if __name__ == "__main__":
    human()
    ladder()
