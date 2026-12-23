# Reproduction guide

This walks through taking a stock Xianfeng / OmniBreeze tower fan with the
`UAM086-A0-V1.0` / `BK7238` module to fully local OpenBeken + Home Assistant control.

## 0. Before you start

**You need**

- The fan with the `UAM086-A0-V1.0` carrier board and a `BK7238` chip. Open the module
  bay or look at the module label; if the chip is a BK7231T, BK7231N, BL602 or something
  else, stop and find the matching OpenBeken build instead.
- 2.4 GHz Wi-Fi that the module can join (BK7238 is 2.4 GHz only).
- An MQTT broker reachable from the fan's LAN (Mosquitto works; this guide uses
  `<BROKER_IP>:1883`).
- Optional: Home Assistant with the MQTT integration pointed at the same broker.
- A way to download the official OpenBeken release file:
  `OpenBK7238_<version>.rbl` from
  <https://github.com/openshwprojects/OpenBK7231T_App/releases>.

**Risks and safeguards**

- Flashing replaces the stock Uascent/Tuya firmware permanently. The vendor cloud / app
  will no longer control the fan.
- Recovery from a bad flash or wrong image is **UART-only** on this carrier board. There
  is no simple stock-firmware restore; back up anything you care about before flashing.
- A failed OTA can leave the module in its bootloader; don't cycle power mid-flash.
- After flashing, keep the device on a trusted LAN/VLAN: its web UI and API have no
  authentication.
- Keep your own copy of the known-good `.rbl` and your `autoexec.bat` before changing
  anything.

Placeholders used below:

| Placeholder | Meaning |
|---|---|
| `<FAN_IP>` | LAN address assigned to the fan (e.g. `192.0.2.10`) |
| `<BROKER_IP>` | MQTT broker address (e.g. `192.0.2.30`) |
| `<FAN_TOPIC>` | MQTT topic base / client id, e.g. `bedroom-fan` |
| `<WIFI_SSID>` / `<WIFI_PASS>` | Your 2.4 GHz network |
| `<MQTT_USER>` / `<MQTT_PASS>` | Broker credentials dedicated to this fan |

## 1. Confirm the module and save the stock details

1. Identify the Wi-Fi module: carrier board `UAM086-A0-V1.0`, shield/chip `BK7238`.
2. Record the module MAC's last six hex digits (you'll use them for the default AP name
   and a DHCP reservation). Do not publish your MAC in issues or screenshots.
3. Optional but useful: capture the stock firmware version from the vendor app (ours
   reported `1.0.8`) and the existing DP behaviour before wiping it. Our reverse-engineered
   DP map is in [`protocol.md`](protocol.md).

## 2. Flash OpenBeken over the stock OTA path

The stock firmware accepts an OTA upload of the **real, unmodified** OpenBeken binary for
the BK7238. No soldering or UART adapter was needed; the existing stock OTA mechanism was
used.

1. Download `OpenBK7238_1.18.329.rbl` (or the current BK7238 release) from the official
   [OpenBeken releases page](https://github.com/openshwprojects/OpenBK7231T_App/releases/tag/1.18.329).
   Verify the downloaded file is the BK7238 build, not a BK7231T/N build.
2. Put the fan in its normal OTA/update mode through the stock app/firmware's update UI
   (menu names vary by vendor app version), with the `.rbl` available as the update
   source, and start the upload.
3. Keep the fan powered throughout. When OpenBeken boots it creates an open access point
   named `OpenBK7238_<last-6-MAC-hex>`.
4. If the upload fails or the device stops responding, stop and treat it as a recovery
   case (UART). Do not repeatedly power-cycle hoping it recovers.

Stock OTA replaces the Wi-Fi module firmware only; the main fan MCU and its TuyaMCU
protocol are untouched.

## 3. Provision Wi-Fi

1. Connect a laptop/phone to the `OpenBK7238_xxxxxxxx` AP.
2. Open `http://192.168.4.1` (OpenBeken initial setup address) and go to the Wi-Fi config
   page, or use the `/cfg_wifi_set` endpoint. Enter `<WIFI_SSID>` / `<WIFI_PASS>` and
   save/reboot.
3. Find the device on the LAN and give it a DHCP reservation (`<FAN_IP>`). Confirm the
   web UI answers:

   ```sh
   curl -s "http://<FAN_IP>/index?state=1" | head -c 400
   ```

4. Open `http://<FAN_IP>` in a browser once to confirm the OpenBeken dashboard loads.
   Leave the device on a trusted network from here on.

## 4. Configure MQTT

Create a dedicated broker user for the fan (`<MQTT_USER>` / `<MQTT_PASS>`), then in
OpenBeken's web UI:

1. Open the MQTT configuration page.
2. Set broker host `<BROKER_IP>`, port `1883`, the credentials above, a unique client id
   and base topic `<FAN_TOPIC>`.
3. Save/reboot and confirm the broker shows the client connected. On the device,
   `http://<FAN_IP>/index?state=1` should report MQTT connected.
4. Optionally publish Home Assistant discovery now or after the TuyaMCU config:
   `http://<FAN_IP>/ha_discovery?prefix=homeassistant` (or the "Start Home Assistant
   Discovery" button in the UI). Do this **after** the channels exist (next step), or
   rerun it once the `autoexec.bat` is loaded so the entity list includes the selects.

If you already run a broker that only listens on loopback, add a LAN listener on
`<BROKER_IP>:1883` (or bind the container interface) and allow the fan's `<FAN_IP>` in the
broker's ACL/listener config.

## 5. Load the TuyaMCU configuration

OpenBeken's TuyaMCU driver uses the default UART1 (P10/P11) at 9600 baud; the carrier
board handles the inverted half-duplex wiring, so only `startDriver TuyaMCU` is needed.
Do **not** add `TuyaRX` / `TuyaTX` / `baudRate` commands from other guides — they are not
valid here.

The exact persistence script is [`../openbeken/autoexec.bat`](../openbeken/autoexec.bat).
Key points:

- `tuyaMcu_defWiFiState 4` is load-bearing: it tells the fan MCU that Wi-Fi/cloud is
  ready, so the MCU sends DP state reports after boot.
- `setChannelType ... Enum` must come before `SetChannelEnum`; otherwise Home Assistant
  discovers a text field instead of a select.
- Each channel number equals its Tuya DP id, and `linkTuyaMCUOutputToChannel <dp> <type>
  <channel>` maps MCU reports/commands to that channel.
- `tuyaMcu_sendQueryState` asks the MCU for a fresh state dump at startup.

Write it to LittleFS via the HTTP API:

```sh
curl -s -X POST --data-binary @openbeken/autoexec.bat \
  "http://<FAN_IP>/api/lfs/autoexec.bat"
```

Read it back to confirm it saved, then reboot:

```sh
curl -s "http://<FAN_IP>/api/lfs/autoexec.bat"
curl -s -X POST "http://<FAN_IP>/api/reboot"
sleep 15
```

## 6. Verify the device side

```sh
# Channel values and driver/MQTT state
curl -s "http://<FAN_IP>/index?state=1"

# All channels (returns HTTP 400 wrapper but includes the body)
curl -s -X POST --data-binary 'Ch' "http://<FAN_IP>/api/cmnd"

# Query the MCU and read the decoded TuyaMCU frames
curl -s -X POST --data-binary 'tuyaMcu_sendQueryState' "http://<FAN_IP>/api/cmnd"
curl -s "http://<FAN_IP>/logs"
```

`/api/channels` can return `{}` because this config uses channel roles only; prefer
`/index?state=1` or `Ch`. In `/logs` expect lines such as
`TuyaMCU:ProcessIncoming[v=3]: cmd 7 (State)` for DP reports and heartbeats.

Send a control through MQTT to confirm the round trip:

```sh
mosquitto_pub -h <BROKER_IP> -u '<MQTT_USER>' -P '<MQTT_PASS>' \
  -t '<FAN_TOPIC>/3/set' -m '3'
```

The MCU should acknowledge speed 3 and MQTT state should come back on `<FAN_TOPIC>/3/get`.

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

## 8. Recovery notes

- **Web UI alive, config broken:** you can usually fix `autoexec.bat` through HTTP or
  re-flash OTA from `http://<FAN_IP>`; keep the previous `.rbl` and `autoexec.bat`.
- **Device unreachable after flash/config:** wait a minute for Wi-Fi reconnect, check the
  DHCP lease/AP, then try the OpenBeken recovery/safe mode. If the bootloader is damaged
  or you flashed the wrong binary, recovery requires UART access to the BK7238 module
  (open the module bay, locate RX/TX/GND, use a 3.3 V USB-UART adapter). We did not need
  UART for this unit, so the exact pad locations are not documented here.
- **OpenBeken updates:** there is no automatic update. Latest builds are frequent; only
  update manually when the release notes mention BK7238/TuyaMCU fixes you need. Back up
  `autoexec.bat` first, then re-verify after flashing.
- **No cloud fallback:** the stock vendor path is gone by design. If the broker or Wi-Fi
  is down, the physical remote/buttons still work; the fan MCU is independent.

## 9. Resetting to a clean state before sharing logs

Before posting logs or config publicly, remove: MAC addresses, LAN IPs, Wi-Fi SSIDs and
passwords, MQTT credentials, Home Assistant URLs, device IDs/serials, and any cloud
account/access tokens. This repo's placeholders and example IPs follow RFC 5737
documentation ranges.
