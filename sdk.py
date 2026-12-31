"""Arena/1. No third-party packages. stdout is reserved for JSON."""

import json
import sys


def emit(obj):
    print(json.dumps(obj, separators=(",", ":")), flush=True)


def query(cmd, **kw):
    emit({"query": cmd, **kw})
    return json.loads(sys.stdin.readline())


def serve(bot):
    for line in sys.stdin:
        frame = json.loads(line)
        if frame["tick"] == 0:
            bot.reset(frame["game"])
        emit({"orders": bot.act(frame["observation"])})
