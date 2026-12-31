"""Trusted private adapter. No model weights in this repository."""

import contextlib
import os
import sys
from pathlib import Path

from sdk import query, serve

folder = Path(os.environ["EVOLUTION_ROOT"]).resolve()
sys.path.insert(0, str(folder))
os.chdir(folder)
import torch
from tools.atlas import options
from vera_agent.live_bot import decisions
from vera_agent.play_env import VeraPlay


class Local(VeraPlay):
    def __init__(self):
        self.v1 = True
        self.obs = {}

    def close(self):
        pass

    def send(self, obj):
        cmd = obj.pop("cmd")
        if cmd == "order":
            self.orders.append(obj["order"])
            return {"event": "queued", "tick": self.obs[0]["tick"]}
        with contextlib.redirect_stdout(sys.__stdout__):
            return query(cmd, **obj)

    def reset(self, game):
        # Only the two-sided referee can end an arena match. This override
        # is confined to this adapter process, never the training tree.
        from vera_agent import stalemate

        class RefereeDecides:
            def observe(self, _obs):
                return None

        stalemate.Stalemate = RefereeDecides
        torch.set_num_threads(1)
        args = options(
            "base", {"map": game["map"], "seed": game["seed"], "difficulty": "hard"}
        )
        if len(sys.argv) > 2:
            from arena.pool import resolve

            args[args.index("--model") + 1] = str(resolve(sys.argv[2]))
        self.runner = decisions(args, session=self, lockstep=True)

    def act(self, obs):
        self.orders = []
        self.obs[0] = obs
        self.last_event = {"event": "state", "observation": obs}
        with contextlib.redirect_stdout(sys.stderr):
            if next(self.runner, None) != 32:
                raise RuntimeError("policy stopped before engine settlement")
        from arena.match import validate_orders

        orders = []
        for o in self.orders:
            try:
                validate_orders([o], obs)
            except ValueError:
                continue
            orders.append(o)
        return orders


if __name__ == "__main__":
    serve(Local())
