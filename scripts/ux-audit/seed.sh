#!/bin/sh
# Seed the UX audit stack with users for every role, projects and tasks.
# Writes .cache/seed.json (session keys and IDs; local only, never commit).
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
CACHE="$HERE/.cache"
P=${UX_AUDIT_PREFIX:-ux-audit}
rm -rf "$CACHE/processing_results"
docker cp "$P-nodeodm:/var/www/tests/processing_results" "$CACHE/processing_results"
docker exec "$P-web" sh -c '. /webodm/venv/bin/activate && cd /src && python3 manage.py shell -c "exec(open(\"/stack/seed.py\").read(), {\"__name__\": \"__main__\"})"'
echo "seeded: $CACHE/seed.json"
