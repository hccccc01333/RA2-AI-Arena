"""Trusted referee and replay verifier."""

import contextlib
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import uuid
from pathlib import Path
from threading import Timer

from .roster import MAPS, ROOT, check, command

EV = Path(
    os.environ.get("EVOLUTION_ROOT", ROOT.parent / "RA2-Evolution" / "llm")
).resolve()
ENGINE = Path(
    os.environ.get(
        "ARENA_ENGINE", EV / "results/repair_20261230/round26/play/arena054.exe"
    )
)
DATA = Path(os.environ.get("RA2_DIR", EV.parent / "RA2YR"))


def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def send(p, obj, prefix=b""):
    p.stdin.write(prefix + json.dumps(obj, separators=(",", ":")).encode() + b"\n")
    p.stdin.flush()


def receive(p, limit=1 << 24):
    line = p.stdout.readline(limit + 1)
    check(
        line.endswith(b"\n") and len(line) <= limit,
        "process stopped or oversize response",
    )
    d = json.loads(line)
    check(type(d) is dict, "expected JSON object")
    return d


@contextlib.contextmanager
def process(args, log, name=None):
    p = subprocess.Popen(
        args,
        stdin=-1,
        stdout=-1,
        stderr=log,
        cwd=ROOT,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        env=dict(
            os.environ,
            EVOLUTION_ROOT=str(EV),
            PYTHONDONTWRITEBYTECODE="1",
            OMP_NUM_THREADS="1",
            MKL_NUM_THREADS="1",
        ),
    )
    try:
        yield p
    finally:
        if p.poll() is None:
            p.kill()
        p.wait()
        p.stdin.close()
        p.stdout.close()
        if name:
            from .isolation import docker

            subprocess.run(
                docker() + ["stop", "--time", "1", name],
                stdout=-3,
                stderr=-3,
                timeout=15,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                check=False,
            )


class Game:
    def __init__(self, stack, game, log):
        self.p = stack.enter_context(
            process(
                [
                    str(ENGINE),
                    "--ra2-dir",
                    str(DATA),
                    "--map",
                    game["map"],
                    "--opponents",
                    "0",
                    "--country",
                    "Iraq",
                    "--difficulty",
                    "hard",
                    "--seed",
                    str(game["seed"]),
                ],
                log,
            )
        )
        event = receive(self.p)
        check(
            event.get("schema") == "vera20k.play.v1" and event["seed"] == game["seed"],
            "wrong engine",
        )
        self.obs = event["observation"]
        self.reason = None

    def ask(self, seat, cmd, **args):
        send(self.p, dict(cmd=cmd, **args), b"@" if seat else b"")
        return receive(self.p)

    def views(self):
        other = self.ask(1, "state")["observation"]
        check(
            other["state_hash"] == self.obs["state_hash"]
            and other["tick"] == self.obs["tick"],
            "desync",
        )
        check(
            not {u["id"] for u in other["units"]}.intersection(
                u["id"] for u in self.obs["units"]
            ),
            "overlapping ownership",
        )
        return [self.obs, other]

    def step(self, orders):
        for i, batch in enumerate(orders):
            for o in batch:
                ev = self.ask(i, "order", order=o)
                check(ev["event"] == "queued", str(ev)[:240])
        ev = self.ask(0, "tick", ticks=32)
        check(ev["event"] in ("state", "finished"), "tick failed")
        self.obs = ev["observation"]
        if ev["event"] == "finished":
            self.reason = ev["reason"]
            check(self.reason in ("victory", "defeat", "match_ended"), "invalid finish")


def frame(game, seat, views):
    o = views[seat]
    opponent = views[1 - seat]["house"]["name"]
    clean = {k: v for k, v in o.items() if k not in ("state_hash", "binary_frame")}
    clean["house"] = dict(o["house"], name="Player")
    clean["units"] = [dict(u, owner="Player") for u in o["units"]]
    clean["contacts"] = [
        dict(u, owner="enemy" if u["owner"] == opponent else "Neutral")
        for u in o["contacts"]
    ]
    starts = MAPS[game["map"]]
    side = seat ^ (game["seed"] % 2)
    if not o["tick"]:
        check(
            o["house"]["credits"] == 10000
            and any(
                u["type_name"] == "SMCV" and [u["x"], u["y"]] == starts[side]
                for u in o["units"]
            ),
            "wrong start",
        )
    return {
        "protocol": 1,
        "game": dict(**game, home=starts[side], goal=starts[1 - side]),
        "tick": o["tick"],
        "observation": clean,
    }


def validate_orders(batch, obs):
    check(type(batch) is list and len(batch) <= 256, "order count")
    own = {u["id"] for u in obs["units"]}
    visible = {u["id"] for u in obs["contacts"]}
    for o in batch:
        check(type(o) is dict and isinstance(o.get("action"), str), "invalid order")
        for k in ("unit", "transport", "building", "target"):
            if k in o:
                allowed = (
                    visible
                    if k == "target" or (k == "building" and o["action"] == "capture")
                    else own
                )
                check(type(o[k]) is int and o[k] in allowed, "unavailable object")
        if "producers" in o:
            check(set(o["producers"]) <= own, "producer ownership")
    return batch


def turn(p, sim, seat, msg):
    if hasattr(p, "exchange"):
        return decide(sim, seat, msg, p.exchange)
    timer = Timer(90 if msg["tick"] == 0 else 8, p.kill)
    timer.daemon = True
    timer.start()
    try:

        def exchange(payload):
            send(p, payload)
            return receive(p, 65536)

        return decide(sim, seat, msg, exchange)
    finally:
        timer.cancel()


def decide(sim, seat, msg, exchange):
    payload = msg
    for _ in range(4097):
        d = exchange(payload)
        if set(d) == {"orders"}:
            return validate_orders(d["orders"], msg["observation"])
        q = d.pop("query", None)
        check(q in ("build_options", "placement", "cell"), "unsupported query")
        check(
            set(d)
            == {
                "build_options": set(),
                "placement": {"type_name", "x", "y"},
                "cell": {"x", "y"},
            }[q],
            "bad query",
        )
        ev = sim.ask(seat, q, **d)
        if q == "cell":
            ev = {"event": ev["event"]}
        if q == "placement":
            ev = {
                k: ev[k]
                for k in ("event", "valid", "in_build_area", "foundation_visible")
                if k in ev
            }
        payload = ev
    raise ValueError("query budget")


class Quiet:
    def __init__(self):
        self.prev = None
        self.since = 0
        self.sectors = set()
        self.last = 0

    def stuck(self, views):
        tick = views[0]["tick"]
        units = [(i, u) for i, o in enumerate(views) for u in o["units"]]
        sig = sorted((i, u["id"], u["type_name"], u["health"]) for i, u in units)
        if sig != self.prev:
            self.prev = sig
            self.since = self.last = tick
        cells = {(i, u["x"] // 10, u["y"] // 10) for i, u in units}
        if cells - self.sectors:
            self.sectors.update(cells)
            self.last = tick
        return tick - self.last >= 16384 or tick - self.since >= 49152


def match(folder, game, entries, allow=False, *, watch=None, human=None, remote=None):
    folder.mkdir()
    check(shutil.disk_usage(folder).free > 128 * 1024**2, "low disk space")
    replay = folder / "match.jsonl.gz"
    with contextlib.ExitStack() as stack:
        log = stack.enter_context((folder / "referee.log").open("xb"))
        sim = Game(stack, game, log)
        agents = []
        for idx, e in enumerate(entries):
            if human is not None and idx == 0:
                agents.append(None)
                continue
            if e.get("track") == "remote":
                check(remote is not None, "remote transport unavailable")
                agents.append(remote.seat(e))
                continue
            name = "ra2-" + uuid.uuid4().hex
            args = command(e, name, allow)
            if e["id"] == "evolution":
                if "model" not in e:
                    from .pool import active

                    e = dict(e, model=active())
                args.append(e["model"])
            external = "image" in e
            agents.append(
                stack.enter_context(
                    process(args, -3 if external else log, name if external else None)
                )
            )
        quiet = Quiet()
        f = stack.enter_context(
            gzip.open(replay, "xt", encoding="utf8", compresslevel=3)
        )

        def emit(**row):
            f.write(json.dumps(row, separators=(",", ":")) + "\n")

        opening = sim.obs["state_hash"]
        emit(
            game=game,
            players=[e["id"] for e in entries],
            engine=digest(ENGINE),
            opening=opening,
        )
        counts = [0, 0]
        from .analysis import Inspector

        inspector = Inspector()
        while not sim.reason:
            views = sim.views()
            inspector.observe(views)
            if watch:
                watch(views)
            if quiet.stuck(views):
                sim.reason = "stalemate"
                break
            batches = []
            for i, p in enumerate(agents):
                try:
                    msg = frame(game, i, views)
                    if p is None:
                        batch = validate_orders(
                            human(msg, sim.ask(0, "build_options").get("options", [])),
                            msg["observation"],
                        )
                    else:
                        batch = turn(p, sim, i, msg)
                except Exception as ex:
                    raise RuntimeError(
                        f"{entries[i]['id']} tick {sim.obs['tick']}: {ex}"
                    ) from ex
                counts[i] += len(batch)
                batches.append(batch)
            sim.step(batches)
            emit(orders=batches, tick=sim.obs["tick"], hash=sim.obs["state_hash"])
        result = dict(
            **game,
            players=[e["id"] for e in entries],
            opening=opening,
            reason=sim.reason,
            tick=sim.obs["tick"],
            orders=counts,
        )
        result["analysis"] = inspector.finish(sim.reason)
        emit(end=result)
    result["sha256"] = digest(replay)
    return result


def verify(replay):
    with contextlib.ExitStack() as stack:
        f = stack.enter_context(gzip.open(replay, "rt", encoding="utf8"))
        header = json.loads(next(f))
        check(header["engine"] == digest(ENGINE), "wrong binary")
        sim = Game(stack, header["game"], -3)
        check(sim.obs["state_hash"] == header["opening"], "opening mismatch")
        quiet = Quiet()
        for line in f:
            row = json.loads(line)
            if "end" in row:
                reason = sim.reason or (
                    "stalemate" if quiet.stuck(sim.views()) else None
                )
                check(
                    reason
                    and row["end"]["reason"] == reason
                    and row["end"]["tick"] == sim.obs["tick"]
                    and not f.readline(),
                    "terminal mismatch",
                )
                return row["end"]
            check(not sim.reason and not quiet.stuck(sim.views()), "extra frame")
            sim.step(row["orders"])
            check(
                row["hash"] == sim.obs["state_hash"] and row["tick"] == sim.obs["tick"],
                "replay divergence",
            )
        raise ValueError("incomplete replay")
