#!/usr/bin/env python3
"""Optional wrong-MD5 pre-flight probe before the real OTA flash.

Serves a small dummy file with a deliberately wrong sign_val, using the same
manual /ota/push path and temporary fan-only port-80 redirect as the real flash.
Expected on a stock 1.0.8 fan:
  - HTTP GET for /dummy/01.bin and full 3840-byte download
  - OTA progress messages, then ota_dev_info step=-3 desc="check fail"
  - fan stays online on version 1.0.8 (never reboots)

This verifies the schema, DNS/broker route, HTTP download and MD5 validation
without writing firmware. Always removes the temporary iptables rule.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DUMMY = b"openbeken-wrong-md5-preflight\n" * 128  # 3840 bytes
DUMMY_PATH = "/dummy/01.bin"
WRONG_MD5 = "0" * 32


def log(msg: str):
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}", flush=True)


def build_handler(events: list):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            pass

        def do_GET(self):
            log(
                f"HTTP GET {self.path} from {self.client_address[0]} "
                f"headers={dict(self.headers)}"
            )
            events.append(("GET", self.path))
            if self.path != DUMMY_PATH:
                body = b"not found\n"
                self.send_response(404)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(DUMMY)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(DUMMY)
            self.wfile.flush()
            events.append(("SERVED", len(DUMMY)))
            log(f"HTTP served {len(DUMMY)} bytes")

        def do_HEAD(self):
            log(f"HTTP HEAD {self.path} from {self.client_address[0]}")
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(DUMMY)))
            self.send_header("Connection", "close")
            self.end_headers()

    return Handler


def iptables(mode: str, action: str, *args):
    if mode == "docker":
        cmd = [
            "docker",
            "run",
            "--rm",
            "--network",
            "host",
            "--cap-add",
            "NET_ADMIN",
            "--cap-add",
            "NET_RAW",
            "nicolaka/netshoot",
            "iptables",
            "-t",
            "nat",
            action,
            *args,
        ]
    else:
        cmd = ["iptables", "-t", "nat", action, *args]
    r = subprocess.run(cmd, capture_output=True, text=True)
    log(
        f"iptables {action} {' '.join(args)} -> rc={r.returncode} "
        f"{r.stdout.strip()} {r.stderr.strip()}"
    )
    return r.returncode, r.stdout


def get_state(broker_url: str):
    try:
        with urllib.request.urlopen(broker_url.rstrip("/") + "/state", timeout=2) as r:
            return json.load(r)
    except Exception:  # noqa: BLE001
        return {}


def broker_logs(container: str):
    if not container:
        return ""
    try:
        r = subprocess.run(
            ["docker", "logs", "--tail", "120", container],
            capture_output=True,
            text=True,
        )
        return (r.stdout or "") + (r.stderr or "")
    except Exception:  # noqa: BLE001
        return ""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--fan-ip", required=True)
    ap.add_argument("--host-ip", required=True)
    ap.add_argument("--http-port", type=int, default=18080)
    ap.add_argument("--broker-url", default="http://127.0.0.1:45633")
    ap.add_argument("--broker-container", default="marsgate-local")
    ap.add_argument("--wait", type=int, default=25)
    ap.add_argument("--skip-iptables", action="store_true")
    ap.add_argument(
        "--iptables-mode", choices=("docker", "direct"), default="docker"
    )
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    payload = {
        "msg_type": "ota_dev_upgrade",
        "payload": {
            "url": f"http://{args.host_ip}{DUMMY_PATH}",
            "version": "1.0.9",
            "sign_val": WRONG_MD5,
            "sign_method": "MD5",
            "size": len(DUMMY),
            "id": "t4md5test",
        },
    }
    raw = json.dumps(payload, separators=(",", ":")).encode()
    redirect_rule = [
        "-s",
        args.fan_ip,
        "-p",
        "tcp",
        "--dport",
        "80",
        "-j",
        "REDIRECT",
        "--to-ports",
        str(args.http_port),
    ]
    use_redirect = args.http_port != 80 and not args.skip_iptables

    log(f"payload ({len(raw)} bytes): {raw.decode()}")
    log(f"HTTP server: 0.0.0.0:{args.http_port} path={DUMMY_PATH}")
    if use_redirect:
        log(
            "redirect rule: iptables -t nat -I PREROUTING 1 "
            f"{' '.join(redirect_rule)} ({args.iptables_mode})"
        )
    else:
        log("no redirect rule (port 80 or --skip-iptables)")
    if args.dry_run:
        log("dry-run: not contacting broker or changing iptables")
        return 0

    s = get_state(args.broker_url)
    log(f"fan online={s.get('online')} version={s.get('version')}")
    if not s.get("online"):
        log("ABORT: fan not online on the fake broker")
        return 2

    events = []
    server = ThreadingHTTPServer(
        ("0.0.0.0", args.http_port), build_handler(events)
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()

    added = False
    try:
        if use_redirect:
            rc, _ = iptables(
                args.iptables_mode, "-I", "PREROUTING", "1", *redirect_rule
            )
            if rc != 0:
                log("ABORT: could not add iptables redirect")
                return 3
            added = True

        req = urllib.request.Request(
            args.broker_url.rstrip("/") + "/ota/push",
            data=raw,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        log("push: " + urllib.request.urlopen(req, timeout=5).read().decode())

        offline_seen = False
        deadline = time.time() + args.wait
        while time.time() < deadline:
            time.sleep(0.5)
            if not get_state(args.broker_url).get("online"):
                offline_seen = True

        st = get_state(args.broker_url)
        served = any(e[0] == "SERVED" for e in events)
        log(
            f"after wait: online={st.get('online')} version={st.get('version')} "
            f"offline_seen={offline_seen} served={served}"
        )
        log(f"http hits: {[e[1] for e in events if e[0] == 'GET']}")
        logs = broker_logs(args.broker_container)
        if logs:
            log("--- broker log (filtered) ---")
            keys = (
                "OTA PUSH",
                "ota_dev_upgrade_reply",
                "OTA info",
                "PUBLISH",
                "TLS OK",
                "MQTT CONNECT",
                "SUBSCRIBE",
                "recv error",
                "connection closed",
            )
            for line in logs.splitlines():
                if any(k in line for k in keys):
                    print(line, flush=True)
        return 0 if served and st.get("online") and not offline_seen else 1
    finally:
        if added:
            iptables(args.iptables_mode, "-D", "PREROUTING", *redirect_rule)
        if use_redirect:
            rc, out = iptables(args.iptables_mode, "-S", "PREROUTING")
            if rc == 0:
                log("PREROUTING after cleanup:\n" + out.strip())
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    sys.exit(main())
