"""A single dedicated Linux Docker daemon. Never fall back to host execution."""

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from .roster import IMAGE, ROOT, check

GIB = 1024**3
WSL = ["wsl.exe", "-d", "RA2Arena", "--cd", "/", "-u", "root", "--exec"]
DAEMON = [
    "/usr/bin/dockerd",
    "--bridge=none",
    "--iptables=false",
    "--ip6tables=false",
    "--userns-remap=arenans",
    "--no-new-privileges",
    "--log-level=warn",
]


def prefix():
    return WSL if os.name == "nt" else []


def docker():
    return prefix() + ["docker"]


def output(args, timeout=30):
    p = subprocess.run(
        args,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=timeout,
        check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    check(p.returncode == 0, "command failed: " + str(args[-2])[:30])
    return p.stdout.decode("utf8").strip()


def space(extra=0):
    check(shutil.disk_usage(ROOT).free >= 192 * 1024**2, "match disk low")
    store = (
        Path(os.environ["LOCALAPPDATA"]) / "RA2Arena"
        if os.name == "nt"
        else Path("/var/lib/docker")
    )
    check(shutil.disk_usage(store).free >= GIB + extra, "image disk low")


def ensure():
    space()
    if prefix():
        check(
            not output(WSL + ["sh", "-c", "grep ' drvfs ' /proc/mounts || true"]),
            "Windows mount detected",
        )
    probe = docker() + [
        "info",
        "--format",
        "{{json .SecurityOptions}} {{.MemoryLimit}} {{.PidsLimit}}",
    ]
    try:
        s = output(probe, 10)
    except (ValueError, subprocess.TimeoutExpired):
        if not prefix():
            raise
        with (ROOT / "local/worker/daemon.log").open("ab") as log:
            subprocess.Popen(
                WSL + DAEMON,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        for _ in range(20):
            time.sleep(1)
            try:
                s = output(probe, 10)
                break
            except ValueError:
                continue
        else:
            raise RuntimeError("isolated engine unavailable") from None
    check(
        "name=seccomp" in s
        and ("name=userns" in s or "name=rootless" in s)
        and s.endswith("true true"),
        "required isolation unavailable",
    )


def inspect_image(image):
    info = json.loads(output(docker() + ["image", "inspect", image]))[0]
    check(
        image in info["RepoDigests"]
        and info["Os"] == "linux"
        and info["Architecture"] == "amd64",
        "image digest or platform mismatch",
    )
    check(not info["Config"].get("Volumes"), "image declares volumes")
    check(info["Size"] <= 2 * GIB, "image too large")
    return info["Id"]


def pull(image):
    check(re.fullmatch(IMAGE, image), "pinned GHCR image required")
    ensure()
    try:
        return inspect_image(image)
    except ValueError as ex:
        if not str(ex).startswith("command failed"):
            raise
    manifest = json.loads(output(docker() + ["manifest", "inspect", image], 90))
    if "manifests" in manifest:
        target = next(
            (
                x["digest"]
                for x in manifest["manifests"]
                if x.get("platform", {}).get("os") == "linux"
                and x["platform"].get("architecture") == "amd64"
            ),
            None,
        )
        check(
            target and re.fullmatch("sha256:[a-f0-9]{64}", target),
            "missing linux/amd64",
        )
        manifest = json.loads(
            output(
                docker() + ["manifest", "inspect", image.split("@")[0] + "@" + target],
                90,
            )
        )
    layers = manifest["layers"]
    check(
        0 < len(layers) <= 128 and all(0 <= x["size"] <= GIB for x in layers),
        "layer size",
    )
    size = sum(x["size"] for x in layers)
    check(0 < size <= GIB, "compressed image too large")
    space(max(256 * 1024**2, size * 4))
    p = subprocess.Popen(
        docker() + ["pull", "--platform=linux/amd64", image],
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    start = time.monotonic()
    try:
        while p.poll() is None:
            time.sleep(0.5)
            space()
            check(time.monotonic() - start < 900, "pull deadline")
        check(p.returncode == 0, "download failed")
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
    return inspect_image(image)
