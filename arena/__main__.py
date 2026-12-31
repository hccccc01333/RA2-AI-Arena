import argparse
from pathlib import Path

from .league import run
from .match import verify
from .roster import MAPS, registry


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(required=True, dest="cmd")
    sub.add_parser("validate")
    sub.add_parser("fixtures")
    worker = sub.add_parser("worker")
    worker.add_argument("plan", type=Path)
    worker.add_argument("--isolated-worker", action="store_true")
    p = sub.add_parser("league")
    p.add_argument("players", nargs="+")
    p.add_argument("--maps", nargs="+", choices=MAPS, default=list(MAPS))
    p.add_argument("--seed", type=int, default=2601)
    p.add_argument("--repeat", type=int, default=1)
    p.add_argument("--isolated-worker", action="store_true")
    sub.add_parser("verify").add_argument("replay", type=Path)
    s = sub.add_parser("site")
    s.add_argument("season", type=Path)
    s.add_argument("--replays", action="store_true")
    a = ap.parse_args()
    if a.cmd == "fixtures":
        import json

        from .fixtures import fixtures

        print(json.dumps(fixtures()))
    if a.cmd == "worker":
        from .fixtures import accepted

        a.players = accepted(a.plan)
        a.seed = 2601
        a.repeat = 1
        a.maps = list(MAPS)
        run(a)
    if a.cmd == "league":
        run(a)
    if a.cmd == "validate":
        print(*registry(include_remote=True))
    if a.cmd == "verify":
        print(verify(a.replay))
    if a.cmd == "site":
        from .site import build

        build(a.season, a.replays)


if __name__ == "__main__":
    main()
