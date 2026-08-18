"""
版面重建：把检测框还原成"人读的顺序和换行"

检测模型给出的是一堆互不相关的文本框，同一行文字经常被切成好几段
（标点、空格、中英文混排处都容易断开）。直接按框的顺序用 \n 拼接会得到
"一行文字变成好几行"的结果，这就是输出格式看起来不对的原因。

这里做三件事：
  1. 按垂直重叠把框归到同一行，行内按 x 排序；
  2. 行内合并时按间距和字符类型决定要不要补空格（中文之间不补，英文单词之间补）；
  3. 行间距明显变大时插入空行，还原段落。
"""
from typing import Dict, List, Tuple

# 垂直重叠超过较矮那个框的这个比例，就算同一行
SAME_LINE_OVERLAP = 0.5
# 行内两段之间的水平间距超过字高的这个倍数，视为有空格
WORD_GAP_RATIO = 0.6
# 行距超过"正常行距"的这个倍数，视为换段。
# 用行距（行顶到行顶）而不是字高做基准：不同截图的行间距差别很大，
# 拿字高当尺子会在行距宽松的界面上到处误插空行。
PARAGRAPH_PITCH_RATIO = 1.6


def _bounds(box) -> Tuple[float, float, float, float]:
    """四点框 → (left, top, right, bottom)"""
    xs = [float(p[0]) for p in box]
    ys = [float(p[1]) for p in box]
    return min(xs), min(ys), max(xs), max(ys)


def _is_word_char(ch: str) -> bool:
    """ASCII 字母数字：这类字符相邻时需要空格分隔"""
    return ch.isascii() and (ch.isalnum() or ch in '_')


def _join_fragments(fragments: List[Dict]) -> str:
    """把同一行的若干段文本拼成一行"""
    parts = []
    prev = None
    for frag in fragments:
        text = frag['text']
        if not text:
            continue
        if prev is not None:
            gap = frag['left'] - prev['right']
            ref = (frag['height'] + prev['height']) / 2 or 1.0
            if gap > WORD_GAP_RATIO * ref:
                parts.append(' ')
            elif parts and _is_word_char(parts[-1][-1]) and _is_word_char(text[0]):
                # 两段紧挨着但都是英文/数字，不补空格会把单词粘在一起
                parts.append(' ')
        parts.append(text)
        prev = frag
    return ''.join(parts).strip()


def group_lines(details: List[Dict]) -> List[Dict]:
    """
    把检测结果按行分组。

    Args:
        details: [{'text', 'box', 'confidence'}, ...]，box 为四点坐标

    Returns:
        [{'text', 'left', 'top', 'right', 'bottom', 'confidence', 'parts'}, ...]
        按从上到下排序
    """
    items = []
    for det in details:
        text = str(det.get('text', ''))
        if not text.strip():
            continue
        left, top, right, bottom = _bounds(det['box'])
        items.append({
            'text': text,
            'left': left, 'top': top, 'right': right, 'bottom': bottom,
            'height': max(1.0, bottom - top),
            'center': (top + bottom) / 2,
            'confidence': float(det.get('confidence', 0.0)),
        })

    if not items:
        return []

    # 先按垂直中心排序，再贪心地并到当前行
    items.sort(key=lambda it: (it['center'], it['left']))

    rows: List[List[Dict]] = []
    for item in items:
        placed = False
        for row in reversed(rows):
            top = min(f['top'] for f in row)
            bottom = max(f['bottom'] for f in row)
            overlap = min(bottom, item['bottom']) - max(top, item['top'])
            shorter = min(bottom - top, item['height'])
            if overlap > SAME_LINE_OVERLAP * shorter:
                row.append(item)
                placed = True
                break
        if not placed:
            rows.append([item])

    lines = []
    for row in rows:
        row.sort(key=lambda f: f['left'])
        confidences = [f['confidence'] for f in row]
        lines.append({
            'text': _join_fragments(row),
            'left': min(f['left'] for f in row),
            'top': min(f['top'] for f in row),
            'right': max(f['right'] for f in row),
            'bottom': max(f['bottom'] for f in row),
            'confidence': sum(confidences) / len(confidences),
            'parts': len(row),
        })

    lines.sort(key=lambda ln: (ln['top'], ln['left']))
    return [ln for ln in lines if ln['text']]


def build_text(details: List[Dict]) -> Tuple[str, List[Dict]]:
    """
    检测结果 → 排好版的文本。

    Returns:
        (文本, 行信息列表)
    """
    lines = group_lines(details)
    if not lines:
        return '', []

    pitches = [cur['top'] - prev['top'] for prev, cur in zip(lines, lines[1:])]
    # 基准取偏小的那一档行距（下四分位附近），代表"正常行距"；
    # 用中位数在只有一两处段落间距时会被拉高，反而漏判
    baseline = sorted(pitches)[len(pitches) // 4] if pitches else 0.0

    chunks = [lines[0]['text']]
    for pitch, cur in zip(pitches, lines[1:]):
        if baseline > 0 and pitch > PARAGRAPH_PITCH_RATIO * baseline:
            chunks.append('')  # 空行分段
        chunks.append(cur['text'])

    return '\n'.join(chunks), lines
