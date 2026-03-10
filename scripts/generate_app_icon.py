#!/usr/bin/env python3
"""Generate the app icon assets for WeChatPdfExporter."""

from __future__ import annotations

import argparse
import math
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter


ICONSET_SIZES = [
    ("icon_16x16.png", 16),
    ("icon_16x16@2x.png", 32),
    ("icon_32x32.png", 32),
    ("icon_32x32@2x.png", 64),
    ("icon_128x128.png", 128),
    ("icon_128x128@2x.png", 256),
    ("icon_256x256.png", 256),
    ("icon_256x256@2x.png", 512),
    ("icon_512x512.png", 512),
    ("icon_512x512@2x.png", 1024),
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate a cute spider app icon.")
    parser.add_argument("--master", required=True, help="Output path for the 1024px master PNG")
    parser.add_argument("--iconset", required=True, help="Output directory for the macOS iconset")
    parser.add_argument("--preview", help="Optional preview PNG path")
    return parser.parse_args()


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def gradient_background(size: int) -> Image.Image:
    image = Image.new("RGBA", (size, size))
    pixels = image.load()

    top = (22, 143, 146)
    bottom = (240, 223, 188)
    center_x = size * 0.34
    center_y = size * 0.26
    radius = size * 0.95

    for y in range(size):
        for x in range(size):
            t = y / max(1, size - 1)
            base = [int(lerp(top[i], bottom[i], t)) for i in range(3)]
            dx = x - center_x
            dy = y - center_y
            glow = max(0.0, 1.0 - math.sqrt(dx * dx + dy * dy) / radius)
            boosted = [min(255, int(channel + glow * 30)) for channel in base]
            pixels[x, y] = (*boosted, 255)

    vignette = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(vignette)
    draw.ellipse(
        (size * 0.04, size * 0.06, size * 0.96, size * 0.98),
        fill=210,
    )
    vignette = vignette.filter(ImageFilter.GaussianBlur(radius=size * 0.08))
    dark = Image.new("RGBA", (size, size), (9, 55, 57, 44))
    image = Image.composite(dark, image, ImageChops.invert(vignette))

    grain = Image.new("RGBA", (size, size), (255, 255, 255, 0))
    grain_draw = ImageDraw.Draw(grain)
    step = max(8, size // 64)
    for y in range(0, size, step):
        alpha = 6 if (y // step) % 2 == 0 else 3
        grain_draw.line((0, y, size, y), fill=(255, 255, 255, alpha), width=1)
    return Image.alpha_composite(image, grain)


def rounded_rectangle_mask(size: int, radius: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle((0, 0, size, size), radius=radius, fill=255)
    return mask


def add_base_plate(image: Image.Image) -> None:
    size = image.width
    plate = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(plate)
    margin = size * 0.08
    draw.rounded_rectangle(
        (margin, margin * 0.92, size - margin, size - margin * 0.88),
        radius=int(size * 0.22),
        fill=(255, 255, 255, 44),
        outline=(255, 255, 255, 72),
        width=max(2, size // 192),
    )
    shadow = plate.filter(ImageFilter.GaussianBlur(radius=size * 0.03))
    image.alpha_composite(shadow)
    image.alpha_composite(plate)


def draw_document_stack(image: Image.Image) -> tuple[float, float]:
    size = image.width
    base_layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
    shadow_layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
    base_draw = ImageDraw.Draw(base_layer)
    shadow_draw = ImageDraw.Draw(shadow_layer)

    paper_w = size * 0.58
    paper_h = size * 0.42
    center_x = size * 0.51
    center_y = size * 0.59
    radius = int(size * 0.04)
    outline = max(3, size // 170)

    papers = [
        (-size * 0.075, size * 0.05, -10, (235, 227, 208), (214, 191, 153)),
        (size * 0.07, size * 0.035, 9, (247, 241, 227), (213, 199, 166)),
        (0, 0, -2, (255, 250, 241), (224, 206, 177)),
    ]

    top_rect = None
    for dx, dy, angle, fill, stroke in papers:
        rect = Image.new("RGBA", image.size, (0, 0, 0, 0))
        rect_draw = ImageDraw.Draw(rect)
        left = center_x - paper_w / 2 + dx
        top = center_y - paper_h / 2 + dy
        bounds = (left, top, left + paper_w, top + paper_h)
        rect_draw.rounded_rectangle(bounds, radius=radius, fill=fill, outline=stroke, width=outline)

        fold = [
            (left + paper_w * 0.76, top),
            (left + paper_w, top),
            (left + paper_w, top + paper_h * 0.19),
        ]
        rect_draw.polygon(fold, fill=(247, 228, 210), outline=stroke)
        rect_draw.line(
            [(left + paper_w * 0.76, top), (left + paper_w, top + paper_h * 0.19)],
            fill=stroke,
            width=outline,
        )

        line_color = (207, 199, 179, 150)
        for line_idx in range(4):
            y = top + paper_h * (0.28 + line_idx * 0.13)
            rect_draw.rounded_rectangle(
                (left + paper_w * 0.14, y, left + paper_w * 0.76, y + paper_h * 0.02),
                radius=max(2, int(size * 0.006)),
                fill=line_color,
            )

        rotated = rect.rotate(angle, resample=Image.Resampling.BICUBIC, center=(center_x + dx, center_y + dy))
        rect_shadow = Image.new("RGBA", image.size, (0, 0, 0, 0))
        rect_shadow_draw = ImageDraw.Draw(rect_shadow)
        rect_shadow_draw.rounded_rectangle(bounds, radius=radius, fill=(0, 0, 0, 115))
        rect_shadow = rect_shadow.rotate(
            angle,
            resample=Image.Resampling.BICUBIC,
            center=(center_x + dx, center_y + dy),
        ).filter(ImageFilter.GaussianBlur(radius=size * 0.018))
        shadow_layer.alpha_composite(rect_shadow)
        base_layer.alpha_composite(rotated)

        if dx == 0 and dy == 0:
            top_rect = bounds

    ribbon_left = center_x - paper_w * 0.19
    ribbon_top = center_y - paper_h * 0.13
    base_draw.rounded_rectangle(
        (ribbon_left, ribbon_top, ribbon_left + paper_w * 0.24, ribbon_top + paper_h * 0.11),
        radius=max(8, int(size * 0.015)),
        fill=(221, 86, 64),
    )
    base_draw.polygon(
        [
            (ribbon_left + paper_w * 0.09, ribbon_top + paper_h * 0.11),
            (ribbon_left + paper_w * 0.13, ribbon_top + paper_h * 0.16),
            (ribbon_left + paper_w * 0.17, ribbon_top + paper_h * 0.11),
        ],
        fill=(221, 86, 64),
    )

    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=size * 0.01))
    image.alpha_composite(shadow_layer)
    image.alpha_composite(base_layer)

    assert top_rect is not None
    spider_anchor_x = top_rect[0] + paper_w * 0.56
    spider_anchor_y = top_rect[1] + paper_h * 0.24
    return spider_anchor_x, spider_anchor_y


def draw_spider(image: Image.Image, x: float, y: float) -> None:
    size = image.width
    layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)

    thread_top = size * 0.12
    draw.line((x + size * 0.06, thread_top, x + size * 0.02, y - size * 0.045), fill=(250, 247, 237, 210), width=max(2, size // 260))

    body_w = size * 0.205
    body_h = size * 0.18
    head_w = size * 0.144
    head_h = size * 0.126
    body_box = (x - body_w * 0.08, y - body_h * 0.03, x + body_w * 0.92, y + body_h * 0.97)
    head_box = (x + body_w * 0.03, y - head_h * 0.76, x + body_w * 0.75, y + head_h * 0.22)

    leg_color = (38, 55, 62, 255)
    leg_width = max(5, size // 150)
    leg_sets = [
        ((x + body_w * 0.02, y + body_h * 0.12), (x - body_w * 0.27, y - body_h * 0.02), (x - body_w * 0.42, y + body_h * 0.12)),
        ((x + body_w * 0.04, y + body_h * 0.28), (x - body_w * 0.29, y + body_h * 0.25), (x - body_w * 0.43, y + body_h * 0.38)),
        ((x + body_w * 0.08, y + body_h * 0.46), (x - body_w * 0.22, y + body_h * 0.54), (x - body_w * 0.36, y + body_h * 0.7)),
        ((x + body_w * 0.12, y + body_h * 0.62), (x - body_w * 0.14, y + body_h * 0.76), (x - body_w * 0.27, y + body_h * 0.92)),
    ]

    for points in leg_sets:
        draw.line(points, fill=leg_color, width=leg_width, joint="curve")

    mirrored = []
    for p0, p1, p2 in leg_sets:
        mirrored.append(
            (
                (2 * x + body_w * 0.86 - p0[0], p0[1]),
                (2 * x + body_w * 0.86 - p1[0], p1[1]),
                (2 * x + body_w * 0.86 - p2[0], p2[1]),
            )
        )
    for points in mirrored:
        draw.line(points, fill=leg_color, width=leg_width, joint="curve")

    halo = Image.new("RGBA", image.size, (0, 0, 0, 0))
    halo_draw = ImageDraw.Draw(halo)
    halo_draw.ellipse(
        (x - body_w * 0.34, y - body_h * 0.88, x + body_w * 1.1, y + body_h * 0.95),
        fill=(255, 237, 209, 72),
    )
    halo = halo.filter(ImageFilter.GaussianBlur(radius=size * 0.018))
    image.alpha_composite(halo)

    shadow = Image.new("RGBA", image.size, (0, 0, 0, 0))
    shadow_draw = ImageDraw.Draw(shadow)
    shadow_draw.ellipse((body_box[0] - size * 0.008, body_box[1] + size * 0.035, body_box[2] + size * 0.008, body_box[3] + size * 0.03), fill=(0, 0, 0, 46))
    shadow_draw.ellipse((head_box[0] - size * 0.008, head_box[1] + size * 0.03, head_box[2] + size * 0.008, head_box[3] + size * 0.028), fill=(0, 0, 0, 34))
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=size * 0.01))
    image.alpha_composite(shadow)

    draw.ellipse(body_box, fill=(55, 79, 92), outline=(24, 40, 46), width=max(4, size // 220))
    draw.ellipse(head_box, fill=(67, 94, 108), outline=(24, 40, 46), width=max(4, size // 220))

    belly_box = (
        body_box[0] + body_w * 0.13,
        body_box[1] + body_h * 0.16,
        body_box[2] - body_w * 0.12,
        body_box[3] - body_h * 0.1,
    )
    draw.ellipse(belly_box, fill=(79, 112, 124))

    highlight = Image.new("RGBA", image.size, (0, 0, 0, 0))
    highlight_draw = ImageDraw.Draw(highlight)
    highlight_draw.ellipse(
        (head_box[0] + head_w * 0.12, head_box[1] + head_h * 0.08, head_box[0] + head_w * 0.58, head_box[1] + head_h * 0.5),
        fill=(255, 255, 255, 50),
    )
    highlight_draw.ellipse(
        (body_box[0] + body_w * 0.16, body_box[1] + body_h * 0.08, body_box[0] + body_w * 0.55, body_box[1] + body_h * 0.36),
        fill=(255, 255, 255, 34),
    )

    eye_r = size * 0.029
    eye_y = head_box[1] + head_h * 0.5
    eye_1 = (head_box[0] + head_w * 0.33, eye_y)
    eye_2 = (head_box[0] + head_w * 0.67, eye_y - size * 0.004)
    for ex, ey in (eye_1, eye_2):
        draw.ellipse((ex - eye_r, ey - eye_r, ex + eye_r, ey + eye_r), fill=(248, 246, 242))
        pupil_r = eye_r * 0.38
        draw.ellipse((ex - pupil_r, ey - pupil_r * 0.5, ex + pupil_r, ey + pupil_r * 1.1), fill=(18, 31, 37))
        glint_r = eye_r * 0.18
        draw.ellipse((ex - eye_r * 0.35, ey - eye_r * 0.45, ex - eye_r * 0.05, ey - eye_r * 0.15), fill=(255, 255, 255))
        draw.ellipse((ex + eye_r * 0.12, ey - eye_r * 0.1, ex + eye_r * 0.24, ey + eye_r * 0.02), fill=(255, 255, 255))

    blush = (236, 155, 136, 180)
    cheek_r = size * 0.017
    for cx, cy in ((head_box[0] + head_w * 0.18, head_box[1] + head_h * 0.74), (head_box[0] + head_w * 0.83, head_box[1] + head_h * 0.72)):
        draw.ellipse((cx - cheek_r, cy - cheek_r, cx + cheek_r, cy + cheek_r), fill=blush)

    mouth_y = head_box[1] + head_h * 0.78
    draw.arc(
        (head_box[0] + head_w * 0.34, mouth_y - size * 0.02, head_box[0] + head_w * 0.68, mouth_y + size * 0.06),
        start=12,
        end=168,
        fill=(245, 244, 239),
        width=max(3, size // 280),
    )

    image.alpha_composite(layer)
    image.alpha_composite(highlight)


def build_icon(size: int = 1024) -> Image.Image:
    image = gradient_background(size)
    image.putalpha(rounded_rectangle_mask(size, radius=int(size * 0.22)))
    add_base_plate(image)
    spider_x, spider_y = draw_document_stack(image)
    draw_spider(image, spider_x, spider_y)

    bloom = Image.new("RGBA", image.size, (0, 0, 0, 0))
    bloom_draw = ImageDraw.Draw(bloom)
    bloom_draw.ellipse(
        (size * 0.19, size * 0.12, size * 0.82, size * 0.89),
        fill=(255, 255, 255, 18),
    )
    bloom = bloom.filter(ImageFilter.GaussianBlur(radius=size * 0.05))
    return Image.alpha_composite(image, bloom)


def main() -> int:
    args = parse_args()
    master_path = Path(args.master).expanduser()
    iconset_dir = Path(args.iconset).expanduser()
    preview_path = Path(args.preview).expanduser() if args.preview else None

    master_path.parent.mkdir(parents=True, exist_ok=True)
    iconset_dir.mkdir(parents=True, exist_ok=True)

    master = build_icon(1024)
    master.save(master_path)

    for filename, size in ICONSET_SIZES:
        target = iconset_dir / filename
        resized = master.resize((size, size), Image.Resampling.LANCZOS)
        resized.save(target)

    if preview_path is not None:
        preview_path.parent.mkdir(parents=True, exist_ok=True)
        master.resize((512, 512), Image.Resampling.LANCZOS).save(preview_path)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
