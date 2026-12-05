#!/bin/sh
# Boot WebODM inside the audit web container (local disposable stack only).
# The image can be older than the mounted source, so missing Python modules are
# installed on the fly until `manage.py check` passes.
set -e
. /webodm/venv/bin/activate
cd /src
pip install -q --no-deps pyodx==1.5.14 dnspython 2>&1 | tail -2 || true
for i in $(seq 1 25); do
  out=$(python3 manage.py check 2>&1) && break
  mod=$(echo "$out" | grep -oE "No module named '[^']+'" | head -1 | sed -E "s/No module named '([^'.]+).*/\1/")
  if [ -z "$mod" ]; then echo "$out" | tail -20; break; fi
  echo "installing $mod"; pip install -q --no-deps "$mod" 2>&1 | tail -1 || true
done
# A fresh database container can still be initialising: wait until it accepts connections,
# or migrate fails and the seed has no tables.
for i in $(seq 1 60); do
  python3 -c "import django, os; os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'webodm.settings'); django.setup(); from django.db import connection; connection.ensure_connection()" >/dev/null 2>&1 && break
  echo "waiting for the database ($i)"; sleep 2
done
python3 manage.py migrate --noinput 2>&1 | tail -3
echo "BOOT-READY"
exec python3 manage.py runserver 0.0.0.0:8000 --noreload --insecure
