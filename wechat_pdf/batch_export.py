#!/usr/bin/env python3
"""Batch export WeChat URLs to PDF for the native mac app."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from .clean_exporter import export_wechat_article
from .safari_exporter import export_page_to_pdf


URL_PATTERN = re.compile(r"https?://\S+")
TRAILING_PUNCTUATION = "，。,；;）)]"


def emit(kind: str, *parts: str) -> None:
    safe_parts = [part.replace("\n", " ").replace("|", "/") for part in parts]
    print("|".join([kind, *safe_parts]), flush=True)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Batch-export WeChat article URLs to PDF.")
    parser.add_argument("--input-file", required=True, help="Text file containing one or more URLs")
    parser.add_argument("--output-dir", required=True, help="Folder where exported PDFs will be saved")
    parser.add_argument(
        "--mode",
        choices=("clean", "safari"),
        default="clean",
        help="Export mode",
    )
    return parser.parse_args(argv)


def extract_urls(text: str) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for match in URL_PATTERN.findall(text):
        cleaned = match.strip()
        while cleaned and cleaned[-1] in TRAILING_PUNCTUATION:
            cleaned = cleaned[:-1]
        if cleaned and cleaned not in seen:
            found.append(cleaned)
            seen.add(cleaned)
    return found


def export_one(url: str, output_dir: Path, mode: str) -> Path:
    if mode == "safari":
        return export_page_to_pdf(url, output_dir=output_dir)
    return export_wechat_article(url, output_dir=output_dir)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    input_path = Path(args.input_file).expanduser()
    output_dir = Path(args.output_dir).expanduser()
    output_dir.mkdir(parents=True, exist_ok=True)

    if not input_path.exists():
        emit("FATAL", f"输入文件不存在: {input_path}")
        return 1

    urls = extract_urls(input_path.read_text(encoding="utf-8"))
    if not urls:
        emit("FATAL", "没有识别到任何微信公众号链接。")
        return 1

    emit("START", str(len(urls)))
    if args.mode == "safari":
        emit("INFO", "Safari 模式需要先在 Safari -> Develop 中打开 Allow Remote Automation。")

    success_count = 0
    error_count = 0

    for index, url in enumerate(urls, start=1):
        emit("ITEM", str(index), str(len(urls)), url)
        try:
            output_path = export_one(url, output_dir, args.mode)
        except Exception as exc:  # noqa: BLE001
            error_count += 1
            emit("ERROR", url, str(exc))
            continue

        success_count += 1
        emit("SUCCESS", str(output_path))

    emit("DONE", str(success_count), str(error_count), str(output_dir.resolve()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

