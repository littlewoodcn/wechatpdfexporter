#!/usr/bin/env python3
"""Open a URL in Safari and export the rendered page as a PDF."""

from __future__ import annotations

import argparse
import base64
import json
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from io import BytesIO
from pathlib import Path

from .utils import ensure_dir, slugify, stable_suffix


class SafariExportError(RuntimeError):
    """Raised when Safari export fails."""


def pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def http_json(method: str, url: str, payload: dict | None = None) -> dict:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(body)
        except json.JSONDecodeError as json_exc:
            raise SafariExportError(body or str(exc)) from json_exc
        raise SafariExportError(extract_error_message(parsed)) from exc
    except urllib.error.URLError as exc:
        raise SafariExportError(str(exc.reason)) from exc

    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        raise SafariExportError(f"WebDriver 返回了非 JSON 响应: {body[:400]}") from exc


def extract_error_message(payload: dict) -> str:
    value = payload.get("value")
    if isinstance(value, dict):
        error = value.get("error")
        message = value.get("message")
        if error and message:
            return f"{error}: {message}"
        if message:
            return str(message)
    return json.dumps(payload, ensure_ascii=False)


def derive_output_path(
    url: str,
    title: str = "",
    explicit_output: str | Path | None = None,
    output_dir: str | Path | None = None,
) -> Path:
    if explicit_output:
        path = Path(explicit_output).expanduser()
    else:
        target_dir = Path(output_dir).expanduser() if output_dir else Path("output/pdf")
        title_part = slugify(title or urllib.parse.urlparse(url).netloc or "page")[:48]
        path = target_dir / f"safari-{title_part}-{stable_suffix(url)}.pdf"
    ensure_dir(path.parent)
    return path


class SafariPDFExporter:
    def __init__(self, *, timeout: float, settle: float) -> None:
        self.timeout = timeout
        self.settle = settle
        self.port = pick_free_port()
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.proc: subprocess.Popen[str] | None = None
        self.session_id: str | None = None

    def start(self) -> None:
        try:
            self.proc = subprocess.Popen(
                ["safaridriver", "-p", str(self.port)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
        except FileNotFoundError as exc:
            raise SafariExportError("找不到 safaridriver，请确认 Safari 已安装。") from exc

        deadline = time.time() + self.timeout
        last_error = "safaridriver did not become ready"
        while time.time() < deadline:
            if self.proc.poll() is not None:
                stderr = ""
                if self.proc.stderr is not None:
                    stderr = self.proc.stderr.read().strip()
                raise SafariExportError(stderr or "safaridriver 启动失败")
            try:
                status = http_json("GET", f"{self.base_url}/status")
                ready = status.get("value", {}).get("ready")
                if ready is True:
                    return
            except SafariExportError as exc:
                last_error = str(exc)
            time.sleep(0.25)
        raise SafariExportError(last_error)

    def stop(self) -> None:
        if self.session_id is not None:
            try:
                http_json("DELETE", f"{self.base_url}/session/{self.session_id}")
            except SafariExportError:
                pass
            self.session_id = None
        if self.proc is not None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            self.proc = None

    def create_session(self) -> None:
        payload = {
            "capabilities": {
                "alwaysMatch": {
                    "browserName": "safari",
                    "acceptInsecureCerts": True,
                }
            }
        }
        response = http_json("POST", f"{self.base_url}/session", payload)
        value = response.get("value", {})
        session_id = value.get("sessionId") or response.get("sessionId")
        if not session_id:
            raise SafariExportError(f"Safari session 初始化失败: {response}")
        self.session_id = str(session_id)

    def navigate(self, url: str) -> None:
        self._request("POST", "/url", {"url": url})

    def execute(self, script: str, args: list | None = None):
        payload = {"script": script, "args": args or []}
        response = self._request("POST", "/execute/sync", payload)
        return response.get("value")

    def wait_for_page(self) -> None:
        deadline = time.time() + self.timeout
        while time.time() < deadline:
            state = self.execute("return document.readyState")
            if state == "complete":
                break
            time.sleep(0.5)
        else:
            raise SafariExportError("页面加载超时。")

        while time.time() < deadline:
            status = self.execute(
                """
                const fontsReady = !document.fonts || document.fonts.status === 'loaded';
                const imagesReady = Array.from(document.images || []).every((img) => img.complete);
                return { fontsReady, imagesReady };
                """
            )
            if isinstance(status, dict) and status.get("fontsReady") and status.get("imagesReady"):
                break
            time.sleep(0.5)
        time.sleep(self.settle)

    def get_page_title(self) -> str:
        title = self.execute("return document.title || '';")
        return title.strip() if isinstance(title, str) else ""

    def prepare_page_for_capture(self) -> None:
        self.execute(
            """
            if (!document.getElementById('__codex_capture_style__')) {
              const style = document.createElement('style');
              style.id = '__codex_capture_style__';
              style.textContent = `
                html { scroll-behavior: auto !important; }
                body { background: #fff !important; }
              `;
              document.head.appendChild(style);
            }
            Array.from(document.querySelectorAll('*')).forEach((el) => {
              const pos = getComputedStyle(el).position;
              if ((pos === 'fixed' || pos === 'sticky') && !el.dataset.codexCaptureKeep) {
                el.dataset.codexCaptureHidden = '1';
                el.style.visibility = 'hidden';
              }
            });
            return true;
            """
        )

    def screenshot_png(self) -> bytes:
        response = self._request("GET", "/screenshot")
        value = response.get("value")
        if not isinstance(value, str):
            raise SafariExportError(f"截图接口返回异常: {response}")
        try:
            return base64.b64decode(value)
        except ValueError as exc:
            raise SafariExportError("截图接口返回的不是有效的 base64 数据。") from exc

    def get_page_metrics(self) -> dict:
        metrics = self.execute(
            """
            return {
              viewportWidth: window.innerWidth,
              viewportHeight: window.innerHeight,
              totalHeight: Math.max(
                document.documentElement.scrollHeight,
                document.body ? document.body.scrollHeight : 0
              ),
              devicePixelRatio: window.devicePixelRatio || 1
            };
            """
        )
        if not isinstance(metrics, dict):
            raise SafariExportError(f"页面尺寸读取失败: {metrics}")
        return metrics

    def scroll_to(self, y: int) -> None:
        self.execute("window.scrollTo(0, arguments[0]); return window.scrollY;", [max(0, int(y))])
        time.sleep(0.4)

    def print_to_pdf(self) -> bytes:
        response = self._request(
            "POST",
            "/print",
            {
                "background": True,
                "orientation": "portrait",
                "scale": 1,
                "shrinkToFit": True,
            },
        )
        value = response.get("value")
        if not isinstance(value, str):
            raise SafariExportError(f"打印接口返回异常: {response}")
        try:
            return base64.b64decode(value)
        except ValueError as exc:
            raise SafariExportError("打印接口返回的不是有效的 base64 PDF。") from exc

    def capture_pdf_via_screenshots(self) -> bytes:
        try:
            from PIL import Image as PILImage
        except ImportError as exc:
            raise SafariExportError(
                "当前 Safari 不支持 WebDriver print，且没有安装 Pillow，无法执行截图回退。"
            ) from exc

        self.prepare_page_for_capture()
        metrics = self.get_page_metrics()
        viewport_height = max(1, int(metrics.get("viewportHeight") or 1))
        total_height = max(viewport_height, int(metrics.get("totalHeight") or viewport_height))

        positions = list(range(0, total_height, viewport_height))
        last_start = max(0, total_height - viewport_height)
        if not positions or positions[-1] != last_start:
            positions.append(last_start)

        images = []
        previous_end = 0
        for y in positions:
            self.scroll_to(y)
            png_bytes = self.screenshot_png()
            with PILImage.open(BytesIO(png_bytes)) as shot:
                image = shot.convert("RGB")

            css_to_px = image.height / float(viewport_height)
            overlap_css = max(0, previous_end - y)
            if overlap_css > 0:
                crop_top = int(round(overlap_css * css_to_px))
                if crop_top < image.height:
                    image = image.crop((0, crop_top, image.width, image.height))
            previous_end = y + viewport_height

            if image.height > 0:
                images.append(image)

        if not images:
            raise SafariExportError("没有从 Safari 获取到有效截图。")

        pdf_buffer = BytesIO()
        first, rest = images[0], images[1:]
        first.save(pdf_buffer, format="PDF", resolution=144, save_all=True, append_images=rest)
        for image in images:
            image.close()
        return pdf_buffer.getvalue()

    def _request(self, method: str, path: str, payload: dict | None = None) -> dict:
        if self.session_id is None:
            raise SafariExportError("WebDriver session 尚未初始化。")
        return http_json(method, f"{self.base_url}/session/{self.session_id}{path}", payload)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Open a URL in Safari and export the rendered page as PDF.")
    parser.add_argument("url", help="Page URL to open in Safari")
    parser.add_argument("-o", "--output", help="Output PDF path")
    parser.add_argument("--output-dir", help="Output folder for the derived PDF filename")
    parser.add_argument("--timeout", type=float, default=30, help="Seconds to wait for page load")
    parser.add_argument("--settle", type=float, default=4, help="Extra seconds to wait before printing")
    return parser


def export_page_to_pdf(
    url: str,
    *,
    output_path: str | Path | None = None,
    output_dir: str | Path | None = None,
    timeout: float = 30,
    settle: float = 4,
) -> Path:
    exporter = SafariPDFExporter(timeout=timeout, settle=settle)
    page_title = ""
    try:
        exporter.start()
        exporter.create_session()
        exporter.navigate(url)
        exporter.wait_for_page()
        page_title = exporter.get_page_title()
        try:
            pdf_bytes = exporter.print_to_pdf()
        except SafariExportError as exc:
            if "unknown command" not in str(exc).lower():
                raise
            pdf_bytes = exporter.capture_pdf_via_screenshots()
    except SafariExportError as exc:
        if "remote automation" in str(exc).lower():
            raise SafariExportError(
                "Safari 未开启远程自动化。请在 Safari 的 Develop 菜单里打开 Allow Remote Automation。"
            ) from exc
        raise
    finally:
        exporter.stop()

    final_output = derive_output_path(url, page_title, output_path, output_dir)
    final_output.write_bytes(pdf_bytes)
    return final_output.resolve()


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        output_path = export_page_to_pdf(
            args.url,
            output_path=args.output,
            output_dir=args.output_dir,
            timeout=args.timeout,
            settle=args.settle,
        )
    except SafariExportError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(output_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

