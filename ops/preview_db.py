"""One-time setup of the persistent test database. Run only during installation."""
import json
import os
from pathlib import Path
import secrets
import subprocess

CONFIG = Path("/etc/todo")


def sql(statement, database="postgres"):
    return subprocess.run(
        ["docker", "exec", "-i", "pg_container", "sh", "-ec",
         'exec psql -X -v ON_ERROR_STOP=1 -Atq -U "$POSTGRES_USER" -d "$1"', "psql", database],
        input=statement + "\n", text=True, check=True, stdout=subprocess.PIPE,
    ).stdout.strip()


def init():
    config = CONFIG / "preview.credentials"
    if config.exists():
        return
    legacy = CONFIG / "release-001.credentials"
    if legacy.exists():
        # Keep the first installation's database, role, schema, data and current sessions.
        name = "todo_preview_001"
        previous = json.loads(legacy.read_text())
        password = previous["password"]
        if not sql(f"SELECT 1 FROM pg_database WHERE datname='{name}'"):
            raise RuntimeError("Cannot find the original preview database")
        (CONFIG / "release-001.key").write_text(previous["secret"])
    else:
        name = "todo_preview_shared"
        if sql(f"SELECT 1 FROM pg_roles WHERE rolname='{name}'") or sql(
                f"SELECT 1 FROM pg_database WHERE datname='{name}'"):
            raise RuntimeError("Restore the managed credentials before continuing")
        password = secrets.token_hex(24)
        sql(f"CREATE ROLE {name} LOGIN PASSWORD '{password}' CONNECTION LIMIT 8;")
        sql(f"CREATE DATABASE {name};")
        sql(f"REVOKE ALL ON DATABASE {name} FROM PUBLIC; GRANT CONNECT ON DATABASE {name} TO {name};")
        sql(f"CREATE SCHEMA {name}; GRANT USAGE, CREATE ON SCHEMA {name} TO {name};", name)
    tmp = config.with_suffix(".tmp")
    tmp.write_text(json.dumps({"database": name, "password": password}))
    tmp.replace(config)
    if legacy.exists():
        legacy.rename(CONFIG / "initial-preview.backup")


if __name__ == "__main__":
    os.umask(0o077)
    init()
