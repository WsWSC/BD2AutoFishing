"""
釣魚小遊戲的進行流程：看指針、判斷結束、解除冰凍、命中
畫面辨識與位置推算在 minigame.py
"""
import random
import time

import cv2

from core.minigame import BarReader, PointerTracker

LOST_AFTER = 0.05        # 指針消失超過這個時間才開始推算 (偶爾漏看一兩個畫面不算)
END_CHECK_INTERVAL = 0.5
BAR_GONE_LIMIT = 3       # 進度條不見這麼久就當作結束
POINTER_GONE_LIMIT = 10  # 指針不見這麼久就當作結束

STILL_AFTER = 0.15       # 指針停住超過這個時間就先不打
FREEZE_AFTER = 0.4       # 停住超過這個時間才當作冰凍
FREEZE_HIT_GAP = 0.8     # 剛命中後的停頓不算冰凍
FREEZE_RETRY = 1.0
FREEZE_MAX_TRIES = 3


class MinigamePlayer:
    """進行一場小遊戲，每場建立一個"""

    def __init__(self, bot, region):
        """:param region: 進度條的螢幕座標 [x, y, w, h]"""
        self.bot = bot
        self.region = region
        params = bot.cfg.get('game_params')
        self.hit_cooldown = params.get('hit_cooldown', 0.02)
        self.end_timeout = params.get('cursor_timeout', 1.0)

        blue = bot.cfg.get_color_bounds('blue')  # 可能未設定 (None)
        if blue[0] is None or not params.get('hit_blue', True):
            blue = None
        self.reader = BarReader(bot.vision.game_rect[3], bot.cfg.get_color_bounds('cursor'),
                                bot.cfg.get_color_bounds('yellow'), blue)
        self.tracker = PointerTracker(int(region[2]))

        self.last_hit = 0
        self.last_seen = time.time()    # 最後一次看到指針
        self.last_bar = self.last_seen  # 最後一次確認進度條還在
        self.next_end_check = 0
        self.predicting = False
        self.known_zones = ([], "")     # 指針看得到時記住的命中區 (墨汁蓋住時使用)
        self.freeze_tries = 0           # 這次冰凍已經嘗試解除幾輪
        self.next_unfreeze = 0

    def play(self):
        self.bot.log("🎮 進入小遊戲模式")
        while self.bot.is_running:
            now = time.time()
            bgr = self.bot.vision.capture_screen(self.region)
            hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)

            cursor = self._locate(now, bgr, hsv)
            if self._finished(now):
                self.bot.log("🏁 小遊戲結束")
                return
            if self._handle_still(now):
                continue
            if cursor is not None and now - self.last_hit > self.hit_cooldown:
                self._try_hit(now, cursor, hsv)

    def _locate(self, now, bgr, hsv):
        """找指針位置；看不見但進度條還在時用時間推算"""
        cursor = self.reader.find_cursor(hsv)
        if cursor is not None:
            self.tracker.update(now, cursor)
            self.reader.remember_bar(bgr)
            self.last_seen = self.last_bar = now
            self.predicting = False
        elif self.reader.bar_visible(bgr):
            self.last_bar = now
            missing = now - self.last_seen
            if missing > LOST_AFTER:
                cursor = self.tracker.predict(now)
                if cursor is not None and not self.predicting and missing > 0.3:
                    self.predicting = True
                    self.bot.log("👻 指針看不見，改用時間推算位置")
        return cursor

    def _finished(self, now):
        """進度條不見了，而且看到結算/拋竿畫面 (或等太久)"""
        missing = now - self.last_seen
        if missing <= self.end_timeout or now < self.next_end_check:
            return False
        self.next_end_check = now + END_CHECK_INTERVAL
        return (now - self.last_bar > BAR_GONE_LIMIT or missing > POINTER_GONE_LIMIT
                or self._round_over())

    def _round_over(self):
        """是否已出現結算或拋竿畫面"""
        vision = self.bot.vision
        frame = vision.capture_frame()
        return any(vision.find_template(key, frame=frame) for key in ('result', 'cast'))

    def _handle_still(self, now):
        """
        指針看得到但停住不動時不打命中區；停得夠久就當作冰凍，連按 3 下解除
        :return: True 表示指針停住
        """
        if now != self.last_seen:
            return False
        still = self.tracker.still_for(now)
        if still <= STILL_AFTER:
            self.freeze_tries = 0
            return False

        if (still > FREEZE_AFTER and now - self.last_hit > FREEZE_HIT_GAP
                and now >= self.next_unfreeze and self.freeze_tries < FREEZE_MAX_TRIES):
            self.next_unfreeze = now + FREEZE_RETRY
            # 小遊戲結束時指針也會停住，先排除
            if not self._round_over():
                self._unfreeze()
        return True

    def _unfreeze(self):
        self.freeze_tries += 1
        self.bot.log("🧊 指針停住 (冰凍)，連按 3 下解除")
        for _ in range(3):
            if not self.bot.is_running:
                break
            self.bot.input.press('space', random.uniform(0.03, 0.05))
            time.sleep(random.uniform(0.07, 0.1))

    def _try_hit(self, now, cursor, hsv):
        """指針在命中區內就按 (黃色優先，沒有黃色才打藍色)"""
        guess = now > self.last_seen  # 位置是推算出來的
        zones, name = self.reader.target_zones(hsv)
        if not guess:
            self.known_zones = (zones, name)
        elif not zones:
            zones, name = self.known_zones

        # 推算的位置有誤差，只打命中區的中間部分
        margin = self.tracker.margin(now) if guess else 0
        if any(x + w * margin <= cursor <= x + w * (1 - margin) for x, w in zones):
            duration = random.uniform(0.02, 0.05)
            self.bot.input.press('space', duration)
            self.bot.log(f"⚡️ HIT {name}{' (推算)' if guess else ''}! (dur: {duration:.3f}s)")
            self.last_hit = time.time()
            self.known_zones = ([], "")  # 打過的命中區會換位置，不能再用
