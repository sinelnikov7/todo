#!/bin/bash
# Install as root on the existing molo-todo.ru host. Never run from a PR checkout.
set -euo pipefail
cd "$(dirname "$0")"
test -x /opt/todo/venv/bin/python
test -f /var/lib/todo-config/.ssh/authorized_keys
install -d -m 755 /opt/todo/releases /etc/nginx/todo /var/www/html/.well-known/acme-challenge
install -d -m 700 /etc/todo /var/lib/todo-cd
python3.10 -I preview_db.py
install -m 644 todo-web@.service todo-cd.service todo-cd.timer /etc/systemd/system/
install -m 644 todo-http.conf /etc/nginx/conf.d/todo-http.conf
install -m 644 deploy.py /opt/todo/deploy.py
install -m 644 runtime_config.py /opt/todo/runtime_config.py
site=/etc/nginx/sites-available/todo
if ! grep -Fq 'include /etc/nginx/todo/*.location;' "$site"; then
    grep -Fq 'proxy_pass http://localhost:8000;' "$site"
    test ! -f /etc/todo/nginx.before-cd
    cp "$site" /etc/todo/nginx.before-cd
    echo 'proxy_pass http://localhost:8000;' > /etc/nginx/todo/production.upstream
    sed -i -e '/^[[:space:]]*server_name molo-todo\.ru;$/a\    include /etc/nginx/todo/*.location;\n    location ~ ^/release- { return 404; }' \
        -e 's|proxy_pass http://localhost:8000;|include /etc/nginx/todo/production.upstream;|' "$site"
    if ! grep -Fq 'include /etc/nginx/todo/*.location;' "$site" || ! nginx -t; then
        cp /etc/todo/nginx.before-cd "$site"
        exit 1
    fi
fi
printf '#!/bin/sh\nnginx -t && systemctl reload nginx\n' > /etc/letsencrypt/renewal-hooks/deploy/todo-reload
chmod 755 /etc/letsencrypt/renewal-hooks/deploy/todo-reload
nginx -t
systemctl reload nginx
systemctl daemon-reload
systemctl enable --now todo-cd.timer
