#!/usr/bin/env python3
"""Find OpenBeken devices answering HTTP on port 80 in a LAN CIDR.

Read-only scan: connects to each address, sends GET / and looks for
"OpenBeken" / "OpenBK" in the response. Example:
    python3 scripts/find-openbeken.py --network 192.0.2.0/24
"""
from __future__ import annotations

import argparse
import asyncio
import ipaddress


async def probe(ip: str, port: int, timeout: float):
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(ip, port), timeout=timeout
        )
        writer.write(
            f"GET / HTTP/1.1\r\nHost: {ip}\r\nConnection: close\r\n\r\n".encode()
        )
        await writer.drain()
        data = await asyncio.wait_for(reader.read(4096), timeout=timeout * 2)
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        text = data.decode("latin1", "ignore")
        if "openbeken" in text.lower() or "openbk" in text.lower():
            title = ""
            lower = text.lower()
            if "<title>" in lower and "</title>" in lower:
                start = lower.index("<title>") + len("<title>")
                title = text[start : lower.index("</title>")].strip()
            return ip, title
    except Exception:
        return None


async def main_async(network: str, port: int, timeout: float, concurrency: int):
    hosts = [str(ip) for ip in ipaddress.ip_network(network, strict=False).hosts()]
    sem = asyncio.Semaphore(concurrency)

    async def limited(ip: str):
        async with sem:
            return await probe(ip, port, timeout)

    results = await asyncio.gather(*(limited(ip) for ip in hosts))
    hits = [r for r in results if r]
    if not hits:
        print("no OpenBeken web interface found")
        return 1
    for ip, title in hits:
        print(f"FOUND {ip} title={title!r}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--network", required=True, help="CIDR, e.g. 192.0.2.0/24")
    ap.add_argument("--port", type=int, default=80)
    ap.add_argument("--timeout", type=float, default=0.5)
    ap.add_argument("--concurrency", type=int, default=100)
    args = ap.parse_args()
    return asyncio.run(
        main_async(args.network, args.port, args.timeout, args.concurrency)
    )


if __name__ == "__main__":
    raise SystemExit(main())
