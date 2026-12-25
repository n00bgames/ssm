"""Optional host-side relay for a dedicated Discord bot. See NEWSROOM.md."""
import argparse
from contextlib import closing
import http.client
import json
from pathlib import Path
import re
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parent
DESKS = {"unn-newswire", "news-tips", "press-photos", "press-releases", "editorial-ideas"}


def number(value):
    if not isinstance(value, str) or not re.fullmatch("[1-9][0-9]{14,19}", value):
        raise ValueError("Expected Discord ID")
    return value


def validate(config):
    number(config["guild"])
    channels = config["channels"]
    if not isinstance(channels, dict) or not channels or set(channels) - DESKS:
        raise ValueError("Invalid channel mapping")
    if len(set(map(number, channels.values()))) != len(channels):
        raise ValueError("Each desk needs its own channel")
    token = config["token"]
    if not isinstance(token, str) or not token or any(c.isspace() for c in token):
        raise ValueError("Expected bot token")


def discord(token, path, method="GET"):
    with closing(http.client.HTTPSConnection("discord.com", timeout=20)) as conn:
        conn.request(method, "/api/v10/" + path, headers={
            "Authorization": "Bot " + token,
            "User-Agent": "DiscordBot (https://github.com/n00bgames/ssm, 1.0)"})
        response = conn.getresponse()
        if response.status == 429:
            time.sleep(max(1, float(json.load(response)["retry_after"]) + 1))
            raise RuntimeError("Rate limited")
        if response.status == 204:
            return
        if response.status != 200:
            print("Discord HTTP", response.status, file=sys.stderr)
            raise RuntimeError("Check Discord access")
        return json.load(response)


def local(payload):
    result = subprocess.run(["docker", "compose", "exec", "-T", "seed", "python", "ssm_newsroom.py"],
                            cwd=ROOT, input=json.dumps(payload).encode(), capture_output=True,
                            check=True, timeout=900,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return json.loads(result.stdout)


def sync(config):
    validate(config)
    state = local({"action": "cursor"})
    token = config["token"]
    app = discord(token, "applications/@me")
    if not app.get("flags", 0) & ((1 << 18) | (1 << 19)):
        raise RuntimeError("Message Content unavailable")
    errors = 0
    for desk, channel in config["channels"].items():
        try:
            path = "channels/" + channel
            info = discord(token, path)
            if info.get("guild_id") != config["guild"] or info.get("type") != 0:
                raise ValueError("Wrong server or channel type")
            after = number(state["after"].get(channel, channel))
            messages = discord(token, path + "/messages?limit=10&after=" + after)
            retries = {number(mid) for ch, mid in state["retry"] if ch == channel}
            for mid in retries:
                messages.append(discord(token, path + "/messages/" + mid))
            for event in sorted(messages, key=lambda m: int(m["id"])):
                mid = number(event["id"])
                if event["channel_id"] != channel:
                    raise ValueError("Unexpected channel")
                result = local({"guild": config["guild"], "entries": [{"desk": desk, "event": event}]})
                status = result[mid]
                print(desk, status, flush=True)
                if status == "ignored":
                    continue
                if status == "retry":
                    errors += 1
                base = path + "/messages/" + mid + "/reactions/"
                icon = "%E2%9D%8C" if status == "retry" else "%E2%9C%85"
                discord(token, base + icon + "/@me", "PUT")
                if mid in retries and status != "retry":
                    discord(token, base + "%E2%9D%8C/@me", "DELETE")
        except (OSError, RuntimeError, ValueError, http.client.HTTPException):
            errors += 1
            print(desk, "Check channel access and reactions.", file=sys.stderr)
    return errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    while True:
        try:
            config = json.loads((ROOT / "private/newsroom/config.json").read_text(encoding="utf-8-sig"))
            failed = sync(config)
        except Exception as exc:
            # Never dump headers, signed links, raw messages, or credentials into service logs.
            print("Check private configuration, Message Content, and SSM.", type(exc).__name__, file=sys.stderr)
            failed = True
        if args.once:
            sys.exit(int(bool(failed)))
        time.sleep(90)
