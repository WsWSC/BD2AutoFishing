from PyQt6.QtWidgets import QApplication, QWidget, QVBoxLayout, QLabel, QSizeGrip
from PyQt6.QtCore import Qt, pyqtSignal, QRect, QPoint
from PyQt6.QtGui import QColor, QPalette, QCursor

class ROISelector(QWidget):
    """
    視覺化區域選擇器
    特點：無邊框、半透明、可拖拽、可縮放
    """
    roi_confirmed = pyqtSignal(list)  # 訊號：傳送 [x, y, w, h]

    def __init__(self, default_rect=None):
        super().__init__()
        
        # 1. 視窗屬性設定
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        
        # 2. 設定初始位置和大小
        if default_rect and len(default_rect) == 4:
            self.setGeometry(*default_rect)
        else:
            self.setGeometry(100, 100, 400, 100)
        self._ensure_on_screen()
            
        # 3. UI 佈局
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        
        # 背景容器 (用於顯示邊框和半透明色)
        self.container = QWidget(self)
        self.container.setStyleSheet("""
            QWidget {
                background-color: rgba(0, 255, 0, 40);
                border: 2px solid #00FF00;
            }
            QLabel {
                color: #00FF00;
                font-weight: bold;
                background-color: rgba(0, 0, 0, 150);
                padding: 4px;
                border: none;
            }
        """)
        self.layout.addWidget(self.container)
        
        # 內部佈局
        container_layout = QVBoxLayout(self.container)
        container_layout.setContentsMargins(0, 0, 0, 0)
        
        # 提示標籤
        self.lbl_info = QLabel("【拖拽】移動位置  【右下角】調整大小\n【雙擊】儲存區域  【ESC】取消")
        self.lbl_info.setAlignment(Qt.AlignmentFlag.AlignCenter)
        container_layout.addWidget(self.lbl_info, 0, Qt.AlignmentFlag.AlignCenter)
        
        # 右下角縮放手柄
        # 注意：在Frameless模式下，需要手動新增QSizeGrip才能縮放
        self.grip = QSizeGrip(self.container)
        # 將手柄固定在右下角
        container_layout.addWidget(self.grip, 0, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignRight)

        # 拖拽相關變數
        self.old_pos = None

    def _ensure_on_screen(self):
        """若選取框不完整落在任何螢幕內 (例如沿用其他解析度的座標)，移到滑鼠所在螢幕中央"""
        rect = self.geometry()
        for screen in QApplication.screens():
            if screen.geometry().contains(rect):
                return
        screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        area = screen.availableGeometry()
        w = min(rect.width(), area.width())
        h = min(rect.height(), area.height())
        self.setGeometry(area.x() + (area.width() - w) // 2,
                         area.y() + (area.height() - h) // 2, w, h)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.old_pos = event.globalPosition().toPoint()

    def mouseMoveEvent(self, event):
        if self.old_pos:
            delta = event.globalPosition().toPoint() - self.old_pos
            self.move(self.x() + delta.x(), self.y() + delta.y())
            self.old_pos = event.globalPosition().toPoint()

    def mouseReleaseEvent(self, event):
        self.old_pos = None

    def mouseDoubleClickEvent(self, event):
        """雙擊確認選擇"""
        if event.button() == Qt.MouseButton.LeftButton:
            rect = self.geometry()
            # 轉換為 [x, y, w, h] 格式
            final_roi = [rect.x(), rect.y(), rect.width(), rect.height()]
            print(f"[ROI Selector] Selected: {final_roi}")
            self.roi_confirmed.emit(final_roi)
            self.close()

    def keyPressEvent(self, event):
        """ESC 取消"""
        if event.key() == Qt.Key.Key_Escape:
            self.close()