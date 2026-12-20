#!/usr/bin/env python3
"""
Web Server Log File Analyzer (AccuKnox Problem Statement 2 - Objective 3).

Parses Apache / Nginx Common or Combined access logs and outputs a summarized
report covering total requests, HTTP 404 errors, status code distribution,
most requested pages, and client IP addresses with the highest request counts.
"""

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

LOG_PATTERN = re.compile(
    r'^(?P<ip>\S+)\s+\S+\s+\S+\s+\[(?P<timestamp>[^\]]+)\]\s+'
    r'"(?P<method>\S+)\s+(?P<path>\S+)\s+(?P<protocol>[^"]+)"\s+'
    r'(?P<status>\d{3})\s+(?P<size>\S+)'
)


def analyze_log(log_path: Path, top_n: int = 5) -> dict:
    if not log_path.is_file():
        raise FileNotFoundError(f"Log file not found: {log_path}")

    total_requests = 0
    malformed_lines = 0
    status_counts: Counter[int] = Counter()
    path_counts: Counter[str] = Counter()
    ip_counts: Counter[str] = Counter()
    not_found_paths: Counter[str] = Counter()

    with log_path.open("r", encoding="utf-8", errors="replace") as fh:
        for raw_line in fh:
            line = raw_line.strip()
            if not line:
                continue
            match = LOG_PATTERN.match(line)
            if not match:
                malformed_lines += 1
                continue

            total_requests += 1
            ip = match.group("ip")
            path = match.group("path")
            status = int(match.group("status"))

            status_counts[status] += 1
            path_counts[path] += 1
            ip_counts[ip] += 1
            if status == 404:
                not_found_paths[path] += 1

    return {
        "file": str(log_path),
        "total_requests": total_requests,
        "malformed_lines": malformed_lines,
        "status_counts": status_counts,
        "error_404_count": status_counts.get(404, 0),
        "top_paths": path_counts.most_common(top_n),
        "top_ips": ip_counts.most_common(top_n),
        "top_404_paths": not_found_paths.most_common(top_n),
    }


def print_report(report: dict) -> None:
    print(f"=== Log Analysis Report: {report['file']} ===")
    print(f"Total Valid Requests : {report['total_requests']}")
    print(f"Malformed Lines      : {report['malformed_lines']}")
    print(f"Total 404 Errors     : {report['error_404_count']}")

    print("\nStatus Code Distribution:")
    for code, count in sorted(report["status_counts"].items()):
        print(f"  {code}: {count}")

    print("\nMost Requested Pages:")
    for path, count in report["top_paths"]:
        print(f"  {count:>5}  {path}")

    print("\nTop Client IP Addresses:")
    for ip, count in report["top_ips"]:
        print(f"  {count:>5}  {ip}")

    if report["top_404_paths"]:
        print("\nTop 404 Not Found Paths:")
        for path, count in report["top_404_paths"]:
            print(f"  {count:>5}  {path}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Analyze Apache/Nginx access logs for 404 errors, top pages, and top IPs."
    )
    parser.add_argument("log_file", type=Path, help="Path to the access log file.")
    parser.add_argument(
        "-n", "--top", type=int, default=5, help="Number of top entries to show (default: 5)."
    )
    args = parser.parse_args()

    try:
        report = analyze_log(args.log_file, top_n=args.top)
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print_report(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
