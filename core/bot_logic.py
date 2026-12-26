"""
自動釣魚主流程
每一輪截一次圖，依 STEPS 的順序檢查，做了其中一件事就進入下一輪
"""
import time

from PyQt6.QtCore import QThread, pyqtSignal

from core.game_input import GameInput
from core.map_switcher import MapSwitcher
from core.minigame_player import MinigamePlayer
from core.vision import Vision
from utils.config_manager import ConfigManager


class FishingBot(QThread):
    log_signal = pyqtSignal(str)      # 日誌訊息
    status_signal = pyqtSignal(str)   # 狀態變更

    # 檢查順序；每個步驟回傳 True 表示有動作
    STEPS = ('_close_result', '_fix_position', '_clean_bag', '_hook_fish', '_cast_rod', '_close_dock_dialog')

    # 一鍵販賣：(圖示, 說明, 點擊後等待秒數)
    SELL_STEPS = (
        ('btn_sell_mode', "點選販賣模式", 1.0),
        ('btn_select_all', "點選全選", 0.5),
        ('btn_check', "點選確認選擇", 1.0),
        ('btn_confirm', "確認販賣", 2.0),
    )

    def __init__(self, config_manager: ConfigManager):
        super().__init__()
        self.cfg = config_manager
        self.vision = Vision(config_manager)
        self.input = GameInput(config_manager, self.log)
        self.map_switcher = MapSwitcher(self)
        self.is_running = False
        self.switch_requested = False  # 介面按下「立即換地圖」
        self.switch_only = False       # 只換地圖，不接著釣魚
        self._reset()

    def _reset(self):
        self.window_missing = False
        self.ignore_result = False     # 結算畫面誤判過，下次咬鉤前不再相信
        self.next_dialog_check = 0
        self.map_switcher.reset()

    def log(self, message):
        self.log_signal.emit(message)

    def stop(self):
        """外部停止指令"""
        self.is_running = False
        self.log("🛑 正在停止腳本...")

    # ================= 主迴圈 =================

    def run(self):
        """工作執行緒主入口"""
        self.vision.init_manager()  # mss 必須在使用它的執行緒內建立
        self.is_running = True
        self.status_signal.emit("執行中")
        try:
            if not self.input.activate():
                self.log("❌ 未找到遊戲視窗！請確保遊戲已啟動。")
                self.status_signal.emit("啟動失敗")
                return
            self.log("🚀 自動化系統已啟動")
            self._reset()
            while self.is_running:
                self._tick()
        except Exception as e:
            self.log(f"❌ 發生未捕獲異常: {e}")
            time.sleep(1)
        finally:
            # 無論如何退出都要釋放 mss，否則下次啟動會出錯
            self.vision.release()
            self.is_running = False
            self.switch_requested = False
            self.switch_only = False
            self.status_signal.emit("已停止")
            self.log("🛑 腳本已結束 (資源已釋放)")

    def _tick(self):
        """執行一輪"""
        if not self._window_ready():
            time.sleep(1.0)
            return
        frame = self.vision.capture_frame()  # 這一輪的檢測共用同一張截圖
        for step in self.STEPS:
            if getattr(self, step)(frame):
                return
        # 沒什麼事發生：這段空檔只看咬鉤區域，出現就立刻拉桿
        if self._wait_bite(0.1):
            self._pull_rod()

    def _window_ready(self):
        """更新遊戲視窗的位置與大小，回傳遊戲畫面是否存在"""
        found = self.update_game_rect() is not None
        if not found and not self.window_missing:
            self.log("⚠️ 找不到遊戲畫面 (視窗關閉或最小化)，等待中...")
        elif found and self.window_missing:
            self.log("✅ 已找到遊戲畫面，繼續執行")
        self.window_missing = not found
        return found

    def update_game_rect(self):
        """
        讀取遊戲視窗目前的位置與大小，大小改變時重新縮放圖示
        :return: 遊戲畫面的螢幕座標 [x, y, w, h]，找不到回傳 None
        """
        rect = self.cfg.get_game_rect()
        if not rect:
            return None
        old = self.vision.game_rect
        if old and old[2:] == rect[2:]:
            self.vision.game_rect = rect  # 只有位置移動，不需重新縮放
        else:
            scale = self.vision.set_game_rect(rect, self.cfg.template_base_width)
            self.log(f"🖥️ 遊戲畫面: {rect[2]}x{rect[3]}，圖示縮放 {scale:.2f}x")
        return rect

    def _roi(self, key):
        """設定的區域換算成目前的螢幕座標"""
        return self.cfg.get_roi(key, self.vision.game_rect)

    # ================= 每一輪的步驟 =================

    def _close_result(self, frame):
        """關閉結算畫面"""
        if self.ignore_result or not self.vision.find_template('result', frame=frame):
            return False
        # 隔一下再確認一次：在釣魚畫面按 ESC 會跳出「返回碼頭」
        time.sleep(0.3)
        if self.vision.find_template('result'):
            self.log("💰 檢測到結算畫面")
            self.input.press('esc')
            time.sleep(2.0)
            if self.map_switcher.cancel_dock_dialog():
                self.ignore_result = True
        return True

    def _fix_position(self, frame):
        """出現「無法在此處釣魚」時後退一步"""
        if not self.vision.find_template('pos_error', region=self._roi('msg_tips'), frame=frame):
            return False
        self.log("⚠️ 位置錯誤，嘗試修正...")
        self.input.press('s', 0.3)
        time.sleep(1.0)
        return True

    def _clean_bag(self, frame):
        """背包滿了就一鍵販賣；失敗時停止腳本保護現場"""
        if not self.vision.find_template('full_warning', region=self._roi('msg_tips'), frame=frame):
            return False
        if not self._sell_all():
            self.log("❌ 無法清理背包，腳本停止")
            self.stop()
            self.status_signal.emit("異常停止")
        return True

    def _hook_fish(self, frame):
        """咬鉤時拉桿"""
        if not self.vision.find_template('bite', region=self._roi('bite'), frame=frame):
            return False
        self._pull_rod()
        return True

    def _cast_rod(self, frame):
        """可以拋竿時，先看要不要換地圖，不用就拋竿"""
        if not self.vision.find_template('cast', frame=frame):
            return False
        if self.switch_requested:
            self.switch_requested = False
            self.map_switcher.run()
            if self.switch_only:
                self.is_running = False
            return True
        if self.map_switcher.check():
            return True

        self.log("🌊 拋竿...")
        self.input.press('space', self.cfg.get('game_params', 'cast_duration', 0.5))
        time.sleep(2.0)  # 等拋竿動畫
        return True

    def _close_dock_dialog(self, _frame):
        """「返回碼頭」視窗擋住畫面時關掉它 (每秒檢查一次)"""
        if time.time() < self.next_dialog_check:
            return False
        self.next_dialog_check = time.time() + 1.0
        return self.map_switcher.cancel_dock_dialog()

    # ================= 動作 =================

    def _wait_bite(self, seconds):
        """持續只看咬鉤區域，出現就立刻回傳 True"""
        region = self._roi('bite')
        end = time.time() + seconds
        while self.is_running:
            if self.vision.find_template('bite', region=region):
                return True
            if time.time() >= end:
                break
            time.sleep(0.01)
        return False

    def _pull_rod(self):
        """拉桿並進行小遊戲"""
        self.ignore_result = False
        self.log("🎣 咬鉤！拉桿！")
        self.input.press('space')
        if self.update_game_rect():
            self.play_minigame(self._roi('minigame'))
        else:
            self.log("❌ 找不到遊戲畫面，略過這次小遊戲")

    def play_minigame(self, region):
        MinigamePlayer(self, region).play()

    def _sell_all(self):
        """開背包一鍵販賣，回傳是否成功"""
        self.log("🎒 背包已滿，嘗試清理...")
        self.input.press('t', 0.1)
        time.sleep(2.5)  # 等背包開啟

        for key, desc, delay in self.SELL_STEPS:
            if not self.is_running:
                return False
            point = self.vision.find_template(key)
            if point:
                self.log(f"   -> {desc}")
                self.input.click(point)
                time.sleep(delay)
            elif key == 'btn_sell_mode':
                self.log("❌ 未找到販賣按鈕，可能在錯誤的介面")
                self.input.press('esc')
                return False
            # 其他按鈕沒找到可能是不需要點 (例如已經全選)，繼續下一步

        self.input.press('esc')
        time.sleep(1.5)
        self.log("✅ 清理完成")
        return True
