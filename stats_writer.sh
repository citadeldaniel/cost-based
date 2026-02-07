#!/bin/sh
# Background loop that writes /data/start9/stats.yaml for the StartOS properties page.

STATS_DIR="/data/start9"
STATS_FILE="${STATS_DIR}/stats.yaml"
API="http://localhost:5000/api"

mkdir -p "$STATS_DIR"

# Wait for the API to become ready
until curl -sf "${API}/health" > /dev/null 2>&1; do
  sleep 5
done

while true; do
  wallets_json=$(curl -sf "${API}/wallets" 2>/dev/null)

  if [ -n "$wallets_json" ]; then
    wallet_count=$(echo "$wallets_json" | python3 -c "import sys,json; print(len(json.load(sys.stdin)))" 2>/dev/null || echo "0")

    labels=$(echo "$wallets_json" | python3 -c "
import sys, json
wallets = json.load(sys.stdin)
print(', '.join(w.get('label','') for w in wallets if w.get('label')))
" 2>/dev/null || echo "")

    total_tx=0
    ids=$(echo "$wallets_json" | python3 -c "
import sys, json
for w in json.load(sys.stdin): print(w['id'])
" 2>/dev/null)

    for wid in $ids; do
      tx_json=$(curl -sf "${API}/wallets/${wid}/transactions" 2>/dev/null)
      if [ -n "$tx_json" ]; then
        count=$(echo "$tx_json" | python3 -c "import sys,json; print(len(json.load(sys.stdin)))" 2>/dev/null || echo "0")
        total_tx=$((total_tx + count))
      fi
    done

    cat > "$STATS_FILE" <<EOF
version: 2
data:
  Wallets Tracked:
    type: string
    value: "${wallet_count}"
    description: Number of xpub wallets being tracked
    copyable: false
    qr: false
    masked: false
  Total Transactions:
    type: string
    value: "${total_tx}"
    description: Total transactions across all wallets
    copyable: false
    qr: false
    masked: false
EOF

    if [ -n "$labels" ]; then
      cat >> "$STATS_FILE" <<EOF
  Wallet Names:
    type: string
    value: "${labels}"
    description: Labels of tracked wallets
    copyable: false
    qr: false
    masked: false
EOF
    fi
  fi

  sleep 60
done
