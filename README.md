# Local control of a Xianfeng / OmniBreeze tower fan with OpenBeken

A reproducible, cloud-free replacement for the vendor firmware on a Tuya-style tower fan.
The fan's Wi-Fi module (a **UAM086-A0-V1.0** carrier board carrying a **BK7238** chip) was
reflashed over its stock OTA path with the open-source **OpenBeken** firmware. OpenBeken
speaks the fan main MCU's **TuyaMCU** protocol over UART and exposes every function to
**Home Assistant** via MQTT discovery, with no internet connection required.

The important part: the stock **app's update UI was not used**. The fan is cloud-only and
has no open LAN ports, so the flash was done by redirecting its vendor cloud DNS to a
local fake MarsGate broker, then **manually pushing an OTA command** from that fake broker
to a local HTTP server. Once OpenBeken booted, the fake cloud and DNS rewrite were removed.
All personal identifiers are replaced with placeholders / RFC 5737 documentation IPs.

> **Result:** local power, 5 fan speeds, 4 modes, oscillation, beep, display, countdown
> timer, and room-temperature feedback — all in Home Assistant and HomeKit — with the
> stock Wi-Fi firmware replaced.

## How the stock OTA flash actually worked

1. **Cloud-only stock firmware.** The BK7238 runs Uascent/Tuya firmware that reports
   version `1.0.8`, resolves only `gw-us.marsgate.com`, and opens one TLS 1.2 MQTT 3.1.1
   connection to port `45632`. A full TCP scan of the fan showed **no LAN services** and
   it does not advertise BLE after provisioning.
2. **Drive the fan to a local broker (DNS bypass).** An **AdGuardHome DNS rewrite** mapped
   `gw-us.marsgate.com` to `<HOST_IP>` (in our setup the home AdGuard resolver points the
   fan's DNS there). AdGuardHome can rewrite any hostname to any local answer — wildcard or
   exact; this fan only asks for `gw-us.marsgate.com`. The stock firmware does **not verify
   the TLS certificate chain**, so a throwaway self-signed `*.marsgate.com` cert was accepted.
3. **Fake MarsGate broker.** [`fake-cloud/broker.py`](fake-cloud/broker.py) terminates TLS
   with that cert, accepts MQTT, logs the fan's topics/DP reports, and exposes a local HTTP
   API. From the real cloud and app RE we knew the fan's `<PRODUCT_ID>` / `<DEVICE_ID>` and
   subscription topics. (These IDs and the embedded MQTT credentials are not published.)
4. **Manually trigger the update.** There is no vendor server to click "update" on, so we
   served the official `OpenBK7238_1.18.329.rbl` from local HTTP and `POST`ed the exact
   `ota_dev_upgrade` JSON to the fake broker's `/ota/push` API. That brokers the message to
   the fan's `/v1/ota/device/<PRODUCT_ID>/<DEVICE_ID>/upgrade` topic. The URL inside the
   message is plain `http://<HOST_IP>/OpenBK7238_1.18.329.rbl` and can point at **any**
   local HTTP host/IP we control — it does not have to be a MarsGate domain.
5. **Port 80 redirect.** To avoid taking over host port 80, the HTTP server listened on
   `18080` and a temporary iptables NAT rule redirected **only the fan's IP** TCP/80 to
   `18080`. The OTA URL used port 80 (no explicit port); earlier probes with a non-standard
   URL port did not trigger a fetch. The fan downloaded all 509,904 bytes, replied
   `ota_dev_upgrade_reply` `success`, sent `ota_dev_info` progress steps, verified MD5 and
   rebooted into OpenBeken; the redirect was then removed.
6. **Provision and configure.** Joined the new `OpenBK7238_<last-6-MAC>` AP, set Wi-Fi via
   `192.168.4.1`, set MQTT, wrote `autoexec.bat` to LittleFS, then loaded the Home Assistant
   template fan. Finally removed the AdGuardHome rewrite and stopped the fake-cloud stack.

A wrong-MD5 pre-flight probe (optional, [`scripts/ota-probe-wrong-md5.py`](scripts/ota-probe-wrong-md5.py))
confirmed the download path without writing firmware: the fan fetched a 3,840-byte dummy,
reported `ota_dev_info` steps 26/53/80, then `step: -3, desc: "check fail"` and stayed on
`1.0.8`. Full details and pitfalls are in [`docs/reproduction.md`](docs/reproduction.md),
the message schema in [`docs/protocol.md`](docs/protocol.md), and the chronological research in
[`docs/investigation-log.md`](docs/investigation-log.md).

## Hardware and versions

| Item | Value |
|---|---|
| Fan | Xianfeng / OmniBreeze tower fan |
| Wi-Fi carrier board | `UAM086-A0-V1.0` (removable module) |
| Radio/MCU | Beken `BK7238` |
| Stock firmware | Uascent/Tuya cloud firmware, reported OTA version `1.0.8` |
| Replacement firmware | OpenBeken `1.18.329` — `OpenBK7238_1.18.329.rbl` |
| RBL size / MD5 / SHA-256 | `509904` / `e9f2b1ba32d5b7ab0c5bd90de80d8d97` / `9c6aa15fa9a7bbdbd52b25f283293c24402753e77a1c544bf260f9bbed71d0b9` |
| Fan MCU link | TuyaMCU over UART1 (P10/P11), 9600 baud, inverted half-duplex through carrier board |
| Local control | OpenBeken MQTT → Mosquitto → Home Assistant MQTT discovery |
| Device web UI | `http://<FAN_IP>` (unauthenticated — keep it on a trusted LAN/VLAN) |

## Quick start

1. **Read the risks in [docs/reproduction.md](docs/reproduction.md)** — recovery after a
   bad flash is UART-only, and the stock cloud firmware is gone for good.
2. Confirm your module is a **BK7238** (label `UAM086-A0-V1.0`), get the fan's
   `<PRODUCT_ID>` and `<DEVICE_ID>` (from the vendor app/API or its cloud traffic), and
   download `OpenBK7238_1.18.329.rbl` from the official
   [OpenBeken 1.18.329 release](https://github.com/openshwprojects/OpenBK7231T_App/releases/tag/1.18.329).
   Verify the size/hashes above.
3. Start the fake cloud using [fake-cloud/README.md](fake-cloud/README.md): copy
   `.env.example` → `.env`, run `generate-cert.sh`, start Compose, and add the AdGuardHome
   rewrite `gw-us.marsgate.com → <HOST_IP>`. Confirm `/state` shows `online: true`,
   `version: "1.0.8"`.
4. Optional pre-flight: run `scripts/ota-probe-wrong-md5.py --fan-ip <FAN_IP> --host-ip <HOST_IP>`
   and check the broker log for `check fail`.
5. Flash:

   ```sh
   ./scripts/flash-over-fake-cloud.py \
     --fan-ip <FAN_IP> \
     --host-ip <HOST_IP> \
     --rbl ./OpenBK7238_1.18.329.rbl
   ```

   It serves the RBL, adds the temporary fan-only port-80 redirect, pushes the exact OTA
   payload to `/ota/push`, watches the download/reboot, and always removes the redirect.
6. Join `OpenBK7238_<last-6-MAC>`, provision Wi-Fi at `http://192.168.4.1`, set MQTT, load
   [`openbeken/autoexec.bat`](openbeken/autoexec.bat), run HA discovery, add
   [`homeassistant/template-fan.yaml`](homeassistant/template-fan.yaml), and verify with
   [`scripts/verify.sh`](scripts/verify.sh). Remove the DNS rewrite and fake cloud once
   OpenBeken is working.

## Repository layout

| Path | What it contains |
|---|---|
| [`docs/reproduction.md`](docs/reproduction.md) | Full step-by-step reproduction guide, including fake cloud, DNS rewrite, manual OTA, provisioning, verification and recovery |
| [`docs/protocol.md`](docs/protocol.md) | Stock MarsGate MQTT + OTA schemas, TuyaMCU frame format, DP map and OpenBeken channel map |
| [`docs/cloud-re.md`](docs/cloud-re.md) | Pre-flash research: vendor cloud/API, first fake-cloud setup, BLE/IR dead ends, and how the OTA path was found |
| [`docs/investigation-log.md`](docs/investigation-log.md) | Chronological research log (captures, APK unpack, API, broker, OTA probes 1–8, flash, provisioning, cleanup) |
| [`fake-cloud/broker.py`](fake-cloud/broker.py) | Local TLS MQTT MarsGate replacement + HTTP API (`/state`, `/command`, `/ota/push`) |
| [`fake-cloud/generate-cert.sh`](fake-cloud/generate-cert.sh) | Throwaway `*.marsgate.com` self-signed cert generator |
| [`fake-cloud/docker-compose.example.yml`](fake-cloud/docker-compose.example.yml) | Compose service template |
| [`fake-cloud/README.md`](fake-cloud/README.md) | Fake-cloud, cert, DNS rewrite and cleanup instructions |
| [`scripts/flash-over-fake-cloud.py`](scripts/flash-over-fake-cloud.py) | Serves RBL, temporary port-80 redirect, manual `/ota/push`, monitor/cleanup |
| [`scripts/ota-probe-wrong-md5.py`](scripts/ota-probe-wrong-md5.py) | Optional wrong-MD5 pre-flight probe |
| [`scripts/find-openbeken.py`](scripts/find-openbeken.py) | Read-only LAN scan for OpenBeken web UIs |
| [`scripts/verify.sh`](scripts/verify.sh) | Read-only state checks against the device and MQTT |
| [`openbeken/autoexec.bat`](openbeken/autoexec.bat) | The exact persisted LittleFS config (channel labels, enums, DP links) |
| [`homeassistant/template-fan.yaml`](homeassistant/template-fan.yaml) | One `fan.*` entity over the discovered MQTT entities |
| [`homeassistant/lovelace-card.example.yaml`](homeassistant/lovelace-card.example.yaml) | Minimal dashboard card using the entities |
| [`docs/sources.md`](docs/sources.md) | Upstream projects, docs, forum threads, AdGuard/iptables references and search keywords |

## Entity map

OpenBeken channels match their Tuya DP IDs, so the MQTT entity names are predictable:

| Function | DP / channel | Type | Home Assistant entity |
|---|---|---|---|
| Power | 1 | bool | `switch.bedroom_fan_power` |
| Mode | 2 | enum (0 Normal, 1 Natural, 2 Sleep, 3 Auto) | `select.bedroom_fan_mode` |
| Fan speed | 3 | int 1–5 (Lowest…Highest) | `select.bedroom_fan_fan_speed` |
| Oscillation | 5 | bool | `switch.bedroom_fan_oscillation` |
| Beep | 13 | bool | `switch.bedroom_fan_beep` |
| Display | 15 | bool | `switch.bedroom_fan_display` |
| Temperature | 21 | int °C (report-only) | `sensor.bedroom_fan_temperature` |
| Timer | 22 | enum 0 Cancel, 1–12 h | `select.bedroom_fan_timer` |

Diagnostic entities (RSSI, uptime, build, SSID, IP, chip temperature) are created
automatically by OpenBeken's discovery message.

## Sources and finding this work

Upstream code, documentation, releases and vendor references are collected in
[docs/sources.md](docs/sources.md). Key links:

- OpenBeken firmware and source: <https://github.com/openshwprojects/OpenBK7231T_App>
- OpenBeken 1.18.329 release: <https://github.com/openshwprojects/OpenBK7231T_App/releases/tag/1.18.329>
- Prior OmniBreeze/Costco fan projects:
  <https://github.com/surshis/OpenBekenCostcoFan>,
  <https://github.com/phdindota/Omnibreeze-esphome>,
  <https://github.com/ToTheLastByte/OpenBekenCostcoFan2025->,
  <https://github.com/MrNRod/OmniBreeze-Fan-ESPHome-LibreTiny>
- Tuya CloudCutter (alternative flashing path for some devices): <https://github.com/tuya-cloudcutter/tuya-cloudcutter>
- AdGuardHome DNS rewrites: <https://adguard-dns.io/kb/adguard-home/configuration/>
- Home Assistant MQTT discovery: <https://www.home-assistant.io/integrations/mqtt/#mqtt-discovery>
- Home Assistant template fan: <https://www.home-assistant.io/integrations/fan.template/>

Search terms for this write-up: `UAM086-A0-V1.0`, `BK7238 fan OpenBeken`,
`Xianfeng fan local control`, `OmniBreeze fan OpenBeken`, `OpenBK7238_1.18.329.rbl`,
`ota_dev_upgrade`, `gw-us.marsgate.com`, `fake MarsGate cloud`, `AdGuardHome DNS rewrite`,
`TuyaMCU tower fan`, `linkTuyaMCUOutputToChannel 21 2 21`.

## Status and caveats

- Verified on one unit; other hardware revisions may use different MCUs or DP maps.
- The stock OTA route requires the fan to accept a self-signed broker certificate (it did
  on this firmware) and the product/device IDs for its cloud topics. A future stock
  firmware update could change either; recovery then remains UART-only.
- OpenBeken has no auto-update mechanism. Updates are manual and optional; pin a known-good
  build unless a release specifically fixes the BK7238 or TuyaMCU path.
- The fake cloud is temporary. Don't leave the `gw-us.marsgate.com` rewrite or unauthenticated
  broker exposed after flashing; remove them once OpenBeken works.
- OpenBeken's web UI is unauthenticated; restrict the device to a trusted LAN/VLAN.

## Disclaimer

Independent community project. Not affiliated with, endorsed by, or sponsored
by Xianfeng, OmniBreeze, or Costco. All product names and trademarks belong
to their respective owners and are used here only to identify the device.
Use at your own risk; flashing custom firmware may void your warranty.
