"""Run the fitted model with python -B -m training.play model.json."""

import json
import sys
from pathlib import Path

from bots.starter import Starter
from sdk import serve


class Student(Starter):
    def reset(self, game):
        super().reset(game)
        delays = json.loads(Path(sys.argv[1]).read_text(encoding="utf8"))
        self.wait = int(delays.get(game["map"], 0))


if __name__ == "__main__":
    serve(Student())
