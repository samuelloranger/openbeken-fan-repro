# Local control of a Xianfeng / OmniBreeze tower fan with OpenBeken

A reproducible, cloud-free replacement for the vendor firmware on a Tuya-style tower fan.
The fan's Wi-Fi module (a **UAM086-A0-V1.0** carrier board carrying a **BK7238** chip) was
reflashed over its stock OTA path with the open-source **OpenBeken** firmware. OpenBeken
speaks the fan main MCU's **TuyaMCU** protocol over UART and exposes every function to
**Home Assistant** via MQTT discovery, with no internet connection required.

This repo documents the whole path: hardware identification, OTA flashing, the TuyaMCU
channel map, Home Assistant setup, validation commands, and the dead ends we explored
first (vendor cloud TLS/MQTT, BLE, IR). All personal identifiers have been replaced with
placeholders in the `192.0.2.0/24` documentation range.

> **Result:** local power, 5 fan speeds, 4 modes, oscillation, beep, display, countdown
> timer, and room-temperature feedback — all in Home Assistant and HomeKit — with the
> stock Wi-Fi firmware replaced.

## Hardware and versions

| Item | Value |
|---|---|
| Fan | Xianfeng / OmniBreeze tower fan |
| Wi-Fi carrier board | `UAM086-A0-V1.0` |
| Radio/MCU | Beken `BK7238` |
| Stock firmware | Uascent/Tuya cloud firmware (reports OTA version `1.0.8`) |
| Replacement firmware | OpenBeken `1.18.329` (`OpenBK7238_1.18.329.rbl`) |
| Fan MCU link | TuyaMCU over UART1 (P10/P11), 9600 baud, inverted half-duplex through carrier board |
| Local control | OpenBeken MQTT → Mosquitto → Home Assistant MQTT discovery |
| Device web UI | `http://<FAN_IP>` (unauthenticated — keep it on a trusted LAN/VLAN) |

## Quick start

1. **Read the risks in [docs/reproduction.md](docs/reproduction.md)** — recovery after a
   bad flash is UART-only, and the stock cloud firmware is gone for good.
2. Confirm your module is a **BK7238** (label `UAM086-A0-V1.0`). A different chip needs a
   different OpenBeken `.rbl` build.
3. Download `OpenBK7238_1.18.329.rbl` from the official
   [OpenBeken releases](https://github.com/openshwprojects/OpenBK7231T_App/releases/tag/1.18.329)
   and flash it through the stock firmware's OTA upload.
4. Provision Wi-Fi on the `OpenBK7238_xxxxxxxx` access point, set up MQTT, and load
   [`openbeken/autoexec.bat`](openbeken/autoexec.bat) into LittleFS.
5. Let Home Assistant MQTT discovery create the entities, then add
   [`homeassistant/template-fan.yaml`](homeassistant/template-fan.yaml) for one clean fan
   entity and HomeKit exposure.
6. Validate with [`scripts/verify.sh`](scripts/verify.sh) and the checks in
   [docs/reproduction.md](docs/reproduction.md).

## Repository layout

| Path | What it contains |
|---|---|
| [`docs/reproduction.md`](docs/reproduction.md) | Full step-by-step reproduction guide, verification and recovery |
| [`docs/protocol.md`](docs/protocol.md) | Reverse-engineered TuyaMCU DP map, frame format, and stock-cloud protocol notes |
| [`docs/cloud-re.md`](docs/cloud-re.md) | What we tried before OTA flashing (cloud API, fake cloud, BLE, IR) and why we abandoned it |
| [`openbeken/autoexec.bat`](openbeken/autoexec.bat) | The exact LittleFS persistence script (channel labels, enums, DP links) |
| [`homeassistant/template-fan.yaml`](homeassistant/template-fan.yaml) | One `fan.*` entity over the discovered MQTT entities |
| [`homeassistant/lovelace-card.example.yaml`](homeassistant/lovelace-card.example.yaml) | Minimal dashboard card using the entities |
| [`scripts/verify.sh`](scripts/verify.sh) | Read-only state checks against the device and MQTT |
| [`docs/sources.md`](docs/sources.md) | Upstream projects, docs, forum threads and vendor references |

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
- OpenBeken docs (autoexec, HA, drivers, commands): <https://github.com/openshwprojects/OpenBK7231T_App/tree/main/docs>
- OpenBeken TuyaMCU notes and examples: [docs/drivers.md](https://github.com/openshwprojects/OpenBK7231T_App/blob/main/docs/drivers.md), [docs/autoexecExamples.md](https://github.com/openshwprojects/OpenBK7231T_App/blob/main/docs/autoexecExamples.md)
- Tuya CloudCutter (alternative flashing path for some devices): <https://github.com/tuya-cloudcutter/tuya-cloudcutter>
- Home Assistant MQTT discovery: <https://www.home-assistant.io/integrations/mqtt/#mqtt-discovery>
- Home Assistant template fan: <https://www.home-assistant.io/integrations/fan.template/>

Search terms for this write-up: `UAM086-A0-V1.0`, `BK7238 fan OpenBeken`, `TuyaMCU tower
fan`, `Xianfeng fan local control`, `OmniBreeze fan OpenBeken`, `OpenBK7238_1.18.329.rbl`,
`linkTuyaMCUOutputToChannel 21 2 21`.

## Status and caveats

- Verified on one unit; other hardware revisions may use different MCUs or DP maps.
- OpenBeken has no auto-update mechanism. Updates are manual and optional; pin a known-good
  build unless a release specifically fixes the BK7238 or TuyaMCU path.
- The OTA path used here replaced the stock firmware without soldering, but brick recovery
  needs UART access to the module.
- OpenBeken's web UI is unauthenticated; restrict the device to a trusted LAN/VLAN.
