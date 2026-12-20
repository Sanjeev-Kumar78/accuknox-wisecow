#!/usr/bin/env python3
"""
Application Health Checker (AccuKnox Problem Statement 2 - Objective 4).

Checks one or more HTTP/HTTPS application URLs by evaluating HTTP status codes
and reports whether each application is UP (2xx/3xx) or DOWN (4xx/5xx, timeout,
or connection failure).
"""

import argparse
import ssl
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


def check_url(url: str, timeout: float = 5.0, insecure: bool = False) -> dict:
    context = None
    if insecure and url.lower().startswith("https://"):
        context = ssl._create_unverified_context()

    request = urllib.request.Request(
        url,
        method="GET",
        headers={"User-Agent": "wisecow-health-checker/1.0"},
    )
    start = time.monotonic()
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    try:
        with urllib.request.urlopen(request, timeout=timeout, context=context) as resp:
            status_code = resp.getcode()
            latency_ms = (time.monotonic() - start) * 1000.0
            is_up = 200 <= status_code < 400
            return {
                "timestamp": timestamp,
                "url": url,
                "status": "UP" if is_up else "DOWN",
                "http_code": status_code,
                "latency_ms": round(latency_ms, 1),
                "detail": "OK" if is_up else f"Unexpected HTTP {status_code}",
            }
    except urllib.error.HTTPError as exc:
        latency_ms = (time.monotonic() - start) * 1000.0
        return {
            "timestamp": timestamp,
            "url": url,
            "status": "DOWN",
            "http_code": exc.code,
            "latency_ms": round(latency_ms, 1),
            "detail": f"HTTP Error: {exc.reason}",
        }
    except Exception as exc:
        latency_ms = (time.monotonic() - start) * 1000.0
        return {
            "timestamp": timestamp,
            "url": url,
            "status": "DOWN",
            "http_code": None,
            "latency_ms": round(latency_ms, 1),
            "detail": str(exc),
        }


def format_result(result: dict) -> str:
    code = result["http_code"] if result["http_code"] is not None else "N/A"
    return (
        f"[{result['timestamp']}] {result['status']:<4} | "
        f"HTTP {code:<3} | {result['latency_ms']:>6.1f} ms | "
        f"{result['url']} ({result['detail']})"
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Check application uptime using HTTP status codes."
    )
    parser.add_argument("urls", nargs="+", help="One or more HTTP/HTTPS URLs to check.")
    parser.add_argument(
        "-t", "--timeout", type=float, default=5.0, help="Request timeout in seconds (default: 5)."
    )
    parser.add_argument(
        "-k", "--insecure", action="store_true", help="Skip TLS certificate verification."
    )
    parser.add_argument(
        "-i", "--interval", type=float, default=0.0,
        help="Repeat checks every N seconds (0 = single run).",
    )
    parser.add_argument(
        "-l", "--log-file", type=Path, default=None, help="Optional file to append results to."
    )
    args = parser.parse_args()

    exit_code = 0
    try:
        while True:
            all_up = True
            for url in args.urls:
                result = check_url(url, timeout=args.timeout, insecure=args.insecure)
                line = format_result(result)
                print(line)
                if args.log_file:
                    with args.log_file.open("a", encoding="utf-8") as fh:
                        fh.write(line + "\n")
                if result["status"] != "UP":
                    all_up = False

            exit_code = 0 if all_up else 1
            if args.interval <= 0:
                break
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\nStopped health checks.")

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
