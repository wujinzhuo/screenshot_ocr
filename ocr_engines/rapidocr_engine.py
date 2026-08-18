"""
RapidOCR引擎 - 基于ONNX的轻量级OCR
"""
import time
from typing import List, Dict
from PIL import Image
import numpy as np

from .base_engine import BaseOCREngine, OCRResult
from . import layout, preprocess


class RapidOCREngine(BaseOCREngine):
    """RapidOCR引擎 - 轻量级，启动快"""
    
    name = "RapidOCR"
    description = "基于ONNX的轻量级OCR引擎，启动快，无需GPU"
    supported_languages = ['ch', 'en', 'japan', 'korean']
    requires_gpu = False
    
    def __init__(self, language: str = "ch"):
        super().__init__(language)
        # 最近一次识别的过程信息，界面日志用
        self.last_stats: Dict = {}
    
    # 最近一次可用性检测失败的真实原因
    last_error: str = ""

    # ---------------------------------------------------------------- 引擎参数
    # 这几个参数是实测调出来的，改动前请先看注释里的原因。
    ENGINE_KWARGS = {
        # 关键项：RapidOCR 默认在 宽/高 > 8 时直接跳过文本检测，
        # 把整张图当成一行送进识别模型。框选窄长的多行文字正好命中这条捷径，
        # 结果就是几行字被压成一行、输出乱码且没有换行。-1 表示禁用该捷径。
        'width_height_ratio': -1,
        # 同理，默认高度 <= 30px 也会跳过检测
        'min_height': 0,
        # 默认 0.5 会把偏低置信度的行整行丢掉，屏幕小字很容易被误杀。
        # 宁可给出一行不太准的文字，也别静默丢内容。
        'text_score': 0.35,
        # 180° 方向分类对屏幕截图没用（截图不会倒置），关掉省一次推理，
        # 也避免把正常文字误判成倒置后翻转导致乱码
        'use_angle_cls': False,
        # 检测输入的缩放策略。默认 limit_type=min 会把小图强行放大到最短边 736，
        # 一个 538x54 的窄条会被放大成 7300x736，既慢又过度放大。
        # 改成 max 之后小图不再被自动放大，缩放完全由 preprocess 控制。
        'det_model_path': None,  # 必须一起传，rapidocr 的参数更新逻辑会读这个键
        'det_limit_type': 'max',
        'det_limit_side_len': 1920,
        # 稍微放宽检测阈值 + 扩大框，避免小字被切掉边缘笔画
        'det_box_thresh': 0.4,
        'det_unclip_ratio': 1.8,
    }
    # 置信度低于此值时，换一种前处理（反色）再试一次
    RETRY_CONFIDENCE = 0.6

    @classmethod
    def is_available(cls) -> bool:
        """
        检查引擎是否可用

        注意：不能只捕获 ImportError 就笼统报"未安装"。
        rapidocr_onnxruntime 会连带 import onnxruntime，
        DLL 加载失败同样抛 ImportError，需要区分开。
        """
        import sys
        import traceback

        cls.last_error = ""
        try:
            import importlib
            importlib.import_module('rapidocr_onnxruntime')
            from rapidocr_onnxruntime import RapidOCR  # noqa: F401
            return True
        except ModuleNotFoundError as e:
            # 真正的"没装"：区分是 rapidocr 本身还是它的依赖
            missing = getattr(e, 'name', '') or str(e)
            if missing.startswith('rapidocr'):
                cls.last_error = (
                    f"未安装 rapidocr-onnxruntime（缺少模块 {missing}）\n"
                    f"当前解释器: {sys.executable}"
                )
            else:
                cls.last_error = (
                    f"rapidocr-onnxruntime 已安装，但缺少依赖模块 {missing}\n"
                    f"请执行: \"{sys.executable}\" -m pip install {missing}"
                )
            return False
        except ImportError as e:
            # 典型场景：onnxruntime 的 DLL 加载失败（缺 VC++ 运行库 / 与 PyQt5 自带运行库冲突）
            hint = ""
            msg = str(e)
            if 'onnxruntime_pybind11_state' in msg or 'DLL load failed' in msg:
                hint = (
                    "\n【排查提示】onnxruntime 原生模块初始化失败，常见原因：\n"
                    "  1. onnxruntime 在 PyQt5 之后才被导入。PyQt5/Qt5/bin 里有一份较旧的 "
                    "msvcp140.dll/vcruntime140.dll，会让 onnxruntime 绑错运行库。\n"
                    "     解决：在导入 PyQt5 之前先 import onnxruntime（main.py 已做此处理）。\n"
                    "  2. 系统缺少 Microsoft Visual C++ Redistributable (x64)。\n"
                )
            cls.last_error = (
                f"导入 rapidocr-onnxruntime 失败（不是没安装，是加载出错）: {e}\n"
                f"当前解释器: {sys.executable}\n"
                f"frozen={getattr(sys, 'frozen', False)}\n"
                f"onnxruntime 是否已预加载: {'onnxruntime' in sys.modules}"
                f"{hint}\n"
                f"{traceback.format_exc()}"
            )
            return False
        except Exception as e:
            cls.last_error = (
                f"检测 rapidocr-onnxruntime 时发生异常: {type(e).__name__}: {e}\n"
                f"当前解释器: {sys.executable}\n"
                f"{traceback.format_exc()}"
            )
            return False
    
    def initialize(self) -> bool:
        """初始化RapidOCR"""
        import sys
        import traceback
        try:
            from rapidocr_onnxruntime import RapidOCR
            
            self._model = RapidOCR(**self.ENGINE_KWARGS)
            self._initialized = True
            print("RapidOCR初始化成功（已启用小字放大、深色底反色、版面重建）")
            return True
        except ImportError as e:
            type(self).last_error = (
                f"导入 rapidocr-onnxruntime 失败: {e}\n"
                f"当前解释器: {sys.executable}\n{traceback.format_exc()}"
            )
            print(type(self).last_error)
            return False
        except Exception as e:
            type(self).last_error = (
                f"RapidOCR 初始化失败: {type(e).__name__}: {e}\n{traceback.format_exc()}"
            )
            print(type(self).last_error)
            return False
    
    # ---------------------------------------------------------------- 内部工具
    @staticmethod
    def _parse(raw) -> List[Dict]:
        """RapidOCR 的返回值 → [{'text','box','confidence'}]（坐标仍是缩放后的）"""
        if raw is None:
            return []
        rows = raw[0] if isinstance(raw, tuple) else raw
        if not rows:
            return []

        details = []
        for line in rows:
            try:
                box = line[0]
                text = str(line[1])
                conf = float(line[2]) if len(line) > 2 else 0.9
            except (IndexError, TypeError, ValueError) as e:
                print(f"解析OCR结果行时出错: {e}, line={line}")
                continue
            details.append({'text': text, 'box': box, 'confidence': conf})
        return details

    @staticmethod
    def _quality(details: List[Dict]) -> float:
        """
        结果好坏的打分：按字符数加权的置信度之和。

        单纯比平均置信度会偏向"只认出两个字但很确定"的结果，
        加权之后既看准不准，也看认出了多少内容。
        """
        return sum(d['confidence'] * len(d['text'].strip()) for d in details)

    @staticmethod
    def _median_text_height(details: List[Dict]) -> float:
        """检测框的中位高度（缩放后的坐标系）"""
        if not details:
            return 0.0
        heights = sorted(
            max(float(p[1]) for p in d['box']) - min(float(p[1]) for p in d['box'])
            for d in details
        )
        return heights[len(heights) // 2]

    @staticmethod
    def _rescale_boxes(details: List[Dict], scale: float) -> List[Dict]:
        """把框坐标还原到原图尺度，界面画框和版面重建都用原图坐标"""
        if abs(scale - 1.0) < 1e-6:
            return details
        out = []
        for d in details:
            box = [[float(p[0]) / scale, float(p[1]) / scale] for p in d['box']]
            out.append({**d, 'box': box})
        return out

    def _run_once(self, arr: np.ndarray) -> List[Dict]:
        """跑一次检测+识别；检测不到任何框时退化成整图单行识别"""
        details = self._parse(self._model(arr))
        if details:
            return details

        # 兜底：det 没框出东西（常见于只有一个词、或对比度很低的窄条），
        # 直接把整张图当成一行交给识别模型，至少给出内容。
        try:
            rec_res, _ = self._model.text_recognizer([arr])
        except Exception as e:
            print(f"整图单行识别兜底失败: {e}")
            return []

        h, w = arr.shape[:2]
        out = []
        for text, score in rec_res or []:
            if str(text).strip():
                out.append({
                    'text': str(text),
                    'box': [[0, 0], [w, 0], [w, h], [0, h]],
                    'confidence': float(score),
                    'fallback': True,
                })
        return out

    def recognize(self, image: Image.Image) -> OCRResult:
        """
        识别图片。

        管线：反色判定 → 放大 → 检测+识别 → 按字高校正倍数重跑（必要时）
              → 低置信度时换反色重试 → 版面重建。
        """
        if not self._initialized:
            if not self.initialize():
                return OCRResult(text="", confidence=0.0)

        started = time.time()
        try:
            width, height = image.size
            stats = {'size': (width, height)}

            # ---- 第一轮：按经验倍数放大，深色底自动反色
            arr, scale, inverted = preprocess.prepare(image)
            details = self._run_once(arr)
            stats['pass1'] = {'scale': round(scale, 2), 'inverted': inverted,
                              'boxes': len(details)}

            # ---- 第二轮：用检测到的字高校正缩放倍数
            # 走了整图兜底时，"字高"其实是整张图的高度，没有参考价值，跳过校正
            fell_back = any(d.get('fallback') for d in details)
            text_height = self._median_text_height(details)
            if details and not fell_back:
                better = preprocess.refine_scale(scale, text_height, width, height)
                if abs(better - scale) > 1e-3:
                    arr2, scale2, _ = preprocess.prepare(
                        image, scale=better, force_invert=inverted)
                    details2 = self._run_once(arr2)
                    stats['pass2'] = {'scale': round(scale2, 2),
                                      'boxes': len(details2),
                                      'text_height': round(text_height, 1)}
                    if self._quality(details2) > self._quality(details):
                        details, scale = details2, scale2
                        stats['pass2']['used'] = True

            # ---- 第三轮：结果不理想时，换一种明暗再试
            confidences = [d['confidence'] for d in details]
            avg_conf = sum(confidences) / len(confidences) if confidences else 0.0
            if avg_conf < self.RETRY_CONFIDENCE:
                arr3, scale3, _ = preprocess.prepare(
                    image, scale=scale, force_invert=not inverted)
                details3 = self._run_once(arr3)
                stats['retry'] = {'inverted': not inverted, 'boxes': len(details3)}
                if self._quality(details3) > self._quality(details):
                    details, scale, inverted = details3, scale3, not inverted
                    stats['retry']['used'] = True

            if not details:
                self.last_stats = stats
                print(f"未识别到文字（{width}x{height}，"
                      f"缩放{scale:.2f}x，反色{inverted}）")
                return OCRResult(text="", confidence=0.0)

            # ---- 坐标还原 + 版面重建
            details = self._rescale_boxes(details, scale)
            text, lines = layout.build_text(details)

            confidences = [d['confidence'] for d in details]
            avg_conf = sum(confidences) / len(confidences)

            stats.update({
                'scale': round(scale, 2), 'inverted': inverted,
                'boxes': len(details), 'lines': len(lines),
                'elapsed': round(time.time() - started, 2),
            })
            self.last_stats = stats
            print(f"识别完成: {width}x{height} → 缩放{scale:.2f}x"
                  f"{'（已反色）' if inverted else ''}，"
                  f"检测框{len(details)}个 → {len(lines)}行，"
                  f"耗时{stats['elapsed']}s")

            return OCRResult(
                text=text,
                boxes=[d['box'] for d in details],
                confidence=avg_conf,
                details=details,
                lines=lines,
            )

        except Exception as e:
            import traceback
            print(f"RapidOCR识别错误: {e}")
            traceback.print_exc()
            return OCRResult(text=f"识别出错: {e}", confidence=0.0)
