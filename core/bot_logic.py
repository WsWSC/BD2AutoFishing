import time
import random
import cv2
import numpy as np
import pydirectinput
import win32api
import win32gui
import win32con
from PyQt6.QtCore import QThread, pyqtSignal

from core.map_switcher import MapSwitcher
from core.minigame import BarReader, PointerTracker
from core.vision import Vision
from utils.config_manager import ConfigManager

class FishingBot(QThread):
    # 訊號定義：用於通知 GUI 更新
    log_signal = pyqtSignal(str)      # 日誌訊息
    status_signal = pyqtSignal(str)   # 狀態變更 (e.g. "執行中", "暫停")
    
    def __init__(self, config_manager: ConfigManager):
        super().__init__()
        self.cfg = config_manager
        self.vision = Vision(config_manager)
        self.map_switcher = MapSwitcher(self)
        self.switch_requested = False  # 介面按下「立即換地圖」
        self.switch_only = False       # 只換地圖，不接著釣魚

        # 執行控制標誌
        self.is_running = False
        
        # 最佳化輸入延遲
        # 極速模式：降低底層輸入庫的預設延遲
        pydirectinput.PAUSE = 0.001
        
    def log(self, message):
        """傳送日誌訊號"""
        self.log_signal.emit(message)

    def stop(self):
        """外部停止指令"""
        self.is_running = False
        self.log("🛑 正在停止腳本...")

    def activate_window(self):
        """嘗試啟用遊戲視窗"""
        title = self.cfg.get("window_title", default="BrownDust II")
        hwnd = win32gui.FindWindow(None, title)
        if hwnd:
            try:
                # 如果最小化了，先還原
                if win32gui.IsIconic(hwnd):
                    win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                
                # 嘗試置頂
                # 注意：Windows 限制應用搶佔焦點，有時需要 Alt 鍵輔助或多次嘗試
                try:
                    win32gui.SetForegroundWindow(hwnd)
                except Exception:
                    # 如果常規置頂失敗，嘗試用 shell 方式
                    pydirectinput.press('alt')
                    win32gui.SetForegroundWindow(hwnd)
                
                time.sleep(0.5) # 給視窗動畫一點時間
                return True
            except Exception as e:
                self.log(f"❌ 視窗啟用失敗: {e}")
        return False

    def update_game_rect(self):
        """
        讀取遊戲視窗目前的位置與大小 (每輪呼叫)
        大小改變時重新縮放圖示模板；回傳遊戲畫面 [x, y, w, h] 或 None
        """
        rect = self.cfg.get_game_rect()
        if not rect:
            return None
        old = self.vision.game_rect
        if not old or old[2] != rect[2] or old[3] != rect[3]:
            # 圖示模板是在寬 2560 的遊戲畫面擷取的，依目前寬度等比例縮放
            base_width = self.cfg.config.get('template_base_width', 2560)
            scale = self.vision.set_game_rect(rect, base_width)
            self.log(f"🖥️ 遊戲畫面: {rect[2]}x{rect[3]}，圖示縮放 {scale:.2f}x")
        else:
            self.vision.game_rect = rect  # 只有位置移動，不需重新縮放
        return rect

    # ================= 🎭 擬人化動作 =================

    def _random_sleep(self, base_time, variance_key='reaction_delay'):
        """
        擬人化延遲
        :param base_time: 基礎時間 (秒)
        :param variance_key: 配置檔案中的擬人化參數鍵名
        """
        human_cfg = self.cfg.get('humanization')
        
        # 如果關閉了隨機延遲，直接 sleep
        if not human_cfg.get('enable_random_delay', True):
            time.sleep(base_time)
            return

        # 獲取波動範圍
        jitter = 0.0
        if variance_key == 'reaction_delay':
            # 反應時間波動
            mn = human_cfg.get('reaction_delay_min', 0.05)
            mx = human_cfg.get('reaction_delay_max', 0.15)
            jitter = random.uniform(mn, mx)
        elif variance_key == 'cast':
            # 拋竿時間波動 (百分比)
            var = human_cfg.get('cast_variance', 0.1)
            jitter = random.uniform(-var, var) * base_time
            
        final_time = max(0, base_time + jitter)
        time.sleep(final_time)

    def ensure_foreground(self):
        """
        按鍵/點擊前確認遊戲在最上層；不是的話切回遊戲
        (模擬輸入只會送到最上層視窗，使用者點了別的視窗時按鍵會送錯地方)
        """
        title = self.cfg.get("window_title", default="BrownDust II")
        hwnd = win32gui.FindWindow(None, title)
        if not hwnd or win32gui.GetForegroundWindow() == hwnd:
            return
        self.log("⚠️ 遊戲不在最上層，切回遊戲視窗")
        try:
            if win32gui.IsIconic(hwnd):
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            try:
                win32gui.SetForegroundWindow(hwnd)
            except Exception:
                # Windows 限制背景程式搶焦點，按一下 Alt 後再試
                pydirectinput.press('alt')
                win32gui.SetForegroundWindow(hwnd)
            time.sleep(0.05)
        except Exception as e:
            self.log(f"❌ 切回遊戲視窗失敗: {e}")

    def _human_press(self, key, duration=None):
        """擬人化按鍵"""
        self.ensure_foreground()
        if duration is None:
            # 快速點選，但也有一點點持續時間
            duration = random.uniform(0.05, 0.1)
        
        pydirectinput.keyDown(key)
        time.sleep(duration)
        pydirectinput.keyUp(key)

    def _human_click(self, point):
        """擬人化滑鼠點選"""
        if not point: return
        
        offset = self.cfg.get('humanization', 'click_offset_pixels', 5)
        
        # 生成高斯分佈的隨機偏移，這樣點選點會集中在中心，但也偶爾會偏一點
        dx = int(random.gauss(0, offset/2))
        dy = int(random.gauss(0, offset/2))
        
        # 限制最大偏移，防止點歪太遠
        dx = max(-offset, min(offset, dx))
        dy = max(-offset, min(offset, dy))
        
        target_x = point[0] + dx
        target_y = point[1] + dy

        self.ensure_foreground()
        self.move_mouse(target_x, target_y)
        time.sleep(0.05)
        pydirectinput.mouseDown()
        time.sleep(random.uniform(0.04, 0.08))
        pydirectinput.mouseUp()

    @staticmethod
    def move_mouse(x, y):
        """移動滑鼠到螢幕座標，支援多螢幕 (pydirectinput 只能移動到主螢幕)"""
        left, top = win32api.GetSystemMetrics(76), win32api.GetSystemMetrics(77)
        width, height = win32api.GetSystemMetrics(78), win32api.GetSystemMetrics(79)
        nx = int((x - left + 0.5) * 65536 / width)
        ny = int((y - top + 0.5) * 65536 / height)
        # MOVE | ABSOLUTE | VIRTUALDESK
        win32api.mouse_event(0x0001 | 0x8000 | 0x4000, nx, ny, 0, 0)

    # ================= 🎮 核心業務邏輯 =================

    def _round_over(self):
        """是否已出現結算或拋竿畫面"""
        frame = self.vision.capture_frame()
        return any(self.vision.find_template(k, confidence=0.7, grayscale=True, frame=frame)
                   for k in ('result', 'cast'))

    def _wait_bite(self, region, seconds):
        """空檔時持續只看咬鉤區域，出現就立刻回傳 True"""
        end = time.time() + seconds
        while self.is_running:
            if self.vision.find_template('bite', region=region):
                return True
            if time.time() >= end:
                break
            time.sleep(0.01)
        return False

    def _handle_bite(self):
        """拉桿並進行小遊戲"""
        self.log("🎣 咬鉤！拉桿！")
        self._human_press('space')

        # 獲取小遊戲區域 (從配置讀取)
        roi = self.cfg.get_roi('minigame', self.update_game_rect())
        if roi:
            self.play_minigame(roi)
        else:
            self.log("❌ 未配置小遊戲區域 ROI")

    def play_minigame(self, region):
        """小遊戲迴圈 (高效能模式)"""
        self.log("🎮 進入小遊戲模式")
        
        # 快取參數，避免迴圈內頻繁讀取字典
        game_params = self.cfg.get('game_params')
        hit_cooldown = game_params.get('hit_cooldown', 0.02)
        timeout = game_params.get('cursor_timeout', 1.0)
        
        blue = self.cfg.get_color_bounds('blue')  # 可能未設定 (None)
        if blue[0] is None or not game_params.get('hit_blue', True):
            blue = None
        reader = BarReader(self.vision.game_rect[3], self.cfg.get_color_bounds('cursor'),
                           self.cfg.get_color_bounds('yellow'), blue)
        tracker = PointerTracker(int(region[2]))

        monitor = {
            "left": int(region[0]),
            "top": int(region[1]),
            "width": int(region[2]),
            "height": int(region[3])
        }

        last_hit_time = 0
        last_seen = time.time()       # 最後一次看到指針
        last_bar = last_seen          # 最後一次確認進度條還在
        next_end_check = 0
        predicting = False
        known_zones = ([], "")        # 指針看得到時記住的命中區 (墨汁蓋住時使用)
        freeze_tries = 0              # 這次冰凍已經嘗試解除幾輪
        next_unfreeze = 0
        
        # 極速檢測迴圈 (High Performance Loop)
        while self.is_running:
            # 1. 擷取進度條 (直接呼叫 mss.grab，減少開銷)
            now = time.time()
            img_bgr = cv2.cvtColor(np.array(self.vision.sct.grab(monitor)), cv2.COLOR_BGRA2BGR)
            img_hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
            
            # 2. 找指針；看不見時用時間推算
            cursor = reader.find_cursor(img_hsv)
            if cursor is not None:
                tracker.update(now, cursor)
                reader.remember_bar(img_bgr)
                last_seen = last_bar = now
                predicting = False
            elif reader.bar_visible(img_bgr):
                last_bar = now
                if now - last_seen > 0.05:  # 偶爾漏看一兩個畫面不算消失
                    cursor = tracker.predict(now)
                    if cursor is not None and not predicting and now - last_seen > 0.3:
                        predicting = True
                        self.log("👻 指針看不見，改用時間推算位置")

            # 3. 結束判定：進度條不見了，而且看到結算/拋竿畫面 (或等太久)
            missing = now - last_seen
            if missing > timeout and now >= next_end_check:
                next_end_check = now + 0.5
                if now - last_bar > 3 or missing > 10 or self._round_over():
                    self.log("🏁 小遊戲結束")
                    return

            # 4. 冰凍：指針看得到但停住不動，連按 3 下解除
            still = tracker.still_for(now) if now == last_seen else 0
            if still > 0.15:
                if (still > 0.4 and now - last_hit_time > 0.8
                        and now >= next_unfreeze and freeze_tries < 3):
                    next_unfreeze = now + 1.0
                    # 小遊戲結束時指針也會停住，先排除
                    if self._round_over():
                        continue
                    freeze_tries += 1
                    self.log("🧊 指針停住 (冰凍)，連按 3 下解除")
                    for _ in range(3):
                        if not self.is_running:
                            break
                        self._human_press('space', random.uniform(0.03, 0.05))
                        time.sleep(random.uniform(0.07, 0.1))
                continue  # 停住時不打命中區
            if now == last_seen:
                freeze_tries = 0

            # 5. 命中判定 (黃色優先，沒有黃色才打藍色)
            if cursor is None or now - last_hit_time <= hit_cooldown:
                continue
            guess = now > last_seen
            zones, zone_name = reader.target_zones(img_hsv)
            if not guess:
                known_zones = (zones, zone_name)
            elif not zones:
                zones, zone_name = known_zones
            # 推算的位置有誤差，只打命中區的中間部分
            margin = tracker.margin(now) if guess else 0
            if any(x + w * margin <= cursor <= x + w * (1 - margin) for x, w in zones):
                # 計算按壓時長：稍微隨機一點，0.02s - 0.05s
                press_duration = random.uniform(0.02, 0.05)
                self._human_press('space', press_duration)
                self.log(f"⚡️ HIT {zone_name}{' (推算)' if guess else ''}! (dur: {press_duration:.3f}s)")
                last_hit_time = time.time()
                known_zones = ([], "")  # 打過的命中區會換位置，不能再用

    def handle_selling(self):
        """自動販賣流程"""
        self.log("🎒 背包已滿，嘗試清理...")
        self._human_press('t', 0.1)
        time.sleep(2.5) # 等待UI開啟
        
        # 步驟列表: (圖片key, 描述, 延遲)
        steps = [
            ('btn_sell_mode', "點選販賣模式", 1.0),
            ('btn_select_all', "點選全選", 0.5),
            ('btn_check', "點選確認選擇", 1.0),
            ('btn_confirm', "確認販賣", 2.0)
        ]
        
        for key, desc, delay in steps:
            if not self.is_running: return False
            
            loc = self.vision.find_template(key)
            if loc:
                self.log(f"   -> {desc}")
                self._human_click(loc)
                time.sleep(delay)
            else:
                if key == 'btn_sell_mode':
                    self.log("❌ 未找到販賣按鈕，可能在錯誤的介面")
                    self._human_press('esc')
                    return False
                # 後續步驟沒找到可能是不需要點（比如全選已經是全選狀態），繼續嘗試
        
        # 退出背包
        self._human_press('esc')
        time.sleep(1.5)
        self.log("✅ 清理完成")
        return True

    def run(self):
        """工作執行緒主入口"""
        # 1. 在子執行緒內部初始化 mss
        self.vision.init_manager()
        
        self.is_running = True
        self.status_signal.emit("執行中")
        
        # 2. 強制啟用遊戲視窗 (解決焦點在腳本導致誤觸停止的問題)
        if not self.activate_window():
            self.log("❌ 未找到遊戲視窗！請確保遊戲已啟動。")
            self.status_signal.emit("啟動失敗")
            self.vision.release()
            return

        self.log("🚀 自動化系統已啟動")

        waiting_for_game = False
        window_missing = False
        ignore_result = False   # 結算畫面誤判過，下次咬鉤前不再相信
        next_dialog_check = 0
        self.map_switcher.reset()

        try:
            while self.is_running:
                # 0. 讀取遊戲視窗目前的位置與大小 (視窗移動/縮放後自動跟上)
                game_rect = self.update_game_rect()
                if not game_rect:
                    if not window_missing:
                        self.log("⚠️ 找不到遊戲畫面 (視窗關閉或最小化)，等待中...")
                        window_missing = True
                    time.sleep(1.0)
                    continue
                if window_missing:
                    self.log("✅ 已找到遊戲畫面，繼續執行")
                    window_missing = False

                # 1. 異常檢測 (結算介面、錯誤提示)
                # 使用灰度匹配加快速度；這一輪的檢測共用同一張截圖
                frame = self.vision.capture_frame()
                if not ignore_result and self.vision.find_template('result', confidence=0.7, grayscale=True, frame=frame):
                    # 隔一下再確認一次：在釣魚畫面按 ESC 會跳出「返回碼頭」
                    time.sleep(0.3)
                    if not self.vision.find_template('result', confidence=0.7, grayscale=True):
                        continue
                    self.log("💰 檢測到結算畫面")
                    self._human_press('esc')
                    time.sleep(2.0)
                    if self.map_switcher.cancel_dock_dialog():
                        ignore_result = True
                    waiting_for_game = False
                    continue

                # 優先使用配置的提示資訊區域
                msg_roi = self.cfg.get_roi('msg_tips', game_rect)

                if self.vision.find_template('pos_error', region=msg_roi, confidence=0.7, frame=frame):
                    self.log("⚠️ 位置錯誤，嘗試修正...")
                    self._human_press('s', 0.3) # 後退一步
                    time.sleep(1.0)
                    waiting_for_game = False
                    continue
                
                # 2. 背包滿檢測
                if self.vision.find_template('full_warning', region=msg_roi, confidence=0.75, frame=frame):
                    if not self.handle_selling():
                        # 販賣失敗，停止腳本保護現場
                        self.log("❌ 無法清理背包，腳本停止")
                        self.stop()
                        self.status_signal.emit("異常停止")
                        break
                    waiting_for_game = False
                    continue

                # 3. 咬鉤檢測
                # 咬鉤圖示通常顏色鮮豔，用彩色匹配
                # 優先使用配置的區域性區域，提高速度和抗干擾能力
                bite_roi = self.cfg.get_roi('bite', game_rect)
                if self.vision.find_template('bite', region=bite_roi, frame=frame):
                    ignore_result = False
                    self._handle_bite()
                    waiting_for_game = True
                    continue

                # 4. 拋竿檢測
                # 只有在還沒進入“等待上鉤”狀態時才拋竿
                # 或者如果等太久了(waiting_for_game邏輯需要在外面加個超時重置，這裡簡化處理)
                if self.vision.find_template('cast', confidence=0.7, grayscale=True, frame=frame):
                    # 如果之前在等魚，說明魚脫鉤了或者上一輪結束了，重置狀態
                    if waiting_for_game:
                        waiting_for_game = False

                    # 拋竿前檢查使用時間，快結束就先換地圖
                    if self.switch_requested:
                        self.switch_requested = False
                        self.map_switcher.run()
                        if self.switch_only:
                            break
                        continue
                    if self.map_switcher.check():
                        continue

                    self.log("🌊 拋竿...")
                    
                    # 蓄力拋竿
                    cast_duration = self.cfg.get('game_params', 'cast_duration', 0.5)
                    self._human_press('space', duration=cast_duration)
                    
                    # 拋竿後會有動畫，休息一下
                    time.sleep(2.0)
                    continue

                # 5. 「返回碼頭」視窗擋住畫面時關掉它
                if time.time() >= next_dialog_check:
                    next_dialog_check = time.time() + 1.0
                    if self.map_switcher.cancel_dock_dialog():
                        continue

                # 沒什麼事發生：這段空檔只看咬鉤區域，出現就立刻拉桿
                if self._wait_bite(bite_roi, 0.1):
                    ignore_result = False
                    self._handle_bite()
                    waiting_for_game = True

        except Exception as e:
            self.log(f"❌ 發生未捕獲異常: {e}")
            time.sleep(1)
        finally:
            # 關鍵：無論如何退出（包括報錯），都釋放 mss 資源
            # 防止下次啟動時出現 '_thread._local' object has no attribute 'srcdc'
            self.vision.release()
            self.switch_requested = False
            self.switch_only = False
            self.status_signal.emit("已停止")
            self.log("🛑 腳本已結束 (資源已釋放)")
