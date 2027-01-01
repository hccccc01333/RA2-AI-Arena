import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAPS = {
    "XNewHghts.MAP": [[26, 50], [89, 52]],
    "XHailMary.MAP": [[79, 109], [89, 61]],
    "XMP29U2.MAP": [[52, 97], [65, 20]],
    "BldFeud.MAP": [[36, 77], [77, 36]],
}
IMAGE = r"ghcr\.io/[a-z0-9][a-z0-9-]*/[a-z0-9][a-z0-9._-]*@sha256:[0-9a-f]{64}"
CODEWAR_SOURCE = "https://github.com/hccccc01333/RA2-AI-Arena/tree/eb4c02f7b917ad9aa65ff5c8d35a52a21e903e2c/bots/codewar"
BUILTIN = {"spear": "open", "guard": "open", "evolution": "closed", "codewar": "open"}


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def validate(d):
    public = d.get("track") == "open"
    remote = d.get("track") == "remote"
    keys = {"id", "author", "track", "version", "token_hash" if remote else "image"} | (
        {"source", "license"} if public else set()
    )
    check(
        set(d) == keys and all(isinstance(v, str) for v in d.values()),
        "manifest fields",
    )
    check(d["track"] in ("open", "closed", "remote"), "track")
    check(
        re.fullmatch("[a-z][a-z0-9-]{1,39}", d["id"]) and d["id"] not in BUILTIN, "id"
    )
    check(re.fullmatch("[a-zA-Z0-9-]{1,39}", d["author"]), "author")
    check(re.fullmatch(r"[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}", d["version"]), "version")
    if remote:
        check(re.fullmatch("[0-9a-f]{64}", d["token_hash"]), "remote token hash")
        return d
    check(re.fullmatch(IMAGE, d["image"]), "image digest")
    if public:
        check(
            re.fullmatch(
                r"https://github\.com/[\w-]+/[\w.-]+/tree/[0-9a-f]{40}", d["source"]
            ),
            "source commit",
        )
        check(
            d["license"]
            in (
                "MIT",
                "Apache-2.0",
                "BSD-3-Clause",
                "GPL-3.0-only",
                "GPL-3.0-or-later",
                "AGPL-3.0-only",
                "MPL-2.0",
                "ISC",
            ),
            "license",
        )
    return d


def registry(*, include_remote=False):
    r = {
        k: {"id": k, "author": "Arena", "version": "1.0.0", "track": v}
        for k, v in BUILTIN.items()
    }
    r["codewar"].update(
        author="hccccc01333",
        license="MIT",
        source=CODEWAR_SOURCE,
    )
    for p in sorted((ROOT / "participants").glob("*.json")):
        check(not p.is_symlink() and p.stat().st_size < 8192, "invalid manifest")
        d = validate(json.loads(p.read_text(encoding="utf8")))
        check(d["id"] == p.stem and p.stem not in r, "filename/id mismatch")
        if d["track"] != "remote" or include_remote:
            r[p.stem] = d
    return r


def docker_args(image, name):
    check(re.fullmatch(IMAGE, image), "digest required")
    return [
        "docker",
        "run",
        "--pull=never",
        "--no-healthcheck",
        "--ipc=private",
        "--security-opt=no-new-privileges",
        "--name",
        name,
        "-i",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--user=65534:65534",
        "--pids-limit=64",
        "--memory=1g",
        "--memory-swap=1g",
        "--cpus=1",
        "--ulimit",
        "nofile=128:128",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,nodev,size=32m",
        "--log-driver=none",
        image,
    ]


def command(entry, name, allow):
    k = entry["id"]
    if k == "arena.student":
        policy = Path(entry["policy"]).resolve()
        check(
            policy.is_relative_to((ROOT / "local").resolve())
            and policy.name == "student.json",
            "invalid fitted policy",
        )
        return [sys.executable, "-B", "-m", "training.play", str(policy)]
    if k in BUILTIN:
        return [
            sys.executable,
            "-B",
            "-m",
            "bots." + (k if k in ("evolution", "codewar") else "starter"),
            k,
        ]
    from .isolation import prefix

    check(
        allow and shutil.which("wsl.exe" if prefix() else "docker"),
        "External agents require --isolated-worker and Docker",
    )
    return prefix() + docker_args(entry["image"], name)
