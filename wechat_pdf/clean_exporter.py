#!/usr/bin/env python3
"""Fetch a WeChat article and render a clean PDF copy."""

from __future__ import annotations

import argparse
import html
import re
import sys
import tempfile
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Iterable
from urllib.parse import unquote, urlparse

import requests
from bs4 import BeautifulSoup, NavigableString, Tag
from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.platypus import HRFlowable, Image, Paragraph, SimpleDocTemplate, Spacer

from .utils import ensure_dir, slugify, stable_suffix


USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"
)
HEADERS = {
    "User-Agent": USER_AGENT,
    "Referer": "https://mp.weixin.qq.com/",
}
BLOCK_TAGS = {"p", "section", "blockquote", "li", "h1", "h2", "h3", "h4", "h5", "h6"}
MEDIA_TAGS = {"img", "iframe"}
SKIP_TAGS = {
    "script",
    "style",
    "svg",
    "audio",
    "video",
    "source",
    "button",
    "input",
    "form",
    "noscript",
    "mp-common-videosnap",
}
STOP_MARKERS = (
    "本文为",
    "转载请联系",
    "转载联系",
)


class CleanExportError(RuntimeError):
    """Raised when a WeChat article cannot be exported to PDF."""


@dataclass
class ArticleMeta:
    title: str
    author: str
    account: str
    publish_time: str
    source_url: str


@dataclass
class Block:
    kind: str
    value: str
    style: str = "body"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Convert a WeChat article URL or HTML file to PDF.")
    parser.add_argument("source", help="WeChat article URL or a local HTML file")
    parser.add_argument("-o", "--output", help="Output PDF path")
    parser.add_argument("--output-dir", help="Output folder for the derived PDF filename")
    parser.add_argument("--html-cache", help="Optional path to save or reuse the downloaded HTML")
    return parser


def load_source(source: str, html_cache: Path | None) -> tuple[str, str]:
    if re.match(r"^https?://", source):
        try:
            response = requests.get(source, headers=HEADERS, timeout=30)
            response.raise_for_status()
        except requests.RequestException as exc:
            raise CleanExportError(f"文章下载失败: {exc}") from exc
        response.encoding = response.encoding or "utf-8"
        html_text = response.text
        if html_cache is not None:
            ensure_dir(html_cache.parent)
            html_cache.write_text(html_text, encoding="utf-8")
        return html_text, source

    html_path = Path(source).expanduser().resolve()
    if not html_path.exists():
        raise CleanExportError(f"HTML 文件不存在: {html_path}")
    return html_path.read_text(encoding="utf-8"), html_path.as_uri()


def first_text(soup: BeautifulSoup, selectors: Iterable[str]) -> str:
    for selector in selectors:
        node = soup.select_one(selector)
        if node:
            text = normalize_text(node.get_text(" ", strip=True))
            if text:
                return text
    return ""


def regex_search(pattern: str, text: str) -> str:
    match = re.search(pattern, text, flags=re.S)
    return match.group(1).strip() if match else ""


def normalize_text(text: str) -> str:
    text = html.unescape(text)
    text = text.replace("\xa0", " ")
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def meta_content(soup: BeautifulSoup, selector: str, attr: str = "content") -> str:
    node = soup.select_one(selector)
    if not node:
        return ""
    return normalize_text(node.get(attr, ""))


def extract_meta(soup: BeautifulSoup, raw_html: str, source_url: str) -> ArticleMeta:
    title = meta_content(soup, 'meta[property="og:title"]') or first_text(
        soup, ["#activity-name", ".rich_media_title"]
    )
    author = meta_content(soup, 'meta[name="author"]') or first_text(soup, ["#js_author_name"])
    account = first_text(soup, ["#js_name"]) or regex_search(
        r'var nickname = htmlDecode\\?\("(.*?)"\\?\);',
        raw_html,
    )
    publish_time = regex_search(r"var createTime = '([^']+)';", raw_html)
    return ArticleMeta(
        title=normalize_text(title) or "Untitled WeChat Article",
        author=normalize_text(author),
        account=normalize_text(account),
        publish_time=normalize_text(publish_time),
        source_url=source_url,
    )


def clean_url(url: str) -> str:
    url = html.unescape(url or "").strip()
    if not url:
        return ""
    if url.startswith("http%3A") or url.startswith("https%3A") or "%2F" in url:
        url = unquote(url)
    if url.startswith("//"):
        url = f"https:{url}"
    if url.startswith("http://"):
        url = "https://" + url[len("http://") :]
    return url


def classify_text(tag: Tag, text: str) -> str:
    paragraph_type = (tag.get("mpa-paragraph-type") or "").lower()
    style_attr = (tag.get("style") or "").lower()
    if tag.name in {"h1", "h2", "h3", "h4", "h5", "h6"}:
        return "heading"
    if paragraph_type in {"title", "secondtitle"}:
        return "heading"
    if "text-align: center" in style_attr and len(text) <= 60:
        return "heading"
    if "font-size: 14px" in style_attr or ("来源" in text and len(text) <= 80):
        return "caption"
    if text.startswith("*") or text.startswith("注："):
        return "caption"
    return "body"


def is_leaf_section(tag: Tag) -> bool:
    for child in tag.children:
        if isinstance(child, Tag) and child.name in BLOCK_TAGS.union(MEDIA_TAGS):
            return False
    return True


def trim_trailing_noise(blocks: list[Block]) -> list[Block]:
    for idx, block in enumerate(blocks):
        if block.kind == "text" and any(marker in block.value for marker in STOP_MARKERS):
            return blocks[: idx + 1]
    return blocks


def extract_blocks(content: Tag) -> list[Block]:
    blocks: list[Block] = []
    seen_images: set[str] = set()

    for node in content.descendants:
        if isinstance(node, NavigableString):
            continue
        if not isinstance(node, Tag):
            continue
        if node.name in SKIP_TAGS:
            continue
        if node.name == "img":
            url = clean_url(node.get("data-src") or node.get("src") or node.get("data-croporisrc"))
            if url and url not in seen_images:
                seen_images.add(url)
                blocks.append(Block("image", url))
            continue
        if node.name == "iframe":
            cover = clean_url(node.get("data-cover") or node.get("data-src"))
            if cover and cover not in seen_images:
                seen_images.add(cover)
                blocks.append(Block("image", cover, "caption"))
            continue
        if node.name in {"p", "blockquote", "li", "h1", "h2", "h3", "h4", "h5", "h6"}:
            text = normalize_text(node.get_text("\n", strip=True))
            if text:
                style = classify_text(node, text)
                if not blocks or blocks[-1].kind != "text" or blocks[-1].value != text:
                    blocks.append(Block("text", text, style))
                if any(marker in text for marker in STOP_MARKERS):
                    break
            continue
        if node.name == "section" and is_leaf_section(node):
            text = normalize_text(node.get_text("\n", strip=True))
            if text:
                style = classify_text(node, text)
                if not blocks or blocks[-1].kind != "text" or blocks[-1].value != text:
                    blocks.append(Block("text", text, style))
                if any(marker in text for marker in STOP_MARKERS):
                    break

    return trim_trailing_noise(blocks)


def fetch_image(url: str, image_dir: Path) -> Path | None:
    digest = stable_suffix(url, length=16)
    suffix = Path(urlparse(url).path).suffix.lower()
    suffix = suffix if suffix in {".png", ".jpg", ".jpeg", ".gif", ".webp"} else ".img"
    target = image_dir / f"{digest}{suffix}"
    if target.exists():
        return target

    try:
        response = requests.get(url, headers=HEADERS, timeout=30)
        response.raise_for_status()
    except requests.RequestException:
        return None

    try:
        image = PILImage.open(BytesIO(response.content))
        if image.mode not in {"RGB", "L"}:
            image = image.convert("RGB")
        if image.mode == "L":
            image = image.convert("RGB")
        target = target.with_suffix(".jpg")
        image.save(target, format="JPEG", quality=90)
    except Exception:
        try:
            target.write_bytes(response.content)
        except OSError:
            return None
    return target


def build_styles():
    if "STSong-Light" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    styles = getSampleStyleSheet()
    styles.add(
        ParagraphStyle(
            name="WechatTitle",
            fontName="STSong-Light",
            fontSize=22,
            leading=30,
            textColor=colors.HexColor("#111111"),
            alignment=TA_CENTER,
            spaceAfter=8,
        )
    )
    styles.add(
        ParagraphStyle(
            name="WechatMeta",
            fontName="STSong-Light",
            fontSize=9,
            leading=14,
            textColor=colors.HexColor("#666666"),
            alignment=TA_CENTER,
            spaceAfter=12,
        )
    )
    styles.add(
        ParagraphStyle(
            name="WechatBody",
            fontName="STSong-Light",
            fontSize=11.5,
            leading=19,
            textColor=colors.HexColor("#222222"),
            spaceAfter=10,
        )
    )
    styles.add(
        ParagraphStyle(
            name="WechatHeading",
            fontName="STSong-Light",
            fontSize=14.5,
            leading=22,
            textColor=colors.HexColor("#103f77"),
            spaceBefore=6,
            spaceAfter=8,
        )
    )
    styles.add(
        ParagraphStyle(
            name="WechatCaption",
            fontName="STSong-Light",
            fontSize=9,
            leading=13,
            textColor=colors.HexColor("#777777"),
            spaceAfter=8,
        )
    )
    return styles


def escape_paragraph(text: str) -> str:
    return html.escape(text).replace("\n", "<br/>")


def add_page_number(canvas, doc) -> None:
    canvas.saveState()
    canvas.setFont("Helvetica", 9)
    canvas.setFillColor(colors.HexColor("#666666"))
    canvas.drawRightString(doc.pagesize[0] - 18 * mm, 12 * mm, str(canvas.getPageNumber()))
    canvas.restoreState()


def build_story(meta: ArticleMeta, blocks: list[Block], image_dir: Path):
    styles = build_styles()
    story = [
        Paragraph(escape_paragraph(meta.title), styles["WechatTitle"]),
        Paragraph(
            escape_paragraph(
                " | ".join(
                    part
                    for part in [meta.account, meta.author and f"作者 {meta.author}", meta.publish_time]
                    if part
                )
            ),
            styles["WechatMeta"],
        ),
        HRFlowable(width="100%", thickness=0.6, color=colors.HexColor("#D7D7D7")),
        Spacer(1, 8),
    ]

    for block in blocks:
        if block.kind == "text":
            style_name = {
                "heading": "WechatHeading",
                "caption": "WechatCaption",
            }.get(block.style, "WechatBody")
            story.append(Paragraph(escape_paragraph(block.value), styles[style_name]))
            continue

        if block.kind == "image":
            local_image = fetch_image(block.value, image_dir)
            if local_image is None:
                continue
            try:
                with PILImage.open(local_image) as img:
                    width_px, height_px = img.size
            except Exception:
                continue
            max_width = A4[0] - 36 * mm
            max_height = A4[1] - 70 * mm
            scale = min(max_width / width_px, max_height / height_px, 1)
            flowable = Image(str(local_image), width=width_px * scale, height=height_px * scale)
            story.append(flowable)
            story.append(Spacer(1, 7))

    story.extend(
        [
            Spacer(1, 10),
            HRFlowable(width="100%", thickness=0.6, color=colors.HexColor("#E1E1E1")),
            Spacer(1, 6),
            Paragraph(escape_paragraph(f"来源链接：{meta.source_url}"), styles["WechatCaption"]),
        ]
    )
    return story


def derive_output_path(
    meta: ArticleMeta,
    explicit_output: str | Path | None = None,
    output_dir: str | Path | None = None,
) -> Path:
    if explicit_output:
        output = Path(explicit_output).expanduser()
    else:
        target_dir = Path(output_dir).expanduser() if output_dir else Path("output/pdf")
        suffix = slugify(meta.title)[:48]
        output = target_dir / f"wechat-{suffix}-{stable_suffix(meta.source_url)}.pdf"
    ensure_dir(output.parent)
    return output


def export_wechat_article(
    source: str,
    *,
    output_path: str | Path | None = None,
    output_dir: str | Path | None = None,
    html_cache: str | Path | None = None,
    image_dir: str | Path | None = None,
) -> Path:
    html_cache_path = Path(html_cache).expanduser() if html_cache else None
    raw_html, source_url = load_source(source, html_cache_path)
    soup = BeautifulSoup(raw_html, "lxml")
    content = soup.select_one("#js_content")
    if content is None:
        raise CleanExportError("未找到微信公众号正文容器 #js_content。")

    meta = extract_meta(soup, raw_html, source_url)
    blocks = extract_blocks(content)
    if not blocks:
        raise CleanExportError("文章内容为空，无法生成 PDF。")

    final_output = derive_output_path(meta, output_path, output_dir)
    final_image_dir = (
        Path(image_dir).expanduser()
        if image_dir
        else Path(tempfile.gettempdir()) / "wechat_pdf_exporter" / "images"
    )
    ensure_dir(final_image_dir)

    doc = SimpleDocTemplate(
        str(final_output),
        pagesize=A4,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        title=meta.title,
        author=meta.author or meta.account,
    )
    story = build_story(meta, blocks, final_image_dir)
    doc.build(story, onFirstPage=add_page_number, onLaterPages=add_page_number)
    return final_output.resolve()


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        output_path = export_wechat_article(
            args.source,
            output_path=args.output,
            output_dir=args.output_dir,
            html_cache=args.html_cache,
        )
    except CleanExportError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(output_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
