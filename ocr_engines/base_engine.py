"""
OCR引擎基类 - 定义所有OCR引擎的统一接口
"""
from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional, Tuple
from PIL import Image
import numpy as np


class OCRResult:
    """OCR识别结果类"""
    
    def __init__(self, text: str = "", boxes: List[List[int]] = None, 
                 confidence: float = 0.0, details: List[Dict] = None,
                 lines: List[Dict] = None):
        self.text = text  # 完整识别文本（已按版面重建，含换行/空行）
        self.boxes = boxes or []  # 文本框坐标列表
        self.confidence = confidence  # 整体置信度
        self.details = details or []  # 详细识别结果 [{text, box, confidence}, ...]
        # 版面重建后的行信息 [{text, left, top, right, bottom, confidence, parts}, ...]
        self.lines = lines or []
    
    def __str__(self):
        return self.text
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'text': self.text,
            'boxes': self.boxes,
            'confidence': self.confidence,
            'details': self.details,
            'lines': self.lines
        }


class BaseOCREngine(ABC):
    """OCR引擎基类"""
    
    # 引擎名称
    name: str = "BaseEngine"
    # 引擎描述
    description: str = "基础OCR引擎"
    # 支持的语言列表
    supported_languages: List[str] = []
    # 是否需要GPU
    requires_gpu: bool = False
    
    def __init__(self, language: str = "ch"):
        """
        初始化OCR引擎
        
        Args:
            language: 识别语言，默认中文
        """
        self.language = language
        self._initialized = False
        self._model = None
    
    @abstractmethod
    def initialize(self) -> bool:
        """
        初始化引擎，加载模型
        
        Returns:
            是否初始化成功
        """
        pass
    
    @abstractmethod
    def recognize(self, image: Image.Image) -> OCRResult:
        """
        识别图片中的文字
        
        Args:
            image: PIL图像对象
            
        Returns:
            OCRResult对象
        """
        pass
    
    def recognize_from_array(self, image_array: np.ndarray) -> OCRResult:
        """
        从numpy数组识别文字
        
        Args:
            image_array: numpy数组格式的图像
            
        Returns:
            OCRResult对象
        """
        image = Image.fromarray(image_array)
        return self.recognize(image)
    
    def recognize_from_file(self, image_path: str) -> OCRResult:
        """
        从文件路径识别文字
        
        Args:
            image_path: 图像文件路径
            
        Returns:
            OCRResult对象
        """
        image = Image.open(image_path)
        return self.recognize(image)
    
    @classmethod
    def is_available(cls) -> bool:
        """
        检查引擎是否可用（依赖是否安装）
        子类应该重写此方法
        
        Returns:
            是否可用
        """
        return False
    
    def set_language(self, language: str):
        """
        设置识别语言
        
        Args:
            language: 语言代码
        """
        if language in self.supported_languages:
            self.language = language
            # 可能需要重新初始化
            self._initialized = False
        else:
            raise ValueError(f"不支持的语言: {language}. 支持: {self.supported_languages}")
    
    def cleanup(self):
        """清理资源"""
        self._model = None
        self._initialized = False
    
    def __del__(self):
        self.cleanup()
    
    def get_info(self) -> Dict[str, Any]:
        """获取引擎信息"""
        return {
            'name': self.name,
            'description': self.description,
            'supported_languages': self.supported_languages,
            'requires_gpu': self.requires_gpu,
            'available': self.is_available(),
            'initialized': self._initialized,
            'current_language': self.language
        }
