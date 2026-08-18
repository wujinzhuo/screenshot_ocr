# -*- mode: python ; coding: utf-8 -*-
"""
截屏OCR识别工具 PyInstaller 打包配置

不要直接手改路径，所有路径都在构建时动态解析。
推荐通过 build.py / build.bat 调用，也可以直接:
    pyinstaller ScreenshotOCR.spec --noconfirm

可用环境变量:
    SOCR_ONEFILE=1   打成单文件 exe（默认是 onedir 目录版，启动更快）
    SOCR_CONSOLE=1   保留控制台窗口（调试用）
"""
import os
import sys

from PyInstaller.utils.hooks import (collect_data_files, collect_dynamic_libs,
                                     collect_submodules)

PROJECT_ROOT = os.path.abspath(SPECPATH)  # noqa: F821  SPECPATH 由 PyInstaller 注入

ONEFILE = os.environ.get('SOCR_ONEFILE') == '1'
CONSOLE = os.environ.get('SOCR_CONSOLE') == '1'

# ---------------------------------------------------------------- 数据文件
# rapidocr 的 onnx 模型和 config.yaml 必须带上，
# 它在运行时按 Path(__file__).parent 定位这些文件。
datas = collect_data_files(
    'rapidocr_onnxruntime',
    include_py_files=False,
    includes=['**/*.yaml', '**/*.yml', '**/*.onnx', '**/*.txt'],
)

# ---------------------------------------------------------------- 图标
# exe 图标由下面 EXE(icon=...) 指定；
# 同时把图标文件带进包里，运行时窗口/任务栏也用同一张。
ICON_ICO = os.path.join(PROJECT_ROOT, 'assets', 'icon.ico')
ICON_PNG = os.path.join(PROJECT_ROOT, 'assets', 'icon.png')

if not os.path.isfile(ICON_ICO):
    # 图标是脚本生成的，产物不进版本库时这里补生成一次
    print('[spec] 未找到 assets/icon.ico，尝试运行 assets/generate_icon.py 生成')
    import subprocess
    subprocess.run([sys.executable,
                    os.path.join(PROJECT_ROOT, 'assets', 'generate_icon.py')],
                   cwd=PROJECT_ROOT, check=False)

for icon_file in (ICON_ICO, ICON_PNG):
    if os.path.isfile(icon_file):
        datas.append((icon_file, 'assets'))

EXE_ICON = ICON_ICO if os.path.isfile(ICON_ICO) else None
print(f'[spec] exe 图标: {EXE_ICON or "未设置（将使用 PyInstaller 默认图标）"}')

# ---------------------------------------------------------------- 二进制
# onnxruntime 的原生 DLL（onnxruntime_pybind11_state.pyd 及其依赖）
binaries = collect_dynamic_libs('onnxruntime')

# ---------------------------------------------------------------- 隐式导入
hiddenimports = [
    # 本项目的模块在函数内部才 import，Analysis 扫不到
    'gui', 'gui.main_window', 'gui.region_selector',
    'ocr_engines', 'ocr_engines.base_engine',
    'ocr_engines.engine_manager', 'ocr_engines.rapidocr_engine',
    'ocr_engines.preprocess', 'ocr_engines.layout',
    'utils.resources',
    'utils', 'utils.screenshot',
    # 第三方
    'onnxruntime', 'onnxruntime.capi', 'onnxruntime.capi._pybind_state',
    # ch_ppocr_v3_det/utils.py 依赖这几个，靠静态分析也能扫到，写上更保险
    'pyclipper', 'six', 'shapely', 'shapely.geometry',
    'PIL.Image', 'PIL.ImageDraw', 'PIL.ImageQt',
    'numpy', 'cv2', 'mss', 'pyperclip', 'yaml',
    'PyQt5.QtCore', 'PyQt5.QtGui', 'PyQt5.QtWidgets',
]

# rapidocr 的检测/识别/分类模块是 importlib 动态加载的，静态分析扫不到，
# 整包收进来，再由运行时钩子把顶层别名指过去。
hiddenimports += collect_submodules('rapidocr_onnxruntime')

# ---------------------------------------------------------------- 排除项
excludes = [
    # onnxruntime 的训练/量化工具链，推理不需要，能省很多体积
    'onnx', 'onnxruntime.quantization', 'onnxruntime.transformers',
    'onnxruntime.backend', 'onnxruntime.tools', 'onnxruntime.training',
    # 常见的体积大户
    'torch', 'torchvision', 'tensorflow', 'matplotlib', 'scipy',
    'pandas', 'sklearn', 'IPython', 'jupyter', 'notebook',
    'tkinter', 'test', 'unittest', 'pydoc_data',
    # 用不到的 Qt 组件
    'PyQt5.QtWebEngine', 'PyQt5.QtWebEngineWidgets', 'PyQt5.QtWebKit',
    'PyQt5.QtBluetooth', 'PyQt5.QtMultimedia', 'PyQt5.QtQuick',
    'PyQt5.QtQml', 'PyQt5.Qt3DCore', 'PyQt5.QtSql', 'PyQt5.QtTest',
    'PyQt5.QtDesigner', 'PyQt5.QtHelp',
]


# ------------------------------------------------------- VC++ 运行库修正
# PyQt5 在 PyQt5/Qt5/bin 里自带一套旧的 msvcp140/vcruntime140/concrt140。
# 如果把这套旧的打进包，程序目录会优先于 System32 被搜索，
# onnxruntime_pybind11_state.pyd 绑到旧运行库上就会报
# "DLL load failed ... 动态链接库(DLL)初始化例程失败"（Windows 错误 1114）。
# 这里统一替换为 System32 中的较新版本，保证包内运行库够新且自包含。
_VC_RUNTIME_DLLS = {
    'msvcp140.dll', 'msvcp140_1.dll', 'msvcp140_2.dll',
    'msvcp140_atomic_wait.dll', 'msvcp140_codecvt_ids.dll',
    'vcruntime140.dll', 'vcruntime140_1.dll',
    'concrt140.dll',
}


def _prefer_system_vcruntime(toc):
    """把 TOC 里的 VC++ 运行库替换成 System32 版本"""
    system32 = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32')
    result = []
    replaced = []
    for entry in toc:
        dest, src, kind = entry[0], entry[1], entry[2]
        filename = os.path.basename(dest)
        if filename.lower() in _VC_RUNTIME_DLLS:
            candidate = os.path.join(system32, filename)
            if os.path.isfile(candidate) and os.path.normcase(candidate) != os.path.normcase(src or ''):
                replaced.append(f'{dest}: {src} -> {candidate}')
                result.append((dest, candidate, kind))
                continue
        result.append(entry)
    if replaced:
        print('[spec] 已用 System32 版本替换 VC++ 运行库:')
        for item in replaced:
            print('  ', item)
    return result


a = Analysis(
    ['main.py'],
    pathex=[PROJECT_ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[
        os.path.join(PROJECT_ROOT, 'pyinstaller_hooks',
                     'rthook_rapidocr_alias.py'),
    ],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

a.binaries = _prefer_system_vcruntime(a.binaries)

pyz = PYZ(a.pure)

if ONEFILE:
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name='ScreenshotOCR',
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        # UPX 压缩过的 onnxruntime DLL 可能加载失败，这里关掉
        upx=False,
        upx_exclude=[],
        runtime_tmpdir=None,
        console=CONSOLE,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
        icon=EXE_ICON,
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name='ScreenshotOCR',
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=CONSOLE,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
        icon=EXE_ICON,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        upx_exclude=[],
        name='ScreenshotOCR',
    )
