"""Read reviewed registration blobs only. Never check out repository changes."""

import base64
import json
import re
import subprocess
import time

from .roster import check, validate

OWNER = "hccccc01333"
REPO = OWNER + "/RA2-AI-Arena"
SHA = r"[0-9a-f]{40}"


def api(path, payload=None):
    args = ["gh", "api", "--hostname", "github.com", "repos/" + REPO + "/" + path]
    if payload is not None:
        args += ["--method", "PUT", "--input", "-"]
    p = subprocess.run(
        args,
        input=json.dumps(payload).encode() if payload is not None else b"",
        capture_output=True,
        timeout=40,
        check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if p.returncode:
        raise RuntimeError("GitHub API request failed: " + path.split("?")[0][:100])
    return json.loads(p.stdout)


def pages(path):
    for page in range(1, 51):
        rows = api(path + ("&" if "?" in path else "?") + f"per_page=100&page={page}")
        yield from rows
        if len(rows) < 100:
            return
    raise ValueError("pagination limit")


def reviewed(pr, reviews, files, item):
    if not (
        (
            pr.get("merged_at")
            or (pr.get("state") == "open" and pr.get("draft") is False)
        )
        and pr["base"]["ref"] == "main"
        and pr["base"]["repo"]["full_name"] == REPO
        and pr["changed_files"] == len(files) == 1
    ):
        return False
    change = files[0]
    if (
        change["status"] not in ("added", "modified")
        or change["filename"] != item["path"]
        or change["sha"] != item["sha"]
    ):
        return False
    votes = [
        r
        for r in reviews
        if (r.get("user") or {}).get("login") == OWNER
        and r["state"] in ("APPROVED", "DISMISSED", "CHANGES_REQUESTED")
    ]
    return bool(
        votes
        and votes[-1]["state"] == "APPROVED"
        and votes[-1]["commit_id"] == pr["head"]["sha"]
    )


def approval(item):
    path = item["path"]
    check(
        re.fullmatch(r"participants/[a-z][a-z0-9-]{1,39}\.json", path), "manifest path"
    )
    check(
        item["type"] == "file"
        and item["size"] < 8192
        and re.fullmatch(SHA, item["sha"]),
        "manifest size or sha",
    )
    tip = api("commits?sha=main&per_page=1&path=" + path)[0]["sha"]
    check(re.fullmatch(SHA, tip), "commit")
    for link in api("commits/" + tip + "/pulls"):
        route = "pulls/" + str(int(link["number"]))
        pr = api(route)
        if (
            tip not in (pr.get("merge_commit_sha"), pr["head"]["sha"])
            or pr["changed_files"] != 1
        ):
            continue
        files = api(route + "/files")
        if not reviewed(pr, list(pages(route + "/reviews")), files, item):
            continue
        blob = api("git/blobs/" + item["sha"])
        check(
            blob["sha"] == item["sha"]
            and blob["encoding"] == "base64"
            and blob["size"] < 8192,
            "blob",
        )
        entry = validate(json.loads(base64.b64decode(blob["content"])))
        check(path == "participants/" + entry["id"] + ".json", "manifest id")
        return {
            "pr": int(link["number"]),
            "blob": item["sha"],
            "entry": entry,
            "user_id": (pr.get("user") or {}).get("id"),
        }
    return None


def approved_open(number):
    route = "pulls/" + str(int(number))
    pr = api(route)
    if pr.get("state") != "open" or pr.get("draft") or pr["changed_files"] != 1:
        return None
    files = api(route + "/files")
    if len(files) != 1:
        return None
    item = {"path": files[0]["filename"], "sha": files[0]["sha"]}
    if not re.fullmatch(
        r"participants/[a-z][a-z0-9-]{1,39}\.json", item["path"]
    ) or not re.fullmatch(SHA, item["sha"]):
        return None
    if not reviewed(pr, list(pages(route + "/reviews")), files, item):
        return None
    blob = api("git/blobs/" + item["sha"])
    check(
        blob["sha"] == item["sha"]
        and blob["encoding"] == "base64"
        and blob["size"] < 8192,
        "blob",
    )
    entry = validate(json.loads(base64.b64decode(blob["content"])))
    check(item["path"] == "participants/" + entry["id"] + ".json", "manifest id")
    return {
        "pr": int(number),
        "blob": item["sha"],
        "entry": entry,
        "user_id": (pr.get("user") or {}).get("id"),
    }


class Inbox:
    def __init__(self):
        self.cache = {}

    def fetch(self):
        items = api("contents/participants?ref=main")
        check(len(items) < 1000, "directory limit")
        selected = []
        present = set()
        for item in items:
            if not item["name"].endswith(".json"):
                continue
            k = (item["path"], item["sha"])
            present.add(k)
            stamp, result = self.cache.get(k, (0, None))
            if time.monotonic() - stamp > 600 or k not in self.cache:
                try:
                    result = approval(item)
                except (ValueError, KeyError, TypeError, IndexError, AttributeError):
                    result = None
                self.cache[k] = (time.monotonic(), result)
            if result:
                selected.append(result)
        self.cache = {k: v for k, v in self.cache.items() if k in present}
        for link in pages("pulls?state=open&base=main"):
            if link.get("draft"):
                continue
            try:
                record = approved_open(link["number"])
            except (ValueError, KeyError, TypeError, IndexError, AttributeError):
                continue
            if record and record not in selected:
                selected.append(record)
        return sorted(selected, key=lambda r: r["pr"])
