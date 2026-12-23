# The road before OpenBeken: cloud, fake cloud, BLE and IR

Before flashing OpenBeken we tried to get local control while keeping the stock Wi-Fi
firmware. None of these routes was permanent, but they produced the protocol map and the
cloud takeover that ultimately made the OTA flash possible. The chronological details are
in [`investigation-log.md`](investigation-log.md).

## 1. Stock cloud / vendor API

The fan shipped as a cloud-only, Tuya-style device: the vendor's uHome+ app talks to the
Uascent/MarsGate cloud, and Google Home used a cloud-to-cloud integration through the
vendor's "uHome intelligence" service.

What we did:

- **Captured the fan's traffic.** ARP relay via a Docker container with `NET_RAW`/`NET_ADMIN`
  (the host user did not have passwordless sudo). The fan opened one persistent TLS 1.2
  connection to `gw-us.marsgate.com:45632` (regional AWS ELB), with no SNI, ECDHE cipher
  suites, and MQTT 3.1.1 inside TLS. The fan's DNS querylog showed only that one hostname.
- **Took apart the vendor Android app.** The app (`uHome+` v1.8.8, arm64-only) used Baidu
  Jiagu native packing around its dex files. We statically decrypted the Jiagu payload,
  decompiled with JADX, and recovered the SDK credentials/signing scheme (values omitted
  from this repo). That gave us the signed vendor REST API and a working business token.
- **Learned the device model and DPs.** The API returned the product model (property names,
  ranges, types) and live status. We actuated the fan live (oscillation on/off and a full
  idempotent state re-assert) to verify the DP map, then built a small HA custom component
  that polled the vendor cloud. This was cloud-mediated, not local.
- **Built a fake MarsGate cloud.** Since the fan did not verify the broker cert, we used an
  AdGuardHome DNS rewrite `gw-us.marsgate.com -> <HOST_IP>` and a local TLS 1.2 MQTT broker
  with a self-signed `*.marsgate.com` cert. Initially a TLS proxy logged plaintext MQTT to
  the real cloud; then `broker.py` replaced the cloud entirely. It decoded the `prod_atr`
  TuyaMCU frames and exposed a local HTTP API for state/commands. This verified every DP
  in [`protocol.md`](protocol.md) directly from real MCU reports.
- **Discovered the manual OTA route.** Because our fake broker now owned the fan's cloud
  topics, we could also publish to `/v1/ota/device/<product>/<device>/upgrade`. We probed
  message schemas until the stock firmware fetched an HTTP URL, tested it with a wrong-MD5
  dummy, then served the official OpenBeken `.rbl` and flashed it. That path is documented
  in [`reproduction.md`](reproduction.md) and [`protocol.md`](protocol.md).

Why we abandoned the fake-cloud-as-final-answer route:

- Keeping the stock firmware would have required running a fake cloud, DNS rewrite, TLS
  cert, broker and HA polling component indefinitely.
- It was still one stock firmware behavior change away from breaking.
- The fake cloud was useful as a stepping stone (state inspection, protocol capture, OTA
  delivery) but after OpenBeken booted it had no remaining job and was removed.

## 2. BLE

The app's code and SDK references standard Tuya-style BLE UUIDs (provisioning service
`FEA0`, control `FEC1`, OTA `FFB4`/`FFB5`, etc.). Scans in the room with iPhones/laptops
right next to the fan found unrelated Apple/Govee devices and no fan advertisement. The
fan does not advertise BLE in normal operation; BLE appears to be provisioning-only (or
inactive). So it was not a practical day-to-day control path.

## 3. IR

The physical remote is infrared (we confirmed the LED flash with a phone camera). A fully
local alternative would have been an ESP32/ESPHome IR receiver+transmitter in the room:
learn the remote's codes, replay them, and use an assumed-state HA template fan. We
sketched the YAML but never deployed it; it was the fallback if the Wi-Fi module couldn't
be touched.

## 4. Opening the module / UART

The carrier board turned out to be a removable `UAM086-A0-V1.0` module with a BK7238 and
breakout pads/pinout for its MCU UART (the fan MCU uses an inverted half-duplex link to
the Wi-Fi module). We assumed UART recovery would be a last resort; it remains the
recovery route, but the **stock OTA upload** of the official OpenBeken `.rbl` worked
without soldering. That became the final path documented in [`reproduction.md`](reproduction.md).

## Lessons for the next device

1. Check the Wi-Fi module identity first — a removable Tuya/Uascent module with a cloud
   OTA topic is often the shortest route to full local control.
2. A cloud-only device may still accept a local fake cloud if it skips TLS chain
   validation; use it to learn the protocol, then replace the firmware if possible.
3. Don't publish vendor SDK credentials, account tokens, device IDs, MACs or personal
   network details when sharing your work; keep only protocol structure and your own
   findings.
4. Prefer the generic mechanisms: an AdGuardHome DNS rewrite can redirect any hostname, and
   the OTA file URL is arbitrary because your broker supplies it.
