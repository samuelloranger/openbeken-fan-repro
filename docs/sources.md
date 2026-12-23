# Sources and references

Links were checked on 2026-12-22. Upstream projects move quickly; prefer release tags
and commit-pinned docs when reproducing. One search-result repo (`Jamessam7660`) returned
404 when checked and is noted below.

## OpenBeken (firmware used here)

- Repository: <https://github.com/openshwprojects/OpenBK7231T_App>
- Release flashed in this project:
  [`OpenBK7231T_App 1.18.329`](https://github.com/openshwprojects/OpenBK7231T_App/releases/tag/1.18.329)
  (`OpenBK7238_1.18.329.rbl`)
- Full release list (frequent builds): <https://github.com/openshwprojects/OpenBK7231T_App/releases>
- Initial setup / flashing overview:
  <https://github.com/openshwprojects/OpenBK7231T_App/blob/main/docs/initialSetup.md>
- Driver reference (TuyaMCU entry):
  <https://github.com/openshwprojects/OpenBK7231T_App/blob/main/docs/drivers.md>
- Autoexec examples and TuyaMCU examples:
  <https://github.com/openshwprojects/OpenBK7231T_App/blob/main/docs/autoexecExamples.md>
- Autoexec file examples directory:
  <https://github.com/openshwprojects/OpenBK7231T_App/tree/main/docs/autoexecs>
- Channel types:
  <https://github.com/openshwprojects/OpenBK7231T_App/blob/main/docs/channelTypes.md>
- Command reference:
  <https://github.com/openshwprojects/OpenBK7231T_App/blob/main/docs/commands.md>
- Home Assistant integration notes:
  <https://github.com/openshwprojects/OpenBK7231T_App/blob/main/docs/homeAssistant.md>
- Supported platforms (BK7231T/N, BK7238, BL602, etc.):
  <https://github.com/openshwprojects/OpenBK7231T_App/blob/main/docs/platforms.md>
- Web device-template database:
  <https://openbekeniot.github.io/webapp/devicesList.html>
- Community forum (OpenBeken/TuyaMCU threads):
  <https://www.elektroda.com/rtvforum/forum390.html>
  (returned connection error from this network on 2026-12-22; forum thread examples below
  were referenced during research):
  - Fan controller example: <https://www.elektroda.com/rtvforum/topic3908093.html>
  - Dimmer example: <https://www.elektroda.com/rtvforum/topic3929151.html>
  - Ceiling fan + light remote kit: <https://www.elektroda.com/rtvforum/topic3895301.html>
  - Simple switch example: <https://www.elektroda.com/rtvforum/topic3906443.html>

## Prior art and related OmniBreeze / Costco fan projects

These document the same family of fans (older 2023 UAM086 module or newer 2025 revisions)
and informed the hardware identification and DP map. Older guides generally swap to an
ESP32/LibreTiny or use UART; this project kept the BK7238 and flashed OpenBeken via the
stock OTA path.

- `surshis/OpenBekenCostcoFan` — prior OpenBeken guide for the Costco fan:
  <https://github.com/surshis/OpenBekenCostcoFan>
- `phdindota/Omnibreeze-esphome` — ESPHome + ESP32-S3 replacement on the DC2313R:
  <https://github.com/phdindota/Omnibreeze-esphome>
- `ToTheLastByte/OpenBekenCostcoFan2025-` — OpenBeken on the 2025 Costco revision
  (FCM242D / BK7238; note the trailing hyphen in the repo name):
  <https://github.com/ToTheLastByte/OpenBekenCostcoFan2025->
- `MrNRod/OmniBreeze-Fan-ESPHome-LibreTiny` — LibreTiny/ESPHome on the 2025
  FCM242D / BK7238 module:
  <https://github.com/MrNRod/OmniBreeze-Fan-ESPHome-LibreTiny>
- `Jamessam7660/Omnibreeze-esphome` — search results listed this project, but GitHub
  returned 404 when checked on 2026-12-22; listed for traceability:
  <https://github.com/Jamessam7660/Omnibreeze-esphome>
- `make-all/tuya-local` PR #2566 (OmniBreeze tower fan):
  <https://github.com/make-all/tuya-local/pull/2566>

## Stock cloud / fake cloud and OTA mechanics

- AdGuardHome DNS rewrites (generic exact/wildcard local answer):
  <https://adguard-dns.io/kb/adguard-home/configuration/> and
  <https://github.com/AdguardTeam/AdGuardHome/wiki/Configuration#rewrites>
- iptables `REDIRECT` / NAT extension reference:
  <https://man7.org/linux/man-pages/man8/iptables-extensions.8.html>
- OpenSSL (self-signed cert and SAN config used by `fake-cloud/generate-cert.sh`):
  <https://docs.openssl.org/>
- Docker networking / published ports:
  <https://docs.docker.com/engine/network/>
- RFC 5737 documentation IP ranges used as placeholders:
  <https://www.rfc-editor.org/rfc/rfc5737>
- Vendor platform background only (the final local setup does not use these):
  - Uascent IoT public help / partner docs: <https://help.uascent-iot.com/>
  - Uascent MarsGate SDK plugin reference (DCloud 21419):
    <https://ext.dcloud.net.cn/plugin?id=21419>
  - Uascent GitHub account / SDK demos: <https://github.com/uascent>,
    <https://github.com/uascent/marsgate-panel-demo>

## Alternative flashing / firmware routes

- Tuya CloudCutter (exploits Tuya cloud OTA on some devices to run custom firmware):
  <https://github.com/tuya-cloudcutter/tuya-cloudcutter>
- LibreTiny (alternative BK723x/BL602 firmware ecosystem):
  <https://github.com/libretiny-eu/libretiny>

## Home Assistant and MQTT

- MQTT integration: <https://www.home-assistant.io/integrations/mqtt/>
- MQTT discovery:
  <https://www.home-assistant.io/integrations/mqtt/#mqtt-discovery>
- Template fan: <https://www.home-assistant.io/integrations/fan.template/>
- HomeKit Bridge (optional single fan accessory):
  <https://www.home-assistant.io/integrations/homekit/>
- Mosquitto broker configuration:
  <https://mosquitto.org/man/mosquitto-conf-5.html>

## Research / reverse-engineering tooling

- JADX (Android decompiler): <https://github.com/skylot/jadx>
- Frida (runtime instrumentation): <https://frida.re/>
- mitmproxy (TLS interception; the vendor app pinned certs and rejected it):
  <https://mitmproxy.org/>
- Wireshark: <https://www.wireshark.org/>
- Aurora Store (used to obtain the Android app on an emulator): <https://auroraoss.com/>
- tcpdump: <https://www.tcpdump.org/>

## Finding this work

If you came here from a search engine or GitHub search, useful keywords are:

- `UAM086-A0-V1.0`
- `BK7238 fan OpenBeken`
- `Xianfeng tower fan OpenBeken`
- `OmniBreeze fan local control`
- `TuyaMCU tower fan Home Assistant`
- `OpenBK7238_1.18.329.rbl`
- `gw-us.marsgate.com` / fake MarsGate cloud
- `ota_dev_upgrade` / `ota_dev_upgrade_reply` / `ota_dev_info`
- `AdGuardHome DNS rewrite` / iptables port 80 redirect
- `linkTuyaMCUOutputToChannel` with `currTemperature` / DP 21
- `tuyaMcu_defWiFiState 4` fan

If you publish a fork or a device profile built from this, please link back to this repo
and keep credentials, device IDs and MAC addresses out of public issues.
