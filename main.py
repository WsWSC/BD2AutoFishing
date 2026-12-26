import sys
import traceback
from PyQt6.QtWidgets import QApplication

# 確保能找到包
sys.path.append(".")

from gui.main_window import MainWindow

def main():
    # 高分屏適配 (High DPI Scaling)
    try:
        from PyQt6.QtCore import Qt
        QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    except Exception:
        pass

    app = QApplication(sys.argv)

    # 使用繁體中文字型 (微軟正黑體)，確保中文字形為台灣標準寫法
    from PyQt6.QtGui import QFont
    font = QFont("Microsoft JhengHei UI", 9)
    font.setStyleHint(QFont.StyleHint.SansSerif)
    app.setFont(font)

    try:
        window = MainWindow()
        window.show()
        sys.exit(app.exec())
        
    except Exception as e:
        # 嚴重錯誤捕獲，防止直接閃退看不到報錯
        print("❌ 致命錯誤:")
        traceback.print_exc()
        input("按 Enter 鍵退出...")

if __name__ == "__main__":
    main()