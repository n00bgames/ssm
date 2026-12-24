"""SSM version and GitHub update discovery (no remote code execution).

The container can discover a newer version but never receives Docker daemon
access. The user runs the matching host installer explicitly.
"""
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
import json
import re
import threading
import time

REPOSITORY = "https://github.com/n00bgames/ssm"
API = "https://api.github.com/repos/n00bgames/ssm/releases/latest"
BRANCH_VERSION = "https://raw.githubusercontent.com/n00bgames/ssm/main/VERSION"
VERSION = Path(__file__).with_name("VERSION").read_text(encoding="ascii").strip()
VERSION_PATTERN = re.compile(r"v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\Z")
_lock = threading.Lock()
_cache = None
_cached_at = 0.0
def version_tuple(v):
    if not isinstance(v,str) or not VERSION_PATTERN.fullmatch(v):
        raise ValueError("Unsupported version format")
    return tuple(map(int,VERSION_PATTERN.fullmatch(v).groups()))
version_tuple(VERSION)

def _fetch(url):
    req = Request(url,headers={"User-Agent":"SSM-version-check","Accept":"application/json" if url==API else "text/plain"})
    with urlopen(req, timeout=8) as response:
        body=response.read(256*1024+1)
        if len(body)>256*1024:
            raise ValueError("Update metadata exceeds limit")
        return body.decode("utf-8")

def discover(fetch=_fetch):
    """Prefer a published non-prerelease; before first release use main VERSION."""
    try:
        release=json.loads(fetch(API))
        if release.get("draft") or release.get("prerelease"):
            raise ValueError("Latest release is not stable")
        tag=release.get("tag_name")
        latest=version_tuple(tag)
        # Never use URLs, code, scripts, or shell instructions returned by GitHub.
        ref=tag
        channel="release"
        url=f"{REPOSITORY}/releases/tag/{tag}"
    except HTTPError as exc:
        if exc.code!=404:raise
        latest=version_tuple(fetch(BRANCH_VERSION).strip())
        ref="main"; channel="development"; url=f"{REPOSITORY}/tree/main"
    current=version_tuple(VERSION)
    return {"current":VERSION,"latest":".".join(map(str,latest)),"available":latest>current,
        "channel":channel,"ref":ref,"url":url,"status":"ok"}

def check(force=False):
    global _cache,_cached_at
    with _lock:
        if _cache is not None and time.monotonic()-_cached_at<60:
            return _cache
        try:
            data=discover()
        except (HTTPError,URLError,TimeoutError,OSError,ValueError,TypeError,AttributeError) as exc:
            data={"current":VERSION,"latest":None,"available":False,"status":"unavailable",
                  "message":"GitHub update information could not be verified. Try again later."}
        _cache=data;_cached_at=time.monotonic()
        return data
