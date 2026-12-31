"""Small pull-based deployer for sinelnikov7/todo. Installed by an operator, never from a branch."""
import datetime as dt
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile
import time
import traceback
from urllib.request import Request, urlopen

REPO = "sinelnikov7/todo"
ORIGIN = f"https://github.com/{REPO}.git"
DOMAIN = "molo-todo.ru"
ROOT = Path("/opt/todo")
RELEASES = ROOT / "releases"
CONFIG = Path("/etc/todo")
STATE = Path("/var/lib/todo-cd")
NGINX = Path("/etc/nginx/todo")
VHOSTS = Path("/etc/nginx/conf.d")
RELEASE = re.compile(r"release-[0-9]{1,6}(?:\.[0-9]{1,6}){0,2}")
MAX_PREVIEWS = 2


def run(*args, stdin=None, timeout=60):
    return subprocess.run(args, check=True, input=stdin, text=True, timeout=timeout,
                          stdout=subprocess.PIPE).stdout.strip()


def write(path, data, mode=0o600):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(data)
    tmp.chmod(mode)
    tmp.replace(path)


def branch_heads():
    refs = run("git", "ls-remote", "--heads", ORIGIN, "main", "release-*")
    heads = {ref.removeprefix("refs/heads/"): sha for sha, ref in
             (line.split() for line in refs.splitlines())}
    if "main" not in heads:
        raise RuntimeError("Cannot verify repository")
    return heads


def github(path):
    request = Request(f"https://api.github.com/repos/{REPO}/{path}",
                      headers={"Accept": "application/vnd.github+json", "User-Agent": "todo-cd"})
    with urlopen(request, timeout=15) as result:
        return json.load(result)


def still_requested(item):
    # A cancelled or failed Actions job must not initiate a late deployment.
    statuses = github(f"deployments/{item['id']}/statuses?per_page=1")
    if not statuses:
        raise RuntimeError("Deployment job has not started yet")
    latest = statuses[0]
    return (latest["state"] == "in_progress" and
            latest["creator"]["login"] == "github-actions[bot]" and
            latest["log_url"].startswith(f"https://github.com/{REPO}/actions/runs/"))


def requests(deployments, heads, cursor, now):
    """Use only the latest request per branch and reject stale/forged metadata."""
    latest = {}
    for item in sorted(deployments, key=lambda x: x["id"]):
        branch = item["environment"]
        sha = item["sha"]
        task = item["task"]
        if (item["id"] <= cursor or (item.get("creator") or {}).get("login") != "github-actions[bot]"
                or not re.fullmatch("[0-9a-f]{40}", sha)
                or not (branch == "main" or RELEASE.fullmatch(branch))
                or task not in ("todo-deploy", "todo-stop")
                or (task == "todo-stop" and branch == "main")
                or heads.get(branch) != sha):
            continue
        created = dt.datetime.fromisoformat(item["created_at"].replace("Z", "+00:00"))
        if dt.timedelta(0) <= now - created <= dt.timedelta(minutes=9):
            latest[branch] = item
    return latest


def checkout(branch, sha, dest):
    """Only copy regular application files. Never execute release scripts as root."""
    with tempfile.TemporaryDirectory(dir=ROOT) as folder:
        source = Path(folder)
        run("git", "clone", "--quiet", "--depth=1", "--no-tags", "--single-branch",
            "--branch", branch, ORIGIN, source)
        if run("git", "-C", source, "rev-parse", "HEAD") != sha:
            raise RuntimeError("Branch has moved")
        if any(f.is_symlink() for f in source.rglob("*")):
            raise RuntimeError("Refusing symlinks in application checkout")
        if (source / "requirements-web.txt").read_text() != (ROOT / "requirements-web.txt").read_text():
            raise RuntimeError("Web dependencies changed. Provision a reviewed runtime first")
        dest.mkdir()
        dest.chmod(0o755)
        for name in ("application", "infrastructure", "presentation", "templates", "static",
                     "main.py", "config.py"):
            src = source / name
            if src.is_dir():
                shutil.copytree(src, dest / name)
            else:
                shutil.copyfile(src, dest / name)
        for file in dest.rglob("*"):
            file.chmod(0o755 if file.is_dir() else 0o644)


def sql(statement, database="postgres"):
    # The postgres admin password and preview credentials never appear in argv.
    return run("docker", "exec", "-i", "pg_container", "sh", "-ec",
               'exec psql -X -v ON_ERROR_STOP=1 -Atq -U "$POSTGRES_USER" -d "$1"', "psql", database,
               stdin=statement + "\n")


def preview_database(branch):
    if not RELEASE.fullmatch(branch):
        raise ValueError(branch)
    return "todo_preview_" + branch[8:].replace(".", "_")


def prepare_preview(branch):
    name = preview_database(branch)
    config = CONFIG / f"{branch}.credentials"
    if not config.exists():
        if sql(f"SELECT 1 FROM pg_roles WHERE rolname='{name}'") or sql(
                f"SELECT 1 FROM pg_database WHERE datname='{name}'"):
            raise RuntimeError("Refusing to reuse an unmanaged preview database")
        write(config, json.dumps({"password": secrets.token_hex(24), "secret": secrets.token_hex(32)}))
    credentials = json.loads(config.read_text())
    password = credentials["password"]
    if not sql(f"SELECT 1 FROM pg_roles WHERE rolname='{name}'"):
        sql(f"CREATE ROLE {name} LOGIN PASSWORD '{password}' CONNECTION LIMIT 8;")
    if not sql(f"SELECT 1 FROM pg_database WHERE datname='{name}'"):
        sql(f"CREATE DATABASE {name};")
    sql(f"REVOKE ALL ON DATABASE {name} FROM PUBLIC; GRANT CONNECT ON DATABASE {name} TO {name};")
    # PostgreSQL puts the role's own schema first on the default search path.
    sql(f"CREATE SCHEMA IF NOT EXISTS {name}; GRANT USAGE, CREATE ON SCHEMA {name} TO {name};", name)
    return (f"DB_USER={name}\nDB_NAME={name}\nDB_PASS={password}\nDB_HOST=127.0.0.1\n"
            f"DB_PORT=54321\nSECRET={credentials['secret']}\nTODO_PREVIEW={branch}\n")


def domain(branch):
    return DOMAIN if branch == "main" else branch.replace(".", "-") + "." + DOMAIN


def certificate(host):
    path = Path("/etc/letsencrypt/live") / host
    if not (path / "fullchain.pem").is_file():
        run("certbot", "certonly", "--non-interactive", "--webroot", "-w", "/var/www/html",
            "--cert-name", host, "-d", host, "--keep-until-expiring", timeout=120)
    return path


def routes(branch, port):
    proxy = f"proxy_pass http://127.0.0.1:{port};\n"
    if branch == "main":
        return {NGINX / "production.upstream": proxy}
    host = domain(branch)
    cert = certificate(host)
    return {
        NGINX / f"{branch}.location": (
            f"location = /{branch} {{ return 302 https://{host}/; }}\n"
            f"location = /{branch}/ {{ return 302 https://{host}/; }}\n"),
        VHOSTS / f"todo-{branch}.conf": f"""server {{
    listen 443 ssl http2;
    listen [::]:443 ssl http2;
    server_name {host};
    ssl_certificate {cert}/fullchain.pem;
    ssl_certificate_key {cert}/privkey.pem;
    add_header X-Robots-Tag "noindex, nofollow" always;
    add_header Cache-Control "no-store" always;
    client_max_body_size 1m;
    location / {{
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto https;
        {proxy.rstrip()}
    }}
}}
"""}


def reload_nginx():
    run("nginx", "-t")
    run("systemctl", "reload", "nginx")


def verify(url, sha):
    for _ in range(20):
        try:
            with urlopen(url + "healthz", timeout=3) as response:
                health = json.load(response)
            if health == {"status": "ok", "revision": sha}:
                with urlopen(url, timeout=3) as home, urlopen(url + "static/js/main.js", timeout=3) as js:
                    if home.headers.get_content_type() == "text/html" and js.status == 200:
                        return
        except (OSError, ValueError):
            pass
        time.sleep(1)
    raise RuntimeError(f"Health check failed for {url} at {sha}")


def switch(changes, check=None):
    before = {p: p.read_text() if p.exists() else None for p in changes}

    def apply(values):
        for file, value in values.items():
            if value is None:
                file.unlink(missing_ok=True)
            else:
                write(file, value, 0o644)
        reload_nginx()

    try:
        apply(changes)
        if check:
            check()
    except Exception:
        apply(before)
        raise


def remove_instance(instance):
    if not re.fullmatch(r"web[0-9]+", instance):
        raise ValueError(instance)
    run("systemctl", "disable", "--now", f"todo-web@{instance}.service")
    (CONFIG / f"{instance}.env").unlink(missing_ok=True)
    (Path("/etc/systemd/system") / f"todo-web@{instance}.service.d/restrict.conf").unlink(missing_ok=True)
    if (RELEASES / instance).exists():
        shutil.rmtree(RELEASES / instance)


def stop(branch, active):
    db = preview_database(branch)  # also rejects main
    old = active.get(branch)
    if old:
        switch({NGINX / f"{branch}.location": None, VHOSTS / f"todo-{branch}.conf": None})
        remove_instance(old["instance"])
    credentials = CONFIG / f"{branch}.credentials"
    if credentials.exists():
        if sql(f"SELECT 1 FROM pg_database WHERE datname='{db}'"):
            archive = STATE / f"{db}-{int(time.time())}.dump"
            with archive.open("xb") as output:
                subprocess.run(["docker", "exec", "pg_container", "sh", "-ec",
                                'exec pg_dump -Fc -U "$1" -d "$1"', "backup", db],
                               check=True, stdout=output, timeout=60)
        sql(f"DROP DATABASE IF EXISTS {db} WITH (FORCE);")
        sql(f"DROP ROLE IF EXISTS {db};")
        credentials.unlink()
    (STATE / f"{branch}.json").unlink(missing_ok=True)
    active.pop(branch, None)


def deploy(branch, item, active):
    sha = item["sha"]
    old = active.get(branch)
    if old and old["sha"] == sha:
        verify(f"https://{domain(branch)}/", sha)
        return
    if branch != "main" and not old and len(set(active) - {"main"}) >= MAX_PREVIEWS:
        raise RuntimeError("Two previews already running. Close an old PR or delete its branch")
    if shutil.disk_usage(ROOT).free < 150 * 1024**2:
        raise RuntimeError("Less than 150 MiB free")
    instance = f"web{item['id']}"
    unit = f"todo-web@{instance}.service"
    used = {app["port"] for app in active.values()}
    port = next(p for p in range(18200, 18210) if p not in used)
    public = f"https://{domain(branch)}/"
    try:
        checkout(branch, sha, RELEASES / instance)
        if branch == "main":
            keys = {"DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASS", "SECRET",
                    "EMAIL_SENDER", "EMAIL_PASSWORD"}
            lines = Path("/home/todo/.env").read_text().splitlines()
            env = "".join(line + "\n" for line in lines if line.partition("=")[0].strip() in keys)
            env += "TODO_PREVIEW=\n"
        else:
            env = prepare_preview(branch)
            dropin = Path("/etc/systemd/system") / f"{unit}.d"
            dropin.mkdir(exist_ok=True)
            write(dropin / "restrict.conf", "[Service]\nIPAddressDeny=any\nIPAddressAllow=localhost\n")
        write(CONFIG / f"{instance}.env",
              env + f"HOST={public}\nTODO_PORT={port}\nTODO_REVISION={sha}\n")
        run("systemctl", "daemon-reload")
        run("systemctl", "start", unit)
        verify(f"http://127.0.0.1:{port}/", sha)
        changes = routes(branch, port)
        if branch_heads().get(branch) != sha:
            raise RuntimeError("Newer commit or deleted branch")
        run("systemctl", "enable", unit)
        switch(changes, lambda: verify(public, sha))
    except Exception:
        remove_instance(instance)
        raise
    record = {"instance": instance, "sha": sha, "port": port}
    write(STATE / f"{branch}.json", json.dumps(record))
    active[branch] = record
    print(f"Serving {public} at {sha}", flush=True)
    if old:
        remove_instance(old["instance"])
    elif branch == "main" and Path("/run/systemd/transient/todo-api.service").exists():
        # This is the one-off process used before the first managed production deployment.
        run("systemctl", "stop", "todo-api.service")


def reconcile():
    import fcntl
    with (STATE / "sync.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        active = {p.stem: json.loads(p.read_text()) for p in STATE.glob("*.json")}
        cursor = STATE / "last-id"
        last = int(cursor.read_text()) if cursor.is_file() else 0
        items = github("deployments?per_page=100")
        heads = branch_heads()
        for branch in set(active) - set(heads) - {"main"}:
            stop(branch, active)
        pending = requests(items, heads, last, dt.datetime.now(dt.timezone.utc))
        # Retry transient failures on the next timer tick. Other branches still progress.
        failed = False
        for branch, item in pending.items():
            try:
                if not still_requested(item):
                    continue
                if item["task"] == "todo-stop":
                    stop(branch, active)
                else:
                    deploy(branch, item, active)
            except Exception:
                traceback.print_exc()
                failed = True
        if failed:
            raise SystemExit(1)
        if pending:
            write(cursor, str(max(d["id"] for d in pending.values())))


if __name__ == "__main__":
    os.umask(0o077)
    reconcile()
