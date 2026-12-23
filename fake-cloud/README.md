# Fake MarsGate cloud (local broker)

This directory contains the throwaway broker used to get the stock firmware onto
our local network **before** flashing OpenBeken. It is not a permanent cloud
replacement: its jobs are to make the fan connect to us, show the stock MQTT
traffic, and expose the manually triggered OTA path.

## How the fan is redirected

The stock firmware resolves only `gw-us.marsgate.com` and connects to port
`45632` with TLS 1.2 and MQTT 3.1.1. It does not validate the broker certificate
chain, so our self-signed `*.marsgate.com` cert is accepted.

1. **AdGuardHome DNS rewrite:** `gw-us.marsgate.com` → `<HOST_IP>` (the LAN IP
   running this broker). The fan must use AdGuardHome as its DNS resolver
   (normally via router/DHCP).
2. **Local broker:** terminates TLS on `<HOST_IP>:45632`, accepts the MQTT
   `CONNECT` and logs the fan's subscriptions.
3. **Manual OTA push:** we publish an `ota_dev_upgrade` JSON message to the
   fan's `/v1/ota/device/<PRODUCT_ID>/<DEVICE_ID>/upgrade` topic through the
   broker's local HTTP API. The URL inside that message points to a local HTTP
   server in [`../scripts/`](../scripts/).

The DNS rewrite is a general DNS trick, not MarsGate-specific: AdGuardHome can
redirect any hostname (exact or wildcard) to a local answer. This fan only asks
for `gw-us.marsgate.com`, so that is the one rewrite needed here. Likewise, the
OTA URL is chosen by the fake broker, not by MarsGate, so it can point at any
local HTTP host/IP you control.

## Files

- `broker.py` — TLS MQTT 3.1.1 broker + small HTTP API and TuyaMCU frame codec.
- `generate-cert.sh` — creates `config/leaf.crt` and `config/leaf.key`.
- `docker-compose.example.yml` — example Compose service.
- `.env.example` — template for IDs and bind IP.

## Start it

```sh
cd fake-cloud
cp .env.example .env
$EDITOR .env                 # set BROKER_BIND_IP, PRODUCT_ID, DEVICE_ID
./generate-cert.sh           # writes config/leaf.crt + leaf.key (git-ignored)
docker compose --env-file .env -f docker-compose.example.yml up -d
docker compose --env-file .env -f docker-compose.example.yml logs -f
```

The broker requires `PRODUCT_ID` and `DEVICE_ID`; these are the identifiers the
fan uses in its MQTT topics. Use your own device's values (see the main
reproduction guide); never commit them.

Check the local API:

```sh
curl -s http://127.0.0.1:45633/health
curl -s http://127.0.0.1:45633/state
```

## Add the AdGuardHome rewrite

In AdGuardHome, add a DNS rewrite (Filters → DNS rewrites) or equivalent config:

- Domain: `gw-us.marsgate.com`
- Answer: `<HOST_IP>` (e.g. `192.0.2.30`)

Or in YAML:

```yaml
rewrites:
  - domain: gw-us.marsgate.com
    answer: 192.0.2.30
    enabled: true
```

Make sure the fan uses this resolver. Verify from the resolver/host:

```sh
dig @<ADGUARD_IP> gw-us.marsgate.com +short
# must return <HOST_IP>
```

Power-cycle the fan or wait for its reconnect backoff (observed up to
~60–100 s). Then watch the broker logs for `fan TLS OK`, `MQTT CONNECT`,
`SUBSCRIBE`, `ota_dev_info`, and `prod_atr`. `/state` should show
`"online": true` and `"version": "1.0.8"` on the stock firmware.

### Alternative without AdGuardHome

Any DNS server or hosts mechanism that makes `gw-us.marsgate.com` resolve to
your local host works. A wildcard rewrite is not required for this fan; use the
one hostname above. Do not redirect the domain globally for unrelated clients.

## HTTP API

- `GET /health` → `{"ok": true}`
- `GET /state` or `/properties` → current online state, stock version, MAC,
  decoded DP values and named properties
- `POST /command` → `{"commands":[{"name":"powerstate","value":1}]}` (diagnostic
  control of the stock MCU; property names are in [`../docs/protocol.md`](../docs/protocol.md))
- `POST /ota/push` → raw JSON body published to
  `/v1/ota/device/<PRODUCT_ID>/<DEVICE_ID>/upgrade` by default; optional
  `?qos=0` and `?topic=down` (downstream data topic) for experiments

The OTA push schema and the exact payload used are in
[`../docs/protocol.md`](../docs/protocol.md). The flashing script
[`../scripts/flash-over-fake-cloud.py`](../scripts/flash-over-fake-cloud.py)
uses `/ota/push` for you.

## Cleanup after OpenBeken is working

1. Delete the `gw-us.marsgate.com` DNS rewrite from AdGuardHome (and confirm
   the hostname resolves normally again).
2. Stop/remove the fake cloud:
   `docker compose --env-file .env -f docker-compose.example.yml down`.
3. Remove `config/` and `.env` if you are done; they are throwaway and ignored
   by git.

This broker is unauthenticated for the fan and binds the local API to
loopback. Keep it on a trusted LAN and never expose port `45632` or `45633` to
the internet. Logs can contain device IDs/MACs — redact them before sharing.
