"""Receive a bounded JSON document, or render it for a verified production SHA."""
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile

INBOX = Path("/var/lib/todo-config/inbox")
FIELDS = ("DB_USER", "DB_PASS", "DB_HOST", "DB_PORT", "DB_NAME",
          "SECRET", "EMAIL_SENDER", "EMAIL_PASSWORD")
LIMIT = 16384


def validate(data):
    if len(data) > LIMIT:
        raise ValueError("Config too large")
    doc = json.loads(data)
    if set(doc) != {"sha", "settings"} or not re.fullmatch("[0-9a-f]{40}", doc["sha"]):
        raise ValueError("Invalid production config")
    settings = doc["settings"]
    if not isinstance(settings, dict) or set(settings) != set(FIELDS):
        raise ValueError("Unexpected configuration keys")
    for value in settings.values():
        if not isinstance(value, str) or not value or any(ord(char) < 32 for char in value):
            raise ValueError("Invalid configuration value")
    if (settings["DB_HOST"] not in ("localhost", "127.0.0.1") or settings["DB_PORT"] != "54321"
            or settings["DB_NAME"] != "todo"):
        raise ValueError("Expected the local production database")
    return doc


def receive(data):
    validate(data)
    # The unprivileged SSH user can replace exactly one pending document.
    with tempfile.NamedTemporaryFile(dir=INBOX, delete=False) as handle:
        handle.write(data)
    os.replace(handle.name, INBOX / "pending.json")


def render(sha):
    fd = os.open(INBOX / "pending.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("Expected regular file")
        doc = validate(handle.read(LIMIT + 1))
    if doc["sha"] != sha:
        raise ValueError("Production SHA does not match pending config")

    def quote(value):
        return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'

    return "\n".join(f"{key}={quote(doc['settings'][key])}" for key in FIELDS)


if __name__ == "__main__":
    try:
        if len(sys.argv) == 1 and not os.getenv("SSH_ORIGINAL_COMMAND"):
            receive(sys.stdin.buffer.read(LIMIT + 1))
        elif len(sys.argv) == 3 and sys.argv[1] == "--render" and os.geteuid() == 0:
            print(render(sys.argv[2]))
        else:
            raise ValueError()
    except Exception:
        sys.exit("Missing, invalid or mismatched ToDo production configuration")
