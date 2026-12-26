import json
import os
import numpy as np

from utils import game_window
from utils.resources import CONFIG_PATH

class ConfigManager:
    # 預設區域 (佔遊戲畫面比例 x, y, w, h)，依 16:9 遊戲畫面的介面配置
    DEFAULT_ROIS = {
        "minigame": [0.375, 0.835, 0.29, 0.07],   # 畫面下方的釣魚進度條
        "msg_tips": [0.338, 0.158, 0.316, 0.09],  # 畫面上方的提示文字
        "bite":     [0.44, 0.20, 0.12, 0.18],     # 角色頭頂的驚嘆號
    }

    def __init__(self, config_path=CONFIG_PATH):
        self.config_path = config_path
        self.config = {}
        self.load_config()

    def load_config(self):
        """載入配置檔案"""
        if not os.path.exists(self.config_path):
            raise FileNotFoundError(f"配置檔案未找到: {self.config_path}")
        
        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                self.config = json.load(f)
        except json.JSONDecodeError as e:
            print(f"配置檔案格式錯誤: {e}")
            self.config = {}

        # 舊版設定檔的 ROI 是螢幕像素座標，無法得知當時的視窗位置，改用預設比例
        rois = self.config.setdefault('rois', {})
        for key, default in self.DEFAULT_ROIS.items():
            if not game_window.is_relative(rois.get(key)):
                rois[key] = list(default)

    def save_config(self):
        """儲存當前配置到檔案"""
        try:
            with open(self.config_path, 'w', encoding='utf-8') as f:
                json.dump(self.config, f, indent=4, ensure_ascii=False)
            print("配置已儲存")
        except Exception as e:
            print(f"儲存配置失敗: {e}")

    def get(self, section, key=None, default=None):
        """
        獲取配置項
        :param section: 一級鍵 (e.g., 'game_params')
        :param key: 二級鍵 (e.g., 'cast_duration'), 如果為None則返回整個section
        :param default: 預設值
        """
        sec_data = self.config.get(section, {})
        if key is None:
            return sec_data
        return sec_data.get(key, default)

    def set(self, section, key, value):
        """更新配置項"""
        if section not in self.config:
            self.config[section] = {}
        self.config[section][key] = value

    @property
    def window_title(self):
        return self.config.get("window_title", "BrownDust II")

    @property
    def template_base_width(self):
        """圖示是在多寬的遊戲畫面下擷取的"""
        return self.config.get("template_base_width", 2560)

    # ---------- 區域 (ROI)：以遊戲畫面比例儲存 ----------

    def get_game_rect(self):
        """遊戲畫面目前的螢幕座標 [x, y, w, h]，找不到回傳 None"""
        return game_window.get_game_rect(self.window_title)

    def get_roi(self, key, game_rect=None):
        """
        取得 ROI 的「螢幕座標」[x, y, w, h]，依遊戲視窗目前位置與大小換算
        :param game_rect: 已取得的遊戲畫面座標 (省略則自動取得)
        :return: list 或 None (未設定 / 找不到遊戲視窗)
        """
        rel = self.get('rois', key)
        if not game_window.is_relative(rel):
            return None
        rect = game_rect or self.get_game_rect()
        if not rect:
            return None
        return game_window.to_screen(rel, rect)

    def set_roi(self, key, screen_roi, game_rect=None):
        """
        以螢幕座標設定 ROI，換算成遊戲畫面比例後存入
        :return: 比例 ROI，或 None (找不到遊戲視窗 / 框在遊戲畫面外)
        """
        rect = game_rect or self.get_game_rect()
        if not rect:
            return None
        rel = game_window.to_relative(screen_roi, rect)
        if rel:
            self.set('rois', key, rel)
        return rel

    def get_color_bounds(self, color_name):
        """
        獲取顏色的HSV閾值，並自動轉換為 numpy array
        :param color_name: e.g., 'yellow' -> 讀取 'yellow_lower' 和 'yellow_upper'
        :return: (lower_np, upper_np)
        """
        colors = self.config.get('colors', {})
        lower = colors.get(f"{color_name}_lower")
        upper = colors.get(f"{color_name}_upper")
        
        if lower and upper:
            return (
                np.array(lower, dtype=np.uint8),
                np.array(upper, dtype=np.uint8)
            )
        return None, None

    def set_color(self, color_name, lower, upper):
        """
        更新顏色閾值
        :param color_name: 'yellow' or 'cursor'
        :param lower: list [h, s, v]
        :param upper: list [h, s, v]
        """
        if 'colors' not in self.config:
            self.config['colors'] = {}
            
        self.config['colors'][f"{color_name}_lower"] = lower
        self.config['colors'][f"{color_name}_upper"] = upper