#!/usr/bin/env python3
"""Local replacement for the MarsGate cloud endpoint of a uHome+/Uascent fan.

The fan connects to gw-us.marsgate.com:45632 over TLS (it does not verify the
server certificate chain) and speaks MQTT 3.1.1. This broker terminates that
TLS connection with a local *.marsgate.com cert, keeps the fan's state from its
`prod_atr` uplink frames, and exposes a small HTTP API for inspection/control
and manual OTA pushes.

MQTT protocol (observed live against the real MarsGate cloud, 2026-12-22):
  fan  -> broker  /v1/sys/device/<pid>/<did>/data/uplink
                  {"msg_type":"prod_atr","payload":{"id":"<seq>","data":"55AA0307..."}}
  broker -> fan   /v1/sys/device/<pid>/<did>/data/downstream
                  {"payload":{"id":"<seq>","message":"success"},"msg_type":"prod_atr_reply"}
                  {"payload":{"data":"55AA0006...","id":"<event>"},"msg_type":"prod_atr"}

Control frames are Tuya-MCU-style 55AA frames: version 0x00, cmd 0x06,
payload = dp_id, type, len16, value. Reported frames use version 0x03,
cmd 0x07.

HTTP API (port 45633; bind address is HTTP_BIND, default 127.0.0.1):
  GET  /health   -> {"ok": true}
  GET  /state    -> {"online":..,"version":..,"dps":{...},"properties":{...}}
  POST /command  -> {"commands":[{"name":"powerstate","value":1}, ...]}
  POST /ota/push -> raw JSON published to the fan's OTA /upgrade topic
                    (optional ?qos=0; optional ?topic=down)
"""
from __future__ import annotations

import json
import os
import socket
import ssl
import struct
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.environ.get("BROKER_CONFIG", os.path.join(HERE, "config"))
MQTT_PORT = int(os.environ.get("MQTT_PORT", "45632"))
HTTP_PORT = int(os.environ.get("HTTP_PORT", "45633"))
HTTP_BIND = os.environ.get("HTTP_BIND", "127.0.0.1")
PRODUCT_ID = os.environ.get("PRODUCT_ID", "").strip()
DEVICE_ID = os.environ.get("DEVICE_ID", "").strip()
if not PRODUCT_ID or not DEVICE_ID:
    raise SystemExit(
        "Set PRODUCT_ID and DEVICE_ID (the fan's cloud identifiers) before starting."
    )

PREFIX = f"/v1/sys/device/{PRODUCT_ID}/{DEVICE_ID}"
UP_TOPIC = PREFIX + "/data/uplink"
DOWN_TOPIC = PREFIX + "/data/downstream"
OTA_TOPIC = f"/v1/ota/device/{PRODUCT_ID}/{DEVICE_ID}/inform"
OTA_UPGRADE_TOPIC = f"/v1/ota/device/{PRODUCT_ID}/{DEVICE_ID}/upgrade"

# MCU DP -> cloud property name (verified 2026-12-22 through the real cloud).
DP_TO_PROP = {
    1: "powerstate",
    2: "working_Mode",
    3: "wind_Speed",
    5: "angleAutoLROnOff",
    13: "sound",
    15: "light_Switch",
    21: "currTemperature",
    22: "countDown",
    255: "rssi",
}

# Cloud property -> (dp, tuya type, value length). Mirrors the frames the real
# cloud sends (notably light_Switch uses type 0x00, countDown type 0x04).
PROP_CMD = {
    "powerstate": (1, 0x01, 1),
    "working_Mode": (2, 0x04, 1),
    "wind_Speed": (3, 0x02, 4),
    "angleAutoLROnOff": (5, 0x01, 1),
    "sound": (13, 0x01, 1),
    "light_Switch": (15, 0x00, 1),
    "countDown": (22, 0x04, 1),
}


def log(*args):
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')}", *args, flush=True)


# --------------------------------------------------------------------------
# State
# --------------------------------------------------------------------------
STATE_LOCK = threading.Lock()
STATE = {
    "online": False,
    "last_seen": 0.0,
    "connected_since": 0.0,
    "version": None,
    "mac": None,
    "dps": {},  # str(dp) -> {"type": int, "value": int | str}
}


def update_dp(dp: int, typ: int, value):
    with STATE_LOCK:
        STATE["dps"][str(dp)] = {"type": typ, "value": value}
        STATE["last_seen"] = time.time()


def prop_value(dp: int):
    with STATE_LOCK:
        info = STATE["dps"].get(str(dp))
    return None if info is None else info["value"]


def state_snapshot():
    with STATE_LOCK:
        dps = {k: dict(v) for k, v in STATE["dps"].items()}
        snap = {
            "online": STATE["online"],
            "last_seen": STATE["last_seen"],
            "connected_since": STATE["connected_since"],
            "version": STATE["version"],
            "mac": STATE["mac"],
            "dps": dps,
        }
    props = {}
    for dp_str, info in dps.items():
        name = DP_TO_PROP.get(int(dp_str))
        if name is not None:
            props[name] = info["value"]
    snap["properties"] = props
    return snap


# --------------------------------------------------------------------------
# MQTT 3.1.1 helpers
# --------------------------------------------------------------------------
def enc_len(n: int) -> bytes:
    out = b""
    while True:
        d = n % 128
        n //= 128
        if n:
            out += bytes([d | 0x80])
        else:
            out += bytes([d])
            return out


def enc_str(s: str) -> bytes:
    b = s.encode()
    return struct.pack(">H", len(b)) + b


def build_publish(topic: str, payload: bytes, qos: int = 0) -> bytes:
    body = enc_str(topic)
    if qos:
        body += struct.pack(">H", 1)
    body += payload
    return bytes([0x30 | (qos << 1)]) + enc_len(len(body)) + body


def rd_str(body: bytes, off: int):
    ln = struct.unpack_from(">H", body, off)[0]
    off += 2
    return body[off : off + ln].decode("utf-8", "replace"), off + ln


class Reader:
    def __init__(self):
        self.buf = b""

    def feed(self, data: bytes):
        self.buf += data

    def packet(self):
        if len(self.buf) < 2:
            return None
        mul, length, i = 1, 0, 1
        while True:
            if i >= len(self.buf):
                return None
            b = self.buf[i]
            length += (b & 0x7F) * mul
            mul *= 128
            i += 1
            if not (b & 0x80):
                break
        if len(self.buf) < i + length:
            return None
        first = self.buf[0]
        body = self.buf[i : i + length]
        self.buf = self.buf[i + length :]
        return first, body


# --------------------------------------------------------------------------
# Fan connection
# --------------------------------------------------------------------------
class FanConnection:
    def __init__(self, tls: ssl.SSLSocket, addr):
        self.tls = tls
        self.addr = addr
        self.lock = threading.Lock()
        self.alive = True

    def send_packet(self, pkt: bytes):
        with self.lock:
            if self.alive:
                self.tls.sendall(pkt)

    def publish(self, topic: str, payload: bytes, qos: int = 0):
        self.send_packet(build_publish(topic, payload, qos))


CURRENT_FAN: FanConnection | None = None
FAN_LOCK = threading.Lock()


def get_fan() -> FanConnection | None:
    with FAN_LOCK:
        return CURRENT_FAN


def set_fan(conn: FanConnection | None):
    global CURRENT_FAN
    with FAN_LOCK:
        CURRENT_FAN = conn


def set_online(online: bool):
    with STATE_LOCK:
        STATE["online"] = online
        if online:
            STATE["connected_since"] = time.time()
            STATE["last_seen"] = time.time()


# --------------------------------------------------------------------------
# Frame build / parse
# --------------------------------------------------------------------------
def build_ctrl_frame(dp: int, typ: int, value, length: int) -> str:
    if typ in (0x00, 0x01, 0x04):
        val = bytes([int(value) & 0xFF])
    elif typ == 0x02:
        val = int(value).to_bytes(4, "big", signed=False)
    elif typ == 0x03:
        val = str(value).encode()[:length]
    else:
        val = int(value).to_bytes(length, "big")
    data = bytes([dp & 0xFF, typ & 0xFF]) + len(val).to_bytes(2, "big") + val
    body = bytes([0x55, 0xAA, 0x00, 0x06]) + len(data).to_bytes(2, "big") + data
    frame = body + bytes([sum(body) & 0xFF])
    return frame.hex().upper()


def parse_report_frame(hex_data: str):
    """Parse an uplink 55AA0307 DP report frame; return (dp, type, value) or None."""
    try:
        b = bytes.fromhex(hex_data)
    except ValueError:
        return None
    if len(b) < 8 or b[0:2] != b"\x55\xaa":
        return None
    ver, cmd = b[2], b[3]
    ln = int.from_bytes(b[4:6], "big")
    if len(b) < 6 + ln + 1:
        return None
    data = b[6 : 6 + ln]
    if ver != 0x03 or cmd != 0x07 or len(data) < 4:
        return None
    dp = data[0]
    typ = data[1]
    vlen = int.from_bytes(data[2:4], "big")
    val = data[4 : 4 + vlen]
    if typ in (0x00, 0x01, 0x04, 0x05):
        value = int.from_bytes(val, "big") if val else 0
    elif typ == 0x02:
        value = int.from_bytes(val, "big") if val else 0
    else:
        value = val.hex()
    # Special-case boolean-typed DPs that report as type 0x01/0x05 cleanly.
    if dp in (1, 5, 13, 15) and isinstance(value, int):
        value = 1 if value else 0
    return dp, typ, value


def send_downstream(frame_hex: str) -> str:
    fan = get_fan()
    if fan is None or not fan.alive:
        raise RuntimeError("fan offline")
    msg_id = str(time.time_ns())
    payload = {
        "payload": {"data": frame_hex, "id": msg_id},
        "msg_type": "prod_atr",
    }
    fan.publish(DOWN_TOPIC, json.dumps(payload, separators=(",", ":")).encode())
    return msg_id


def send_reply(seq_id: str):
    fan = get_fan()
    if fan is None or not fan.alive:
        return
    payload = {
        "payload": {"id": seq_id, "message": "success"},
        "msg_type": "prod_atr_reply",
    }
    fan.publish(DOWN_TOPIC, json.dumps(payload, separators=(",", ":")).encode())


def execute_commands(commands: list[dict]) -> list[dict]:
    """Validate and publish a batch of {name, value} commands; wait briefly for reports."""
    built: list[tuple[int, int, str]] = []
    for cmd in commands:
        name = cmd.get("name")
        if name not in PROP_CMD:
            raise ValueError(f"unsupported property {name!r}")
        dp, typ, length = PROP_CMD[name]
        value = cmd.get("value")
        if value is None:
            raise ValueError(f"missing value for {name}")
        if name == "working_Mode":
            value = int(value)
            if not 0 <= value <= 3:
                raise ValueError("working_Mode out of range (0-3)")
        elif name == "wind_Speed":
            value = int(value)
            if not 1 <= value <= 5:
                raise ValueError("wind_Speed out of range (1-5)")
        elif name == "countDown":
            value = int(value)
            if not 0 <= value <= 12:
                raise ValueError("countDown out of range (0-12)")
        else:
            value = 1 if int(value) else 0
        frame = build_ctrl_frame(dp, typ, value, length)
        built.append((dp, int(value), frame))

    fan = get_fan()
    if fan is None or not fan.alive:
        raise RuntimeError("fan offline")

    sent_ids = []
    for dp, expected, frame in built:
        sent_ids.append(send_downstream(frame))

    # Wait (max ~1.5 s) for the MCU to report the new values.
    deadline = time.time() + 1.5
    pending = list(built)
    while pending and time.time() < deadline:
        pending = [
            (dp, expected, frame)
            for (dp, expected, frame) in pending
            if prop_value(dp) != expected
        ]
        if pending:
            time.sleep(0.05)
    return [{"ids": sent_ids, "confirmed": len(pending) == 0}]


# --------------------------------------------------------------------------
# MQTT connection handler
# --------------------------------------------------------------------------
def handle_fan(conn: socket.socket, addr):
    log("fan TCP accept", addr)
    try:
        tls = ctx.wrap_socket(conn, server_side=True)
    except ssl.SSLError as e:
        log("fan TLS handshake FAILED", addr, repr(e))
        conn.close()
        return
    log("fan TLS OK", addr, tls.version(), tls.cipher()[0])

    fc = FanConnection(tls, addr)
    old = get_fan()
    if old is not None:
        old.alive = False
        try:
            old.tls.close()
        except Exception:
            pass
    set_fan(fc)
    tls.settimeout(None)

    r = Reader()
    try:
        while True:
            try:
                data = tls.recv(65536)
            except (ssl.SSLError, OSError) as e:
                log("fan recv error", addr, repr(e))
                break
            if not data:
                log("fan EOF/close", addr)
                break
            r.feed(data)
            while True:
                pkt = r.packet()
                if pkt is None:
                    break
                first, body = pkt
                ptype = first >> 4
                flags = first & 0xF
                if ptype == 1:  # CONNECT
                    off = 0
                    _proto, off = rd_str(body, off)
                    _level = body[off]
                    cflags = body[off + 1]
                    keepalive = struct.unpack_from(">H", body, off + 2)[0]
                    off += 4
                    cid, off = rd_str(body, off)
                    user = None
                    if cflags & 0x80:
                        user, off = rd_str(body, off)
                    set_online(True)
                    fc.send_packet(b"\x20\x02\x00\x00")
                    log(
                        f"MQTT CONNECT cid={cid[:16]}... user={user!r} ka={keepalive} -> CONNACK"
                    )
                elif ptype == 8:  # SUBSCRIBE
                    pid = struct.unpack_from(">H", body, 0)[0]
                    off = 2
                    topics = []
                    grants = b""
                    while off < len(body):
                        t, off = rd_str(body, off)
                        q = body[off]
                        off += 1
                        topics.append(t)
                        grants += bytes([q])
                    fc.send_packet(
                        b"\x90"
                        + enc_len(2 + len(grants))
                        + struct.pack(">H", pid)
                        + grants
                    )
                    log("SUBSCRIBE", topics, "-> SUBACK")
                elif ptype == 3:  # PUBLISH
                    qos = (flags >> 1) & 3
                    topic, off = rd_str(body, 0)
                    pid = None
                    if qos:
                        pid = struct.unpack_from(">H", body, off)[0]
                        off += 2
                    payload = body[off:]
                    if qos == 1:
                        fc.send_packet(b"\x40\x02" + struct.pack(">H", pid))
                    try:
                        msg = json.loads(payload.decode())
                    except Exception:
                        log("PUBLISH unparsable", topic, payload[:120])
                        continue
                    mtype = msg.get("msg_type")
                    if mtype == "ota_dev_info":
                        info = msg.get("payload", {})
                        with STATE_LOCK:
                            STATE["version"] = info.get("version")
                            STATE["mac"] = info.get("mac")
                        log("OTA info", info)
                    elif mtype == "prod_atr":
                        pl = msg.get("payload", {})
                        parsed = parse_report_frame(pl.get("data", ""))
                        if parsed is not None:
                            dp, typ, value = parsed
                            update_dp(dp, typ, value)
                            log(
                                f"report dp={dp} prop={DP_TO_PROP.get(dp, '-')} value={value}"
                            )
                        if pl.get("id") is not None:
                            send_reply(str(pl["id"]))
                    else:
                        log(
                            "PUBLISH",
                            topic,
                            mtype,
                            payload[:1200].decode("utf-8", "replace"),
                        )
                elif ptype == 10:  # UNSUBSCRIBE
                    pid = struct.unpack_from(">H", body, 0)[0]
                    fc.send_packet(b"\xb0\x02" + struct.pack(">H", pid))
                elif ptype == 12:  # PINGREQ
                    fc.send_packet(b"\xd0\x00")
                elif ptype == 14:  # DISCONNECT
                    log("DISCONNECT from fan")
                    break
                elif ptype == 4:  # PUBACK
                    log("PUBACK", struct.unpack_from(">H", body, 0)[0] if len(body) >= 2 else None)
                elif ptype in (5, 6, 7):
                    pass  # acks
                else:
                    log("MQTT unknown type", ptype, body[:80].hex())
    finally:
        fc.alive = False
        if get_fan() is fc:
            set_fan(None)
            set_online(False)
        try:
            tls.close()
        except Exception:
            pass
        log("fan connection closed", addr)


# --------------------------------------------------------------------------
# HTTP API
# --------------------------------------------------------------------------
class ApiHandler(BaseHTTPRequestHandler):
    server_version = "MarsGateLocal/1.0"

    def log_message(self, fmt, *args):  # compact logs
        log("HTTP", self.address_string(), fmt % args)

    def _send(self, code: int, obj):
        body = json.dumps(obj, separators=(",", ":")).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            return self._send(200, {"ok": True})
        if self.path in ("/state", "/properties"):
            return self._send(200, state_snapshot())
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path == "/ota/push" or self.path.startswith("/ota/push?"):
            try:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length)
                json.loads(raw.decode())  # validate before publishing
                query = parse_qs(urlsplit(self.path).query)
                qos = 0 if query.get("qos", ["1"])[0] == "0" else 1
                topic = DOWN_TOPIC if query.get("topic", [""])[0] == "down" else OTA_UPGRADE_TOPIC
                fan = get_fan()
                if fan is None or not fan.alive:
                    raise RuntimeError("fan offline")
                fan.publish(topic, raw, qos=qos)
                log(f"OTA PUSH qos={qos}", topic, raw[:400].decode("utf-8", "replace"))
                return self._send(
                    200, {"ok": True, "topic": topic, "bytes": len(raw)}
                )
            except ValueError as err:
                return self._send(400, {"ok": False, "error": str(err)})
            except RuntimeError as err:
                return self._send(503, {"ok": False, "error": str(err)})
            except Exception as err:  # noqa: BLE001
                log("ota push error", repr(err))
                return self._send(500, {"ok": False, "error": repr(err)})
        if self.path != "/command":
            return self._send(404, {"error": "not found"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode() or "{}")
            commands = body.get("commands")
            if commands is None and "name" in body:
                commands = [{"name": body["name"], "value": body.get("value")}]
            if not isinstance(commands, list):
                raise ValueError("expected {'commands': [...]}")
            result = execute_commands(commands)
            return self._send(200, {"ok": True, "commands": commands, "result": result})
        except ValueError as err:
            return self._send(400, {"ok": False, "error": str(err)})
        except RuntimeError as err:
            return self._send(503, {"ok": False, "error": str(err)})
        except Exception as err:  # noqa: BLE001
            log("command error", repr(err))
            return self._send(500, {"ok": False, "error": repr(err)})


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
ctx.minimum_version = ssl.TLSVersion.TLSv1_2
ctx.maximum_version = ssl.TLSVersion.TLSv1_2
ctx.load_cert_chain(
    os.path.join(CONFIG, "leaf.crt"), os.path.join(CONFIG, "leaf.key")
)
try:
    ctx.set_ciphers(
        "ECDHE-RSA-AES256-GCM-SHA384:ECDHE-RSA-AES128-GCM-SHA256:"
        "ECDHE-RSA-AES256-SHA384:ECDHE-RSA-AES128-SHA256"
    )
except Exception as e:  # noqa: BLE001
    log("cipher set failed", e)


def serve_http():
    httpd = ThreadingHTTPServer((HTTP_BIND, HTTP_PORT), ApiHandler)
    log(f"HTTP API listening on {HTTP_BIND}:{HTTP_PORT}")
    httpd.serve_forever()


def main():
    threading.Thread(target=serve_http, daemon=True).start()
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", MQTT_PORT))
    srv.listen(16)
    log(f"marsgate-local MQTT(TLS) listening on :{MQTT_PORT}")
    while True:
        conn, addr = srv.accept()
        threading.Thread(target=handle_fan, args=(conn, addr), daemon=True).start()


if __name__ == "__main__":
    main()
