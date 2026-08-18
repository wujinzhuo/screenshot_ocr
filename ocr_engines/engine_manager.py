"""
OCR引擎管理器 - 简化版，仅支持RapidOCR
"""
from typing import Optional
from PIL import Image

from .base_engine import OCRResult
from .rapidocr_engine import RapidOCREngine


class OCREngineManager:
    """OCR引擎管理器"""
    
    def __init__(self):
        self._engine: Optional[RapidOCREngine] = None
        self._initialized = False
    
    def initialize(self, language: str = "ch") -> bool:
        """初始化RapidOCR引擎"""
        try:
            self._engine = RapidOCREngine(language=language)
            if self._engine.initialize():
                self._initialized = True
                return True
            return False
        except Exception as e:
            print(f"引擎初始化失败: {e}")
            return False
    
    def is_available(self) -> bool:
        """检查引擎是否可用"""
        return RapidOCREngine.is_available()

    def get_last_error(self) -> str:
        """获取最近一次检测/初始化失败的详细原因"""
        return RapidOCREngine.last_error or "未知原因"
    
    def is_initialized(self) -> bool:
        """检查引擎是否已初始化"""
        return self._initialized
    
    def get_engine_name(self) -> str:
        """获取引擎名称"""
        return "RapidOCR"
    
    def get_engine_info(self) -> dict:
        """获取引擎信息"""
        return {
            'name': 'RapidOCR',
            'description': '基于ONNX的轻量级OCR引擎',
            'available': self.is_available(),
            'initialized': self._initialized
        }
    
    def recognize(self, image: Image.Image) -> OCRResult:
        """识别图片"""
        if not self._initialized:
            if not self.initialize():
                return OCRResult(text="OCR引擎初始化失败", confidence=0.0)
        
        return self._engine.recognize(image)
    
    def cleanup(self):
        """清理资源"""
        if self._engine:
            self._engine.cleanup()
            self._engine = None
            self._initialized = False
