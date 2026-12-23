# Protocol notes

This page records what we learned about the fan before and after replacing its Wi-Fi
firmware. Personal identifiers, device IDs, MQTT credentials and MAC addresses are
deliberately omitted.

## 1. TuyaMCU framing (used by OpenBeken)

The BK7238 Wi-Fi module talks to the fan's main MCU over UART1 (P10/P11), 9600 baud,
8N1, with inverted half-duplex handled by the carrier board. Frames are Tuya MCU frames
with a single-byte checksum.

### Frame layout

| Byte(s) | Meaning |
|---|---|
| `55 AA` | Header |
| `00` (control) / `03` (report) | Version/command byte pair observed on this fan |
| `06` control / `07` report | Command type |
| `<len2>` | Big-endian length of the following payload |
| `<dp>` | Data point ID (1 byte on this device) |
| `<type>` | Payload type: `0x01` bool, `0x02` value (4-byte big-endian), `0x04` enum, `0x05` bitmap/raw |
| `<len2>` | Big-endian length of the value |
| `<value>` | Payload bytes |
| `<chk>` | `sum(all preceding bytes) mod 256` |

- Control frame: `55 AA 00 06 <len2> <dp> <type> <len2> <value> <chk>`
- Report frame:  `55 AA 03 07 <len2> <dp> <type> <len2> <value> <chk>`
- All multi-byte integers are big-endian.
- An empty control frame (`55 AA 00 06 00 00 05`) was seen for cloud-level properties
  (`electricControl`, `transportFlag`) that have no MCU DP mapping.

### DP map (verified live on this fan)

| Property | DP | Control type | Length | Notes |
|---|---|---|---|---|
| `powerstate` | 1 (`0x01`) | `0x01` bool | 1 | On/off |
| `working_Mode` | 2 | `0x04` enum | 1 | `0` normal, `1` natural, `2` sleep, `3` auto/intelligent |
| `wind_Speed` | 3 | `0x02` value | 4 | 1–5, big-endian |
| `angleAutoLROnOff` | 5 | `0x01` bool | 1 | Oscillation |
| `sound` | 13 (`0x0D`) | `0x01` bool | 1 | Beep/buzzer |
| `light_Switch` | 15 (`0x0F`) | `0x00`* | 1 | Display LED. Stock cloud sends raw type `0x00`; MCU reports type `0x01`. OpenBeken links it as bool. |
| `currTemperature` | 21 (`0x15`) | `0x02` value | — | Report-only, °C |
| `countDown` | 22 (`0x16`) | `0x04` enum | 1 | `0` cancel, `1`–`12` hours |
| `rssi` | 255 (`0xFF`) | `0x02` value | — | Report-only, not mapped to a channel in our config |

\* The stock cloud treated `light_Switch` as a raw/unknown type; the MCU's own reports
use bool type `0x01`. OpenBeken's `linkTuyaMCUOutputToChannel 15 1 15` works.

Unmapped report-only DPs observed in the startup burst: `32` (bool), `33` (bool), and
`24` (type `0x05`, bitmap/raw). They are not needed for the exposed fan functions.

### OpenBeken channel mapping

Channel number = DP id. See [`../openbeken/autoexec.bat`](../openbeken/autoexec.bat).

| Channel | OpenBeken type | Role |
|---|---|---|
| 1 | Toggle | Power |
| 2 | Enum | Mode (Normal/Natural/Sleep/Auto) |
| 3 | Enum | Fan speed (Lowest/Low/Medium/High/Highest) |
| 5 | Toggle | Oscillation |
| 13 | Toggle | Beep |
| 15 | Toggle | Display |
| 21 | Temperature | Room temperature (report-only in `linkTuyaMCUOutputToChannel` type `2`) |
| 22 | Enum | Timer (Cancel, 1h–12h) |

OpenBeken MQTT topics are `<base>/<channel>/set` (commands) and `<base>/<channel>/get`
(state). With base `bedroom-fan`, power is `bedroom-fan/1/set` and speed is
`bedroom-fan/3/set`.

## 2. Stock cloud protocol (what we replaced)

The stock Wi-Fi firmware is Uascent/Tuya cloud firmware; the consumer app talks to it
through the vendor's MarsGate cloud and a Google Home cloud-to-cloud integration. For
completeness, this is what we observed while investigating a cloud-side or local-cloud
workaround.

- **Transport:** one persistent TLS 1.2 connection from the fan to the vendor's
  regional gateway (`gw-us.marsgate.com:45632` in North America; port 45632). TCP
  TLS ClientHello had no SNI, ECDHE suites, mbedTLS-class fingerprint.
- **Certificate validation:** on our unit the stock firmware did **not** validate the
  broker certificate chain; it accepted a self-signed certificate for the gateway name.
  That is what made a local fake-cloud broker possible.
- **Application protocol:** plain MQTT 3.1.1 inside TLS, client id and MQTT
  username/password embedded in stock firmware. Topics were built from the product id
  and device id:
  - Subscribe: `/v1/sys/device/<product>/<device>/data/downstream`,
    `/v1/ota/device/<product>/<device>/upgrade`
  - Publish: `/v1/sys/device/<product>/<device>/data/uplink`,
    `/v1/ota/device/<product>/<device>/inform`
- **Payloads:** JSON with `msg_type` `prod_atr` / `prod_atr_reply`; the TuyaMCU frame is
  hex-encoded in `payload.data`. Uplink `payload.id` is a sequence number; `inform`
  carries `ota_dev_info: {"version": "...", "mac": "..."}`.
- **Cloud API:** the vendor exposes an account/device API (SDK docs, partner
  credentials, signed requests) and an app bridge for control. All of that became
  irrelevant once we flashed OpenBeken.

See [`cloud-re.md`](cloud-re.md) for the investigation path and why the local fake cloud
was superseded by the OTA reflash.
