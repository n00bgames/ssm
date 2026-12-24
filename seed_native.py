"""Adapter for the Rust validation worker. Native required in the container.

Python reference mode remains available for development without a Rust compiler.
No worker subprocess receives shell commands or credentials.
"""
from __future__ import annotations
import json
import os
import shutil
import subprocess
from pathlib import Path

def native_path():
    explicit = os.environ.get("SEED_CORE_BIN")
    if explicit:
        path = shutil.which(explicit)
        if not path:
            raise RuntimeError("Configured SEED_CORE_BIN is not executable")
        return path
    path = shutil.which("seed-core")
    if not path:
        local = Path(__file__).parent / "rust-core/target/release/seed-core"
        if os.name == "nt":
            local = local.with_suffix(".exe")
        if local.is_file() and os.access(local, os.X_OK):
            path = str(local)
    if not path and os.environ.get("SEED_REQUIRE_RUST") == "1":
        raise RuntimeError("Rust core required but unavailable")
    return path

def invoke(command, lines, *args):
    binary = native_path()
    if binary is None:
        return None
    data = "\n".join(lines) + "\n"
    try:
        p = subprocess.run([binary, command, *map(str, args)], input=data,
                           text=True, encoding="utf-8", capture_output=True,
                           timeout=120, check=False, shell=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError("Rust core execution failed") from exc
    if p.returncode:
        raise ValueError(p.stderr.strip() or "Rust validation failed")
    return p.stdout.strip()

def encode(value):
    # Canonical JSON escapes embedded line breaks, tabs, and Unicode control chars.
    if isinstance(value,(tuple,list)):
        value=[0.0 if isinstance(v,float) and v==0 else v for v in value]
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"), allow_nan=False)

def validate_finance(tables):
    if native_path() is None:
        return False
    def lines():
        for h, _day, direction, amount, category, *_ in tables["transactions"]:
            yield f"T\t{h}\t{direction}\t{amount}\t{encode(category)}"
        for h, _day, balance, inc, out in tables["balance"]:
            yield f"B\t{h}\t{balance}\t{inc}\t{out}"
        for category, inc, out in tables["categories"]:
            yield f"C\t{encode(category)}\t{inc}\t{out}"
    if invoke("finance", lines()) != "OK":
        raise RuntimeError("Unexpected Rust finance response")
    return True

def compare_overlap(existing, incoming, older_end):
    if native_path() is None:
        return None
    def lines():
        for side, rows in (("A", existing), ("B", incoming)):
            for row in rows:
                yield f"{side}\t{row[0]}\t{encode(row)}"
    result = invoke("overlap", lines(), older_end)
    try:
        values = tuple(map(int, result.split("\t")))
        if len(values) != 3 or min(values) < 0:
            raise ValueError
        return values
    except (ValueError, AttributeError) as exc:
        raise RuntimeError("Unexpected Rust overlap response") from exc
