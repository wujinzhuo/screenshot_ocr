"""
资源定位与应用图标

源码运行和 PyInstaller 打包后的资源根目录不一样，
统一走 resource_path() 解析，避免到处写 sys._MEIPASS 判断。
"""
import os
import sys


def resource_root() -> str:
    """资源根目录：打包后是解包目录，源码运行是项目根目录"""
    if getattr(sys, 'frozen', False):
        return getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(sys.executable)))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def resource_path(*parts) -> str:
    return os.path.join(resource_root(), *parts)


def icon_path() -> str:
    """
    返回应用图标路径，找不到就返回空字符串。
    优先 .ico（Windows 下多尺寸，任务栏更清晰），其次 .png。
    """
    for name in ('icon.ico', 'icon.png'):
        path = resource_path('assets', name)
        if os.path.isfile(path):
            return path
    return ''


def app_icon():
    """返回 QIcon；拿不到图标时返回空 QIcon（Qt 会退回默认图标）"""
    from PyQt5.QtGui import QIcon

    path = icon_path()
    return QIcon(path) if path else QIcon()


def set_windows_app_id(app_id: str = 'ScreenshotOCR.Tool') -> None:
    """
    设置 Windows 的 AppUserModelID。

    不设的话，源码运行时任务栏会把窗口归到 python.exe 上、
    显示 Python 的图标；设置后才会用我们自己的窗口图标。
    对打包后的 exe 也有好处：任务栏图标不会和其他 Python 程序合并。
    """
    if sys.platform != 'win32':
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except Exception:
        pass  # 老系统上没有这个 API，失败了也不影响功能
