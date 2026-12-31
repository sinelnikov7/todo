#!/bin/bash
# Supply the public half of the single-purpose production delivery key.
set -euo pipefail
cd "$(dirname "$0")"
test "$(id -u)" = 0
key=$(cat "$1")
[[ "$key" =~ ^ssh-ed25519\ [A-Za-z0-9+/=]+\ todo-production-config$ ]]
home=/var/lib/todo-config
if ! id todo-config >/dev/null 2>&1; then
    useradd --system --user-group --home-dir "$home" --no-create-home --shell /bin/sh todo-config
fi
test "$(getent passwd todo-config | cut -d: -f6)" = "$home"
install -d -m 755 -o root -g root "$home" "$home/.ssh" /opt/todo
install -d -m 700 -o todo-config -g todo-config "$home/inbox"
install -m 644 runtime_config.py /opt/todo/runtime_config.py
printf 'restrict,command="/usr/bin/python3.10 -I /opt/todo/runtime_config.py" %s\n' "$key" > "$home/.ssh/authorized_keys"
chmod 644 "$home/.ssh/authorized_keys"
