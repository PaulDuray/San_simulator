# -*- coding:utf-8 -*-
"""生成 Android 启动器图标：图片/手机图标.jpeg → res/mipmap-* 全套。

产物（app/src/main/res/）：
- mipmap-{mdpi..xxxhdpi}/ic_launcher.png   —— 传统全幅图标（48/72/96/144/192）
- mipmap-{mdpi..xxxhdpi}/ic_launcher_fg.png —— adaptive 前景（108dp 画布，
  内容缩到安全区 ~66% 居中：54/81/108/162/216 px 内容）
- mipmap-anydpi-v26/ic_launcher.xml        —— adaptive 图定义（≥ Android 8.0）
- values/colors.xml 的 ic_launcher_background 更新为图源边缘平均色

用法：.venv 的 python -X utf8 运行本脚本（依赖 pillow）。
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image

REPO = Path(__file__).resolve().parents[2]
SOURCE = REPO / "图片" / "手机图标.jpeg"
RES = Path(__file__).resolve().parents[1] / "app" / "src" / "main" / "res"

LEGACY_SIZES = {  # density → full-size px
    "mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192,
}
FG_CANVAS = {  # density → adaptive 画布 px（108dp）
    "mdpi": 108, "hdpi": 162, "xhdpi": 216, "xxhdpi": 324, "xxxhdpi": 432,
}
SAFE_RATIO = 108 / 162  # 内容占画布 ~66%（安全区直径 66/108）


def average_edge_color(img: Image.Image) -> str:
    rgb = img.convert("RGB")
    width, height = rgb.size
    samples = []
    for x in range(0, width, max(1, width // 64)):
        samples.append(rgb.getpixel((x, 0)))
        samples.append(rgb.getpixel((x, height - 1)))
    for y in range(0, height, max(1, height // 64)):
        samples.append(rgb.getpixel((0, y)))
        samples.append(rgb.getpixel((width - 1, y)))
    r = sum(p[0] for p in samples) // len(samples)
    g = sum(p[1] for p in samples) // len(samples)
    b = sum(p[2] for p in samples) // len(samples)
    return f"#{r:02x}{g:02x}{b:02x}"


def main() -> int:
    if not SOURCE.is_file():
        print(f"图源不存在：{SOURCE}", file=sys.stderr)
        return 1
    src = Image.open(SOURCE).convert("RGBA")
    if src.width != src.height:
        side = min(src.width, src.height)
        left = (src.width - side) // 2
        top = (src.height - side) // 2
        src = src.crop((left, top, left + side, top + side))

    for density, size in LEGACY_SIZES.items():
        folder = RES / f"mipmap-{density}"
        folder.mkdir(parents=True, exist_ok=True)
        src.resize((size, size), Image.LANCZOS).save(folder / "ic_launcher.png")

    for density, canvas in FG_CANVAS.items():
        folder = RES / f"mipmap-{density}"
        inner = round(canvas * SAFE_RATIO / 2) * 2
        fg = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
        resized = src.resize((inner, inner), Image.LANCZOS)
        fg.paste(resized, ((canvas - inner) // 2, (canvas - inner) // 2), resized)
        fg.save(folder / "ic_launcher_fg.png")

    adaptive = RES / "mipmap-anydpi-v26"
    adaptive.mkdir(parents=True, exist_ok=True)
    (adaptive / "ic_launcher.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        "<adaptive-icon xmlns:android=\"http://schemas.android.com/apk/res/android\">\n"
        '    <background android:drawable="@color/ic_launcher_background" />\n'
        '    <foreground android:drawable="@mipmap/ic_launcher_fg" />\n'
        "</adaptive-icon>\n",
        encoding="utf-8",
    )

    color = average_edge_color(src)
    colors = RES / "values" / "colors.xml"
    colors.write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n<resources>\n'
        f'    <color name="ic_launcher_background">{color}</color>\n'
        "</resources>\n",
        encoding="utf-8",
    )
    print(f"图标生成完成：legacy ×5、adaptive fg ×5、背景色 {color}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
