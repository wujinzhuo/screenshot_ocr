# 截屏OCR识别工具

轻量级截屏文字识别工具，基于RapidOCR引擎。

## 功能

- 📷 F4快捷键截屏识别
- 📋 剪贴板图片识别
- 📁 本地图片文件识别
- 🎨 深色主题界面

## 快速使用

### 方式一：运行exe
下载 `ScreenshotOCR.exe` 直接运行

### 方式二：源码运行
```bash
# 安装依赖
pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

# 运行
python main.py
```

### 方式三：自己打包
```bash
build.bat                 # 目录版（推荐）
build.bat --onefile       # 单文件 exe
build.bat --icon-only     # 只重新生成图标
```

## 应用图标

图标是用脚本画出来的（蓝色圆角底 + 白色取景框 + 三行文字，第一行青色高亮），
不需要美工文件，只依赖项目已有的 Pillow + numpy：

```bash
python assets/generate_icon.py
```

生成物：
- `assets/icon.ico` — 9 个尺寸（16~256），exe 图标和窗口图标都用它
- `assets/icon.png` — 256x256 预览
- `assets/icon_preview.png` — 各尺寸并排 + 小尺寸放大，用来检查 16x16 会不会糊

想换配色或版面，改 `assets/generate_icon.py` 顶部的常量后重新生成即可
（`C_LIGHT`/`C_DARK` 是底色渐变，`C_ACCENT` 是高亮行颜色）。
打包时 `build.py` 会检查 `icon.ico`，缺了会自动补生成，并在产物检查里
报告 exe 里实际嵌入了几个图标尺寸。

## 识别质量说明

屏幕文字（小字号、深色主题、窄长选区）和 RapidOCR 的默认设定不太合，
所以识别管线做了这些处理，参数都是实测调出来的：

- **强制走文本检测**。RapidOCR 默认在 `宽/高 > 8` 或 `高 <= 30px` 时跳过检测，
  把整张图当成一行送去识别。框选多行文字时正好命中，几行字被压成一行，
  结果既乱码又没有换行。现在关掉了这条捷径（`width_height_ratio=-1`、`min_height=0`）。
- **小图先放大**。选区较小时放大 2.5 倍再识别（识别模型输入高度是 48，
  字高落在 32~64 之间效果最好）；第一轮检测拿到实际字高后会再校正一次倍数。
  放大不会超过检测的长边上限 1920，超过了检测也会缩回去，纯浪费时间。
- **深色底自动反色**。灰度中位数偏低就判定为浅字深底，反色后再识别。
- **低置信度重试**。平均置信度低于 0.6 时换一种明暗再跑一次，取更好的结果。
- **版面重建**（`ocr_engines/layout.py`）。检测框按垂直重叠归行、行内按 x 排序，
  中文之间不补空格、英文单词之间补空格，行距明显变大时插入空行还原段落。
  不做这一步的话，一行文字会因为标点或中英混排被切成好几行输出。

实测（合成用例，含深/浅底、中英数混排、12px 小字、单行、多段）平均字符错误率
从 0.29 降到 0.01，行数全部与原文一致。识别过程（缩放倍数、是否反色、
检测框数、行数、耗时）会写在界面的「日志」标签页里。

参数集中在 `ocr_engines/rapidocr_engine.py` 的 `ENGINE_KWARGS`
和 `ocr_engines/preprocess.py` 顶部常量里。

## 快捷键

- `F4` - 截屏识别
- `Ctrl+O` - 打开图片
- `Ctrl+S` - 保存结果
- `ESC` - 取消截屏

## 项目结构

```
screenshot_ocr/
├── main.py              # 入口
├── requirements.txt     # 依赖
├── build.bat / build.py # 打包脚本
├── ScreenshotOCR.spec   # PyInstaller 配置
├── assets/
│   ├── generate_icon.py # 图标生成脚本
│   └── icon.ico         # 应用图标（多尺寸）
├── gui/
│   ├── main_window.py   # 主窗口
│   └── region_selector.py # 截屏选择器
├── ocr_engines/
│   ├── base_engine.py   # 引擎基类
│   ├── engine_manager.py # 引擎管理
│   ├── preprocess.py    # 前处理（放大/反色/缩放策略）
│   ├── layout.py        # 版面重建（归行、空格、段落）
│   └── rapidocr_engine.py # RapidOCR引擎
└── utils/
    ├── screenshot.py    # 截屏工具
    └── resources.py     # 资源定位 / 应用图标
```

## 依赖

- Python 3.8+
- PyQt5
- rapidocr-onnxruntime
- pillow, numpy, mss, pyperclip
