#!/bin/sh
# Start the disposable UX audit stack on 127.0.0.1 (local only). See README.md.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
CACHE="$HERE/.cache"
P=${UX_AUDIT_PREFIX:-ux-audit}
PORT=${UX_AUDIT_PORT:-8792}
IMAGE=${UX_AUDIT_IMAGE:?set UX_AUDIT_IMAGE to a WebODM webapp image, see README.md}
NM=${UX_AUDIT_NODE_MODULES:-$REPO/node_modules}
AXE_VERSION=4.10.2

[ -d "$NM" ] || { echo "No node_modules at $NM: set UX_AUDIT_NODE_MODULES" >&2; exit 1; }
mkdir -p "$CACHE"

echo "1/4 snapshot of the working tree (uncommitted changes included)"
rm -rf "$CACHE/src"; mkdir -p "$CACHE/src"
(cd "$REPO" && git ls-files -z -c -o --exclude-standard \
  | python3 -c "import os,sys; sys.stdout.write(''.join(p + '\0' for p in sys.stdin.read().split('\0') if p and os.path.lexists(p)))" \
  | tar --null -T - -cf - | tar -xf - -C "$CACHE/src")

echo "2/4 webpack build of the main bundles (host)"
ln -sfn "$NM" "$CACHE/src/node_modules"
(cd "$CACHE/src" && NODE_OPTIONS=--openssl-legacy-provider ./node_modules/.bin/webpack --mode production \
  > "$CACHE/webpack.log" 2>&1) || { tail -20 "$CACHE/webpack.log"; exit 1; }
# Plugin bundles are built inside the container, against the image's node_modules.
ln -sfn /webodm/node_modules "$CACHE/src/node_modules"

[ -f "$CACHE/axe.min.js" ] || curl -fsSL "https://cdn.jsdelivr.net/npm/axe-core@$AXE_VERSION/axe.min.js" -o "$CACHE/axe.min.js"

echo "3/4 containers ($P-*)"
docker network inspect "$P" >/dev/null 2>&1 || docker network create "$P" >/dev/null
run() { name=$1; shift; docker inspect "$name" >/dev/null 2>&1 || docker run -d --name "$name" --network "$P" "$@" >/dev/null; }
run "$P-db" opendronemap/webodm_db:latest
run "$P-broker" redis:7.0.10
run "$P-nodeodm" opendronemap/nodeodm:latest
docker rm -f "$P-web" >/dev/null 2>&1 || true
docker run -d --name "$P-web" --network "$P" -p "127.0.0.1:$PORT:8000" \
  -v "$CACHE/src:/src" -v "$HERE/stack:/stack:ro" -v "$CACHE:/stack-cache" -w /src \
  -e WO_DATABASE_HOST="$P-db" -e WO_BROKER="redis://$P-broker" -e WO_DEBUG="${UX_AUDIT_DEBUG:-YES}" \
  -e WO_UI_TASK_WIZARD=YES -e WO_HOST=localhost -e WO_SECRET_KEY=ux-audit-local-only \
  -e WO_TASK_LIFECYCLE_V2="${UX_AUDIT_TASK_LIFECYCLE:-NO}" -e WO_TASK_STATUS_TTL_SECONDS=86400 \
  -e UX_AUDIT_NODE_HOST="$P-nodeodm" -e UX_AUDIT_BASE="http://127.0.0.1:$PORT" \
  -e WO_DSO_AGENT_URL="${UX_AUDIT_DSO_AGENT_URL:-http://dso-agent.invalid}" \
  --entrypoint sh "$IMAGE" /stack/start.sh >/dev/null

echo "4/4 waiting for WebODM to boot (plugin builds take a few minutes)"
i=0
until docker logs "$P-web" 2>&1 | grep -q "Quit the server"; do
  i=$((i + 1)); [ "$i" -gt 180 ] && { docker logs --tail 30 "$P-web"; exit 1; }
  sleep 5
done
echo "UX audit stack is up: http://127.0.0.1:$PORT  (next: ./seed.sh)"
