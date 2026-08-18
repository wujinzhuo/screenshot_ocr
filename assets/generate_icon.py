"""
截屏OCR识别工具 - 应用图标生成脚本

只依赖 Pillow + numpy（项目已有依赖），不需要美工文件。
运行后在本目录生成：
    icon.ico   多尺寸图标（16/20/24/32/40/48/64/128/256），用于 exe 和窗口
    icon.png   256x256 预览图
    icon_preview.png  各尺寸并排预览，方便肉眼检查小尺寸是否糊

用法:
    python assets/generate_icon.py

设计说明:
    蓝色圆角底 + 白色截图取景框（四个角标）+ 三条文本行，
    第一行用青色高亮，表示"识别中的那一行文字"。
    每个尺寸都单独按比例绘制（8 倍超采样后缩小），
    小尺寸下会自动省略过细的装饰，避免 16x16 糊成一团。
"""
import io
import os
import struct
import sys

import numpy as np
from PIL import Image, ImageDraw

OUT_DIR = os.path.dirname(os.path.abspath(__file__))
ICO_SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]
SUPERSAMPLE = 8

# 背景渐变（左上 -> 右下）
C_LIGHT = (62, 166, 255)
C_DARK = (10, 82, 198)
# 前景
C_WHITE = (255, 255, 255, 255)
C_ACCENT = (104, 227, 255, 255)      # 高亮文本行的青色
C_DIM = (255, 255, 255, 205)         # 次要文本行

# 版面（0~1 相对坐标）
PAD = 0.020          # 圆角矩形留白
RADIUS = 0.235       # 圆角半径
FRAME = (0.180, 0.185, 0.820, 0.815)  # 取景框范围
ARM = 0.180          # 角标臂长
BAR_X = 0.302        # 文本行左边界

# 大尺寸：细一点、三行文字，细节更丰富
STROKE = 0.060       # 角标线宽
BAR_H = 0.058        # 文本行高
BARS = [             # (中心y, 右边界, 颜色)
    (0.398, 0.700, C_ACCENT),
    (0.516, 0.700, C_WHITE),
    (0.634, 0.560, C_DIM),
]

# 中等尺寸（32~48px，任务栏/桌面最常见）：线略粗一点，保证边缘不发虚
MID_MAX = 48
STROKE_MID = 0.070
BAR_H_MID = 0.068

# 小尺寸（<=24px）：线加粗、只留两行，否则缩下去就糊成一坨
SMALL_MAX = 24
STROKE_SMALL = 0.080
BAR_H_SMALL = 0.086
BARS_SMALL = [
    (0.425, 0.700, C_ACCENT),
    (0.600, 0.610, C_WHITE),
]


def _gradient(size):
    """左上到右下的线性渐变"""
    axis = np.linspace(0.0, 1.0, size, dtype=np.float32)
    t = axis[None, :] * 0.55 + axis[:, None] * 0.45
    c1 = np.array(C_LIGHT, dtype=np.float32)
    c2 = np.array(C_DARK, dtype=np.float32)
    rgb = c1[None, None, :] + (c2 - c1)[None, None, :] * t[:, :, None]
    return Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), 'RGB')


def _render(size):
    """按目标尺寸单独绘制一张图（内部 8 倍超采样再缩小做抗锯齿）"""
    s = size * SUPERSAMPLE

    def u(v):
        return v * s

    # --- 底：圆角矩形 + 渐变
    canvas = Image.new('RGBA', (s, s), (0, 0, 0, 0))
    mask = Image.new('L', (s, s), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [u(PAD), u(PAD), s - 1 - u(PAD), s - 1 - u(PAD)],
        radius=u(RADIUS), fill=255)
    canvas.paste(_gradient(s), (0, 0), mask)

    overlay = Image.new('RGBA', (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    if size <= SMALL_MAX:
        stroke, bar_h, bars = STROKE_SMALL, BAR_H_SMALL, BARS_SMALL
    elif size <= MID_MAX:
        stroke, bar_h, bars = STROKE_MID, BAR_H_MID, BARS
    else:
        stroke, bar_h, bars = STROKE, BAR_H, BARS

    # --- 内描边：只在够大的尺寸上加，小图上会变成一层脏边
    if size >= 32:
        inset = PAD + 0.022
        draw.rounded_rectangle(
            [u(inset), u(inset), s - 1 - u(inset), s - 1 - u(inset)],
            radius=u(RADIUS - 0.022), outline=(255, 255, 255, 46),
            width=max(1, int(u(0.012))))

    # --- 取景框四个角标
    x0, y0, x1, y1 = FRAME
    half = stroke / 2.0
    for cx, cy, sx, sy in ((x0, y0, 1, 1), (x1, y0, -1, 1),
                           (x0, y1, 1, -1), (x1, y1, -1, -1)):
        # 横臂（向内延伸 ARM，端点为圆头）
        hx0, hx1 = sorted((cx - sx * half, cx + sx * ARM))
        draw.rounded_rectangle(
            [u(hx0), u(cy - half), u(hx1), u(cy + half)],
            radius=u(half), fill=C_WHITE)
        # 竖臂
        vy0, vy1 = sorted((cy - sy * half, cy + sy * ARM))
        draw.rounded_rectangle(
            [u(cx - half), u(vy0), u(cx + half), u(vy1)],
            radius=u(half), fill=C_WHITE)

    # --- 文本行
    for cy, bx1, color in bars:
        draw.rounded_rectangle(
            [u(BAR_X), u(cy - bar_h / 2), u(bx1), u(cy + bar_h / 2)],
            radius=u(bar_h / 2), fill=color)

    canvas = Image.alpha_composite(canvas, overlay)
    return canvas.resize((size, size), Image.LANCZOS)


def _dib_bytes(im):
    """把图片编码成 ICO 里的 BMP(DIB) 条目：BITMAPINFOHEADER + BGRA 倒序行 + 空 AND 掩码"""
    w, h = im.size
    rgba = np.array(im.convert('RGBA'), dtype=np.uint8)
    bgra = rgba[::-1, :, [2, 1, 0, 3]]              # 自下而上，BGRA
    pixels = bgra.tobytes()
    mask_stride = ((w + 31) // 32) * 4              # 1bpp，行按 4 字节对齐
    and_mask = b'\x00' * (mask_stride * h)
    header = struct.pack('<IiiHHIIiiII',
                         40, w, h * 2, 1, 32, 0,
                         len(pixels) + len(and_mask), 0, 0, 0, 0)
    return header + pixels + and_mask


def _png_bytes(im):
    buf = io.BytesIO()
    im.save(buf, format='PNG', optimize=True)
    return buf.getvalue()


def write_ico(path, images):
    """
    手写 ICO，保证每个尺寸都用我们自己绘制的那一张。

    <=64 用 BMP(DIB) 编码，>=128 用 PNG 压缩，这是兼容性最好的组合：
    老接口只认 DIB，256x256 用 DIB 会让文件白白大出 250KB。
    """
    entries = []
    for im in images:
        data = _dib_bytes(im) if im.width <= 64 else _png_bytes(im)
        entries.append((im.width, im.height, data))

    offset = 6 + 16 * len(entries)
    out = bytearray(struct.pack('<HHH', 0, 1, len(entries)))
    for w, h, data in entries:
        out += struct.pack('<BBBBHHII',
                           0 if w >= 256 else w, 0 if h >= 256 else h,
                           0, 0, 1, 32, len(data), offset)
        offset += len(data)
    for _, _, data in entries:
        out += data

    with open(path, 'wb') as f:
        f.write(bytes(out))
    return len(out)


def make_preview(images, path):
    """
    上排：各尺寸原始大小（看真实观感）
    下排：小尺寸按整数倍放大（看像素细节有没有糊）
    背景用浅灰，蓝色图标在白底上边界不明显。
    """
    gap = 14
    by_size = {im.width: im for im in images}
    zoom_targets = [(16, 6), (20, 5), (24, 4), (32, 3), (48, 2)]
    zoomed = [by_size[s].resize((s * f, s * f), Image.NEAREST)
              for s, f in zoom_targets if s in by_size]

    row1_w = sum(im.width for im in images) + gap * (len(images) + 1)
    row2_w = sum(im.width for im in zoomed) + gap * (len(zoomed) + 1)
    row1_h = max(im.height for im in images)
    row2_h = max(im.height for im in zoomed)

    canvas = Image.new('RGBA', (max(row1_w, row2_w), row1_h + row2_h + gap * 3),
                       (238, 238, 238, 255))
    x = gap
    for im in images:
        canvas.alpha_composite(im, (x, gap + (row1_h - im.height) // 2))
        x += im.width + gap
    x, y = gap, gap * 2 + row1_h
    for im in zoomed:
        canvas.alpha_composite(im, (x, y + (row2_h - im.height) // 2))
        x += im.width + gap
    canvas.save(path)


def main():
    images = [_render(size) for size in ICO_SIZES]

    ico_path = os.path.join(OUT_DIR, 'icon.ico')
    png_path = os.path.join(OUT_DIR, 'icon.png')
    preview_path = os.path.join(OUT_DIR, 'icon_preview.png')

    size_bytes = write_ico(ico_path, images)
    images[-1].save(png_path)
    make_preview(images, preview_path)

    print(f'已生成 {ico_path}  ({size_bytes / 1024:.1f} KB, '
          f'{len(ICO_SIZES)} 个尺寸: {ICO_SIZES})')
    print(f'已生成 {png_path}')
    print(f'已生成 {preview_path}')

    # 回读校验：确认写出来的 ICO 能被正常解析
    with Image.open(ico_path) as check:
        got = sorted(check.ico.sizes())
    want = sorted((s, s) for s in ICO_SIZES)
    if got != want:
        print(f'校验失败：读回的尺寸 {got} 与预期 {want} 不一致')
        return 1
    print(f'校验通过：读回尺寸 {got}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
