"""
對遊戲送出鍵盤與滑鼠操作
模擬輸入只會送到最上層視窗，所以每次操作前都會確認遊戲在最上層
"""
import random
import time

import pydirectinput
import win32api
import win32con
import win32gui

from utils import game_window

# 降低底層輸入庫的預設延遲
pydirectinput.PAUSE = 0.001


class GameInput:
    def __init__(self, config_manager, log):
        self.cfg = config_manager
        self.log = log

    # ---------- 視窗 ----------

    def _find_window(self):
        return game_window.find_game_window(self.cfg.window_title)

    @staticmethod
    def _bring_to_front(hwnd):
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        try:
            win32gui.SetForegroundWindow(hwnd)
        except Exception:
            # Windows 限制背景程式搶焦點，按一下 Alt 後再試
            pydirectinput.press('alt')
            win32gui.SetForegroundWindow(hwnd)

    def activate(self):
        """啟動時把遊戲切到最上層，回傳是否成功"""
        hwnd = self._find_window()
        if not hwnd:
            return False
        try:
            self._bring_to_front(hwnd)
            time.sleep(0.5)  # 等視窗動畫
            return True
        except Exception as e:
            self.log(f"❌ 視窗啟用失敗: {e}")
            return False

    def ensure_foreground(self):
        """遊戲不在最上層時切回遊戲"""
        hwnd = self._find_window()
        if not hwnd or win32gui.GetForegroundWindow() == hwnd:
            return
        self.log("⚠️ 遊戲不在最上層，切回遊戲視窗")
        try:
            self._bring_to_front(hwnd)
            time.sleep(0.05)
        except Exception as e:
            self.log(f"❌ 切回遊戲視窗失敗: {e}")

    # ---------- 操作 ----------

    def press(self, key, duration=None):
        """按鍵，未指定時間時隨機按 0.05 ~ 0.1 秒"""
        self.ensure_foreground()
        if duration is None:
            duration = random.uniform(0.05, 0.1)
        pydirectinput.keyDown(key)
        time.sleep(duration)
        pydirectinput.keyUp(key)

    def click(self, point):
        """點擊螢幕座標，位置會隨機偏移幾個像素"""
        limit = self.cfg.get('humanization', 'click_offset_pixels', 5)
        dx, dy = (max(-limit, min(limit, int(random.gauss(0, limit / 2)))) for _ in range(2))

        self.ensure_foreground()
        self.move_mouse(point[0] + dx, point[1] + dy)
        time.sleep(0.05)
        pydirectinput.mouseDown()
        time.sleep(random.uniform(0.04, 0.08))
        pydirectinput.mouseUp()

    def drag(self, points):
        """按住滑鼠左鍵，依序移動到各個螢幕座標後放開"""
        self.ensure_foreground()
        self.move_mouse(*points[0])
        time.sleep(0.05)
        pydirectinput.mouseDown()
        try:
            for point in points[1:]:
                self.move_mouse(*point)
                time.sleep(0.02)
            time.sleep(0.2)  # 停一下再放開，避免慣性滑動
        finally:
            pydirectinput.mouseUp()

    @staticmethod
    def move_mouse(x, y):
        """移動滑鼠到螢幕座標，支援多螢幕 (pydirectinput 只能移動到主螢幕)"""
        left, top, width, height = (win32api.GetSystemMetrics(i) for i in (76, 77, 78, 79))
        nx = int((x - left + 0.5) * 65536 / width)
        ny = int((y - top + 0.5) * 65536 / height)
        # MOVE | ABSOLUTE | VIRTUALDESK
        win32api.mouse_event(0x0001 | 0x8000 | 0x4000, nx, ny, 0, 0)
