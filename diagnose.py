"""
OCR 环境诊断脚本

用途：当程序提示"RapidOCR引擎不可用"时，运行本脚本定位真实原因。
用法：python diagnose.py
"""
import sys
import os
import platform
import traceback


def line(title=""):
    print("-" * 60)
    if title:
        print(title)
        print("-" * 60)


def main():
    line("环境信息")
    print(f"解释器      : {sys.executable}")
    print(f"Python 版本 : {sys.version}")
    print(f"架构        : {platform.machine()} / {platform.architecture()[0]}")
    print(f"工作目录    : {os.getcwd()}")
    print(f"frozen      : {getattr(sys, 'frozen', False)}")

    line("依赖导入检查")
    # 按依赖链顺序检查，先失败的那个就是根因
    checks = [
        ("numpy", "import numpy"),
        ("PIL", "from PIL import Image"),
        ("onnxruntime", "import onnxruntime"),
        ("onnxruntime.capi._pybind_state", "import onnxruntime.capi._pybind_state"),
        ("opencv (cv2)", "import cv2"),
        ("rapidocr_onnxruntime", "import rapidocr_onnxruntime"),
        ("RapidOCR 类", "from rapidocr_onnxruntime import RapidOCR"),
    ]

    first_failure = None
    for name, stmt in checks:
        try:
            exec(stmt, {})
            print(f"[ OK ] {name}")
        except Exception as e:
            print(f"[FAIL] {name} -> {type(e).__name__}: {e}")
            if first_failure is None:
                first_failure = (name, e, traceback.format_exc())

    line("版本信息")
    for mod in ("onnxruntime", "rapidocr_onnxruntime", "numpy", "PyQt5.QtCore"):
        try:
            m = __import__(mod, fromlist=['*'])
            ver = getattr(m, '__version__', None) or getattr(m, 'QT_VERSION_STR', '未知')
            print(f"{mod:<24} {ver}")
        except Exception as e:
            print(f"{mod:<24} 不可用 ({type(e).__name__})")

    if first_failure:
        name, err, tb = first_failure
        line("根因（第一个失败的依赖）")
        print(f"模块: {name}")
        print(tb)
        line("建议")
        if name.startswith("onnxruntime"):
            print("onnxruntime 加载失败，通常是以下原因之一：")
            print(f'  1. 缺少 VC++ 运行库，安装 Microsoft Visual C++ Redistributable (x64)')
            print(f'  2. onnxruntime 未装或版本与 Python {sys.version_info.major}.{sys.version_info.minor} 不匹配：')
            print(f'     "{sys.executable}" -m pip install -U onnxruntime')
        elif name == "opencv (cv2)":
            print(f'  "{sys.executable}" -m pip install opencv-python')
        elif name.startswith("rapidocr"):
            print(f'  "{sys.executable}" -m pip install -U rapidocr-onnxruntime')
        else:
            print(f'  "{sys.executable}" -m pip install -U {name}')
        return 1

    line("实际跑一次 OCR")
    try:
        import numpy as np
        from rapidocr_onnxruntime import RapidOCR
        engine = RapidOCR()
        img = np.full((80, 320, 3), 255, dtype=np.uint8)
        result = engine(img)
        print("RapidOCR 实例化并调用成功，返回:", result)
        line("结论")
        print("环境完全正常。如果程序里仍提示不可用，说明程序运行时用的不是这个解释器，")
        print("或者你运行的是 dist\\ScreenshotOCR.exe（旧的打包产物）。")
        print("请用 run.bat / python main.py 运行源码版本，并对比日志里的\"运行环境\"一行。")
        return 0
    except Exception:
        line("模型加载/推理失败")
        traceback.print_exc()
        print("\n多数是首次运行下载模型失败，或 onnx 模型文件缺失，重装即可：")
        print(f'  "{sys.executable}" -m pip install --force-reinstall rapidocr-onnxruntime')
        return 1


if __name__ == "__main__":
    sys.exit(main())
