#!/usr/bin/env bash
# Read-only checks for an OpenBeken-flashed Xianfeng/OmniBreeze fan.
# Usage:
#   FAN_IP=192.0.2.10 ./scripts/verify.sh
#   FAN_IP=192.0.2.10 BROKER_IP=192.0.2.30 FAN_TOPIC=bedroom-fan \
#     MQTT_USER=bedroom-fan MQTT_PASS=... ./scripts/verify.sh mqtt
set -euo pipefail

FAN_IP="${FAN_IP:-192.0.2.10}"
BROKER_IP="${BROKER_IP:-192.0.2.30}"
FAN_TOPIC="${FAN_TOPIC:-bedroom-fan}"

echo "== OpenBeken state =="
curl -fsS "http://${FAN_IP}/index?state=1" | head -c 500
echo

echo "== Persisted autoexec.bat =="
curl -fsS "http://${FAN_IP}/api/lfs/autoexec.bat" | head -n 5

echo "== Channels (Ch) =="
curl -sS -X POST --data-binary 'Ch' "http://${FAN_IP}/api/cmnd" || true
echo

echo "== Last TuyaMCU lines =="
curl -fsS "http://${FAN_IP}/logs" | grep -i "TuyaMCU" | tail -n 5 || true

if [[ "${1:-}" == "mqtt" ]]; then
  echo "== Recent MQTT state =="
  auth=()
  if [[ -n "${MQTT_USER:-}" ]]; then
    auth=(-u "${MQTT_USER}" -P "${MQTT_PASS:-}")
  fi
  timeout 4 mosquitto_sub -h "${BROKER_IP}" "${auth[@]}" \
    -t "${FAN_TOPIC}/#" -v || true
fi
