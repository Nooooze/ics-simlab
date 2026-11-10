#!/usr/bin/env bash
set -euo pipefail

: "${SERVICE_ROLE:?SERVICE_ROLE must identify the container}"
plan="$(python -m network.interface_plan --role "$SERVICE_ROLE")"
while IFS=$'\t' read -r operation interface value; do
    case "$operation" in
        ADDRESS)
            if ! ip -o -4 address show dev "$interface" | grep -Fq " $value "; then
                ip addr add "$value" dev "$interface"
            fi
            ;;
        PROMISC)
            ip link set dev "$interface" promisc on
            ;;
        MAC)
            current_mac="$(cat "/sys/class/net/$interface/address")"
            if [[ "$current_mac" != "$value" ]]; then
                ip link set dev "$interface" address "$value"
            fi
            ;;
        *)
            echo "Unknown network operation: $operation" >&2
            exit 1
            ;;
    esac
done <<< "$plan"

case "$SERVICE_ROLE" in
    PLC[1-7])
        exec python -m src.controllers.plc_node --plc-id "$SERVICE_ROLE"
        ;;
    SCADA_HMI)
        exec python -m src.supervisory.hmi_poller
        ;;
    Historian)
        ip -4 route flush default
        mode="${SWAT_PLANT_MODE:-physics}"
        if [[ "$mode" == "physics" ]]; then
            python -m src.hil_physics.swat_plant --mode physics --dt 1.0 &
        elif [[ "$mode" == "csv-replay" ]]; then
            python -m src.hil_physics.swat_plant --mode csv-replay \
                --csv-file "${SWAT_CSV_FILE:-/app/datasets/swat_sample_normal_and_attack.csv}" \
                --interval 1.0 --loop &
        else
            echo "Unsupported SWAT_PLANT_MODE: $mode" >&2
            exit 1
        fi
        plant_pid=$!
        python -m src.supervisory.historian &
        historian_pid=$!
        cleanup() {
            kill "$plant_pid" "$historian_pid" 2>/dev/null || true
            wait "$plant_pid" "$historian_pid" 2>/dev/null || true
        }
        trap 'cleanup; exit 0' TERM INT
        set +e
        wait -n "$plant_pid" "$historian_pid"
        status=$?
        set -e
        echo "Historian or HIL process exited unexpectedly (status $status)" >&2
        cleanup
        if [[ "$status" -eq 0 ]]; then
            status=1
        fi
        exit "$status"
        ;;
    attacker)
        exec sleep infinity
        ;;
    *)
        echo "Unknown service role: $SERVICE_ROLE" >&2
        exit 1
        ;;
esac
