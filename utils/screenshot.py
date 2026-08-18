"""
截屏模块
"""
import sys
from typing import Optional
from PIL import Image


class ScreenCapture:
    """屏幕截图工具"""
    
    def __init__(self):
        self._mss = None
        try:
            import mss
            self._mss = mss.mss()
        except ImportError:
            print("警告: mss库未安装")
    
    def capture_full_screen(self, monitor: int = 0) -> Optional[Image.Image]:
        """截取全屏"""
        if not self._mss:
            return None
        try:
            monitor_info = self._mss.monitors[monitor]
            screenshot = self._mss.grab(monitor_info)
            return Image.frombytes('RGB', screenshot.size, screenshot.bgra, 'raw', 'BGRX')
        except Exception as e:
            print(f"全屏截图失败: {e}")
            return None
    
    def capture_region(self, x: int, y: int, width: int, height: int) -> Optional[Image.Image]:
        """截取指定区域"""
        if not self._mss:
            return None
        try:
            region = {'left': x, 'top': y, 'width': width, 'height': height}
            screenshot = self._mss.grab(region)
            return Image.frombytes('RGB', screenshot.size, screenshot.bgra, 'raw', 'BGRX')
        except Exception as e:
            print(f"区域截图失败: {e}")
            return None
    
    def cleanup(self):
        """清理资源"""
        if self._mss:
            self._mss.close()
            self._mss = None


class ClipboardManager:
    """剪贴板管理器"""
    
    @staticmethod
    def copy_text(text: str):
        """复制文本到剪贴板"""
        try:
            import pyperclip
            pyperclip.copy(text)
        except ImportError:
            pass
    
    @staticmethod
    def get_text() -> str:
        """从剪贴板获取文本"""
        try:
            import pyperclip
            return pyperclip.paste()
        except ImportError:
            return ""
    
    @staticmethod
    def get_image() -> Optional[Image.Image]:
        """从剪贴板获取图片"""
        try:
            from PIL import ImageGrab
            return ImageGrab.grabclipboard()
        except Exception:
            return None
