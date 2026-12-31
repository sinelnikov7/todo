#!/bin/bash
# Supply the public half of the single-purpose production delivery key.
set -euo pipefail
cd "$(dirname "$0")"
test "$(id -u)" = 0
key=$(cat "$1")
[[ "$key" =~ ^ssh-ed25519\ [A-Za-z0-9+/=]+\ ship-production-config$ ]]
home=/var/lib/ship-config
if ! id ship-config >/dev/null 2>&1; then
    useradd --system --user-group --home-dir "$home" --no-create-home --shell /bin/sh ship-config
fi
test "$(getent passwd ship-config | cut -d: -f6)" = "$home"
install -d -m 755 -o root -g root "$home" "$home/.ssh" /opt/ship
install -d -m 700 -o ship-config -g ship-config "$home/inbox"
install -m 644 runtime_config.py /opt/ship/runtime_config.py
printf 'restrict,command="/usr/bin/python3 -I /opt/ship/runtime_config.py" %s\n' "$key" > "$home/.ssh/authorized_keys"
chmod 644 "$home/.ssh/authorized_keys"
