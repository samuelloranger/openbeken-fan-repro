#!/usr/bin/env bash
# Generate a throwaway self-signed TLS cert for the fake MarsGate broker.
# The stock fan accepts it because it does not verify the server cert chain.
# Do not use this certificate anywhere else.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT="${1:-$HERE/config}"
mkdir -p "$OUT"
umask 077

openssl req -x509 -newkey rsa:2048 -nodes -sha256 -days 3650 \
  -keyout "$OUT/leaf.key" -out "$OUT/leaf.crt" \
  -subj "/C=CN/ST=Beijing/L=Beijing/O=MarsGate Company/OU=IoT Department/CN=*.marsgate.com" \
  -addext "subjectAltName=DNS:*.marsgate.com,DNS:marsgate.com,DNS:gw-us.marsgate.com,DNS:localhost,IP:127.0.0.1" \
  -addext "basicConstraints=critical,CA:FALSE" \
  -addext "keyUsage=critical,digitalSignature,keyEncipherment" \
  -addext "extendedKeyUsage=serverAuth"

chmod 600 "$OUT/leaf.key"
chmod 644 "$OUT/leaf.crt"
echo "wrote $OUT/leaf.crt and $OUT/leaf.key (throwaway cert; keep out of git)"
