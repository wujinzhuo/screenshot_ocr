"""
主窗口 - 截屏OCR程序的主界面
"""
import sys
import os
from typing import Optional
from datetime import datetime
from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, 
    QPushButton, QTextEdit, QLabel,
    QSplitter, QStatusBar, QMenuBar, QMenu, QAction,
    QFileDialog, QMessageBox, QApplication,
    QShortcut, QCheckBox, QTabWidget
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QRect, QTimer, QSettings, QBuffer, QIODevice
from PyQt5.QtGui import QPixmap, QKeySequence, QPainter, QColor, QTextCursor
from PIL import Image
import io

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ocr_engines.engine_manager import OCREngineManager
from ocr_engines.base_engine import OCRResult
from utils.screenshot import ScreenCapture, ClipboardManager
from gui.region_selector import RegionSelector


class LogRedirector:
    """重定向print输出到日志控件"""
    def __init__(self, text_widget, original_stdout):
        self.text_widget = text_widget
        self.original_stdout = original_stdout
    
    def write(self, text):
        if text.strip():
            timestamp = datetime.now().strftime("%H:%M:%S")
            self.text_widget.append(f"[{timestamp}] {text.rstrip()}")
            self.text_widget.moveCursor(QTextCursor.End)
        if self.original_stdout:
            self.original_stdout.write(text)
    
    def flush(self):
        if self.original_stdout:
            self.original_stdout.flush()


class OCRWorker(QThread):
    """OCR识别工作线程"""
    finished = pyqtSignal(OCRResult)
    error = pyqtSignal(str)
    
    def __init__(self, engine_manager: OCREngineManager, image: Image.Image):
        super().__init__()
        self.engine_manager = engine_manager
        self.image = image
    
    def run(self):
        try:
            result = self.engine_manager.recognize(self.image)
            self.finished.emit(result)
        except Exception as e:
            self.error.emit(str(e))


class ImagePreviewWidget(QLabel):
    """图片预览控件"""
    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(200, 150)
        self.setStyleSheet("QLabel { background-color: #2b2b2b; border: 1px solid #555; border-radius: 4px; }")
        self.setText("截图预览区域\n点击「截屏识别」或按F4开始")
        self._original_pixmap = None
        self._ocr_result = None
        self._show_boxes = True
    
    def set_image(self, pixmap: QPixmap, ocr_result: OCRResult = None):
        self._original_pixmap = pixmap
        self._ocr_result = ocr_result
        self._update_display()
    
    def set_show_boxes(self, show: bool):
        self._show_boxes = show
        self._update_display()
    
    def _update_display(self):
        if not self._original_pixmap:
            return
        scaled = self._original_pixmap.scaled(self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        if self._ocr_result and self._show_boxes and self._ocr_result.boxes:
            scale_x = scaled.width() / self._original_pixmap.width()
            scale_y = scaled.height() / self._original_pixmap.height()
            painter = QPainter(scaled)
            painter.setPen(QColor(0, 174, 255, 200))
            for box in self._ocr_result.boxes:
                if len(box) >= 4:
                    points = [(int(p[0] * scale_x), int(p[1] * scale_y)) for p in box[:4]]
                    for i in range(4):
                        painter.drawLine(points[i][0], points[i][1], points[(i+1)%4][0], points[(i+1)%4][1])
            painter.end()
        self.setPixmap(scaled)
    
    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_display()
    
    def clear_image(self):
        self._original_pixmap = None
        self._ocr_result = None
        self.setText("截图预览区域\n点击「截屏识别」或按F4开始")


class MainWindow(QMainWindow):
    """主窗口"""
    
    def __init__(self):
        super().__init__()
        
        self.engine_manager = OCREngineManager()
        self.screen_capture = ScreenCapture()
        self.region_selector = None
        self.current_image: Optional[Image.Image] = None
        self.current_pixmap: Optional[QPixmap] = None
        self.ocr_worker: Optional[OCRWorker] = None
        self.settings = QSettings('ScreenshotOCR', 'Settings')
        
        self._init_ui()
        self._init_shortcuts()
        self._load_settings()
        self._setup_logging()
        self._init_region_selector()
        self._init_engine()
    
    def _setup_logging(self):
        """设置日志重定向"""
        self._original_stdout = sys.stdout
        self._original_stderr = sys.stderr
        sys.stdout = LogRedirector(self.log_text, self._original_stdout)
        sys.stderr = LogRedirector(self.log_text, self._original_stderr)
        self.log("日志系统初始化完成")
    
    def log(self, message: str):
        """添加日志"""
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.log_text.append(f"[{timestamp}] {message}")
        self.log_text.moveCursor(QTextCursor.End)
    
    def _init_engine(self):
        """初始化OCR引擎"""
        self.log("正在检测OCR引擎...")
        self.log(f"运行环境: {sys.executable} | frozen={getattr(sys, 'frozen', False)}")
        if self.engine_manager.is_available():
            self.log("RapidOCR引擎可用，正在初始化...")
            if self.engine_manager.initialize():
                self.status_bar.showMessage("RapidOCR引擎已就绪 - 按F4截屏识别")
                self.label_engine.setText("✓ RapidOCR")
                self.label_engine.setStyleSheet("color: #4ec9b0;")
                self.log("RapidOCR引擎初始化成功")
            else:
                self.status_bar.showMessage("RapidOCR引擎初始化失败")
                self.label_engine.setText("✗ 初始化失败")
                self.label_engine.setStyleSheet("color: #f44747;")
                self.log("RapidOCR引擎初始化失败")
                self.log(f"失败详情:\n{self.engine_manager.get_last_error()}")
        else:
            self.status_bar.showMessage("RapidOCR引擎不可用")
            self.label_engine.setText("✗ 不可用")
            self.label_engine.setStyleSheet("color: #f44747;")
            self.log("RapidOCR引擎不可用，详细原因如下：")
            self.log(self.engine_manager.get_last_error())
    
    def _init_region_selector(self):
        """初始化区域选择器"""
        try:
            self.region_selector = RegionSelector(self)
            self.region_selector.region_selected.connect(self._on_region_selected)
            self.region_selector.selection_cancelled.connect(self._on_selection_cancelled)
            self.log("区域选择器初始化完成")
        except Exception as e:
            self.log(f"区域选择器初始化失败: {e}")
            self.region_selector = None
    
    def _init_ui(self):
        """初始化UI"""
        self.setWindowTitle("截屏OCR识别工具")
        from utils.resources import app_icon
        self.setWindowIcon(app_icon())
        self.setMinimumSize(900, 600)
        
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(10, 10, 10, 10)
        main_layout.setSpacing(10)
        
        # 工具栏
        toolbar_layout = QHBoxLayout()
        
        self.btn_screenshot = QPushButton("📷 截屏识别 (F4)")
        self.btn_screenshot.setMinimumHeight(40)
        self.btn_screenshot.setStyleSheet("""
            QPushButton { background-color: #0078d4; color: white; border: none; border-radius: 4px; font-size: 14px; padding: 8px 20px; }
            QPushButton:hover { background-color: #106ebe; }
            QPushButton:pressed { background-color: #005a9e; }
        """)
        self.btn_screenshot.clicked.connect(self.start_screenshot)
        toolbar_layout.addWidget(self.btn_screenshot)
        
        self.btn_clipboard = QPushButton("📋 剪贴板识别")
        self.btn_clipboard.setMinimumHeight(40)
        self.btn_clipboard.clicked.connect(self.recognize_from_clipboard)
        toolbar_layout.addWidget(self.btn_clipboard)
        
        self.btn_open = QPushButton("📁 打开图片")
        self.btn_open.setMinimumHeight(40)
        self.btn_open.clicked.connect(self.open_image_file)
        toolbar_layout.addWidget(self.btn_open)
        
        toolbar_layout.addStretch()
        
        engine_label = QLabel("引擎:")
        toolbar_layout.addWidget(engine_label)
        self.label_engine = QLabel("检测中...")
        toolbar_layout.addWidget(self.label_engine)
        
        main_layout.addLayout(toolbar_layout)
        
        # 主内容区域
        splitter = QSplitter(Qt.Horizontal)
        
        # 左侧：图片预览
        left_panel = QWidget()
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(0, 0, 0, 0)
        
        preview_label = QLabel("图片预览")
        preview_label.setStyleSheet("font-weight: bold; font-size: 13px;")
        left_layout.addWidget(preview_label)
        
        self.image_preview = ImagePreviewWidget()
        left_layout.addWidget(self.image_preview, 1)
        
        self.chk_show_boxes = QCheckBox("显示识别文本框")
        self.chk_show_boxes.setChecked(True)
        self.chk_show_boxes.toggled.connect(self.image_preview.set_show_boxes)
        left_layout.addWidget(self.chk_show_boxes)
        
        splitter.addWidget(left_panel)
        
        # 右侧：结果和日志（使用TabWidget）
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)
        
        self.tab_widget = QTabWidget()
        
        # Tab 1: 识别结果
        result_tab = QWidget()
        result_layout = QVBoxLayout(result_tab)
        result_layout.setContentsMargins(5, 5, 5, 5)
        
        result_header = QHBoxLayout()
        self.label_confidence = QLabel("")
        self.label_confidence.setStyleSheet("color: #888;")
        result_header.addWidget(self.label_confidence)
        result_header.addStretch()
        
        self.btn_copy = QPushButton("📋 复制")
        self.btn_copy.clicked.connect(self.copy_result)
        result_header.addWidget(self.btn_copy)
        
        self.btn_clear = QPushButton("🗑 清空")
        self.btn_clear.clicked.connect(self.clear_result)
        result_header.addWidget(self.btn_clear)
        
        result_layout.addLayout(result_header)
        
        self.text_result = QTextEdit()
        self.text_result.setPlaceholderText("识别结果将显示在这里...")
        self.text_result.setStyleSheet("QTextEdit { font-size: 14px; border: 1px solid #555; border-radius: 4px; padding: 8px; }")
        result_layout.addWidget(self.text_result, 1)
        
        self.tab_widget.addTab(result_tab, "识别结果")
        
        # Tab 2: 日志
        log_tab = QWidget()
        log_layout = QVBoxLayout(log_tab)
        log_layout.setContentsMargins(5, 5, 5, 5)
        
        log_header = QHBoxLayout()
        log_header.addStretch()
        self.btn_clear_log = QPushButton("清空日志")
        self.btn_clear_log.clicked.connect(self.clear_log)
        log_header.addWidget(self.btn_clear_log)
        log_layout.addLayout(log_header)
        
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setStyleSheet("QTextEdit { font-family: Consolas, monospace; font-size: 12px; border: 1px solid #555; border-radius: 4px; padding: 5px; background-color: #1a1a1a; }")
        log_layout.addWidget(self.log_text, 1)
        
        self.tab_widget.addTab(log_tab, "日志")
        
        right_layout.addWidget(self.tab_widget)
        splitter.addWidget(right_panel)
        splitter.setSizes([400, 500])
        
        main_layout.addWidget(splitter, 1)
        
        # 状态栏
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("正在初始化...")
        
        # 菜单栏
        self._init_menu()
    
    def _init_menu(self):
        """初始化菜单栏"""
        menubar = self.menuBar()
        
        file_menu = menubar.addMenu("文件")
        open_action = QAction("打开图片", self)
        open_action.setShortcut("Ctrl+O")
        open_action.triggered.connect(self.open_image_file)
        file_menu.addAction(open_action)
        
        save_action = QAction("保存结果", self)
        save_action.setShortcut("Ctrl+S")
        save_action.triggered.connect(self.save_result)
        file_menu.addAction(save_action)
        
        file_menu.addSeparator()
        exit_action = QAction("退出", self)
        exit_action.setShortcut("Ctrl+Q")
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)
        
        edit_menu = menubar.addMenu("编辑")
        copy_action = QAction("复制结果", self)
        copy_action.setShortcut("Ctrl+Shift+C")
        copy_action.triggered.connect(self.copy_result)
        edit_menu.addAction(copy_action)
        
        clear_action = QAction("清空结果", self)
        clear_action.triggered.connect(self.clear_result)
        edit_menu.addAction(clear_action)
        
        help_menu = menubar.addMenu("帮助")
        about_action = QAction("关于", self)
        about_action.triggered.connect(self._show_about)
        help_menu.addAction(about_action)
    
    def _init_shortcuts(self):
        """初始化快捷键"""
        self.shortcut_screenshot = QShortcut(QKeySequence("F4"), self)
        self.shortcut_screenshot.activated.connect(self.start_screenshot)
    
    def _load_settings(self):
        """加载设置"""
        geometry = self.settings.value('geometry')
        if geometry:
            self.restoreGeometry(geometry)
    
    def _save_settings(self):
        """保存设置"""
        self.settings.setValue('geometry', self.saveGeometry())
    
    def clear_log(self):
        """清空日志"""
        self.log_text.clear()
    
    def start_screenshot(self):
        """开始截屏"""
        try:
            self.log("开始截屏...")
            self.hide()
            QApplication.processEvents()
            QTimer.singleShot(300, self._do_screenshot)
        except Exception as e:
            self.log(f"截屏启动失败: {e}")
            self.show()
    
    def _do_screenshot(self):
        """执行截屏"""
        try:
            if self.region_selector is None:
                self._init_region_selector()
            if self.region_selector:
                self.region_selector.start_selection()
            else:
                self.log("区域选择器不可用")
                self.show()
                self.activateWindow()
        except Exception as e:
            self.log(f"截屏执行失败: {e}")
            import traceback
            traceback.print_exc()
            self.show()
            self.activateWindow()
    
    def _on_region_selected(self, rect: QRect):
        """区域选择完成"""
        try:
            self.log(f"选择区域: {rect.width()}x{rect.height()}")
            pixmap = self.region_selector.get_selected_image()
            
            if pixmap and not pixmap.isNull():
                self.current_pixmap = pixmap
                
                qbuffer = QBuffer()
                qbuffer.open(QIODevice.WriteOnly)
                pixmap.save(qbuffer, "PNG")
                qbuffer.close()
                
                buffer = io.BytesIO(qbuffer.data().data())
                self.current_image = Image.open(buffer).copy()
                
                self.image_preview.set_image(pixmap)
                self._start_ocr()
            else:
                self.log("截图失败或区域无效")
                self.status_bar.showMessage("截图失败或区域无效")
        except Exception as e:
            self.log(f"处理截图错误: {e}")
            import traceback
            traceback.print_exc()
        finally:
            self.show()
            self.activateWindow()
            self.raise_()
    
    def _on_selection_cancelled(self):
        """选择取消"""
        self.log("截屏已取消")
        self.show()
        self.activateWindow()
        self.raise_()
        self.status_bar.showMessage("已取消截屏")
    
    def recognize_from_clipboard(self):
        """从剪贴板识别"""
        self.log("从剪贴板获取图片...")
        image = ClipboardManager.get_image()
        
        if image:
            self.log(f"剪贴板图片: {image.size}")
            self.current_image = image.copy()
            
            buffer = io.BytesIO()
            image.save(buffer, "PNG")
            buffer.seek(0)
            
            self.current_pixmap = QPixmap()
            self.current_pixmap.loadFromData(buffer.getvalue())
            
            self.image_preview.set_image(self.current_pixmap)
            self._start_ocr()
        else:
            self.log("剪贴板中没有图片")
            QMessageBox.information(self, "提示", "剪贴板中没有图片")
    
    def open_image_file(self):
        """打开图片文件"""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "打开图片", "",
            "图片文件 (*.png *.jpg *.jpeg *.bmp *.gif *.webp);;所有文件 (*)"
        )
        
        if file_path:
            self.log(f"打开文件: {file_path}")
            self.current_image = Image.open(file_path)
            self.current_pixmap = QPixmap(file_path)
            self.image_preview.set_image(self.current_pixmap)
            self._start_ocr()
    
    def _start_ocr(self):
        """开始OCR识别"""
        if not self.current_image:
            return
        
        if not self.engine_manager.is_initialized():
            self.log("引擎未初始化，正在初始化...")
            if not self.engine_manager.initialize():
                self.log("OCR引擎初始化失败")
                QMessageBox.warning(self, "错误", "OCR引擎初始化失败")
                return
        
        self.log("开始OCR识别...")
        self.status_bar.showMessage("正在识别...")
        self.text_result.setPlaceholderText("识别中，请稍候...")
        
        self.ocr_worker = OCRWorker(self.engine_manager, self.current_image)
        self.ocr_worker.finished.connect(self._on_ocr_finished)
        self.ocr_worker.error.connect(self._on_ocr_error)
        self.ocr_worker.start()
    
    def _on_ocr_finished(self, result: OCRResult):
        """OCR完成"""
        line_count = len(result.lines) if result.lines else len(result.text.splitlines())
        self.log(f"识别完成: {line_count}行 / {len(result.text)}字符, "
                 f"置信度{result.confidence:.1%}")
        self.text_result.setText(result.text)
        self.label_confidence.setText(
            f"置信度: {result.confidence:.1%} | {line_count} 行 / {len(result.text)} 字符")
        self.status_bar.showMessage(f"识别完成 - {line_count} 行 / {len(result.text)} 字符")
        self.tab_widget.setCurrentIndex(0)  # 切换到结果tab
        
        if self.current_pixmap:
            self.image_preview.set_image(self.current_pixmap, result)
    
    def _on_ocr_error(self, error_msg: str):
        """OCR错误"""
        self.log(f"识别错误: {error_msg}")
        self.status_bar.showMessage(f"识别错误: {error_msg}")
        QMessageBox.warning(self, "识别错误", f"OCR识别失败:\n{error_msg}")
    
    def copy_result(self):
        """复制识别结果"""
        text = self.text_result.toPlainText()
        if text:
            ClipboardManager.copy_text(text)
            self.status_bar.showMessage("已复制到剪贴板")
            self.log("结果已复制到剪贴板")
    
    def clear_result(self):
        """清空结果"""
        self.text_result.clear()
        self.image_preview.clear_image()
        self.label_confidence.clear()
        self.current_image = None
        self.current_pixmap = None
        self.status_bar.showMessage("已清空")
        self.log("已清空结果")
    
    def save_result(self):
        """保存识别结果"""
        text = self.text_result.toPlainText()
        if not text:
            QMessageBox.information(self, "提示", "没有可保存的内容")
            return
        
        file_path, _ = QFileDialog.getSaveFileName(
            self, "保存结果", "", "文本文件 (*.txt);;所有文件 (*)"
        )
        
        if file_path:
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(text)
            self.status_bar.showMessage(f"已保存到: {file_path}")
            self.log(f"结果已保存到: {file_path}")
    
    def _show_about(self):
        """显示关于对话框"""
        QMessageBox.about(self, "关于",
            """<h3>截屏OCR识别工具</h3>
            <p>版本: 1.0.0</p>
            <p>OCR引擎: RapidOCR</p>
            <p>快捷键: F4 截屏识别</p>""")
    
    def closeEvent(self, event):
        """关闭事件"""
        # 恢复stdout/stderr
        sys.stdout = self._original_stdout
        sys.stderr = self._original_stderr
        self._save_settings()
        self.screen_capture.cleanup()
        self.engine_manager.cleanup()
        event.accept()
