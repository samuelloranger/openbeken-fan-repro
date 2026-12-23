#!/usr/bin/env python3
"""Flash OpenBeken over the stock OTA path using the fake MarsGate cloud.

What it does, matching the verified workflow:
  1. serves the .rbl on a local HTTP server (default port 18080)
  2. temporarily redirects only --fan-ip TCP/80 -> --http-port with iptables
  3. POSTs an ota_dev_upgrade message to the fake broker's /ota/push API
  4. watches for the fan HTTP GET, full download, disconnect/reboot
  5. always removes the temporary NAT rule in a finally block

The OTA URL has no explicit port (http://<host-ip>/<file>): that is the path
verified against the stock firmware. Use --dry-run to print the payload and rule
without touching the network.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PINNED = {
    "OpenBK7238_1.18.329.rbl": {
        "size": 509904,
        "md5": "e9f2b1ba32d5b7ab0c5bd90de80d8d97",
        "sha256": "9c6aa15fa9a7bbdbd52b25f283293c24402753e77a1c544bf260f9bbed71d0b9",
    }
}


def log(msg: str):
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}", flush=True)


def build_handler(data: bytes, url_path: str, events: list):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            pass

        def do_GET(self):
            log(
                f"HTTP GET {self.path} from {self.client_address[0]} "
                f"headers={dict(self.headers)}"
            )
            events.append(("GET", self.path, self.client_address[0]))
            if self.path != url_path:
                body = b"not found\n"
                self.send_response(404)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)
                return
            sent = 0
            try:
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Connection", "close")
                self.end_headers()
                chunk = 16384
                while sent < len(data):
                    part = data[sent : sent + chunk]
                    self.wfile.write(part)
                    sent += len(part)
                self.wfile.flush()
                events.append(("SERVED", sent))
                log(f"HTTP served {sent}/{len(data)} bytes")
            except Exception as err:  # noqa: BLE001
                events.append(("SERVE_ERR", repr(err)))
                log(f"HTTP serve error after {sent}/{len(data)} bytes: {err!r}")

        def do_HEAD(self):
            log(f"HTTP HEAD {self.path} from {self.client_address[0]}")
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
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


def list_prerouting(mode: str):
    rc, out = iptables(mode, "-S", "PREROUTING")
    if rc == 0:
        log("PREROUTING after cleanup:\n" + out.strip())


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
            ["docker", "logs", "--tail", "200", container],
            capture_output=True,
            text=True,
        )
        return (r.stdout or "") + (r.stderr or "")
    except Exception:  # noqa: BLE001
        return ""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--fan-ip", required=True, help="stock fan LAN IP (e.g. 192.0.2.10)")
    ap.add_argument(
        "--host-ip",
        required=True,
        help="LAN IP of the host running the fake broker and HTTP server",
    )
    ap.add_argument("--rbl", required=True, help="path to OpenBK7238_*.rbl")
    ap.add_argument("--http-port", type=int, default=18080)
    ap.add_argument("--broker-url", default="http://127.0.0.1:45633")
    ap.add_argument(
        "--broker-container",
        default="marsgate-local",
        help="container name for log tailing; pass '' to disable",
    )
    ap.add_argument("--expect-version", default="1.0.8")
    ap.add_argument("--new-version", default="1.0.9")
    ap.add_argument("--push-id", default="ota-flash")
    ap.add_argument("--timeout", type=int, default=150)
    ap.add_argument("--skip-iptables", action="store_true")
    ap.add_argument(
        "--iptables-mode", choices=("docker", "direct"), default="docker"
    )
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    data = open(args.rbl, "rb").read()
    base = os.path.basename(args.rbl)
    md5 = hashlib.md5(data).hexdigest()
    sha256 = hashlib.sha256(data).hexdigest()
    size = len(data)
    log(f"RBL {base}: size={size} md5={md5} sha256={sha256}")
    if base in PINNED:
        pin = PINNED[base]
        if (size, md5, sha256) != (pin["size"], pin["md5"], pin["sha256"]):
            log("ABORT: RBL does not match the pinned release hashes")
            return 2
        log("RBL matches pinned release hashes")
    else:
        log("unpinned RBL filename; using computed MD5/size (no known-good hash check)")

    url_path = "/" + urllib.parse.quote(base)
    payload = {
        "msg_type": "ota_dev_upgrade",
        "payload": {
            "url": f"http://{args.host_ip}{url_path}",
            "version": args.new_version,
            "sign_val": md5,
            "sign_method": "MD5",
            "size": size,
            "id": args.push_id,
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
    log(f"HTTP server: 0.0.0.0:{args.http_port} path={url_path}")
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
    log(f"fan before: online={s.get('online')} version={s.get('version')}")
    if not s.get("online"):
        log("ABORT: fan not online on the fake broker")
        return 3
    if args.expect_version and s.get("version") != args.expect_version:
        log(
            f"ABORT: expected stock version {args.expect_version}, "
            f"saw {s.get('version')!r} (override with --expect-version)"
        )
        return 3

    events = []
    server = ThreadingHTTPServer(
        ("0.0.0.0", args.http_port), build_handler(data, url_path, events)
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
                return 4
            added = True

        req = urllib.request.Request(
            args.broker_url.rstrip("/") + "/ota/push",
            data=raw,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        log("push: " + urllib.request.urlopen(req, timeout=5).read().decode())

        t_push = time.time()
        deadline = t_push + args.timeout
        got_get = served = False
        offline_at = None
        last_online = True
        rule_removed = False
        online_after_offline = False

        while time.time() < deadline:
            time.sleep(0.5)
            st = get_state(args.broker_url)
            online = bool(st.get("online"))
            if online != last_online:
                log(
                    f"state transition online {last_online} -> {online} "
                    f"version={st.get('version')}"
                )
                last_online = online
                if not online and offline_at is None:
                    offline_at = time.time()
                if online and offline_at is not None:
                    online_after_offline = True

            if not got_get and any(e[0] == "GET" for e in events):
                got_get = True
            if any(e[0] == "SERVED" for e in events):
                served = True

            if added and not rule_removed and served and (
                (offline_at is not None and time.time() - offline_at > 3)
                or time.time() - t_push > 45
            ):
                iptables(args.iptables_mode, "-D", "PREROUTING", *redirect_rule)
                added = False
                rule_removed = True
                log("redirect removed after download")

            if online_after_offline and st.get("version") == args.expect_version:
                log("fan reconnected on stock version; stopping wait")
                break
            if served and st.get("version") == args.new_version:
                log(
                    f"fan reported target version {args.new_version}; "
                    "download complete, OpenBeken boot/AP should follow"
                )
                break
            if served and offline_at is not None and time.time() - offline_at > 60:
                log("fan stayed offline 60s after download; likely booted OpenBeken")
                break
            if not got_get and time.time() - t_push > 30:
                log("no HTTP GET within 30s")
                break

        log(
            f"summary: got_get={got_get} served={served} "
            f"offline_at={offline_at} online_after_offline={online_after_offline}"
        )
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
                "fan TCP",
                "PUBACK",
                "report dp=",
            )
            for line in logs.splitlines():
                if any(k in line for k in keys):
                    print(line, flush=True)
        st = get_state(args.broker_url)
        log(f"fan after: online={st.get('online')} version={st.get('version')}")
        return 0 if (got_get and served) else 1
    finally:
        if added:
            iptables(args.iptables_mode, "-D", "PREROUTING", *redirect_rule)
        if use_redirect:
            list_prerouting(args.iptables_mode)
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    sys.exit(main())
