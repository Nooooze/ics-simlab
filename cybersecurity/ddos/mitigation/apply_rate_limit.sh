#!/usr/bin/env bash
# Rate-limiting mitigation for the DDoS flood tests (PLC2 Modbus TCP, Historian HTTP).
# Applies per-source-IP rate limiting on the Docker host via the DOCKER-USER iptables chain.
# Not restricted to a specific source IP: --hashlimit-mode srcip tracks each source
# separately, so any single IP exceeding the rate gets throttled, while normal
# low-volume traffic (e.g. HMI/Historian polling) from other sources is unaffected.
#
# Must be run on the Docker host itself (the VM running docker compose), with root
# privileges, since it loads a kernel module and edits the host's firewall rules.
#
# Usage:
#   sudo ./apply_rate_limit.sh          # apply the rules
#   sudo ./apply_rate_limit.sh remove   # remove the rules

set -euo pipefail

PLC2_IP="192.168.1.20"
PLC2_PORT="502"
PLC2_RULE_NAME="plc2limit"

HISTORIAN_IP="192.168.1.200"
HISTORIAN_PORT="8000"
HISTORIAN_RULE_NAME="historianlimit"

RATE="20/sec"
BURST="20"

apply_rule() {
  local ip="$1" port="$2" name="$3"
  if iptables -C DOCKER-USER -d "$ip" -p tcp --dport "$port" \
      -m conntrack --ctstate NEW \
      -m hashlimit --hashlimit-above "$RATE" --hashlimit-burst "$BURST" \
      --hashlimit-mode srcip --hashlimit-name "$name" -j DROP 2>/dev/null; then
    echo "Rule for $ip:$port already present, skipping."
    return
  fi
  iptables -I DOCKER-USER -d "$ip" -p tcp --dport "$port" \
    -m conntrack --ctstate NEW \
    -m hashlimit --hashlimit-above "$RATE" --hashlimit-burst "$BURST" \
    --hashlimit-mode srcip --hashlimit-name "$name" -j DROP
  echo "Applied rate limit for $ip:$port"
}

remove_rule() {
  local ip="$1" port="$2" name="$3"
  if iptables -D DOCKER-USER -d "$ip" -p tcp --dport "$port" \
      -m conntrack --ctstate NEW \
      -m hashlimit --hashlimit-above "$RATE" --hashlimit-burst "$BURST" \
      --hashlimit-mode srcip --hashlimit-name "$name" -j DROP 2>/dev/null; then
    echo "Removed rate limit for $ip:$port"
  else
    echo "No matching rule for $ip:$port (already removed or never applied)."
  fi
}

if [[ "${1:-}" == "remove" ]]; then
  remove_rule "$PLC2_IP" "$PLC2_PORT" "$PLC2_RULE_NAME"
  remove_rule "$HISTORIAN_IP" "$HISTORIAN_PORT" "$HISTORIAN_RULE_NAME"
  exit 0
fi

# Prerequisite: br_netfilter must be loaded, and bridge traffic must be routed
# through iptables - without this, DOCKER-USER rules silently have no effect
# on container-to-container traffic on the same Docker bridge network.
if ! lsmod | grep -q br_netfilter; then
  echo "Loading br_netfilter kernel module..."
  modprobe br_netfilter
fi

BRIDGE_NF_FILE="/proc/sys/net/bridge/bridge-nf-call-iptables"
if [[ -f "$BRIDGE_NF_FILE" ]]; then
  if [[ "$(cat "$BRIDGE_NF_FILE")" != "1" ]]; then
    echo 1 > "$BRIDGE_NF_FILE"
  fi
else
  echo "Warning: $BRIDGE_NF_FILE not found even after loading br_netfilter." >&2
fi

apply_rule "$PLC2_IP" "$PLC2_PORT" "$PLC2_RULE_NAME"
apply_rule "$HISTORIAN_IP" "$HISTORIAN_PORT" "$HISTORIAN_RULE_NAME"

echo "Done. Current DOCKER-USER chain:"
iptables -L DOCKER-USER -n --line-numbers
