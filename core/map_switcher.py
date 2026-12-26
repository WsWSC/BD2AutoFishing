"""
地圖切換：使用時間快結束時，先到中轉地圖再回到原本的釣魚地圖，讓使用時間重新計算

座標一律以 1152x648 的遊戲畫面為基準，擷取的畫面會先縮放到這個大小，
所以遊戲視窗的位置和大小不影響判斷。
"""
import os
import re
import time

import cv2
import pydirectinput

try:
    from winrt.windows.globalization import Language
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter
    # 以下兩個模組是上面套件執行時需要的
    import winrt.windows.foundation  # noqa: F401
    import winrt.windows.foundation.collections  # noqa: F401
except ImportError:
    OcrEngine = None

BASE_W, BASE_H = 1152, 648

# 各地圖圖示的位置 (地圖未平移時)。天空島在畫面左側外，需要先拖曳地圖
MAP_NODES = {
    "濃霧湖": (543, 502),
    "淺海沿岸": (516, 355),
    "冰霜海峽": (408, 187),
    "深淵岔口": (84, 304),
    "亞特蘭蒂斯": (201, 488),
    "天空島": (-42, 425),
}
MAP_NAMES = list(MAP_NODES)

DEFAULTS = {"enabled": True, "home": "冰霜海峽", "transit": "濃霧湖", "threshold_minutes": 2}

# 用來判斷地圖平移量的地形：(x, y, w, h)
TERRAIN = [(230, 60, 150, 110), (400, 390, 110, 90), (530, 240, 110, 90),
           (600, 470, 150, 110), (60, 100, 120, 75), (690, 210, 110, 100)]
TERRAIN_IMAGE = "map_terrain.png"

# 固定介面位置
TIMER_BOX = (196, 78, 132, 29)
TITLE_BOX = (161, 13, 150, 39)
SAIL_BOX = (864, 590, 253, 45)
DIALOG_BOX = (392, 220, 368, 207)
BTN_CHANGE = (240, 63)     # 左上角「變更」
BTN_SAIL = (992, 612)      # 「出航」
BTN_CONFIRM = (576, 387)   # 「確認」
BTN_DIALOG_X = (738, 245)
BTN_DOCK_CANCEL = (509, 378)       # 「返回碼頭」視窗的「取消」
DOCK_BLANK = (410, 346, 330, 12)   # 「返回碼頭」視窗文字與按鈕之間的空白處

# 地圖可安全點擊的範圍 (避開標題、返回鍵、任務鍵、右側面板)
SAFE = (60, 80, 770, 560)


class SwitchError(Exception):
    pass


def parse_minutes(text):
    """把辨識出的倒數文字轉成剩餘分鐘數，無法確定時回傳 None"""
    text = text.replace(' ', '')
    m = re.search(r'下(\d{1,2})(?:小時?|時)\D?(\d{1,2})?', text)
    if m:
        return int(m.group(1)) * 60 + int(m.group(2) or 0)
    # 必須緊接在「下」後面，避免「5小時2分」漏字時被當成 2 分鐘
    m = re.search(r'下(\d{1,2})(分|秒)', text)
    if m:
        return int(m.group(1)) if m.group(2) == '分' else 0
    return None


def match_map_name(text):
    """從確認視窗的文字找出地圖名稱 (容許辨識錯一兩個字)"""
    m = re.search(r'地點(.*?)確定', text)
    segment = m.group(1) if m else ''
    scores = {n: sum(c in segment for c in n) / len(n) for n in MAP_NAMES}
    best = max(scores, key=scores.get)
    return best if scores[best] >= 0.6 else None


class MapSwitcher:
    def __init__(self, bot):
        self.bot = bot
        self.pending_return = False  # 已到中轉地圖，還沒回到原本的地圖
        self.failures = 0
        self.next_try = 0
        self.last_unread_log = 0
        self.last_dock_error = 0
        self._engine = None
        path = os.path.join(os.getcwd(), "resources", "images", "templates", TERRAIN_IMAGE)
        self.terrain = cv2.imread(path, cv2.IMREAD_GRAYSCALE)

    # ---------- 設定 ----------

    def setting(self, key):
        return self.bot.cfg.get('map_switch', key, DEFAULTS[key])

    def reset(self):
        self.failures = 0
        self.next_try = 0
        self.last_unread_log = 0

    # ---------- 讀取畫面 ----------

    def grab(self):
        rect = self.bot.update_game_rect()
        if not rect:
            raise SwitchError("找不到遊戲畫面")
        img = self.bot.vision.capture_screen(rect)
        if img.shape[1] != BASE_W or img.shape[0] != BASE_H:
            interp = cv2.INTER_AREA if img.shape[1] > BASE_W else cv2.INTER_CUBIC
            img = cv2.resize(img, (BASE_W, BASE_H), interpolation=interp)
        return img

    def ocr(self, img):
        if OcrEngine is None:
            raise SwitchError("缺少文字辨識套件，請用 run.bat 啟動，或執行 pip install -r requirements.txt")
        if self._engine is None:
            self._engine = OcrEngine.try_create_from_language(Language("zh-Hant-TW"))
            if self._engine is None:
                raise SwitchError("Windows 沒有安裝繁體中文的文字辨識功能")
        bgra = cv2.cvtColor(img, cv2.COLOR_BGR2BGRA)
        writer = DataWriter()
        writer.write_bytes(bgra.tobytes())
        bmp = SoftwareBitmap.create_copy_from_buffer(
            writer.detach_buffer(), BitmapPixelFormat.BGRA8, bgra.shape[1], bgra.shape[0])
        return self._engine.recognize_async(bmp).get().text.replace(' ', '')

    def read_box(self, img, box, zoom):
        x, y, w, h = box
        crop = img[y:y + h, x:x + w]
        return self.ocr(cv2.resize(crop, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC))

    def read_minutes(self, img):
        """讀取左上角剩餘分鐘數；至少兩種處理方式結果一致才採用"""
        x, y, w, h = TIMER_BOX
        gray = cv2.cvtColor(img[y:y + h, x:x + w], cv2.COLOR_BGR2GRAY)
        results = []
        for zoom, threshold in ((3, 200), (4, 200), (3, 170), (4, 170)):
            big = cv2.resize(gray, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
            black = 255 - cv2.threshold(big, threshold, 255, cv2.THRESH_BINARY)[1]
            value = parse_minutes(self.ocr(cv2.cvtColor(black, cv2.COLOR_GRAY2BGR)))
            if value is not None:
                if value in results:
                    return value
                results.append(value)
        return None

    def map_offset(self, img):
        """回傳地圖目前的平移量 (dx, dy)；不在地圖頁面時回傳 None"""
        if self.terrain is None:
            raise SwitchError(f"找不到圖片 {TERRAIN_IMAGE}")
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)[:, :815]
        found = []
        for x, y, w, h in TERRAIN:
            res = cv2.matchTemplate(gray, self.terrain[y:y + h, x:x + w], cv2.TM_CCOEFF_NORMED)
            _, score, _, loc = cv2.minMaxLoc(res)
            if score >= 0.8:
                found.append((loc[0] - x, loc[1] - y))
        # 至少兩塊地形算出相同的平移量才可信
        for a in found:
            if sum(abs(a[0] - b[0]) <= 3 and abs(a[1] - b[1]) <= 3 for b in found) >= 2:
                return a
        return None

    def sail_text(self, img):
        return ''.join(self.read_box(img, SAIL_BOX, z) for z in (2, 3))

    def dialog_text(self, img):
        return self.read_box(img, DIALOG_BOX, 2)

    # ---------- 操作 ----------

    def sleep(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            if not self.bot.is_running:
                raise SwitchError("已停止")
            time.sleep(0.05)

    def to_screen(self, point):
        rect = self.bot.update_game_rect()
        if not rect:
            raise SwitchError("找不到遊戲畫面")
        return (int(rect[0] + point[0] * rect[2] / BASE_W),
                int(rect[1] + point[1] * rect[3] / BASE_H))

    def click(self, point):
        if not self.bot.is_running:
            raise SwitchError("已停止")
        self.bot._human_click(self.to_screen(point))

    def drag(self, dx, dy):
        """拖曳地圖"""
        start = (400 - dx / 2, 320 - dy / 2)
        self.bot.ensure_foreground()
        self.bot.move_mouse(*self.to_screen(start))
        time.sleep(0.05)
        pydirectinput.mouseDown()
        try:
            for i in range(1, 21):
                self.bot.move_mouse(*self.to_screen((start[0] + dx * i / 20, start[1] + dy * i / 20)))
                time.sleep(0.02)
            time.sleep(0.2)  # 停一下再放開，避免地圖慣性滑動
        finally:
            pydirectinput.mouseUp()

    def wait_for(self, check, timeout, error):
        end = time.time() + timeout
        while time.time() < end:
            result = check(self.grab())
            if result:
                return result
            self.sleep(0.3)
        raise SwitchError(error)

    # ---------- 流程 ----------

    def open_map(self):
        def is_open(img):
            return self.map_offset(img) is not None and '地區' in self.read_box(img, TITLE_BOX, 2)

        self.click(BTN_CHANGE)
        try:
            self.wait_for(is_open, 5, "")
        except SwitchError:
            if not self.bot.is_running:
                raise
            self.bot._human_press('m')  # 「變更」的快捷鍵
            self.wait_for(is_open, 5, "按了「變更」但地圖沒有打開")
        self.sleep(0.8)  # 等開啟動畫

    def select_map(self, name):
        node = MAP_NODES[name]
        for _ in range(5):
            offset = self.wait_for(self.map_offset, 4, "無法判斷地圖位置")
            x, y = node[0] + offset[0], node[1] + offset[1]
            # 需要移動多少才會進入可安全點擊的範圍
            dx = min(max(x, SAFE[0]), SAFE[2]) - x
            dy = min(max(y, SAFE[1]), SAFE[3]) - y
            if dx == 0 and dy == 0:
                self.click((x, y))
                self.sleep(1.2)
                return
            self.drag(dx + (40 if dx > 0 else -40 if dx < 0 else 0), dy)
            self.sleep(0.8)
        raise SwitchError(f"地圖拖曳後仍看不到「{name}」")

    def travel(self, name):
        """從釣魚畫面前往指定地圖"""
        self.bot.log(f"🗺️ 前往「{name}」...")
        self.open_map()
        self.select_map(name)

        # 只有確定是「出航」才按，絕不點「購買進入許可證」
        text = self.sail_text(self.grab())
        if '許可' in text or '購買' in text or '進入' in text:
            raise SwitchError(f"「{name}」尚未解鎖，不會自動購買許可證")
        if '出航' not in text:
            raise SwitchError("找不到「出航」按鈕")
        self.click(BTN_SAIL)

        text = self.wait_for(
            lambda img: (lambda t: t if '釣魚地點' in t and '確定' in t else None)(self.dialog_text(img)),
            5, "沒有出現移動確認視窗")
        target = match_map_name(text)
        if target != name:
            self.click(BTN_DIALOG_X)
            self.sleep(0.8)
            raise SwitchError(f"確認視窗顯示的是「{target or '無法辨識'}」，不是「{name}」，已取消")
        self.click(BTN_CONFIRM)

        # 等載入完成：出現拋竿圖示
        self.sleep(2.0)
        self.wait_for(lambda _: self.bot.vision.find_template('cast', confidence=0.7, grayscale=True),
                      60, f"等待「{name}」載入逾時")
        self.sleep(1.5)
        self.bot.log(f"✅ 已抵達「{name}」")

    def run(self):
        """執行換圖，回傳是否成功"""
        home, transit = self.setting('home'), self.setting('transit')
        try:
            if home not in MAP_NODES or transit not in MAP_NODES or home == transit:
                raise SwitchError("釣魚地圖和中轉地圖必須是兩個不同的地圖")
            if not self.pending_return:
                self.travel(transit)
                self.pending_return = True
            self.travel(home)
            self.pending_return = False
            self.failures = 0
            minutes = self.read_minutes(self.grab())
            if minutes is not None:
                self.bot.log(f"⏱️ 目前剩餘時間：{minutes // 60} 小時 {minutes % 60} 分鐘")
            return True
        except SwitchError as e:
            if not self.bot.is_running:
                return False
            self.failures += 1
            self.next_try = time.time() + 30
            self.bot.log(f"❌ 換地圖失敗: {e}")
            self.leave_map()
            return False

    def is_dock_dialog(self, img):
        """是否出現「返回碼頭」視窗；先看是不是白色視窗，是才做文字辨識"""
        x, y, w, h = DOCK_BLANK
        if img[y:y + h, x:x + w].mean() < 215:
            return False
        text = self.dialog_text(img)
        # 視窗很小時會漏字，認出其中一段就算
        return any(word in text for word in ('返回碼', '碼頭', '下船'))

    def cancel_dock_dialog(self):
        """
        出現「返回碼頭」視窗時按「取消」留在船上 (按「確認」會下船，沒辦法繼續釣魚)
        :return: True 表示視窗出現過而且已關閉
        """
        try:
            if not self.is_dock_dialog(self.grab()):
                return False
            for _ in range(3):
                self.bot.log("↩️ 出現「返回碼頭」視窗，按「取消」留在船上")
                self.click(BTN_DOCK_CANCEL)
                self.sleep(1.0)
                if not self.is_dock_dialog(self.grab()):
                    return True
            raise SwitchError("按了「取消」但視窗沒有關閉")
        except SwitchError as e:
            if self.bot.is_running and time.time() - self.last_dock_error > 60:
                self.last_dock_error = time.time()
                self.bot.log(f"❌ 無法處理「返回碼頭」視窗: {e}")
            return False

    def leave_map(self):
        """失敗時如果還停在地圖頁面，退回釣魚畫面"""
        try:
            if self.map_offset(self.grab()) is not None:
                self.bot._human_press('esc')
                self.sleep(1.5)
        except SwitchError:
            pass
        self.cancel_dock_dialog()

    def check(self):
        """
        可以拋竿時呼叫。需要換地圖就執行
        :return: True 表示有動作，主迴圈應重新判斷畫面
        """
        if not self.setting('enabled') or self.failures >= 3 or time.time() < self.next_try:
            return False
        try:
            if not self.pending_return:
                minutes = self.read_minutes(self.grab())
                if minutes is None:
                    if time.time() - self.last_unread_log > 300:
                        self.last_unread_log = time.time()
                        self.bot.log("⚠️ 這次讀不到剩餘時間，下次拋竿前再試")
                    return False
                if minutes > self.setting('threshold_minutes'):
                    return False
                # 隔一下再讀一次，避免單次誤判就換地圖
                self.sleep(0.7)
                again = self.read_minutes(self.grab())
                if again is None or again > self.setting('threshold_minutes'):
                    return False
                self.bot.log(f"⏰ 使用時間剩下約 {again} 分鐘，開始換地圖")
        except SwitchError as e:
            if self.bot.is_running:
                self.failures = 3
                self.bot.log(f"❌ 自動換地圖已停用: {e}")
            return False

        self.run()
        if self.failures >= 3:
            self.bot.log("❌ 換地圖連續失敗 3 次，這次掛機不再嘗試")
        return True
