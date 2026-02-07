#!/bin/sh

set -e

if [ "$1" = "check-web" ]; then
    curl -sf http://localhost:5000/api/health > /dev/null 2>&1 || exit 1
    exit 0
fi

export DATABASE_PATH="${DATABASE_PATH:-/data/cost_basis.db}"
export MEMPOOL_URL="${MEMPOOL_URL:-http://mempool.embassy:8080}"

# Read Start9 config values if the config file exists
if [ -f /data/start9/config.yaml ]; then
    export DEFAULT_CURRENCY=$(python3 -c "import yaml; print(yaml.safe_load(open('/data/start9/config.yaml')).get('currency', 'USD'))")
    export GAP_LIMIT=$(python3 -c "import yaml; print(yaml.safe_load(open('/data/start9/config.yaml')).get('gap_limit', 20))")
    export COST_BASIS_METHOD=$(python3 -c "import yaml; print(yaml.safe_load(open('/data/start9/config.yaml')).get('cost_basis_method', 'HIFO'))")
fi
export DEFAULT_CURRENCY="${DEFAULT_CURRENCY:-USD}"
export GAP_LIMIT="${GAP_LIMIT:-20}"
export COST_BASIS_METHOD="${COST_BASIS_METHOD:-HIFO}"

printf "\n [i] Starting BTC xPub Cost Basis Tracker...\n"
printf " [i] Currency: %s, Gap Limit: %s, Cost Basis Method: %s\n\n" "$DEFAULT_CURRENCY" "$GAP_LIMIT" "$COST_BASIS_METHOD"

# Write stats.yaml in the background for StartOS properties page
/usr/local/bin/stats_writer.sh &

exec tini -- gunicorn \
    --bind 0.0.0.0:5000 \
    --workers 2 \
    --timeout 120 \
    app:app
