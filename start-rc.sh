#!/bin/bash
# Start WebODM + NodeODM pool AND ensure:
#  1. the admin user exists (so the RC backend can log in)
#  2. both real NodeODM workers (node-odm-1, node-odm-2) are registered
#  3. stale default node "node-odx-1" is removed if WebODM ever re-adds it
#
# Use this instead of plain `docker compose up -d`.
#
#   ./start-rc.sh           # defaults WO_PORT=8005
#   WO_PORT=9000 ./start-rc.sh

set -euo pipefail
cd "$(dirname "$0")"

export WO_PORT="${WO_PORT:-8005}"
ADMIN_USER="${WEBODM_ADMIN_USER:-admin}"
ADMIN_PASS="${WEBODM_ADMIN_PASS:-admin}"

echo "› Starting WebODM stack (WO_PORT=$WO_PORT)..."
docker compose -f docker-compose.yml -f docker-compose.nodeodm.yml up -d

echo "› Waiting for webapp to accept Django shell..."
for i in {1..30}; do
    if docker compose exec -T webapp python manage.py shell -c "pass" >/dev/null 2>&1; then
        break
    fi
    sleep 2
done

echo "› Ensuring admin user + processing nodes..."
docker compose exec -T webapp python manage.py shell <<PY
from django.contrib.auth.models import User
from nodeodm.models import ProcessingNode

# 1) admin user
u, created = User.objects.get_or_create(
    username="$ADMIN_USER",
    defaults={"is_superuser": True, "is_staff": True, "is_active": True, "email": "admin@local"},
)
u.is_superuser = True; u.is_staff = True; u.is_active = True
u.set_password("$ADMIN_PASS")
u.save()
print(f"  admin user ready (created={created}, username={u.username})")

# 2) remove stale "node-odx-1" (WebODM's hardcoded default, wrong hostname)
stale_deleted, _ = ProcessingNode.objects.filter(hostname="node-odx-1").delete()
if stale_deleted:
    print(f"  removed stale node-odx-1 ({stale_deleted} rows)")

# 3) register real workers (idempotent)
for name in ("node-odm-1", "node-odm-2"):
    node, n_created = ProcessingNode.objects.get_or_create(
        hostname=name, port=3000, defaults={"label": name},
    )
    node.label = name
    node.save()
    print(f"  {'registered' if n_created else 'already present'}: {name}:3000")
PY

echo "› Done. WebODM: http://localhost:$WO_PORT  (login: $ADMIN_USER / $ADMIN_PASS)"
echo "  Nodes: node-odm-1, node-odm-2 (on webodm_default network)"
