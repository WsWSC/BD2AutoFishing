"""主視窗：執行控制、參數設定、地圖切換三個分頁"""
from PyQt6.QtGui import QTextCursor
from PyQt6.QtWidgets import (QLabel, QMainWindow, QPushButton, QTabWidget, QTextEdit,
                             QVBoxLayout, QWidget)

from core.bot_logic import FishingBot
from gui import styles
from gui.map_tab import MapTab
from gui.settings_tab import SettingsTab
from utils.config_manager import ConfigManager


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("BrownDust II Auto Fishing System v2.0")
        self.resize(600, 500)

        self.cfg = ConfigManager()
        self.bot = FishingBot(self.cfg)

        self.tab_console = self._build_console_tab()
        self.tab_settings = SettingsTab(self.cfg)
        self.tab_map = MapTab(self.cfg, self.bot.map_switcher.setting)

        self.tabs = QTabWidget()
        self.tabs.addTab(self.tab_console, "🎣 執行控制")
        self.tabs.addTab(self.tab_settings, "⚙️ 參數設定")
        self.tabs.addTab(self.tab_map, "🗺️ 地圖切換")
        central = QWidget()
        QVBoxLayout(central).addWidget(self.tabs)
        self.setCentralWidget(central)

        self.status_label = QLabel("就緒")
        self.statusBar().addWidget(self.status_label)

        self.bot.log_signal.connect(self.append_log)
        self.bot.status_signal.connect(self.status_label.setText)
        self.bot.finished.connect(self.on_bot_finished)
        self.tab_settings.message.connect(self.append_log)
        self.tab_map.message.connect(self.append_log)
        self.tab_map.switch_requested.connect(self.switch_map_now)

        self.append_log("本軟體完全免費！\n原作者開源地址：https://github.com/BiggestBears/BD2AutoFishing\n"
                        "如果你是付費購買的，請立即退款並舉報商家。")
        self.append_log("----")
        self.append_log("系統就緒。請確認遊戲視窗已開啟，並配置好 ROI 區域。")

    def _build_console_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setStyleSheet(styles.LOG_VIEW)
        layout.addWidget(self.log_text)

        self.btn_toggle = QPushButton("啟動掛機")
        self.btn_toggle.setMinimumHeight(40)
        self.btn_toggle.setStyleSheet(styles.START_BUTTON)
        self.btn_toggle.clicked.connect(self.toggle_bot)
        layout.addWidget(self.btn_toggle)
        return tab

    def toggle_bot(self):
        if self.bot.isRunning():
            self.bot.stop()
            self.btn_toggle.setEnabled(False)  # 防止重複點選，等待執行緒結束
            self.status_label.setText("正在停止...")
        else:
            self.bot.start()
            self.btn_toggle.setText("停止執行")
            self.btn_toggle.setStyleSheet(styles.STOP_BUTTON)
            self.status_label.setText("正在執行...")

    def switch_map_now(self):
        self.tabs.setCurrentWidget(self.tab_console)
        self.append_log("🗺️ 等可以拋竿時就開始換地圖...")
        self.bot.switch_requested = True
        if not self.bot.isRunning():
            self.bot.switch_only = True
            self.toggle_bot()

    def on_bot_finished(self):
        self.btn_toggle.setText("啟動掛機")
        self.btn_toggle.setStyleSheet(styles.START_BUTTON)
        self.btn_toggle.setEnabled(True)
        self.status_label.setText("已停止")
        self.append_log("--- 腳本已結束 ---")

    def append_log(self, msg):
        self.log_text.append(msg)
        self.log_text.moveCursor(QTextCursor.MoveOperation.End)  # 自動捲到底部
