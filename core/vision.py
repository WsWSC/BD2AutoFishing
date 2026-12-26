import cv2
import numpy as np
import mss
import os
from utils.config_manager import ConfigManager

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
        self.sct = None # 延遲初始化，避免多執行緒衝突
        self.raw_templates = {} # 原始圖片 (2K 解析度截圖)
        self.templates = {} # 依遊戲視窗大小縮放後的圖片快取
        self.scale = 1.0
        self.game_rect = None # 遊戲畫面區域 [x, y, w, h] (螢幕座標)，未搜尋區域時使用

        # 預載入所有模板圖片
        self._load_all_templates()

    def set_game_rect(self, rect, base_width=2560):
        """
        設定遊戲畫面區域，並依寬度把模板縮放到對應比例
        (模板是在寬 base_width 的遊戲畫面下擷取的)
        """
        self.game_rect = rect
        scale = rect[2] / float(base_width) if rect else 1.0
        self.scale = scale
        self.templates = {}
        for key, img in self.raw_templates.items():
            if abs(scale - 1.0) < 0.01:
                self.templates[key] = img
            else:
                interp = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_LINEAR
                self.templates[key] = cv2.resize(img, None, fx=scale, fy=scale, interpolation=interp)
        return scale

    def _get_image_path(self, filename):
        """構建圖片絕對路徑"""
        base_path = os.getcwd() # 假定在專案根目錄執行
        return os.path.join(base_path, "resources", "images", "templates", filename)

    def _load_all_templates(self):
        """載入配置中定義的所有圖片到記憶體"""
        img_dict = self.cfg.get("images")
        if not img_dict:
            return

        for key, filename in img_dict.items():
            path = self._get_image_path(filename)
            if os.path.exists(path):
                #以此模式讀取：完整保留顏色，不自動轉灰度（某些按鈕可能區分顏色）
                img = cv2.imread(path, cv2.IMREAD_UNCHANGED)
                if img is None:
                    print(f"[Vision] 警告: 無法解碼圖片 {path}")
                    continue
                
                # 如果是透明PNG，去掉Alpha通道，轉為BGR，避免匹配出錯
                if img.shape[2] == 4:
                    img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)

                self.raw_templates[key] = img
                self.templates[key] = img
            else:
                print(f"[Vision] 錯誤: 圖片檔案不存在 {path}")

    def init_manager(self):
        """在工作執行緒內初始化 mss 例項"""
        if self.sct is None:
            self.sct = mss.mss()

    def release(self):
        """釋放 mss 資源"""
        if self.sct:
            self.sct.close()
            self.sct = None

    def capture_screen(self, region=None):
        """
        擷取螢幕
        :param region: (x, y, w, h) 或 None (全螢幕)
        :return: BGR格式的 numpy array
        """
        # 確保已初始化
        if self.sct is None:
            self.init_manager()

        if region:
            monitor = {
                "left": int(region[0]),
                "top": int(region[1]),
                "width": int(region[2]),
                "height": int(region[3])
            }
            img = self.sct.grab(monitor)
        else:
            # 全螢幕擷取 (通常不建議，效能較差)
            img = self.sct.grab(self.sct.monitors[1])
            
        img_np = np.array(img)
        # MSS 返回的是 BGRA，轉換為 OpenCV 標準 BGR
        return cv2.cvtColor(img_np, cv2.COLOR_BGRA2BGR)

    def capture_frame(self):
        """擷取整個遊戲畫面，供多次 find_template 共用"""
        return Frame(self.capture_screen(self.game_rect), self.game_rect)

    def find_template(self, key, region=None, confidence=None, grayscale=False, frame=None):
        """
        在螢幕或指定區域尋找模板
        :param key: 模板圖片的key (如 'cast', 'bite')
        :param region: 搜尋區域 (x, y, w, h)
        :param confidence: 置信度，如果不傳則使用配置預設值
        :param grayscale: 是否灰度匹配 (速度快，適合形狀匹配)
        :param frame: capture_frame() 的截圖，不傳則重新擷取
        :return: (center_x, center_y) or None
        """
        if key not in self.templates:
            return None

        # 未指定區域時，只搜尋遊戲畫面 (而非整個主螢幕)
        if not region and self.game_rect:
            region = self.game_rect

        # 1. 獲取螢幕截圖
        screen = frame.crop(region, grayscale) if frame and region else None
        if screen is None:
            screen = self.capture_screen(region)
        template = self.templates[key]

        # 2. 預處理 (灰度化)
        if grayscale:
            if len(screen.shape) == 3:
                screen = cv2.cvtColor(screen, cv2.COLOR_BGR2GRAY)
            if len(template.shape) == 3:
                template = cv2.cvtColor(template, cv2.COLOR_BGR2GRAY)

        # 3. 匹配
        # 如果置信度未指定，根據 key 型別智慧選擇預設值
        if confidence is None:
            if 'text' in key or 'btn' in key:
                confidence = self.cfg.get('game_params', 'confidence_text', 0.7)
            else:
                confidence = self.cfg.get('game_params', 'confidence_common', 0.8)

        # 模板比搜尋區域大時無法比對 (例如 ROI 框太小)
        if template.shape[0] > screen.shape[0] or template.shape[1] > screen.shape[1]:
            return None

        res = cv2.matchTemplate(screen, template, cv2.TM_CCOEFF_NORMED)
        min_val, max_val, min_loc, max_loc = cv2.minMaxLoc(res)

        if max_val >= confidence:
            # 計算中心座標
            h, w = template.shape[:2]
            center_x = max_loc[0] + w // 2
            center_y = max_loc[1] + h // 2
            
            # 如果指定了區域，需要把區域性座標轉換回全域性座標
            if region:
                center_x += region[0]
                center_y += region[1]
                
            return (int(center_x), int(center_y))
        
        return None

    def detect_color_rect(self, region, color_name):
        """
        在指定區域檢測特定顏色的矩形輪廓 (用於小遊戲遊標識別)
        :return: list of bounding boxes [(x, y, w, h), ...] (相對於 region)
        """
        img = self.capture_screen(region)
        img_hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        
        lower, upper = self.cfg.get_color_bounds(color_name)
        if lower is None:
            return []
            
        mask = cv2.inRange(img_hsv, lower, upper)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        
        results = []
        for cnt in contours:
            if cv2.contourArea(cnt) > 20: # 過濾噪點
                results.append(cv2.boundingRect(cnt))
                
        return results