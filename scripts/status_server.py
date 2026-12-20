#!/usr/bin/env python3
"""
Lightweight HTTP server exposing Problem Statement 2 scripts as web routes:
  - /health             -> Live app_health_checker.py check (HTML; ?format=json for JSON)
  - /logs               -> Live log_analyzer.py report (HTML; ?format=json for JSON)
  - /logs?source=sample -> Report against scripts/sample_access.log
  - /favicon.ico        -> 204 No Content

All incoming requests are appended in Apache/Nginx Common Log Format so /logs
reflects real traffic as well as optional sample data. Uses Python stdlib only.
"""

import html
import json
import os
import sys
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

import app_health_checker  # noqa: E402
import log_analyzer  # noqa: E402

HOST = os.environ.get("STATUS_BIND_HOST", "0.0.0.0")
PORT = int(os.environ.get("STATUS_PORT", "8080"))
TARGET_URL = os.environ.get("HEALTH_TARGET_URL", "http://127.0.0.1:4499/")
ACCESS_LOG = Path(os.environ.get("ACCESS_LOG_PATH", "/tmp/wisecow-access.log"))
SAMPLE_LOG = SCRIPT_DIR / "sample_access.log"
TOP_N = int(os.environ.get("LOG_TOP_N", "5"))

_LOG_LOCK = threading.Lock()

PAGE_STYLE = """
body { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; margin: 2rem; background: #0f172a; color: #e2e8f0; }
a { color: #38bdf8; margin-right: 1rem; text-decoration: none; }
a:hover { text-decoration: underline; }
.card { background: #1e293b; border-radius: 8px; padding: 1.25rem; margin-top: 1rem; border: 1px solid #334155; }
.up { color: #4ade80; font-weight: bold; }
.down { color: #f87171; font-weight: bold; }
table { border-collapse: collapse; width: 100%; margin-top: 0.5rem; }
th, td { text-align: left; padding: 0.35rem 0.6rem; border-bottom: 1px solid #334155; }
"""


def _write_access_log(client_ip: str, method: str, path: str, status: int, size: int) -> None:
    ts = datetime.now(timezone.utc).strftime("%d/%b/%Y:%H:%M:%S +0000")
    safe_path = path.replace('"', "%22").replace("\n", "").replace("\r", "")
    line = f'{client_ip} - - [{ts}] "{method} {safe_path} HTTP/1.1" {status} {size}\n'
    with _LOG_LOCK:
        ACCESS_LOG.parent.mkdir(parents=True, exist_ok=True)
        with ACCESS_LOG.open("a", encoding="utf-8") as fh:
            fh.write(line)


def _nav() -> str:
    return (
        '<nav>'
        '<a href="/">Wisecow</a>'
        '<a href="/health">/health</a>'
        '<a href="/health?format=json">/health (JSON)</a>'
        '<a href="/logs">/logs (live)</a>'
        '<a href="/logs?source=sample">/logs (sample)</a>'
        '<a href="/logs?format=json">/logs (JSON)</a>'
        '</nav>'
    )


def _render_html(title: str, body: str) -> bytes:
    doc = (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<title>{html.escape(title)}</title><style>{PAGE_STYLE}</style></head>"
        f"<body><h2>{html.escape(title)}</h2>{_nav()}{body}</body></html>"
    )
    return doc.encode("utf-8")


def _render_rows(items: list[tuple]) -> str:
    if not items:
        return "<tr><td colspan='2'>None</td></tr>"
    return "".join(
        f"<tr><td>{html.escape(str(k))}</td><td>{html.escape(str(v))}</td></tr>"
        for k, v in items
    )


class StatusHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return

    def _send(self, status: int, content_type: str, payload: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(payload)
        client_ip = self.headers.get("X-Real-IP") or self.client_address[0]
        _write_access_log(client_ip, self.command, self.path, status, len(payload))

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        wants_json = query.get("format", [""])[0].lower() == "json"

        if parsed.path == "/favicon.ico":
            self._send(204, "image/x-icon", b"")
            return

        if parsed.path == "/health":
            if urlparse(TARGET_URL).scheme not in ("http", "https"):
                payload = json.dumps({"error": "Invalid HEALTH_TARGET_URL scheme"}).encode()
                self._send(500, "application/json", payload)
                return

            result = app_health_checker.check_url(TARGET_URL, timeout=3.0, insecure=True)
            http_status = 200 if result["status"] == "UP" else 503

            if wants_json:
                self._send(http_status, "application/json", json.dumps(result, indent=2).encode())
                return

            cls = "up" if result["status"] == "UP" else "down"
            code = result["http_code"] if result["http_code"] is not None else "N/A"
            body = (
                "<div class='card'>"
                f"<p>Status: <span class='{cls}'>{html.escape(result['status'])}</span></p>"
                f"<p>Target: {html.escape(result['url'])}</p>"
                f"<p>HTTP Code: {html.escape(str(code))}</p>"
                f"<p>Latency: {html.escape(str(result['latency_ms']))} ms</p>"
                f"<p>Detail: {html.escape(result['detail'])}</p>"
                f"<p>Checked (UTC): {html.escape(result['timestamp'])}</p>"
                "</div>"
            )
            self._send(http_status, "text/html; charset=utf-8", _render_html("Wisecow Health Checker", body))
            return

        if parsed.path == "/logs":
            use_sample = query.get("source", [""])[0].lower() == "sample"
            target_log = SAMPLE_LOG if use_sample or not ACCESS_LOG.is_file() else ACCESS_LOG

            try:
                raw_report = log_analyzer.analyze_log(target_log, top_n=TOP_N)
            except FileNotFoundError as exc:
                self._send(404, "application/json", json.dumps({"error": str(exc)}).encode())
                return

            report = {
                **raw_report,
                "status_counts": {str(k): v for k, v in sorted(raw_report["status_counts"].items())},
                "source": "sample" if target_log == SAMPLE_LOG else "live",
            }
            if wants_json:
                self._send(200, "application/json", json.dumps(report, indent=2).encode())
                return

            recent_lines = [
                ln.rstrip("\r\n")
                for ln in target_log.read_text(encoding="utf-8", errors="replace").splitlines()[-20:]
                if ln.strip()
            ]
            raw_log_html = html.escape("\n".join(recent_lines)) if recent_lines else "No log entries yet."
            body = (
                "<div class='card'>"
                f"<p>Source: <strong>{html.escape(report['source'])}</strong> ({html.escape(report['file'])})</p>"
                f"<p>Total Valid Requests: <strong>{report['total_requests']}</strong> | "
                f"Malformed Lines: <strong>{report['malformed_lines']}</strong> | "
                f"404 Errors: <strong>{report['error_404_count']}</strong></p>"
                "</div>"
                "<div class='card'><h3>Status Code Distribution</h3><table>"
                "<tr><th>Code</th><th>Count</th></tr>"
                f"{_render_rows(list(report['status_counts'].items()))}</table></div>"
                "<div class='card'><h3>Most Requested Pages</h3><table>"
                "<tr><th>Path</th><th>Count</th></tr>"
                f"{_render_rows(report['top_paths'])}</table></div>"
                "<div class='card'><h3>Top Client IPs</h3><table>"
                "<tr><th>IP</th><th>Count</th></tr>"
                f"{_render_rows(report['top_ips'])}</table></div>"
                f"<div class='card'><h3>Recent Raw Logs (last 20 lines)</h3><pre>{raw_log_html}</pre></div>"
            )
            self._send(200, "text/html; charset=utf-8", _render_html("Wisecow Log Analyzer", body))
            return

        payload = json.dumps({"error": "Not found", "routes": ["/health", "/logs"]}).encode()
        self._send(404, "application/json", payload)


def main() -> int:
    server = ThreadingHTTPServer((HOST, PORT), StatusHandler)
    print(f"Status server listening on http://{HOST}:{PORT} (target={TARGET_URL}, log={ACCESS_LOG})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down status server.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
