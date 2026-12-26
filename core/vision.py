"""擷取遊戲畫面與尋找圖示"""
import cv2
import mss
import numpy as np

from utils.config_manager import ConfigManager
from utils.resources import load_template

# 各圖示的比對方式：(相似度門檻, 是否用灰階比對)。沒列出的依設定檔的門檻、用彩色比對
MATCH_RULES = {
    'result': (0.7, True),
    'cast': (0.7, True),
    'pos_error': (0.7, False),
    'full_warning': (0.75, False),
}


class Frame:
    """一張遊戲畫面截圖，讓同一輪的多個檢測共用，不必每次重新擷取"""
    def __init__(self, img, rect):
        self.img = img
        self.x, self.y = int(rect[0]), int(rect[1])
        self._gray = None

    def crop(self, region, grayscale):
        """取出螢幕座標 region 的畫面；超出截圖範圍時回傳 None"""
        x, y = int(region[0]) - self.x, int(region[1]) - self.y
        w, h = int(region[2]), int(region[3])
        if x < 0 or y < 0 or x + w > self.img.shape[1] or y + h > self.img.shape[0]:
            return None
        if grayscale and self._gray is None:
            self._gray = cv2.cvtColor(self.img, cv2.COLOR_BGR2GRAY)
        return (self._gray if grayscale else self.img)[y:y + h, x:x + w]


class Vision:
    def __init__(self, config_manager: ConfigManager):
        self.cfg = config_manager
        self.sct = None         # 必須在使用它的執行緒內建立，見 init_manager
        self.raw_templates = {} # 原始圖示
        self.templates = {}     # 依遊戲視窗大小縮放後的圖示
        self.game_rect = None   # 遊戲畫面的螢幕座標 [x, y, w, h]
        self._load_all_templates()

    def _load_all_templates(self):
        for key, filename in self.cfg.get("images").items():
            img = load_template(filename)
            if img is None:
                print(f"[Vision] 錯誤: 無法讀取圖片 {filename}")
                continue
            self.raw_templates[key] = self.templates[key] = img

    def set_game_rect(self, rect, base_width=2560):
        """
        設定遊戲畫面區域，並依寬度縮放圖示
        (圖示是在寬 base_width 的遊戲畫面下擷取的)
        :return: 縮放比例
        """
        self.game_rect = rect
        scale = rect[2] / float(base_width)
        interp = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_LINEAR
        self.templates = {
            key: img if abs(scale - 1.0) < 0.01
            else cv2.resize(img, None, fx=scale, fy=scale, interpolation=interp)
            for key, img in self.raw_templates.items()
        }
        return scale

    # ---------- 擷取畫面 ----------

    def init_manager(self):
        """在工作執行緒內初始化 mss"""
        if self.sct is None:
            self.sct = mss.mss()

    def release(self):
        """釋放 mss 資源"""
        if self.sct:
            self.sct.close()
            self.sct = None

    def capture_screen(self, region):
        """擷取螢幕座標 region [x, y, w, h]，回傳 BGR 影像"""
        self.init_manager()
        x, y, w, h = (int(v) for v in region)
        shot = self.sct.grab({"left": x, "top": y, "width": w, "height": h})
        return cv2.cvtColor(np.array(shot), cv2.COLOR_BGRA2BGR)

    def capture_frame(self):
        """擷取整個遊戲畫面，供多次 find_template 共用"""
        return Frame(self.capture_screen(self.game_rect), self.game_rect)

    # ---------- 尋找圖示 ----------

    def _match_rule(self, key):
        if key in MATCH_RULES:
            return MATCH_RULES[key]
        if key.startswith('btn'):
            return self.cfg.get('game_params', 'confidence_text', 0.7), False
        return self.cfg.get('game_params', 'confidence_common', 0.8), False

    def find_template(self, key, region=None, frame=None):
        """
        尋找圖示
        :param key: 圖示名稱 (如 'cast', 'bite')
        :param region: 搜尋範圍的螢幕座標，不傳則搜尋整個遊戲畫面
        :param frame: capture_frame() 的截圖，不傳則重新擷取
        :return: 圖示中心的螢幕座標 (x, y)，找不到回傳 None
        """
        template = self.templates.get(key)
        if template is None:
            return None
        region = region or self.game_rect
        confidence, grayscale = self._match_rule(key)

        screen = frame.crop(region, grayscale) if frame else None
        if screen is None:
            screen = self.capture_screen(region)
            if grayscale:
                screen = cv2.cvtColor(screen, cv2.COLOR_BGR2GRAY)
        if grayscale:
            template = cv2.cvtColor(template, cv2.COLOR_BGR2GRAY)

        h, w = template.shape[:2]
        if h > screen.shape[0] or w > screen.shape[1]:
            return None  # 搜尋範圍比圖示還小
        _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(screen, template, cv2.TM_CCOEFF_NORMED))
        if score < confidence:
            return None
        return int(region[0]) + x + w // 2, int(region[1]) + y + h // 2
