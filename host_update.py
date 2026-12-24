"""Run on the Docker host, never inside the web service. Python 3.11+."""
import argparse
from pathlib import Path
import logging
import os
import re
import subprocess
import time

ROOT = Path(__file__).resolve().parent
ORIGIN = "https://github.com/n00bgames/ssm.git"
COMPOSE = ("docker", "compose", "-p", "ssm")
BRIDGE = (*COMPOSE, "exec", "-T", "seed", "python", "ssm_deploy.py")
SHA = re.compile(r"[0-9a-f]{40}")
BACKUP = """
import datetime, pathlib, sqlite3
folder = pathlib.Path('/data/backups')
folder.mkdir(exist_ok=True)
name = datetime.datetime.now(datetime.timezone.utc).strftime('pre-deploy-%Y%m%dT%H%M%S%fZ.sqlite3')
with sqlite3.connect('file:/data/seed.sqlite3?mode=ro', uri=True) as src, sqlite3.connect(folder/name) as dst:
    src.backup(dst)
    if dst.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
        raise RuntimeError('Backup failed validation')
"""


def run(*args, timeout=120, revision=""):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")
    if revision:
        env["SSM_REVISION"] = revision
    result = subprocess.run(args, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            encoding="utf-8", errors="replace", timeout=timeout,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode:
        raise RuntimeError(f"{args[0]} {args[1]} failed: {result.stderr[-1500:]}")
    return result.stdout.strip()


def fetch(expected=None):
    if expected is not None and not SHA.fullmatch(expected):
        raise ValueError("Invalid commit.")
    if run("git", "remote", "get-url", "origin") != ORIGIN:
        raise RuntimeError("Not the official SSM origin.")
    if run("git", "rev-parse", "--abbrev-ref", "HEAD") not in ("main", "HEAD"):
        return "dirty"
    if run("git", "status", "--porcelain"):
        return "dirty"
    run("git", "fetch", "--no-tags", "--no-recurse-submodules", "origin", "refs/heads/main")
    target = run("git", "rev-parse", "--verify", "FETCH_HEAD^{commit}")
    if not SHA.fullmatch(target) or (expected and target != expected):
        return "changed"
    run("git", "merge-base", "--is-ancestor", "HEAD", target)
    run("git", "merge", "--ff-only", "--no-edit", target)
    if run("git", "rev-parse", "HEAD") != target or run("git", "status", "--porcelain"):
        return "dirty"
    return target


def activate():
    run(*COMPOSE, "up", "--no-build", "--no-deps", "--force-recreate",
        "--detach", "--wait", "--wait-timeout", "180", "seed", timeout=240)


def deploy(expected=None, progress=print):
    target = fetch(expected)
    if not SHA.fullmatch(target):
        return target
    container = run(*COMPOSE, "ps", "--status", "running", "-q", "seed")
    if not re.fullmatch("[0-9a-f]{12,64}", container):
        raise RuntimeError("Expected one running SSM container.")
    old = run("docker", "inspect", "--format", "{{.Image}}", container)
    if not re.fullmatch("sha256:[0-9a-f]{64}", old):
        raise RuntimeError("Unable to identify previous image.")
    run("docker", "image", "tag", old, "ssm:rollback")
    progress("building")
    run(*COMPOSE, "build", "seed", timeout=1200, revision=target)
    try:
        if run("git", "rev-parse", "HEAD") != target or run("git", "status", "--porcelain"):
            run("docker", "image", "tag", old, "ssm:local")
            return "dirty"
        progress("backup")
        run("docker", "exec", container, "python", "-c", BACKUP, timeout=300)
        progress("starting")
    except Exception:
        run("docker", "image", "tag", old, "ssm:local")
        raise
    try:
        activate()
        current = run(*COMPOSE, "exec", "-T", "seed", "printenv", "SSM_REVISION")
        if current != target:
            raise RuntimeError("Wrong revision after restart.")
    except Exception:
        logging.exception("Could not start the candidate image")
        try:
            run("docker", "image", "tag", old, "ssm:local")
            activate()
            return "rollback"
        except Exception:
            logging.exception("Previous image could not be restored")
            return "rollback_failed"
    return "success"


def process(target):
    # Treat even the container's output as untrusted. It can request only the exact
    # current main commit, never a command, repository, branch, path or image.
    if not SHA.fullmatch(target):
        return

    def report(stage):
        logging.info("%s %s", target, stage)
        run(*BRIDGE, "report", target, stage)

    try:
        result = deploy(target, report)
    except Exception:
        logging.exception("Deployment failed")
        result = "failed"
    report(result)


def watch():
    while True:
        try:
            target = run(*BRIDGE, "poll", timeout=100)
            if target:
                process(target)
        except (OSError, RuntimeError, subprocess.SubprocessError):
            # Docker Desktop may still be starting at login.
            time.sleep(15)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--watch", action="store_true", help="Wait for host-approved updates")
    mode.add_argument("--deploy", action="store_true", help="Deploy main once from the terminal")
    args = parser.parse_args()
    if args.watch:
        log = ROOT / "private" / "updater.log"
        log.parent.mkdir(exist_ok=True)
        logging.basicConfig(filename=log, level=logging.INFO, format="%(asctime)s %(message)s")
        watch()
    else:
        outcome = deploy()
        print(outcome)
        raise SystemExit(0 if outcome == "success" else 1)
