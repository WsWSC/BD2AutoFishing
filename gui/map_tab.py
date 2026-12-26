"""「地圖切換」頁：使用時間快結束時自動換地圖的設定"""
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFormLayout, QGridLayout,
                             QGroupBox, QLabel, QMessageBox, QPushButton, QSpinBox,
                             QVBoxLayout, QWidget)

from core.map_switcher import MAP_NAMES
from gui import styles


class MapTab(QWidget):
    message = pyqtSignal(str)
    switch_requested = pyqtSignal()  # 按下「立即換地圖」

    def __init__(self, config_manager, setting):
        """:param setting: 讀取地圖切換設定的函式 (MapSwitcher.setting)"""
        super().__init__()
        self.cfg = config_manager
        self.setting = setting
        layout = QVBoxLayout(self)

        self.chk_enabled = QCheckBox("使用時間快結束時自動換地圖")
        self.chk_enabled.setChecked(setting('enabled'))
        self.chk_enabled.toggled.connect(lambda v: self.set_option('enabled', v))
        layout.addWidget(self.chk_enabled)
        layout.addWidget(self._build_home_group())
        layout.addLayout(self._build_form())

        self.btn_switch_now = QPushButton("🗺️ 立即換地圖 (測試)")
        self.btn_switch_now.setMinimumHeight(36)
        self.btn_switch_now.clicked.connect(self.request_switch)
        layout.addWidget(self.btn_switch_now)

        hint = QLabel("未解鎖的地圖不會自動購買許可證。移動時，目前套用的釣魚消耗品會失去效果。")
        hint.setStyleSheet(styles.HINT)
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addStretch()

    def _build_home_group(self):
        """釣魚地圖：換完後會回到這裡"""
        group = QGroupBox("我要釣魚的地圖 (換完會回到這裡)")
        grid = QGridLayout(group)
        self.map_buttons = QButtonGroup(self)  # 同時只能選一個
        for i, name in enumerate(MAP_NAMES):
            button = QPushButton(name)
            button.setCheckable(True)
            button.setMinimumHeight(36)
            button.setStyleSheet(styles.MAP_BUTTON)
            button.setChecked(name == self.setting('home'))
            self.map_buttons.addButton(button)
            grid.addWidget(button, i // 3, i % 3)
        self.map_buttons.buttonClicked.connect(lambda b: self.set_option('home', b.text()))
        return group

    def _build_form(self):
        form = QFormLayout()
        self.cmb_transit = QComboBox()
        self.cmb_transit.addItems(MAP_NAMES)
        self.cmb_transit.setCurrentText(self.setting('transit'))
        self.cmb_transit.currentTextChanged.connect(lambda v: self.set_option('transit', v))
        form.addRow("先去哪張地圖再回來:", self.cmb_transit)

        self.spin_minutes = QSpinBox()
        self.spin_minutes.setRange(1, 30)
        self.spin_minutes.setValue(self.setting('threshold_minutes'))
        self.spin_minutes.valueChanged.connect(lambda v: self.set_option('threshold_minutes', v))
        form.addRow("剩下幾分鐘時換地圖:", self.spin_minutes)
        return form

    def set_option(self, key, value):
        """選項改變時直接儲存"""
        self.cfg.set('map_switch', key, value)
        self.cfg.save_config()
        self.maps_valid()

    def maps_valid(self):
        if self.setting('home') != self.setting('transit'):
            return True
        self.message.emit("⚠️ 釣魚地圖和中轉地圖不能一樣，請改選其中一個")
        return False

    def request_switch(self):
        """不等倒數，直接執行一次換地圖"""
        if self.maps_valid():
            self.switch_requested.emit()
        else:
            QMessageBox.warning(self, "警告", "釣魚地圖和中轉地圖不能一樣，請改選其中一個。")
