# The road not taken: cloud, fake-cloud, BLE and IR

Before flashing OpenBeken we tried to get local control while keeping the stock Wi-Fi
firmware. None of these routes was needed in the end, but the findings explain the
protocol notes and show how the DP map was verified.

## 1. Stock cloud / vendor API

The fan shipped as a cloud-only Tuya-style device: the vendor app talks to the vendor's
MarsGate cloud (`api-us.marsgate.com` family, `gw-us.marsgate.com:45632`), and Google
Home uses a cloud-to-cloud integration through the vendor's "uHome intelligence" service.

What we did:

- Captured the fan's traffic (ARP relay on a home router with a Docker `NET_RAW`/`NET_ADMIN`
  container). The fan opened one persistent TLS 1.2 connection to the regional gateway
  and sent/received uniform-length application records — MQTT inside TLS.
- Took apart the vendor Android app to find the SDK credentials and signing scheme. The
  vendor's public developer docs and collaboration pages document the MarsGate SDK flow
  (connect WebSocket, subscribe device, `sendControl`, etc.), including the DCloud plugin
  reference.
- Built a small Python client for the vendor's signed REST API and used it to read the
  device model and query state. That confirmed the property names and ranges and let us
  actuate the fan live (oscillation on/off, full-state re-assert).
- Built a fake MarsGate broker locally: stopped the vendor destination via a DNS rewrite
  to the lab host, terminated TLS with a self-signed cert for `gw-us.marsgate.com:45632`
  (the stock firmware accepted it), spoke MQTT 3.1.1 and logged the plaintext frames.
  This produced the frame format and verified every DP in
  [`protocol.md`](protocol.md) against real MCU reports.

Why we abandoned it:

- It kept the stock firmware and depended on a fake-cloud container, DNS rewrite, TLS
  certs and vendor topics — brittle, and still one flash/update of the stock firmware
  away from disappearing.
- Reimplementing the cloud didn't give us the device; it just rented it back from
  ourselves.

## 2. BLE

The app's provisioning/control code references a BLE service (standard Tuya-style UUIDs),
and earlier notes suggested the module might expose BLE control. In normal operation the
fan did **not** advertise BLE: scans right next to the fan only saw unrelated Apple/Govee
devices. BLE appears to be provisioning-only (or inactive), so it was not a practical
day-to-day control path.

## 3. IR

The physical remote is infrared (visible LED flash on a phone camera). A fully local
alternative would have been an ESP32/IR receiver+transmitter in the room: learn the
remote's codes and replay them from an ESPHome device, with an assumed-state template fan
in Home Assistant. We sketched the YAML but never deployed it; it was a fallback if the
Wi-Fi module couldn't be touched.

## 4. Opening the module / UART

The carrier board turned out to be a removable `UAM086-A0-V1.0` module with a BK7238 and
breakout pads/pinout for its MCU UART. We assumed earlier that UART recovery would be a
last resort; it remains the recovery route, but the **stock OTA upload** of the official
OpenBeken `.rbl` worked without soldering. That became the final path documented in
[`reproduction.md`](reproduction.md).

## Lessons for the next device

1. Check the Wi-Fi module identity first — a removable Tuya/Beken module with an OTA path
   is usually the shortest route to full local control.
2. The stock cloud protocol was only needed to learn the DP map; if you can flash
   OpenBeken first, you can discover the same map from its logs and channel UI.
3. Don't publish vendor SDK credentials, account tokens, device IDs or MACs when sharing
   your work; keep only the protocol structure and your own DP findings.
