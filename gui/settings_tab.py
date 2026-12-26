"""「參數設定」頁：偵測區域、遊戲參數、顏色校準"""
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (QDoubleSpinBox, QFormLayout, QGroupBox, QLabel, QMessageBox,
                             QPushButton, QVBoxLayout, QWidget)

from gui import styles
from gui.hsv_tuner import HSVTuner
from gui.roi_selector import ROISelector
from utils import game_window

# (設定鍵, 顯示名稱, 按鈕文字, 按鈕提示)
ROI_ITEMS = (
    ('minigame', "🎮 小遊戲", "🎯 設定小遊戲區域", ""),
    ('bite', "🎣 咬鉤點", "🎯 設定咬鉤檢測區域", ""),
    ('msg_tips', "💬 提示資訊 (背包/位置)", "🎯 設定提示資訊區域",
     "框選螢幕上會出現【背包已滿】或【位置錯誤】文字的區域"),
)
COLOR_ITEMS = (
    ('yellow', "🎨 校準黃色命中區域", "彈出視覺化的顏色閾值調節視窗"),
    ('blue', "🎨 校準藍色命中區域", "進度條上沒有黃色區域時，改為命中藍色區域 (優先順序：黃 > 藍)"),
)


class SettingsTab(QWidget):
    message = pyqtSignal(str)

    def __init__(self, config_manager):
        super().__init__()
        self.cfg = config_manager
        self.roi_labels = {}
        # 視窗必須保留引用，否則會被垃圾回收
        self.roi_selector = None
        self.hsv_tuner = None

        layout = QVBoxLayout(self)
        layout.addWidget(self._build_roi_group())
        layout.addWidget(self._build_params_group())
        layout.addWidget(self._build_color_group())
        self.btn_save = QPushButton("💾 儲存配置")
        self.btn_save.clicked.connect(self.save)
        layout.addWidget(self.btn_save)
        layout.addStretch()
        self.refresh_roi_labels()

    # ---------- 版面 ----------

    def _build_roi_group(self):
        group = QGroupBox("區域檢測 (ROI)")
        layout = QVBoxLayout(group)
        hint = QLabel("區域以遊戲畫面比例記錄，遊戲視窗移動或改變大小後不需重新框選。")
        hint.setStyleSheet(styles.HINT)
        hint.setWordWrap(True)
        layout.addWidget(hint)
        for key, _, text, tooltip in ROI_ITEMS:
            self.roi_labels[key] = QLabel()
            layout.addWidget(self.roi_labels[key])
            layout.addWidget(self._button(text, tooltip, self.open_roi_selector, key))
        return group

    def _build_params_group(self):
        group = QGroupBox("遊戲參數微調")
        form = QFormLayout(group)
        self.spin_cast = self._spin(2.0, 0.1, self.cfg.get('game_params', 'cast_duration', 0.5))
        form.addRow("拋竿蓄力 (秒):", self.spin_cast)
        self.spin_conf = self._spin(1.0, 0.05, self.cfg.get('game_params', 'confidence_common', 0.8))
        form.addRow("影像識別置信度:", self.spin_conf)
        return group

    def _build_color_group(self):
        group = QGroupBox("視覺識別校準")
        layout = QVBoxLayout(group)
        for key, text, tooltip in COLOR_ITEMS:
            layout.addWidget(self._button(text, tooltip, self.open_hsv_tuner, key))
        return group

    @staticmethod
    def _button(text, tooltip, handler, key):
        button = QPushButton(text)
        button.setToolTip(tooltip)
        button.clicked.connect(lambda: handler(key))
        return button

    @staticmethod
    def _spin(maximum, step, value):
        spin = QDoubleSpinBox()
        spin.setRange(0.1, maximum)
        spin.setSingleStep(step)
        spin.setValue(value)
        return spin

    # ---------- 操作 ----------

    def open_roi_selector(self, key):
        """開啟區域框選"""
        game_rect = self.cfg.get_game_rect()
        if not game_rect:
            QMessageBox.warning(self, "警告", "找不到遊戲視窗！請先開啟遊戲 (不要最小化) 再框選區域。")
            return
        self.roi_selector = ROISelector(self.cfg.get_roi(key, game_rect))
        self.roi_selector.roi_confirmed.connect(lambda roi: self.on_roi_selected(key, roi))
        self.roi_selector.show()
        self.message.emit(f"正在設定區域: {key} ...")

    def on_roi_selected(self, key, roi):
        if not self.cfg.set_roi(key, roi):  # 螢幕座標 -> 佔遊戲畫面的比例
            QMessageBox.warning(self, "警告", "框選的區域不在遊戲畫面內 (或找不到遊戲視窗)，請重新框選。")
            return
        self.refresh_roi_labels(unsaved=key)
        self.message.emit(f"[{key}] 區域已更新，請點選儲存。")

    def refresh_roi_labels(self, unsaved=None):
        for key, name, _, _ in ROI_ITEMS:
            text = f"{name}: {game_window.format_roi(self.cfg.get('rois', key))}"
            self.roi_labels[key].setText(text + (" (未儲存)" if key == unsaved else ""))

    def open_hsv_tuner(self, color_key):
        """開啟顏色校準"""
        if not self.cfg.get_roi('minigame'):  # 校準用的截圖來自小遊戲區域
            QMessageBox.warning(self, "警告", "找不到遊戲視窗，或尚未配置【小遊戲區域】，無法擷取樣本圖片！")
            return
        self.hsv_tuner = HSVTuner(self.cfg, color_key)
        self.hsv_tuner.show()

    def save(self):
        self.cfg.set('game_params', 'cast_duration', self.spin_cast.value())
        self.cfg.set('game_params', 'confidence_common', self.spin_conf.value())
        self.cfg.save_config()
        self.message.emit("✅ 配置已儲存到 settings.json")
        self.refresh_roi_labels()
