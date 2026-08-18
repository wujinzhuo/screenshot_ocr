"""
截屏OCR识别工具 - 主入口
"""
import sys
import os

# 确保模块路径正确
if getattr(sys, 'frozen', False):
    # 打包后的exe
    base_path = sys._MEIPASS
    # 添加onnxruntime capi路径到DLL搜索路径
    onnx_capi = os.path.join(base_path, 'onnxruntime', 'capi')
    if os.path.exists(onnx_capi):
        os.add_dll_directory(onnx_capi)
        os.environ['PATH'] = onnx_capi + os.pathsep + os.environ.get('PATH', '')
else:
    # 源码运行
    base_path = os.path.dirname(os.path.abspath(__file__))

# 添加到模块搜索路径
if base_path not in sys.path:
    sys.path.insert(0, base_path)


def _preload_onnxruntime():
    """
    必须在导入 PyQt5 之前加载 onnxruntime。

    原因：PyQt5 自带一份较旧的 msvcp140.dll / vcruntime140.dll（位于 PyQt5/Qt5/bin），
    导入 PyQt5 会把该目录加入 DLL 搜索路径。之后再导入 onnxruntime，
    其原生模块 onnxruntime_pybind11_state.pyd 会绑到这份旧运行库上，
    导致 "DLL load failed ... 动态链接库(DLL)初始化例程失败"（Windows 错误 1114）。
    先导入 onnxruntime，它会从 System32 拿到正确版本的运行库，Qt 随后复用同一份即可。
    """
    try:
        import onnxruntime  # noqa: F401
        return True, ""
    except Exception as e:
        import traceback
        return False, f"{type(e).__name__}: {e}\n{traceback.format_exc()}"


_ONNX_PRELOAD_OK, _ONNX_PRELOAD_ERROR = _preload_onnxruntime()

from PyQt5.QtWidgets import QApplication
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont


def _selftest() -> int:
    """
    无界面自检：验证 onnxruntime / rapidocr 在当前（尤其是打包后）环境能真正跑起来。

    因为发布版是 console=False 的窗口程序，标准输出不可见，
    所以结果同时写到可执行文件同级目录的 selftest.log 里，供打包脚本读取。
    返回 0 表示全部通过。
    """
    lines = []
    ok = True

    def emit(msg):
        lines.append(msg)
        print(msg)

    emit(f"frozen        : {getattr(sys, 'frozen', False)}")
    emit(f"可执行文件    : {sys.executable}")
    emit(f"base_path     : {base_path}")

    if _ONNX_PRELOAD_OK:
        import onnxruntime
        emit(f"onnxruntime   : OK {onnxruntime.__version__}")
    else:
        emit(f"onnxruntime   : FAIL\n{_ONNX_PRELOAD_ERROR}")
        ok = False

    if ok:
        try:
            from ocr_engines.engine_manager import OCREngineManager
            manager = OCREngineManager()
            if not manager.is_available():
                emit(f"引擎可用性    : FAIL\n{manager.get_last_error()}")
                ok = False
            elif not manager.initialize():
                emit(f"引擎初始化    : FAIL\n{manager.get_last_error()}")
                ok = False
            else:
                emit("引擎初始化    : OK")
                from PIL import Image, ImageDraw
                image = Image.new("RGB", (400, 100), "white")
                ImageDraw.Draw(image).text((20, 35), "Hello OCR 12345", fill="black")
                result = manager.recognize(image)
                emit(f"识别结果      : {result.text!r} (置信度 {result.confidence:.3f})")
                if not result.text.strip():
                    emit("识别结果为空，模型文件可能没有打包进来")
                    ok = False
        except Exception as e:
            import traceback
            emit(f"自检异常      : {type(e).__name__}: {e}\n{traceback.format_exc()}")
            ok = False

    emit("SELFTEST_RESULT: " + ("PASS" if ok else "FAIL"))

    log_dir = os.path.dirname(os.path.abspath(sys.executable)) \
        if getattr(sys, 'frozen', False) else base_path
    try:
        with open(os.path.join(log_dir, 'selftest.log'), 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines) + '\n')
    except OSError:
        pass

    return 0 if ok else 1


def main():
    """主函数"""
    from utils.resources import app_icon, set_windows_app_id

    # 必须在创建窗口之前设置，否则任务栏会沿用 python.exe 的图标
    set_windows_app_id()

    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    
    app = QApplication(sys.argv)
    app.setApplicationName("截屏OCR识别工具")
    app.setOrganizationName("ScreenshotOCR")
    app.setApplicationVersion("1.0.0")
    app.setWindowIcon(app_icon())
    app.setFont(QFont("Microsoft YaHei", 9))
    app.setStyle('Fusion')
    
    # 深色主题
    app.setStyleSheet("""
    QMainWindow, QWidget { background-color: #1e1e1e; color: #d4d4d4; }
    QMenuBar { background-color: #2d2d2d; color: #d4d4d4; }
    QMenuBar::item:selected { background-color: #3d3d3d; }
    QMenu { background-color: #2d2d2d; color: #d4d4d4; border: 1px solid #3d3d3d; }
    QMenu::item:selected { background-color: #094771; }
    QPushButton { background-color: #3c3c3c; color: #d4d4d4; border: 1px solid #555; border-radius: 4px; padding: 6px 12px; min-height: 20px; }
    QPushButton:hover { background-color: #4c4c4c; border-color: #666; }
    QPushButton:pressed { background-color: #2c2c2c; }
    QTextEdit { background-color: #1e1e1e; color: #d4d4d4; border: 1px solid #3d3d3d; border-radius: 4px; }
    QLabel { color: #d4d4d4; }
    QCheckBox { color: #d4d4d4; }
    QStatusBar { background-color: #007acc; color: white; }
    QSplitter::handle { background-color: #3d3d3d; }
    QScrollBar:vertical { background-color: #1e1e1e; width: 12px; }
    QScrollBar::handle:vertical { background-color: #3d3d3d; border-radius: 6px; min-height: 20px; }
    QMessageBox { background-color: #2d2d2d; }
    QMessageBox QLabel { color: #d4d4d4; }
    QTabWidget::pane { border: 1px solid #3d3d3d; }
    QTabBar::tab { background-color: #2d2d2d; color: #d4d4d4; padding: 8px 16px; }
    QTabBar::tab:selected { background-color: #1e1e1e; border-bottom: 2px solid #007acc; }
    """)
    
    from gui.main_window import MainWindow
    window = MainWindow()

    # 预加载失败时把真实原因显示在界面日志里
    if not _ONNX_PRELOAD_OK:
        window.log("onnxruntime 预加载失败，OCR 将不可用：")
        window.log(_ONNX_PRELOAD_ERROR)

    window.show()
    
    sys.exit(app.exec_())


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(_selftest())
    main()
