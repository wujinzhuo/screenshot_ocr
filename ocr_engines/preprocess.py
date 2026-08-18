"""
OCR 前处理

屏幕截图和拍照/扫描件差别很大：
  - 字号小（正文常见 12~20px），直接喂给模型识别率很差，需要先放大；
  - 深色主题是浅字深底，模型主要在深字浅底上训练，反色后明显更准；
  - 框选出来的常是窄长条，尺寸差异极大，放大倍数必须有上限，否则推理会很慢。

这里只做纯函数，不依赖具体引擎。
"""
from typing import Tuple

import numpy as np

# 放大后的像素上限，超过就按比例收敛（CPU 上 4M 像素的检测大约 1~2 秒）
MAX_PIXELS = 4_000_000
# 必须与引擎的 det_limit_side_len 一致：检测会把长边超过该值的图缩回去，
# 所以放大到这个尺寸以上是白费力气（实测 1920x1080 的截图放大 1.4~1.8 倍，
# 准确率没有变化，只是更慢）。
DET_LIMIT_SIDE = 1920
# 识别模型的输入高度是 48，实测文字高度落在 32~64 之间效果最好，
# 放大到 4 倍以上（字高 ~76px）反而会掉点
TARGET_TEXT_HEIGHT = 48
MIN_TEXT_HEIGHT = 32
MAX_TEXT_HEIGHT = 64
# 缩放倍数的硬边界
MIN_SCALE = 0.5
MAX_SCALE = 6.0
# 灰度中位数低于该值就认为是深色背景（中位数比均值稳，背景占多数像素）
DARK_MEDIAN = 110


def to_rgb_array(image) -> np.ndarray:
    """PIL 图像 → RGB 的 uint8 数组"""
    if image.mode != 'RGB':
        image = image.convert('RGB')
    return np.asarray(image, dtype=np.uint8)


def gray_median(arr: np.ndarray) -> float:
    """灰度中位数。取样计算，大图上省时间。"""
    if arr.ndim == 3:
        gray = (arr[..., 0] * 0.299 + arr[..., 1] * 0.587 + arr[..., 2] * 0.114)
    else:
        gray = arr
    step = max(1, int((gray.size / 200_000) ** 0.5))
    return float(np.median(gray[::step, ::step]))


def is_dark_background(arr: np.ndarray) -> bool:
    """是否深色背景（浅字深底）"""
    return gray_median(arr) < DARK_MEDIAN


def invert(arr: np.ndarray) -> np.ndarray:
    """反色。深色主题的截图反色后接近常规的深字浅底。"""
    return 255 - arr


def clamp_scale(scale: float, width: int, height: int) -> float:
    """
    把缩放倍数收进合理范围：
      - 不超过 [MIN_SCALE, MAX_SCALE]
      - 放大后长边不超过检测上限（超过部分会被检测缩回去，纯浪费）
      - 放大后总像素不超过 MAX_PIXELS
    """
    scale = max(MIN_SCALE, min(MAX_SCALE, scale))

    # 长边上限，但不因此把图缩小（缩小只会丢信息）
    side_cap = max(1.0, DET_LIMIT_SIDE / max(1, max(width, height)))
    scale = min(scale, side_cap)

    if width * height * scale * scale > MAX_PIXELS:
        scale = (MAX_PIXELS / (width * height)) ** 0.5
    return max(MIN_SCALE, scale)


def initial_scale(width: int, height: int) -> float:
    """
    首轮放大倍数。

    还没有检测结果时无法知道字有多大，按经验分两种情况：
    小图基本来自"框选一小段文字"，字号小，放大 2.5 倍（实测比 1x/4x 都好）；
    本身就大的截图字号一般够用，不放大。
    真正的倍数会在第一轮检测拿到字高后再校正。
    """
    pixels = width * height
    scale = 2.5 if (pixels <= 1_200_000 and max(width, height) <= 1600) else 1.0
    return clamp_scale(scale, width, height)


def refine_scale(current_scale: float, median_text_height: float,
                 width: int, height: int) -> float:
    """
    根据第一轮检测到的中位字高校正缩放倍数。

    返回值等于 current_scale 表示不需要重跑。
    """
    if median_text_height <= 1:
        return current_scale
    if MIN_TEXT_HEIGHT <= median_text_height <= MAX_TEXT_HEIGHT:
        return current_scale
    # 大图上字号只是略小时不值得重跑：第二轮检测+识别在 300 万像素上要 1 秒以上，
    # 收益却很有限（检测本身还会把超过 1920px 的边downscale 回去）
    if width * height > 3_000_000 and median_text_height >= 24:
        return current_scale

    wanted = current_scale * (TARGET_TEXT_HEIGHT / median_text_height)
    wanted = clamp_scale(wanted, width, height)
    # 差异太小不值得重跑一次推理
    if abs(wanted - current_scale) / current_scale < 0.15:
        return current_scale
    return wanted


def rescale(arr: np.ndarray, scale: float) -> np.ndarray:
    """按倍数缩放。放大用 CUBIC（文字边缘更锐），缩小用 AREA（不产生摩尔纹）。"""
    if abs(scale - 1.0) < 1e-3:
        return arr
    import cv2

    h, w = arr.shape[:2]
    new_size = (max(1, int(round(w * scale))), max(1, int(round(h * scale))))
    interp = cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA
    return cv2.resize(arr, new_size, interpolation=interp)


def prepare(image, scale: float = None, force_invert: bool = None
            ) -> Tuple[np.ndarray, float, bool]:
    """
    把 PIL 图像转成送进 OCR 的数组。

    Returns:
        (数组, 实际缩放倍数, 是否反色)
    """
    arr = to_rgb_array(image)
    h, w = arr.shape[:2]

    inverted = is_dark_background(arr) if force_invert is None else force_invert
    if inverted:
        arr = invert(arr)

    if scale is None:
        scale = initial_scale(w, h)
    else:
        scale = clamp_scale(scale, w, h)

    return rescale(arr, scale), scale, inverted
