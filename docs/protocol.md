# Protocol notes

This page records the stock cloud protocol (MQTT + manually triggered OTA) and the
TuyaMCU protocol used after OpenBeken was flashed. Personal identifiers, device IDs,
MQTT credentials and MAC addresses are deliberately omitted.

## 1. Stock cloud connection (what the fake cloud replaces)

The stock BK7238 firmware is Uascent/Tuya cloud firmware. It reports itself as version
`1.0.8` and talks only to the vendor's MarsGate cloud.

- **Transport:** one persistent TCP connection to `gw-us.marsgate.com:45632`, wrapped in
  TLS 1.2, carrying plain MQTT 3.1.1 inside. The TLS ClientHello had no SNI and used
  ECDHE cipher suites; the fan did not validate the broker certificate chain and accepted
  our self-signed `*.marsgate.com` certificate. That missing validation is what makes the
  fake cloud possible.
- **DNS:** the only hostname the fan looked up was `gw-us.marsgate.com`. AdGuardHome's
  DNS rewrite pointed that name at the local broker host. The rewrite mechanism itself is
  generic (any exact or wildcard hostname can be mapped to a local address), and the OTA
  URL host is chosen by the broker, so it can be any local HTTP host/IP.
- **MQTT CONNECT:** the stock firmware sends a device-specific client ID, username,
  password and keepalive (observed 120 s). The embedded credentials were captured during
  research but are **not published**; the fake broker accepts the CONNECT without checking
  them. Topic names are built from the product and device IDs.
- **Subscriptions (fan → broker):**
  - `/v1/sys/device/<PRODUCT_ID>/<DEVICE_ID>/data/downstream`
  - `/v1/ota/device/<PRODUCT_ID>/<DEVICE_ID>/upgrade`
- **Publications (fan → broker):**
  - `/v1/sys/device/<PRODUCT_ID>/<DEVICE_ID>/data/uplink`
  - `/v1/ota/device/<PRODUCT_ID>/<DEVICE_ID>/inform`

### MQTT message envelopes

Uplink DP report (`prod_atr`):

```json
{"msg_type":"prod_atr","payload":{"id":"<sequence>","data":"55AA0307..."}}
```

The broker acknowledges each uplink on the downstream topic:

```json
{"msg_type":"prod_atr_reply","payload":{"id":"<sequence>","message":"success"}}
```

Downstream control frame (`prod_atr`) carries a hex-encoded TuyaMCU control frame:

```json
{"msg_type":"prod_atr","payload":{"id":"<event-id>","data":"55AA0006..."}}
```

The embedded `data` field is the same 55AA frame format described in section 3.

### OTA inform and progress (fan → broker)

On connect the fan publishes an `ota_dev_info` JSON message on
`/v1/ota/device/<PRODUCT_ID>/<DEVICE_ID>/inform` containing at least its stock version
and module MAC:

```json
{"msg_type":"ota_dev_info","payload":{"version":"1.0.8","mac":"<DEVICE_MAC>"}}
```

During an OTA attempt it also sends progress/completion `ota_dev_info` messages with a
sequence `id`, `step`, `desc` and current `version`. Example progress (`version` still the
running stock version):

```json
{"msg_type":"ota_dev_info","payload":{"id":"217","step":1,"desc":"","version":"1.0.8"}}
```

On a wrong-MD5 test we saw progress steps `26`, `53`, `80`, followed by:

```json
{"msg_type":"ota_dev_info","payload":{"id":"216","step":-3,"desc":"check fail","version":"1.0.8"}}
```

### Manual OTA upgrade command (broker → fan)

There is no vendor app "upload" involved in our flash. The broker (or the fake broker's
`POST /ota/push` API) publishes this JSON to
`/v1/ota/device/<PRODUCT_ID>/<DEVICE_ID>/upgrade`:

```json
{
  "msg_type": "ota_dev_upgrade",
  "payload": {
    "url": "http://<HOST_IP>/OpenBK7238_1.18.329.rbl",
    "version": "1.0.9",
    "sign_val": "e9f2b1ba32d5b7ab0c5bd90de80d8d97",
    "sign_method": "MD5",
    "size": 509904,
    "id": "<correlation-id>"
  }
}
```

| Field | Meaning |
|---|---|
| `url` | Plain HTTP URL the stock firmware downloads. In the working flash it had **no explicit port** (`http://<HOST_IP>/<file>` → TCP port 80). Any local HTTP host/path can be used; it need not be a MarsGate domain. |
| `version` | Target version string (we used `1.0.9` for the OpenBeken image; stock was `1.0.8`). |
| `sign_val` | Lowercase hex MD5 of the exact file bytes. For the OpenBeken 1.18.329 BK7238 RBL this is `e9f2b1ba32d5b7ab0c5bd90de80d8d97`. |
| `sign_method` | `"MD5"`. |
| `size` | Exact file size in bytes (`509904` for the verified RBL). |
| `id` | Arbitrary correlation ID echoed in the reply (`t4real` was used in the working flash; `ota-flash` in the script). |

Expected fan response sequence:

1. HTTP `GET` for the URL (observed headers: `Accept: text/html,application/octet-stream,...`,
   `Accept-Encoding: gzip, deflate`; plain HTTP).
2. Full file transfer. Observed for OpenBeken: all `509904` bytes in about 13 s.
3. `ota_dev_upgrade_reply` on the `data/uplink` topic:

   ```json
   {"msg_type":"ota_dev_upgrade_reply","payload":{"id":"<correlation-id>","message":"success"}}
   ```

   This `success` only means the command was accepted, not that validation/flashing
   succeeded.
4. `ota_dev_info` progress messages (`step` increasing), then validation/flash and reboot.
   On MD5/size failure the fan emits `step: -3, desc: "check fail"` and stays online on the
   old version. On success the stock cloud connection ends and the module boots OpenBeken
   (default AP `OpenBK7238_<last-6-MAC>`), so the fake broker no longer sees the fan.

Observed details from the successful flash: the GET arrived immediately after the push,
all 509,904 bytes were served by 13 s, progress steps 1..76+ followed, and the temporary
port redirect was removed about 45 s after the push. The fake broker's state still showed
the fan `online` reporting version `1.0.9` at the script's 150 s summary (no immediate
disconnect was observed in that window). The actual proof of OpenBeken was the later new
AP/LAN web UI on build `1.18.329`; the stock cloud did not return.

### Why the port-80 redirect

The host already had a web server on port 80. Rather than stop it, we bound the OTA HTTP
server to `18080` and added a temporary NAT rule redirecting only the fan's IP:

```sh
iptables -t nat -I PREROUTING 1 -s <FAN_IP> -p tcp --dport 80 \
  -j REDIRECT --to-ports 18080
```

The OTA URL remained `http://<HOST_IP>/OpenBK7238_1.18.329.rbl`. Earlier schema probes
that put a non-standard port in the URL (`http://<HOST_IP>:18080/...`) produced no fetch;
the port-80 URL plus redirect did. The script always deletes the rule in a `finally`
block and prints `PREROUTING` afterwards to verify cleanup.

## 2. OTA endpoint probing (how the schema was found)

With the fake broker already replacing the cloud, we could publish arbitrary JSON to the
fan's upgrade topic and watch for an HTTP GET. Eight probe scripts tried:

1. Message-type sweep (`ota_dev_upgrade`, `upgrade`, `ota_upgrade`, `ota_upgrade_info`,
   `ota_update`, `firmware_upgrade`, …), nested vs flat payloads.
2. Field aliases (`sign`, `signVal`, `md5`, `sign_method`, `size`, `version`) and QoS.
3. HTTP vs HTTPS, stringified JSON payload, `data`/`params` wrappers, full upgrade-object
   shapes.
4. A "kitchen-sink" payload containing every plausible field alias.
5. Broader message types and disconnect detection.
6. `size`/`version`/`otaType`/signature-algorithm variations.
7. The schema recovered from `libt32_app.so` (`MqttProtocolHandler::SubscribeMessage`):
   `msg_type: "ota_dev_upgrade"` with `payload.url/version/sign_val/size` — still no fetch
   with non-standard URL ports.
8. Combined schema/QoS/HTTP/HTTPS variants, still no fetch.

The next probe (wrong-MD5 pre-flight, documented in
[`../scripts/ota-probe-wrong-md5.py`](../scripts/ota-probe-wrong-md5.py)) used the final
schema with `sign_val` + `sign_method` + `size` + `id` and a port-80 URL with the
fan-only redirect. It immediately got a GET, proving schema and download path without
flashing. The real flash then used the same shape with the RBL bytes/MD5.

## 3. TuyaMCU framing (used by OpenBeken)

The BK7238 Wi-Fi module talks to the fan's main MCU over UART1 (P10/P11), 9600 baud,
8N1, with inverted half-duplex handled by the carrier board. Frames are Tuya MCU frames
with a single-byte checksum. This part is independent of the stock cloud.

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

Verified both through the real MarsGate cloud/API and later through the fake broker logs.

| Property | DP | Control type | Length | Notes |
|---|---|---|---|---|
| `powerstate` | 1 (`0x01`) | `0x01` bool | 1 | On/off |
| `working_Mode` | 2 | `0x04` enum | 1 | `0` normal, `1` natural, `2` sleep, `3` auto/intelligent |
| `wind_Speed` | 3 | `0x02` value | 4 | 1–5, big-endian |
| `angleAutoLROnOff` | 5 | `0x01` bool | 1 | Oscillation |
| `sound` | 13 (`0x0D`) | `0x01` bool | 1 | Beep/buzzer |
| `light_Switch` | 15 (`0x0F`) | `0x00`* | 1 | Display LED. Stock cloud sends raw type `0x00` on control; MCU reports type `0x01`. OpenBeken links it as bool. |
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
| 21 | Temperature | Room temperature (report-only; linked type `2`) |
| 22 | Enum | Timer (Cancel, 1h–12h) |

OpenBeken MQTT topics are `<base>/<channel>/set` (commands) and `<base>/<channel>/get`
(state). With base `bedroom-fan`, power is `bedroom-fan/1/set` and speed is
`bedroom-fan/3/set`.

OpenBeken notes that cost time to verify:

- Only `startDriver TuyaMCU` is needed for the UART; the board handles inversion.
- `tuyaMcu_defWiFiState 4` is load-bearing: it tells the MCU Wi-Fi/cloud is ready even
  without the vendor cloud, so the MCU emits DP state reports after boot.
- `setChannelType ... Enum` must precede `SetChannelEnum`; otherwise Home Assistant
  discovery produces a text entity instead of a select.
- `tuyaMcu_sendQueryState` asks the MCU for a fresh state burst at startup.
- In `/logs`, incoming DP reports appear as
  `TuyaMCU:ProcessIncoming[v=3]: cmd 7 (State)`.

See [`cloud-re.md`](cloud-re.md) and [`investigation-log.md`](investigation-log.md) for
how the cloud and DP map were reverse-engineered, and why the fake cloud was removed after
OpenBeken was working.
