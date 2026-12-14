"""Manually paste a Lavka Cookie header locally; never reads a browser store."""
import argparse
import getpass
import math
import json
import os
import sys
from http.cookies import SimpleCookie
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--latitude', type=float)
    parser.add_argument('--longitude', type=float)
    args = parser.parse_args()
    if (args.latitude is None) != (args.longitude is None):
        parser.error('Provide both latitude and longitude, or neither')
    location = {}
    if args.latitude is not None:
        if not math.isfinite(args.latitude) or not math.isfinite(args.longitude) or not -90 <= args.latitude <= 90 or not -180 <= args.longitude <= 180:
            parser.error('Invalid coordinates')
        location = {'lat': args.latitude, 'lon': args.longitude}
    if not sys.stdin.isatty():
        raise SystemExit("Run in your own interactive terminal; piped input is disabled.")
    target = Path(__file__).resolve().parents[1] / "outputs/lavka-private/config.json"
    if target.exists():
        raise SystemExit("Config already exists; it was not overwritten.")
    raw = getpass.getpass("Lavka Cookie header (hidden input): ")
    if raw.lower().startswith("cookie:"):
        raw = raw.split(":", 1)[1].strip()
    parsed = SimpleCookie()
    try:
        parsed.load(raw)
    except Exception:
        raise SystemExit("Invalid Cookie header; nothing saved.") from None
    cookies = {key: value.value for key, value in parsed.items()}
    if not (cookies.get("Session_id") or cookies.get("Session_id2")):
        raise SystemExit("No signed-in Yandex session found; nothing saved.")
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as output:
        json.dump({"cookies": cookies, "location": location, "context": {"webCity": "2"}}, output)
    print("Location configured." if location else "Location is not configured yet.")
    print("Saved locally with owner-only permissions. Do not share or commit this file.")


if __name__ == "__main__":
    main()
