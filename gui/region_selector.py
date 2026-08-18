"""
区域选择器 - 用于选择截屏区域
"""
from PyQt5.QtWidgets import QWidget, QApplication, QDesktopWidget
from PyQt5.QtCore import Qt, QRect, QPoint, pyqtSignal, QTimer
from PyQt5.QtGui import QPainter, QColor, QPen, QPixmap, QCursor
import sys
import traceback


class RegionSelector(QWidget):
    """全屏区域选择器"""
    
    # 信号：选择完成，发送选择的区域
    region_selected = pyqtSignal(QRect)
    # 信号：取消选择
    selection_cancelled = pyqtSignal()
    
    def __init__(self, parent=None):
        super().__init__(None)  # 不设置父窗口，独立窗口
        self.start_pos = None
        self.end_pos = None
        self.is_selecting = False
        self.screenshot = None
        self._parent = parent
        # 截图像素 / 窗口逻辑坐标 的比例。
        # 系统缩放为 125%/150% 时，grabWindow 拿到的是物理像素，
        # 而鼠标事件是逻辑坐标，不换算的话裁出来的区域会偏、会小。
        self._dpr = 1.0
        
        self._init_ui()
    
    def _init_ui(self):
        """初始化UI"""
        # 设置窗口属性：全屏、无边框、置顶
        self.setWindowFlags(
            Qt.FramelessWindowHint | 
            Qt.WindowStaysOnTopHint |
            Qt.BypassWindowManagerHint
        )
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        self.setCursor(QCursor(Qt.CrossCursor))
    
    def start_selection(self):
        """开始区域选择"""
        try:
            # 获取整个桌面的截图（支持多显示器）
            screen = QApplication.primaryScreen()
            if screen is None:
                print("Error: Cannot get primary screen")
                self.selection_cancelled.emit()
                return
            
            # 获取虚拟桌面几何（所有显示器）
            desktop = QDesktopWidget()
            virtual_geometry = desktop.geometry()
            
            # 截取整个桌面
            self.screenshot = screen.grabWindow(
                0,  # 桌面窗口
                virtual_geometry.x(),
                virtual_geometry.y(),
                virtual_geometry.width(),
                virtual_geometry.height()
            )
            
            if self.screenshot.isNull():
                print("Error: Screenshot is null")
                self.selection_cancelled.emit()
                return
            
            # 记录物理像素与逻辑坐标的比例（100% 缩放时为 1.0）
            self._dpr = self.screenshot.width() / max(1, virtual_geometry.width())
            if abs(self._dpr - 1.0) > 0.01:
                print(f"检测到系统缩放，截图 {self.screenshot.width()}px / "
                      f"逻辑宽度 {virtual_geometry.width()} = {self._dpr:.2f}")
            
            # 设置窗口几何
            self.setGeometry(virtual_geometry)
            
            # 重置状态
            self.start_pos = None
            self.end_pos = None
            self.is_selecting = False
            
            # 显示窗口
            self.showFullScreen()
            self.raise_()
            self.activateWindow()
            self.setFocus()
            
        except Exception as e:
            print(f"Error in start_selection: {e}")
            traceback.print_exc()
            self.selection_cancelled.emit()
    
    def paintEvent(self, event):
        """绘制事件"""
        try:
            painter = QPainter(self)
            
            # 绘制截图背景（按窗口逻辑尺寸铺满，缩放不为 100% 时才有实际缩放）
            if self.screenshot and not self.screenshot.isNull():
                painter.drawPixmap(self.rect(), self.screenshot)
            else:
                painter.fillRect(self.rect(), QColor(50, 50, 50))
            
            # 绘制半透明遮罩
            overlay_color = QColor(0, 0, 0, 100)
            painter.fillRect(self.rect(), overlay_color)
            
            # 如果正在选择，绘制选择区域
            if self.start_pos and self.end_pos:
                selection_rect = self._get_selection_rect()
                
                # 清除选择区域的遮罩（显示原图）
                if self.screenshot and not self.screenshot.isNull():
                    painter.drawPixmap(selection_rect, self.screenshot,
                                       self._to_device_rect(selection_rect))
                
                # 绘制选择框边框
                pen = QPen(QColor(0, 174, 255), 2)
                painter.setPen(pen)
                painter.drawRect(selection_rect)
                
                # 显示尺寸信息
                size_text = f"{selection_rect.width()} x {selection_rect.height()}"
                text_x = selection_rect.left()
                text_y = selection_rect.top() - 8
                if text_y < 20:
                    text_y = selection_rect.bottom() + 20
                
                # 绘制文字背景
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(0, 0, 0, 150))
                text_rect = painter.fontMetrics().boundingRect(size_text)
                painter.drawRect(text_x - 2, text_y - text_rect.height(), 
                               text_rect.width() + 4, text_rect.height() + 4)
                
                painter.setPen(QColor(255, 255, 255))
                painter.drawText(text_x, text_y, size_text)
            
            # 绘制提示文字
            painter.setPen(QColor(255, 255, 255))
            hint_text = "Drag to select | ESC to cancel | Right-click to cancel"
            painter.drawText(10, 25, hint_text)
            
        except Exception as e:
            print(f"Error in paintEvent: {e}")
    
    def _get_selection_rect(self) -> QRect:
        """获取规范化的选择矩形"""
        if not self.start_pos or not self.end_pos:
            return QRect()
        
        x1 = min(self.start_pos.x(), self.end_pos.x())
        y1 = min(self.start_pos.y(), self.end_pos.y())
        x2 = max(self.start_pos.x(), self.end_pos.x())
        y2 = max(self.start_pos.y(), self.end_pos.y())
        
        return QRect(x1, y1, x2 - x1, y2 - y1)
    
    def _to_device_rect(self, rect: QRect) -> QRect:
        """逻辑坐标矩形 → 截图里的物理像素矩形"""
        if abs(self._dpr - 1.0) < 0.01:
            return rect
        d = self._dpr
        return QRect(int(round(rect.x() * d)), int(round(rect.y() * d)),
                     int(round(rect.width() * d)), int(round(rect.height() * d)))
    
    def mousePressEvent(self, event):
        """鼠标按下事件"""
        try:
            if event.button() == Qt.LeftButton:
                self.start_pos = event.pos()
                self.end_pos = event.pos()
                self.is_selecting = True
                self.update()
            elif event.button() == Qt.RightButton:
                self._cancel()
        except Exception as e:
            print(f"Error in mousePressEvent: {e}")
    
    def mouseMoveEvent(self, event):
        """鼠标移动事件"""
        if self.is_selecting:
            self.end_pos = event.pos()
            self.update()
    
    def mouseReleaseEvent(self, event):
        """鼠标释放事件"""
        try:
            if event.button() == Qt.LeftButton and self.is_selecting:
                self.is_selecting = False
                self.end_pos = event.pos()
                
                selection_rect = self._get_selection_rect()
                
                # 最小选择区域 5x5
                if selection_rect.width() > 5 and selection_rect.height() > 5:
                    self.hide()
                    # 使用定时器延迟发送信号，确保窗口已隐藏
                    QTimer.singleShot(50, lambda: self.region_selected.emit(selection_rect))
                else:
                    # 区域太小，继续选择
                    self.start_pos = None
                    self.end_pos = None
                    self.update()
        except Exception as e:
            print(f"Error in mouseReleaseEvent: {e}")
            self._cancel()
    
    def keyPressEvent(self, event):
        """键盘事件"""
        if event.key() == Qt.Key_Escape:
            self._cancel()
    
    def _cancel(self):
        """取消选择"""
        self.hide()
        QTimer.singleShot(50, self.selection_cancelled.emit)
    
    def get_selected_image(self) -> QPixmap:
        """获取选择区域的截图"""
        try:
            if self.screenshot and not self.screenshot.isNull() and self.start_pos and self.end_pos:
                rect = self._get_selection_rect()
                if rect.width() > 0 and rect.height() > 0:
                    # 按物理像素裁剪：系统缩放时能拿到更多真实像素，OCR 也更准
                    return self.screenshot.copy(self._to_device_rect(rect))
        except Exception as e:
            print(f"Error in get_selected_image: {e}")
        return QPixmap()
    
    def closeEvent(self, event):
        """关闭事件"""
        event.ignore()  # 阻止关闭，只隐藏
        self.hide()
