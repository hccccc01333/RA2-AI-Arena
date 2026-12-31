"""Generate deterministic public pairing plans without importing or running bots."""

import json

from .league import schedule
from .roster import MAPS, check, registry


def fixtures():
    r = registry()
    return {
        "roster": r,
        "seed": 2601,
        "jobs": [[game, ids] for game, ids in schedule(list(r), list(MAPS), 1, 2601)],
    }


def accepted(path):
    plan = json.loads(path.read_text(encoding="utf8"))
    check(plan == fixtures(), "fixtures do not match current approved roster")
    return list(plan["roster"])
