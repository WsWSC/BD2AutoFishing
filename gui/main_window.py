import sys
from PyQt6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, 
                             QPushButton, QTextEdit, QLabel, QTabWidget, 
                             QGroupBox, QFormLayout, QDoubleSpinBox, QMessageBox,
                             QApplication, QButtonGroup, QCheckBox, QComboBox,
                             QGridLayout, QSpinBox)
from PyQt6.QtCore import pyqtSlot, Qt
from PyQt6.QtGui import QIcon, QTextCursor, QColor

from utils.config_manager import ConfigManager
from utils import game_window
from core.bot_logic import FishingBot
from core.map_switcher import MAP_NAMES
from gui.roi_selector import ROISelector
from gui.hsv_tuner import HSVTuner

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("BrownDust II Auto Fishing System v2.0")
        self.resize(600, 500)
        
        # 1. 初始化核心元件
        self.cfg = ConfigManager()
        self.bot = FishingBot(self.cfg)
        self.roi_selector = None
        self.hsv_tuner = None       # 保持 HSV 視窗引用
        self.current_roi_key = None # 標記當前正在設定哪個 ROI

        # 2. 構建介面
        self.init_ui()

        # 3. 連線訊號
        self.connect_signals()

        # 4. 載入初始日誌
        self.append_log("本軟體完全免費！\n開源地址：https://github.com/BiggestBears/BD2AutoFishing\n如果你是付費購買的，請立即退款並舉報商家。")
        self.append_log("----")
        self.append_log("系統就緒。請確認遊戲視窗已開啟，並配置好 ROI 區域。")

    def init_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)

        # === 頂部 Tab 頁 ===
        self.tabs = QTabWidget()
        main_layout.addWidget(self.tabs)

        # Tab 1: 執行控制台
        self.tab_console = QWidget()
        self._init_console_tab()
        self.tabs.addTab(self.tab_console, "🎣 執行控制")

        # Tab 2: 參數設定
        self.tab_settings = QWidget()
        self._init_settings_tab()
        self.tabs.addTab(self.tab_settings, "⚙️ 參數設定")

        # Tab 3: 地圖切換
        self.tab_map = QWidget()
        self._init_map_tab()
        self.tabs.addTab(self.tab_map, "🗺️ 地圖切換")

        # === 底部狀態列 ===
        self.status_label = QLabel("就緒")
        self.statusBar().addWidget(self.status_label)

    def _init_console_tab(self):
        layout = QVBoxLayout(self.tab_console)

        # 日誌顯示區
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setStyleSheet("background-color: #1e1e1e; color: #00ff00; font-family: Consolas;")
        layout.addWidget(self.log_text)

        # 按鈕區
        btn_layout = QHBoxLayout()
        
        self.btn_toggle = QPushButton("啟動掛機")
        self.btn_toggle.setMinimumHeight(40)
        self.btn_toggle.setStyleSheet("background-color: #28a745; color: white; font-weight: bold;")
        self.btn_toggle.clicked.connect(self.toggle_bot)

        btn_layout.addWidget(self.btn_toggle)
        layout.addLayout(btn_layout)

    def _init_settings_tab(self):
        layout = QVBoxLayout(self.tab_settings)

        # --- ROI 設定 ---
        group_roi = QGroupBox("區域檢測 (ROI)")
        roi_layout = QVBoxLayout()
        
        # 1. 小遊戲區域
        roi_hint = QLabel("區域以遊戲畫面比例記錄，遊戲視窗移動或改變大小後不需重新框選。")
        roi_hint.setStyleSheet("color: gray;")
        roi_hint.setWordWrap(True)
        roi_layout.addWidget(roi_hint)

        self.lbl_roi_minigame = QLabel()
        roi_layout.addWidget(self.lbl_roi_minigame)
        
        self.btn_set_roi_game = QPushButton("🎯 設定小遊戲區域")
        self.btn_set_roi_game.clicked.connect(lambda: self.open_roi_selector('minigame'))
        roi_layout.addWidget(self.btn_set_roi_game)

        # 2. 咬鉤區域
        self.lbl_roi_bite = QLabel()
        roi_layout.addWidget(self.lbl_roi_bite)

        self.btn_set_roi_bite = QPushButton("🎯 設定咬鉤檢測區域")
        self.btn_set_roi_bite.clicked.connect(lambda: self.open_roi_selector('bite'))
        roi_layout.addWidget(self.btn_set_roi_bite)

        # 3. 提示資訊區域 (新增)
        self.lbl_roi_msg = QLabel()
        roi_layout.addWidget(self.lbl_roi_msg)

        self.btn_set_roi_msg = QPushButton("🎯 設定提示資訊區域")
        self.btn_set_roi_msg.setToolTip("框選螢幕上會出現【背包已滿】或【位置錯誤】文字的區域")
        self.btn_set_roi_msg.clicked.connect(lambda: self.open_roi_selector('msg_tips'))
        roi_layout.addWidget(self.btn_set_roi_msg)
        
        self.refresh_roi_labels()
        group_roi.setLayout(roi_layout)
        layout.addWidget(group_roi)

        # --- 遊戲參數 ---
        group_params = QGroupBox("遊戲參數微調")
        form_layout = QFormLayout()
        
        self.spin_cast = QDoubleSpinBox()
        self.spin_cast.setRange(0.1, 2.0)
        self.spin_cast.setSingleStep(0.1)
        self.spin_cast.setValue(self.cfg.get('game_params', 'cast_duration', 0.5))
        form_layout.addRow("拋竿蓄力 (秒):", self.spin_cast)

        self.spin_conf = QDoubleSpinBox()
        self.spin_conf.setRange(0.1, 1.0)
        self.spin_conf.setSingleStep(0.05)
        self.spin_conf.setValue(self.cfg.get('game_params', 'confidence_common', 0.8))
        form_layout.addRow("影像識別置信度:", self.spin_conf)
        
        group_params.setLayout(form_layout)
        layout.addWidget(group_params)

        # --- 顏色校準 ---
        group_color = QGroupBox("視覺識別校準")
        color_layout = QVBoxLayout()
        
        self.btn_tune_yellow = QPushButton("🎨 校準黃色命中區域")
        self.btn_tune_yellow.setToolTip("彈出視覺化的顏色閾值調節視窗")
        self.btn_tune_yellow.clicked.connect(lambda: self.open_hsv_tuner('yellow'))
        color_layout.addWidget(self.btn_tune_yellow)

        self.btn_tune_blue = QPushButton("🎨 校準藍色命中區域")
        self.btn_tune_blue.setToolTip("進度條上沒有黃色區域時，改為命中藍色區域 (優先順序：黃 > 藍)")
        self.btn_tune_blue.clicked.connect(lambda: self.open_hsv_tuner('blue'))
        color_layout.addWidget(self.btn_tune_blue)

        group_color.setLayout(color_layout)
        layout.addWidget(group_color)

        # --- 儲存按鈕 ---
        self.btn_save = QPushButton("💾 儲存配置")
        self.btn_save.clicked.connect(self.save_settings)
        layout.addWidget(self.btn_save)
        
        layout.addStretch() # 頂上去

    def _init_map_tab(self):
        layout = QVBoxLayout(self.tab_map)
        setting = self.bot.map_switcher.setting

        self.chk_map_switch = QCheckBox("使用時間快結束時自動換地圖")
        self.chk_map_switch.setChecked(setting('enabled'))
        self.chk_map_switch.toggled.connect(lambda v: self.set_map_option('enabled', v))
        layout.addWidget(self.chk_map_switch)

        # 釣魚地圖：換完後會回到這裡
        group_home = QGroupBox("我要釣魚的地圖 (換完會回到這裡)")
        grid = QGridLayout()
        self.map_buttons = QButtonGroup(self)  # 同時只能選一個
        for i, name in enumerate(MAP_NAMES):
            btn = QPushButton(name)
            btn.setCheckable(True)
            btn.setMinimumHeight(36)
            btn.setStyleSheet("QPushButton:checked { background-color: #28a745; color: white; font-weight: bold; }")
            btn.setChecked(name == setting('home'))
            self.map_buttons.addButton(btn)
            grid.addWidget(btn, i // 3, i % 3)
        self.map_buttons.buttonClicked.connect(lambda b: self.set_map_option('home', b.text()))
        group_home.setLayout(grid)
        layout.addWidget(group_home)

        form = QFormLayout()
        self.cmb_transit = QComboBox()
        self.cmb_transit.addItems(MAP_NAMES)
        self.cmb_transit.setCurrentText(setting('transit'))
        self.cmb_transit.currentTextChanged.connect(lambda v: self.set_map_option('transit', v))
        form.addRow("先去哪張地圖再回來:", self.cmb_transit)

        self.spin_map_minutes = QSpinBox()
        self.spin_map_minutes.setRange(1, 30)
        self.spin_map_minutes.setValue(setting('threshold_minutes'))
        self.spin_map_minutes.valueChanged.connect(lambda v: self.set_map_option('threshold_minutes', v))
        form.addRow("剩下幾分鐘時換地圖:", self.spin_map_minutes)
        layout.addLayout(form)

        self.btn_switch_now = QPushButton("🗺️ 立即換地圖 (測試)")
        self.btn_switch_now.setMinimumHeight(36)
        self.btn_switch_now.clicked.connect(self.switch_map_now)
        layout.addWidget(self.btn_switch_now)

        hint = QLabel("未解鎖的地圖不會自動購買許可證。移動時，目前套用的釣魚消耗品會失去效果。")
        hint.setStyleSheet("color: gray;")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addStretch()

    def set_map_option(self, key, value):
        """地圖切換的選項改變時直接儲存"""
        self.cfg.set('map_switch', key, value)
        self.cfg.save_config()
        self.maps_valid()

    def maps_valid(self):
        setting = self.bot.map_switcher.setting
        if setting('home') != setting('transit'):
            return True
        self.append_log("⚠️ 釣魚地圖和中轉地圖不能一樣，請改選其中一個")
        return False

    @pyqtSlot()
    def switch_map_now(self):
        """不等倒數，直接執行一次換地圖"""
        if not self.maps_valid():
            QMessageBox.warning(self, "警告", "釣魚地圖和中轉地圖不能一樣，請改選其中一個。")
            return
        self.tabs.setCurrentWidget(self.tab_console)
        self.append_log("🗺️ 等可以拋竿時就開始換地圖...")
        if not self.bot.isRunning():
            self.bot.switch_only = True
            self.bot.switch_requested = True
            self.toggle_bot()
        else:
            self.bot.switch_requested = True

    def connect_signals(self):
        # Bot 訊號
        self.bot.log_signal.connect(self.append_log)
        self.bot.status_signal.connect(self.update_status_label)
        self.bot.finished.connect(self.on_bot_finished)

    # ================= 槽函式 (Slots) =================

    def open_hsv_tuner(self, color_key):
        """開啟顏色調校視窗"""
        # 檢查是否配置了 ROI，因為截圖依賴它
        if not self.cfg.get_roi('minigame'):
            QMessageBox.warning(self, "警告", "找不到遊戲視窗，或尚未配置【小遊戲區域】，無法擷取樣本圖片！")
            return

        # 建立並顯示視窗 (必須儲存為成員變數 self.hsv_tuner，否則會被垃圾回收)
        self.hsv_tuner = HSVTuner(self.cfg, color_key)
        self.hsv_tuner.show()

    def open_roi_selector(self, key):
        """開啟 ROI 選擇器，並記錄當前正在設定的 key"""
        game_rect = self.cfg.get_game_rect()
        if not game_rect:
            QMessageBox.warning(self, "警告", "找不到遊戲視窗！請先開啟遊戲 (不要最小化) 再框選區域。")
            return

        self.current_roi_key = key
        # 依遊戲視窗目前的位置與大小，把已存的比例換算成螢幕座標
        current_roi = self.cfg.get_roi(key, game_rect)

        self.roi_selector = ROISelector(current_roi)
        self.roi_selector.roi_confirmed.connect(self.on_roi_selected)
        self.roi_selector.show()
        self.append_log(f"正在設定區域: {key} ...")

    @pyqtSlot(list)
    def on_roi_selected(self, roi):
        if self.current_roi_key:
            # 螢幕座標 -> 佔遊戲畫面的比例
            rel = self.cfg.set_roi(self.current_roi_key, roi)
            if not rel:
                QMessageBox.warning(self, "警告", "框選的區域不在遊戲畫面內 (或找不到遊戲視窗)，請重新框選。")
                return
            self.refresh_roi_labels(unsaved=self.current_roi_key)
            self.append_log(f"[{self.current_roi_key}] 區域已更新，請點選儲存。")

    def refresh_roi_labels(self, unsaved=None):
        """更新三個區域的顯示文字"""
        for key, lbl, name in [('minigame', self.lbl_roi_minigame, "🎮 小遊戲"),
                               ('bite', self.lbl_roi_bite, "🎣 咬鉤點"),
                               ('msg_tips', self.lbl_roi_msg, "💬 提示資訊 (背包/位置)")]:
            text = f"{name}: {game_window.format_roi(self.cfg.get('rois', key))}"
            if key == unsaved:
                text += " (未儲存)"
            lbl.setText(text)

    @pyqtSlot()
    def save_settings(self):
        # 更新參數到記憶體
        self.cfg.set('game_params', 'cast_duration', self.spin_cast.value())
        self.cfg.set('game_params', 'confidence_common', self.spin_conf.value())
        
        # 寫入檔案
        self.cfg.save_config()
        self.append_log("✅ 配置已儲存到 settings.json")
        
        # 重新整理 Label 移除 (未儲存) 字樣
        self.refresh_roi_labels()

    @pyqtSlot()
    def toggle_bot(self):
        if not self.bot.isRunning():
            # 啟動邏輯
            self.bot.start()
            self.btn_toggle.setText("停止執行")
            self.btn_toggle.setStyleSheet("background-color: #dc3545; color: white; font-weight: bold;")
            self.status_label.setText("正在執行...")
        else:
            # 停止邏輯
            self.bot.stop()
            self.btn_toggle.setEnabled(False) # 防止重複點選，等待執行緒結束
            self.status_label.setText("正在停止...")

    @pyqtSlot(str)
    def append_log(self, msg):
        self.log_text.append(msg)
        # 自動滾動到底部
        cursor = self.log_text.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self.log_text.setTextCursor(cursor)

    @pyqtSlot(str)
    def update_status_label(self, status):
        self.status_label.setText(status)

    @pyqtSlot()
    def on_bot_finished(self):
        self.btn_toggle.setText("啟動掛機")
        self.btn_toggle.setStyleSheet("background-color: #28a745; color: white; font-weight: bold;")
        self.btn_toggle.setEnabled(True)
        self.status_label.setText("已停止")
        self.append_log("--- 腳本已結束 ---")