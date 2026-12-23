# Reproduction guide

This walks through taking a stock Xianfeng / OmniBreeze tower fan with the
`UAM086-A0-V1.0` / `BK7238` module to fully local OpenBeken + Home Assistant control.

The stock flash path is **not** the vendor app's update UI. It is:

1. redirect the fan's cloud DNS (`gw-us.marsgate.com`) to a local fake MarsGate broker
   with an **AdGuardHome DNS rewrite**;
2. let the stock firmware connect over TLS/MQTT to the fake broker (it does not check the
   broker certificate chain);
3. serve the official OpenBeken `.rbl` over local HTTP and **manually trigger the OTA**
   with an `ota_dev_upgrade` message pushed through the fake broker (`POST /ota/push`);
4. temporarily redirect the fan's TCP/80 to the local HTTP server to avoid taking over
   the host's port 80.

## 0. Before you start

### You need

- The fan with the `UAM086-A0-V1.0` carrier board and a `BK7238` chip. Open the module bay
  and check the label; if the chip is BK7231T/N, BL602, etc., stop and find the matching
  OpenBeken build instead.
- 2.4 GHz Wi-Fi that the module can join (BK7238 is 2.4 GHz only).
- **DNS control:** AdGuardHome (or another resolver) that the fan uses and where you can
  add a rewrite `gw-us.marsgate.com -> <HOST_IP>`. In our setup the fan used the home
  AdGuardHome resolver via DHCP.
- A Linux host reachable by the fan on the LAN (`<HOST_IP>`) with Docker (used for the
  fake-cloud container and, if needed, the temporary iptables helper). The scripts can
  also use host `iptables` with `--iptables-mode direct` or skip the redirect if your
  setup handles port 80 another way.
- The fan's `<PRODUCT_ID>` and `<DEVICE_ID>`: the identifiers used in its cloud topics.
  We obtained them from the vendor app/account API after reverse-engineering the Android
  app; see [`cloud-re.md`](cloud-re.md) and [`investigation-log.md`](investigation-log.md).
  They are not secret keys, but keep them out of public logs/issues anyway.
- MQTT broker reachable from the fan's LAN (Mosquitto works; this guide uses
  `<MQTT_BROKER_IP>:1883`).
- Optional: Home Assistant with the MQTT integration pointed at the same broker.
- The official OpenBeken release file `OpenBK7238_1.18.329.rbl` from
  <https://github.com/openshwprojects/OpenBK7231T_App/releases/tag/1.18.329>.

Verify the RBL before using it:

```sh
stat -c '%s' OpenBK7238_1.18.329.rbl
md5sum OpenBK7238_1.18.329.rbl
sha256sum OpenBK7238_1.18.329.rbl
```

Expected for the verified build:

| Check | Value |
|---|---|
| Size | `509904` bytes |
| MD5 | `e9f2b1ba32d5b7ab0c5bd90de80d8d97` |
| SHA-256 | `9c6aa15fa9a7bbdbd52b25f283293c24402753e77a1c544bf260f9bbed71d0b9` |

### Risks and safeguards

- Flashing replaces the stock Uascent/Tuya firmware permanently. The vendor cloud/app will
  no longer control the fan.
- Recovery from a bad flash or wrong image is **UART-only** on this carrier board. There
  is no simple stock-firmware restore; back up anything you care about before flashing.
- A failed OTA can leave the module in its bootloader; don't cycle power mid-download.
- After flashing, keep the device on a trusted LAN/VLAN: OpenBeken's web UI and API have
  no authentication.
- Keep your own copy of the known-good `.rbl` and your `autoexec.bat` before changing
  anything.
- Don't expose the fake broker (`:45632` TLS MQTT, `:45633` HTTP API) to the internet.
  The local API is bound to `127.0.0.1` in the example Compose file.

### Placeholders

| Placeholder | Meaning |
|---|---|
| `<FAN_IP>` | LAN address of the fan on your network (e.g. `192.0.2.10`) |
| `<HOST_IP>` | LAN address of the Linux host running the fake broker + HTTP OTA server (e.g. `192.0.2.30`) |
| `<PRODUCT_ID>` | Product identifier used in the fan's cloud MQTT topics |
| `<DEVICE_ID>` | Device identifier used in the fan's cloud MQTT topics |
| `<FAN_MAC_LAST6>` | Last 6 hex digits of the module MAC, used in `OpenBK7238_...` AP name |
| `<ADGUARD_IP>` | AdGuardHome resolver address (often `<HOST_IP>` or a router/LAN address) |
| `<WIFI_SSID>` / `<WIFI_PASS>` | Your 2.4 GHz Wi-Fi network |
| `<MQTT_BROKER_IP>` / `<FAN_TOPIC>` | MQTT broker address (often `<HOST_IP>`) and base topic / client id, e.g. `bedroom-fan` |
| `<MQTT_USER>` / `<MQTT_PASS>` | Dedicated broker credentials for the fan |

## 1. Confirm the module and save the stock details

1. Identify the Wi-Fi module: carrier board `UAM086-A0-V1.0`, chip `BK7238`.
2. Record the module MAC's last six hex digits for the default AP name and a DHCP
   reservation. Do not publish your MAC in issues or screenshots.
3. Note the stock firmware version (ours reported `1.0.8` in the vendor app and on the
   fake-cloud `/state`). The DP map we verified before flashing is in
   [`protocol.md`](protocol.md).
4. Make sure the fan is on a network where your AdGuardHome resolver handles its DNS.

## 2. Flash OpenBeken over the fake MarsGate cloud

The stock cloud connection is replaced locally for the duration of the flash. The full
broker setup and file descriptions are in [`../fake-cloud/README.md`](../fake-cloud/README.md).

### 2.1 Generate the cert and start the fake broker

```sh
cd fake-cloud
cp .env.example .env
$EDITOR .env                 # set BROKER_BIND_IP=<HOST_IP>, PRODUCT_ID, DEVICE_ID
./generate-cert.sh           # writes config/leaf.crt and config/leaf.key
docker compose --env-file .env -f docker-compose.example.yml up -d
docker compose --env-file .env -f docker-compose.example.yml logs -f
```

The cert is a throwaway self-signed `*.marsgate.com` certificate with SANs including
`gw-us.marsgate.com` and `localhost`. The stock firmware accepted a self-issued/mimicked
wildcard cert and negotiated TLS 1.2; it did not reject the chain. The container uses
`python:3.12-alpine`, stdlib only, and the broker opens:

- `<HOST_IP>:45632` — TLS MQTT 3.1.1 for the fan (published from the container)
- `127.0.0.1:45633` — HTTP API (`/health`, `/state`, `/command`, `/ota/push`), loopback only

Check it is up:

```sh
curl -s http://127.0.0.1:45633/health
# {"ok":true}
```

### 2.2 Add the AdGuardHome DNS rewrite

In AdGuardHome add a DNS rewrite (Filters → DNS rewrites) or equivalent:

| Domain | Answer |
|---|---|
| `gw-us.marsgate.com` | `<HOST_IP>` |

Or in the config/YAML form:

```yaml
rewrites:
  - domain: gw-us.marsgate.com
    answer: 192.0.2.30   # replace with <HOST_IP>
    enabled: true
```

Notes:

- AdGuardHome can rewrite any hostname (exact or wildcard) to a local answer. The rewrite
  itself is generic; this fan only asks for `gw-us.marsgate.com`, so that is the one host
  needed. No firewall/DNS blackhole of the vendor IP is required: the fan gets our host's
  IP from DNS.
- Make sure the fan is actually using this resolver (DHCP DNS or static config). If another
  DNS server answers first, the rewrite never applies.
- Verify from a client using the same resolver:

  ```sh
  dig @<ADGUARD_IP> gw-us.marsgate.com +short
  # must print <HOST_IP>
  ```

- The OTA file URL is supplied by the fake broker and can be any local HTTP host/IP; it
  does not have to be a MarsGate domain or even this host if you serve the file elsewhere.

### 2.3 Wait for the stock fan to connect

Power-cycle the fan or wait for its reconnect backoff (observed up to ~60–100 s). Watch the
broker log and confirm:

```text
fan TLS OK ...
MQTT CONNECT ...
SUBSCRIBE ['/v1/sys/device/<PRODUCT_ID>/<DEVICE_ID>/data/downstream', '/v1/ota/device/<PRODUCT_ID>/<DEVICE_ID>/upgrade'] -> SUBACK
PUBLISH ... ota_dev_info ...
report dp=... prop=...
```

```sh
curl -s http://127.0.0.1:45633/state | jq .
```

Expected: `"online": true`, `"version": "1.0.8"` (for the stock firmware), and DP/property
values from the MCU. If the fan never connects:

- check `dig` result and that the fan's DNS is AdGuardHome;
- check the broker is bound on `<HOST_IP>:45632` and not blocked by the host firewall;
- `fan TLS handshake FAILED` means the cert/SAN or TLS version is wrong — regenerate with
  `generate-cert.sh` (TLS 1.2 only, `*.marsgate.com` + `gw-us.marsgate.com` SAN).

The same fake broker exposes diagnostic control (`POST /command` with DP/property names)
and logs the stock DP reports. This is optional; the DP map is already in
[`protocol.md`](protocol.md). You can also probe what the stock firmware does via
`/state` and `/ota/push`.

### 2.4 Optional: wrong-MD5 pre-flight probe

Before writing firmware, confirm the OTA schema and HTTP download path with a dummy file
and a deliberately wrong MD5:

```sh
./scripts/ota-probe-wrong-md5.py --fan-ip <FAN_IP> --host-ip <HOST_IP>
```

It starts an HTTP server on `18080`, inserts a temporary NAT redirect for only `<FAN_IP>`
TCP/80 → `18080`, pushes the exact OTA shape pointing at `http://<HOST_IP>/dummy/01.bin`
(3,840 bytes, `sign_val` all zeroes), then waits and always removes the rule. A working
run shows:

- `HTTP GET /dummy/01.bin` from `<FAN_IP>` and `HTTP served 3840 bytes`;
- broker `OTA info` progress steps (`26`, `53`, `80` observed);
- then `OTA info ... step: -3, desc: check fail, version: 1.0.8`;
- `/state` still `online: true version: 1.0.8` — no reboot.

`ota_dev_upgrade_reply success` in the log means the fan accepted the message, not that
the firmware passed validation. A failure here is useful: it means don't proceed to the
real flash yet. Use `--dry-run` to see the payload/rule without changing anything. If
your host's `iptables` is available directly, add `--iptables-mode direct`; otherwise the
default `docker` mode runs `iptables` in a temporary `nicolaka/netshoot` container with
host networking and `NET_ADMIN`/`NET_RAW`.

### 2.5 Real OTA flash

With the fan online on stock `1.0.8` and the fake broker running:

```sh
./scripts/flash-over-fake-cloud.py \
  --fan-ip <FAN_IP> \
  --host-ip <HOST_IP> \
  --rbl ./OpenBK7238_1.18.329.rbl
```

What the script does, and what happened in the verified run:

1. Verifies the RBL size/hashes against the pinned `OpenBK7238_1.18.329.rbl` values, serves
   it on HTTP port `18080` at `/OpenBK7238_1.18.329.rbl`.
2. Inserts a temporary `PREROUTING` NAT rule redirecting only `<FAN_IP>` TCP/80 to `18080`.
   The URL in the OTA payload has **no explicit port**:
   `http://<HOST_IP>/OpenBK7238_1.18.329.rbl`.
3. Pushes the exact JSON to the fake broker's `/ota/push` (QoS 1):

   ```json
   {"msg_type":"ota_dev_upgrade","payload":{"url":"http://<HOST_IP>/OpenBK7238_1.18.329.rbl","version":"1.0.9","sign_val":"e9f2b1ba32d5b7ab0c5bd90de80d8d97","sign_method":"MD5","size":509904,"id":"ota-flash"}}
   ```

   The fields and observed responses are documented in [`protocol.md`](protocol.md).
4. The fan immediately fetches the file over plain HTTP. In our run: GET at 13:04:16,
   all 509,904 bytes served by 13:04:29 (~13 s), then `ota_dev_upgrade_reply {"id":...,
   "message":"success"}`, `ota_dev_info` progress steps, flash write and reboot.
5. Script monitors broker state and removes the redirect once the download is done and
   the fan disconnects (or 45 s after push); it also removes it in a `finally` block and
   prints `PREROUTING` after cleanup. Always check the output for the deletion line.

Success on the network is confirmed by the full HTTP download, the
`ota_dev_upgrade_reply`/`ota_dev_info` progress, and then the new OpenBeken AP/LAN
appearance. Don't rely on an immediate disconnect: in our run the fake broker's final
state still showed the fan online reporting version `1.0.9` 150 s after the push even
though the download had completed and OpenBeken came up afterward. The script watches for
the GET/full serve, logs state/version changes, and removes the rule; it stops when the
fan reports the target version, disconnects/reboots, or the timeout expires. If the fan
stays on `1.0.8` and logs `step: -3, desc: check fail`, the RBL hash/URL/schema was
rejected and no flash happened; check the file hashes and the port-80 redirect. Do not
power-cycle mid-download.

The script's `--dry-run` prints the payload and iptables rule without pushing. If you use
a newer OpenBeken `.rbl`, adjust `--new-version`/file name; the pinned hash check only
applies to the exact `OpenBK7238_1.18.329.rbl` filename. Keep `--expect-version 1.0.8`
unless your stock version differs.

## 3. Provision Wi-Fi

1. Connect a laptop/phone to the new open AP `OpenBK7238_<FAN_MAC_LAST6>` (the last six
   hex digits of the module MAC). It has no password.
2. Open `http://192.168.4.1` (OpenBeken initial setup address) and use the Wi-Fi config
   page, or from the connected client call the endpoint used during setup:

   ```sh
   curl -sG 'http://192.168.4.1/cfg_wifi_set' \
     --data-urlencode 'ssid=<WIFI_SSID>' \
     --data-urlencode 'pass=<WIFI_PASS>'
   ```

   The module reboots and joins `<WIFI_SSID>`.
3. Find the device on the LAN (DHCP lease, router client list, or a read-only scan):

   ```sh
   python3 scripts/find-openbeken.py --network <LAN_CIDR>
   ```

   Give it a DHCP reservation (`<FAN_IP>`). Confirm the web UI answers:

   ```sh
   curl -s "http://<FAN_IP>/index?state=1" | head -c 400
   ```

4. Open `http://<FAN_IP>` in a browser once to confirm the OpenBeken dashboard loads.
   Leave the device on a trusted network from here on.

## 4. Configure MQTT

Create a dedicated broker user for the fan (`<MQTT_USER>` / `<MQTT_PASS>`) and make sure
the broker listens on a fan-reachable LAN address. In our setup Mosquitto originally
listened only on loopback; we added a LAN listener bound to `<MQTT_BROKER_IP>:1883` with
authentication (backup/config changes are environment-specific).

In OpenBeken's web UI open the MQTT configuration page and set:

- broker host `<MQTT_BROKER_IP>`, port `1883`
- `<MQTT_USER>` / `<MQTT_PASS>`
- unique client id and base topic `<FAN_TOPIC>` (e.g. `bedroom-fan`)

Save/reboot and confirm the broker shows the client connected; on the device,
`http://<FAN_IP>/index?state=1` should report MQTT connected. You can run Home Assistant
discovery now or again after loading `autoexec.bat` (do it again after channels exist so
the entity list includes the selects):

```sh
curl -s "http://<FAN_IP>/ha_discovery?prefix=homeassistant"
```

Do not expose the MQTT broker to the internet; use a trusted LAN/VLAN and dedicated
credentials.

## 5. Load the TuyaMCU configuration

OpenBeken's TuyaMCU driver uses the default UART1 (P10/P11) at 9600 baud; the carrier
board handles inverted half-duplex, so only `startDriver TuyaMCU` is needed. Do **not**
add `TuyaRX` / `TuyaTX` / `baudRate` commands from other guides — they are not valid here.

The exact persisted script is [`../openbeken/autoexec.bat`](../openbeken/autoexec.bat).
Key points:

- `tuyaMcu_defWiFiState 4` is load-bearing: it tells the fan MCU that Wi-Fi/cloud is
  ready, so the MCU sends DP state reports after boot even without the vendor cloud.
- `setChannelType ... Enum` must come before `SetChannelEnum`; otherwise Home Assistant
  discovers a text field instead of a select.
- Each channel number equals its Tuya DP id, and `linkTuyaMCUOutputToChannel <dp> <type>
  <channel>` maps MCU reports/commands to that channel.
- `tuyaMcu_sendQueryState` asks the MCU for a fresh state dump at startup.

Write it to LittleFS via the HTTP API, read it back, then reboot:

```sh
curl -s -X POST --data-binary @openbeken/autoexec.bat \
  "http://<FAN_IP>/api/lfs/autoexec.bat"
curl -s "http://<FAN_IP>/api/lfs/autoexec.bat"
curl -s -X POST "http://<FAN_IP>/api/reboot"
sleep 15
```

## 6. Verify the device side

```sh
# Channel values and driver/MQTT state
curl -s "http://<FAN_IP>/index?state=1"

# All channels (returns an HTTP 400 wrapper but includes the body)
curl -s -X POST --data-binary 'Ch' "http://<FAN_IP>/api/cmnd"

# Query the MCU and read decoded TuyaMCU frames
curl -s -X POST --data-binary 'tuyaMcu_sendQueryState' "http://<FAN_IP>/api/cmnd"
curl -s "http://<FAN_IP>/logs"
```

`/api/channels` can return `{}` because this config uses channel roles only; prefer
`/index?state=1` or `Ch`. In `/logs` expect lines such as
`TuyaMCU:ProcessIncoming[v=3]: cmd 7 (State)` for DP reports and heartbeats.

Send a control through MQTT to confirm the round trip:

```sh
mosquitto_pub -h <MQTT_BROKER_IP> -u '<MQTT_USER>' -P '<MQTT_PASS>' \
  -t '<FAN_TOPIC>/3/set' -m '3'
```

The fan MCU should acknowledge speed 3 and MQTT state should come back on
`<FAN_TOPIC>/3/get`.

Or run the read-only helper:

```sh
FAN_IP=<FAN_IP> BROKER_IP=<MQTT_BROKER_IP> FAN_TOPIC=<FAN_TOPIC> \
  MQTT_USER=<MQTT_USER> MQTT_PASS=<MQTT_PASS> ./scripts/verify.sh mqtt
```

## 7. Home Assistant

1. Ensure the HA MQTT integration points at the broker.
2. OpenBeken's discovery message (`/ha_discovery?prefix=homeassistant`) creates device
   **Bedroom Fan** with the entities listed in the README table.
3. To get one polished fan entity (and HomeKit exposure), add the template fan from
   [`../homeassistant/template-fan.yaml`](../homeassistant/template-fan.yaml) to your
   HA configuration/package and reload templates. It maps the 5-step `select` to a
   `fan` entity with `speed_count: 5` and oscillation support.
4. Optional: add a dashboard card using
   [`../homeassistant/lovelace-card.example.yaml`](../homeassistant/lovelace-card.example.yaml).
5. Restart Home Assistant (or reload MQTT/template entities) and test from the UI:
   power on/off, speed 1→5, mode, oscillation, display, beep, timer. Confirm the physical
   fan responds and the entity state tracks it.

`switch.bedroom_fan_power` etc. are the entity IDs generated by MQTT discovery with the
default names shown in the README; if your discovery names differ, rename or adjust the
template to match.

## 8. Cleanup after OpenBeken works

Once you have verified OpenBeken/MQTT/HA, remove the temporary cloud takeover:

1. Delete the AdGuardHome rewrite `gw-us.marsgate.com -> <HOST_IP>` (and confirm normal
   resolution resumes).
2. Stop/remove the fake broker:
   `cd fake-cloud && docker compose --env-file .env -f docker-compose.example.yml down`.
   Remove the throwaway `config/` and `.env` when done; keep `broker.py`/scripts if you
   want the research reference.
3. Confirm the iptables redirect is gone:
   `docker run --rm --network host --cap-add NET_ADMIN nicolaka/netshoot iptables -t nat -S PREROUTING`
   (or `sudo iptables -t nat -S PREROUTING`). The flash script deletes it automatically,
   but check if you interrupted a run.
4. Keep a copy of the verified `.rbl` and `autoexec.bat` somewhere safe for recovery.

Do not leave the rewrite pointing at a dead broker or expose the fake broker afterward.

## 9. Recovery notes

- **Web UI alive, config broken:** fix `autoexec.bat` through HTTP or re-flash OTA from
  `http://<FAN_IP>`; keep the previous `.rbl` and `autoexec.bat`.
- **Device unreachable after flash/config:** wait a minute for Wi-Fi reconnect, check the
  DHCP lease/AP, then try the OpenBeken recovery/safe mode. If the bootloader is damaged
  or you flashed the wrong binary, recovery requires UART access to the BK7238 module
  (open the module bay, locate RX/TX/GND, use a 3.3 V USB-UART adapter). We did not need
  UART for this unit, so exact pad locations are not documented here.
- **OpenBeken updates:** there is no automatic update. Latest builds are frequent; only
  update manually when the release notes mention BK7238/TuyaMCU fixes you need. Back up
  `autoexec.bat` first, then re-verify after flashing.
- **No cloud fallback:** the stock vendor path is gone by design. If the broker or Wi-Fi
  is down, the physical remote/buttons still work; the fan MCU is independent.

## 10. Resetting to a clean state before sharing logs

Before posting logs or config publicly, remove: MAC addresses, LAN IPs, Wi-Fi SSIDs and
passwords, MQTT credentials, Home Assistant URLs, device IDs/serials, product IDs if you
consider them identifying, and any cloud account/access tokens. This repo's placeholders
and example IPs follow RFC 5737 documentation ranges.
