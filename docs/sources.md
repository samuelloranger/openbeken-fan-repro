# Sources and references

All links were checked on 2026-12-22. Upstream projects move quickly; prefer release tags
and commit-pinned docs when reproducing.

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
- Autoexec examples and TuyaMCU fan examples:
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
- TuyaMCU examples from the OpenBeken docs:
  - Fan controller example: <https://www.elektroda.com/rtvforum/topic3908093.html>
  - Dimmer example: <https://www.elektroda.com/rtvforum/topic3929151.html>
  - Ceiling fan + light remote kit: <https://www.elektroda.com/rtvforum/topic3895301.html>
  - Simple switch example: <https://www.elektroda.com/rtvforum/topic3906443.html>

## Alternative flashing route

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

## Vendor cloud / app research (background only)

These documents describe the stock vendor platform; the final solution does not depend
on them.

- Uascent IoT public help / partner documentation: <https://help.uascent-iot.com/>
- MarsGate SDK integration notes referenced by the vendor app (DCloud plugin 21419):
  <https://ext.dcloud.net.cn/plugin?id=21419>
- Uascent IoT GitHub organization: <https://github.com/uascent-iot>

## Tooling used during investigation

- JADX (Android decompiler): <https://github.com/skylot/jadx>
- Frida (runtime instrumentation, used for app probing):
  <https://frida.re/>
- Wireshark / tcpdump (captures and TLS handshake inspection):
  <https://www.wireshark.org/>
- RFC 5737 documentation IP ranges used as placeholders:
  <https://www.rfc-editor.org/rfc/rfc5737>

## Finding this work

If you came here from a search engine or GitHub search, useful keywords are:

- `UAM086-A0-V1.0`
- `BK7238 fan OpenBeken`
- `Xianfeng tower fan OpenBeken`
- `OmniBreeze fan local control`
- `TuyaMCU tower fan Home Assistant`
- `OpenBK7238_1.18.329.rbl`
- `linkTuyaMCUOutputToChannel` with `currTemperature` / DP 21
- `tuyaMcu_defWiFiState 4` fan

If you publish a fork or a device profile built from this, please link back to this repo
and keep credentials, device IDs and MAC addresses out of public issues.
