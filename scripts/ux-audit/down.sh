#!/bin/sh
# Remove the UX audit stack: its containers, their anonymous volumes and its network.
# Touches only containers named $UX_AUDIT_PREFIX-* (default ux-audit-*).
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
P=${UX_AUDIT_PREFIX:-ux-audit}
docker rm -f -v "$P-web" "$P-nodeodm" "$P-broker" "$P-db" 2>/dev/null
docker network rm "$P" 2>/dev/null
rm -f "$HERE/.cache/seed.json"
echo "removed $P-* (the .cache source snapshot is kept; delete it by hand if wanted)"
