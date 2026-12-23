# Investigation log

Chronological record of how the stock fan was understood, how the fake MarsGate cloud and
manual OTA path were found, and how the final OpenBeken setup was verified. Identifiers,
credentials, MACs, SSIDs, personal IPs and paths are redacted with `<...>` placeholders.
Vendor credentials and device IDs recovered during research are intentionally not
reproduced in this repository.

## Day 1 — 2026-12-21: stock-cloud recon and app reverse engineering

### Device and network baseline

- Fan: Xianfeng / OmniBreeze tower fan, stock app `uHome+` (Uascent), Google Home linked
  through "uHome intelligence". Stock firmware report: version `1.0.8`.
- LAN scan: IPv4 only, TTL 255, **no open TCP ports across a full scan**; no mDNS/SSDP.
- Physical remote: infrared (visible LED flash on a phone camera).
- DNS querylog: only `gw-us.marsgate.com`.
- Capture setup: ARP relay on the LAN using a Docker container with `NET_RAW`/`NET_ADMIN`
  (the host had no passwordless sudo). Host forwarding needed scoped `FORWARD` ACCEPT
  rules for the fan IP; userspace relay alone caused duplicate ACKs. Captures showed one
  persistent TLS 1.2 connection to `gw-us.marsgate.com:45632` (AWS ELB), no SNI, ECDHE
  cipher suites, mbedTLS-like ClientHello, and uniform-size records (TLS application data
  carrying MQTT-like traffic).
- iOS MITM attempt failed because the vendor app/extension pins certificates (even after
  installing a local CA). Google Home's path is cloud-to-cloud, so it did not provide a
  local control hook either.

### APK acquisition, Baidu Jiagu unpack, signed API

- Obtained the Android app `uHome+` v1.8.8 (arm64-only splits) via Aurora Store on an
  Android emulator. The app contains uni-app shells plus React Native Hermes bundles;
  the RN layer receives `clientID`/`securityKey` from the native host.
- Native dexes were protected by Baidu Jiagu. The x86_64 emulator hit Jiagu `envcheck`
  (`state=520`) due to translation/anti-debug checks. Rather than fight the emulator,
  the protection was unpacked statically: recovered the HKDF/AES-CTR/zlib parameters for
  `baiduprotect*.jar`, decrypted the embedded dex files (size-verified), and harvested
  StringFog-decoded strings. This yielded the vendor SDK client credentials and signing
  recipe; the actual values are not published here.
- Vendor API signing scheme recovered: HMAC-SHA256 over method/body hash/headers with
  tenant `client-id`, timestamp and optional access token; access tokens minted through
  the SDK endpoints. Business token worked for device/product/status/command calls.
- Device identity from the app's device-info screen: `<DEVICE_ID>`. `GET /v1.0/device/
  <DEVICE_ID>` returned `<PRODUCT_ID>` and online status; the product model endpoint
  returned all properties and ranges. The device was a `uHome+` fan with properties
  `powerstate`, `wind_Speed` (1–5), `working_Mode` (0–3), `angleAutoLROnOff`, `countDown`
  (0–12 h), `currTemperature`, `sound`, `light_Switch`, `electricControl`, `transportFlag`,
  `rssi`.
- Verified live control via the API (oscillation on/off and a full idempotent state
  re-assert). Built a temporary HA custom component that polled the cloud; it worked but
  was cloud-mediated. Later replaced by OpenBeken MQTT.

### Dead ends checked the same day

- **BLE:** decompiled app code references standard BLE provisioning/control UUIDs, but
  scans next to the fan (iPhone nRF Connect and Linux `bluetoothctl`/`bleak`) found no
  fan advertisement, only unrelated devices. The running module is not BLE-controllable
  outside provisioning mode.
- **IR:** remote is IR; an ESP32/ESPHome receiver+transmitter fallback YAML was drafted
  but never deployed because the module route became practical.
- **Module identity:** opening the bay showed the Wi-Fi module is a removable
  `UAM086-A0-V1.0` carrier board with a **BK7238** chip and breakout pads, contrary to
  earlier guesses. This made the stock OTA flash of OpenBeken feasible without soldering.

## Day 2 — 2026-12-22: fake cloud, OTA discovery, OpenBeken

### 1. Fake MarsGate broker and DNS rewrite

- Tested whether the fan validates the broker certificate: it does **not**. It accepted a
  local self-signed `*.marsgate.com` cert on TLS 1.2.
- Added an AdGuardHome DNS rewrite `gw-us.marsgate.com -> <HOST_IP>`. Note this is a
  generic DNS rewrite; the fan only resolves this one hostname, and the OTA URL host is
  chosen by our broker, so any local HTTP host could be used.
- First ran a TLS-terminating proxy to the real cloud to capture plaintext MQTT; then
  replaced it with a local broker (`fake-cloud/broker.py`). It logs MQTT `CONNECT`,
  `SUBSCRIBE`, `PUBLISH`, decodes `prod_atr` frames, and exposes `/health`, `/state`,
  `/command`, `/ota/push` on loopback port `45633`.
- Captured stock protocol:
  - `prod_atr` uplink frames in `payload.data` as `55AA0307...` hex; broker replies with
    `prod_atr_reply`.
  - Downstream commands as `prod_atr` on `/data/downstream`.
  - OTA info on `/v1/ota/device/<PRODUCT_ID>/<DEVICE_ID>/inform` (`ota_dev_info`).
  - Fan subscribes to `/v1/sys/device/<PRODUCT_ID>/<DEVICE_ID>/data/downstream` and
    `/v1/ota/device/<PRODUCT_ID>/<DEVICE_ID>/upgrade`.
- Verified all DPs against the real MCU reports and tested a temporary HA local-polling
  integration against the fake broker. The fake cloud was never intended to be permanent.

### 2. OTA endpoint probing (probes 1–8)

Because the broker could publish to the fan's upgrade topic, we tried to make the stock
firmware fetch a file. No real firmware was served during probing.

| Probe | What it tried | Result |
|---|---|---|
| 1 | 17 message-type names (`ota_dev_upgrade`, `ota_upgrade`, `upgrade`, …), nested/flat payloads, documented-looking fields | accepted by broker, no fan HTTP GET |
| 2 | Field aliases (`signVal`, `sign_method`, `md5`, `size` as int/string), QoS/message-type variants | no GET |
| 3 | HTTP vs HTTPS, stringified JSON payloads, `params`/`data`/flat/double wrappers, UpgradeObject-like shape | no GET |
| 4 | "Kitchen sink" payload containing every plausible URL/sign/size/version alias | no GET |
| 5 | Broader message-type sweep and disconnect detection | no GET |
| 6 | `size` small/zero/omitted, version formats, `otaType`, SHA-256/uppercase sign | no GET |
| 7 | Schema recovered from `libt32_app.so` `MqttProtocolHandler::SubscribeMessage`: `msg_type: ota_dev_upgrade`, payload `url`, `version`, `sign_val`, `size`; URLs used explicit non-standard ports | no GET |
| 8 | QoS 0/1, HTTP/HTTPS, version `1.18.329`/`1.0.9`, small sizes, message-type variants | no GET |

The missing pieces for the real path were: (a) the OTA URL must be a plain port-80 URL
(no explicit non-standard port), and (b) the final payload includes `sign_method` and a
correlation `id`. We served HTTP on `18080` and added a temporary NAT rule redirecting
only the fan IP's TCP/80 to `18080`.

### 3. Wrong-MD5 pre-flight

Using the final schema with `sign_val` = all zeroes, `sign_method` `MD5`, `size` `3840`,
`url` `http://<HOST_IP>/dummy/01.bin`, `id` `t4md5test`:

- Fan connected via the fake broker as stock `1.0.8`.
- HTTP GET `/dummy/01.bin` arrived immediately; all 3,840 dummy bytes were served.
- Fan replied `ota_dev_upgrade_reply {"id":"t4md5test","message":"success"}`.
- Progress `ota_dev_info` messages arrived with steps `26`, `53`, `80`, then
  `step: -3, desc: "check fail", version: "1.0.8"`.
- Fan stayed online on `1.0.8`; the temporary redirect was removed and `PREROUTING`
  listed clean.

This proved the schema, DNS rewrite, fake broker, HTTP fetch, redirect and MD5 check all
worked before touching real firmware flash.

### 4. Real OpenBeken flash

- Downloaded official `OpenBK7238_1.18.329.rbl`:
  size `509904`, MD5 `e9f2b1ba32d5b7ab0c5bd90de80d8d97`,
  SHA-256 `9c6aa15fa9a7bbdbd52b25f283293c24402753e77a1c544bf260f9bbed71d0b9`.
- Started HTTP server on `18080` with the RBL, inserted the fan-only port-80 redirect,
  and pushed:

  ```json
  {"msg_type":"ota_dev_upgrade","payload":{"url":"http://<HOST_IP>/OpenBK7238_1.18.329.rbl","version":"1.0.9","sign_val":"e9f2b1ba32d5b7ab0c5bd90de80d8d97","sign_method":"MD5","size":509904,"id":"t4real"}}
  ```

- Observed:
  - GET arrived immediately; HTTP headers included `Accept` for HTML/octet-stream etc.
  - All 509,904 bytes were served in about 13 s.
  - `ota_dev_upgrade_reply {"id":"t4real","message":"success"}`.
  - `ota_dev_info` progress steps 1..76+ over ~17 s (13:04:17–13:04:33) and more
    progress/version updates after that; the broker state at the script's 150 s summary
    still showed `online: true`, `version: "1.0.9"` (no offline transition inside the
    wait). Redirect was deleted ~45 s after push (13:05:02) and `PREROUTING` was clean.
  - The definitive confirmation came afterward: a new open AP
    `OpenBK7238_<FAN_MAC_LAST6>` appeared; the stock cloud did not return. Wi-Fi
    provisioning and the OpenBeken web UI (build `1.18.329`) were then verified.

### 5. Wi-Fi provisioning and verification

- Joined the `OpenBK7238_<FAN_MAC_LAST6>` AP from a laptop (macOS CoreWLAN script during
  research; any phone/laptop Wi-Fi client works).
- Opened `http://192.168.4.1` and called `/cfg_wifi_set` with the home SSID/password.
  Device rebooted and joined the LAN; got a DHCP reservation at `<FAN_IP>`.
- Located it with a subnet HTTP scan (`find-openbeken.py` is the sanitized generic
  version of the research scan).
- Web UI confirmed OpenBeken build `1.18.329` on BK7238.

### 6. OpenBeken MQTT and TuyaMCU

- Broker had only listened on loopback; added an authenticated LAN listener on
  `<MQTT_BROKER_IP>:1883` and a dedicated fan user. (No broker config is published here;
  adapt to your own Mosquitto setup.)
- Configured OpenBeken MQTT with that host/port/user/password and base topic `<FAN_TOPIC>`.
- Wrote `autoexec.bat` to LittleFS via `POST /api/lfs/autoexec.bat`, read it back and
  rebooted. Confirmed every line persisted.
- Logs showed `TuyaMCU:ProcessIncoming[v=3]: cmd 7 (State)` for DP reports/heartbeats.
- Tested round trip with `mosquitto_pub` to `<FAN_TOPIC>/3/set` and via HA discovery.
  Note: `/api/channels` returned `{}` with this role-only config; `Ch`/`/index?state=1`
  and `/logs` show the real state.

### 7. Home Assistant migration and cleanup

- Ran OpenBeken HA discovery (`/ha_discovery?prefix=homeassistant`), which created the
  device and entities listed in the README. Added the template fan and optional Lovelace
  card; toggled power/speed/oscillation/display/beep/timer and confirmed MCU reports.
- Removed the old vendor-cloud HA custom component, its YAML config and orphaned entity.
- Removed the `gw-us.marsgate.com` AdGuardHome rewrite, stopped/removed the fake-cloud
  container, and verified normal DNS resolution returned.
- Kept backups of the pre-change broker/config, DNS rewrite and HA state outside the
  public repo. Kept the `.rbl` and `autoexec.bat` for recovery/rollback; UART remains the
  only recovery route for a bad flash.

## Redaction and reproducibility notes

- Never publish: vendor client IDs/secrets, account tokens, device IDs/product IDs you
  consider identifying, MAC addresses, LAN IPs, SSIDs/passwords, MQTT credentials, personal
  domains, or host shell paths.
- Public placeholders follow RFC 5737 (`192.0.2.0/24`) in this repo; replace them with
  your own values locally.
- The actual flash needed no soldering and no extra hardware: AdGuardHome DNS rewrite +
  fake TLS MQTT broker + local HTTP RBL + temporary iptables port-80 redirect + manual
  `/ota/push`. The scripts in [`../scripts/`](../scripts/) reproduce that exact flow.
