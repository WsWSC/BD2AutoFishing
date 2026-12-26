"""程式進入點"""
import sys
import traceback

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QApplication

from gui.main_window import MainWindow


def main():
    # 高解析度螢幕縮放
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)

    # 微軟正黑體，確保中文字形為台灣標準寫法
    font = QFont("Microsoft JhengHei UI", 9)
    font.setStyleHint(QFont.StyleHint.SansSerif)
    app.setFont(font)

    try:
        window = MainWindow()
        window.show()
        sys.exit(app.exec())
    except Exception:
        # 防止直接閃退看不到錯誤訊息
        print("❌ 致命錯誤:")
        traceback.print_exc()
        input("按 Enter 鍵退出...")


if __name__ == "__main__":
    main()
