"""
釣魚小遊戲：讀取進度條，並在指針看不見時用時間推算位置
"""
from collections import deque

import cv2
import numpy as np


def _runs(flags, max_gap, min_width):
    """把連續為 True 的欄位合併成 [(x, w), ...]，容許中間有小缺口"""
    xs = np.flatnonzero(flags)
    if len(xs) == 0:
        return []
    runs, start, prev = [], xs[0], xs[0]
    for x in xs[1:]:
        if x - prev > max_gap + 1:
            runs.append((int(start), int(prev - start + 1)))
            start = x
        prev = x
    runs.append((int(start), int(prev - start + 1)))
    return [r for r in runs if r[1] >= min_width]


class BarReader:
    """
    從進度條畫面找指針和命中區
    以「每一欄有多少像素符合顏色」判斷，進度條邊緣的光暈高度不夠，不會被誤認
    """
    def __init__(self, game_h, cursor, yellow, blue=None):
        self.cursor, self.yellow, self.blue = cursor, yellow, blue
        self.cursor_px = game_h * 0.026    # 指針高約佔遊戲畫面 4%
        self.zone_px = game_h * 0.014      # 命中區高約佔 3.5%，有斜紋所以放寬
        self.max_cursor_w = max(4, game_h * 0.012)
        self.gap = max(2, int(game_h * 0.008))
        self.min_zone_w = max(3, int(game_h * 0.006))
        self.ends = None                   # 進度條兩端的外觀，用來確認它還在畫面上

    @staticmethod
    def _columns(hsv, bounds):
        return np.count_nonzero(cv2.inRange(hsv, *bounds), axis=0)

    def find_cursor(self, hsv):
        """回傳指針中心的 x，找不到回傳 None"""
        count = self._columns(hsv, self.cursor)
        runs = [r for r in _runs(count >= self.cursor_px, 1, 1) if r[1] <= self.max_cursor_w]
        if not runs:
            return None
        x, w = max(runs, key=lambda r: count[r[0]:r[0] + r[1]].max())
        return x + (w - 1) / 2

    def find_zones(self, hsv, bounds):
        return _runs(self._columns(hsv, bounds) >= self.zone_px, self.gap, self.min_zone_w)

    def target_zones(self, hsv):
        """黃色優先，沒有黃色才用藍色。回傳 (命中區, 名稱)"""
        zones = self.find_zones(hsv, self.yellow)
        if zones:
            return zones, "黃"
        if self.blue:
            return self.find_zones(hsv, self.blue), "藍"
        return [], ""

    def _end_patches(self, bgr):
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
        w = max(8, gray.shape[1] // 8)
        return gray[:, :w], gray[:, -w:]

    def remember_bar(self, bgr):
        """指針看得到時，記住進度條兩端的樣子"""
        patches = self._end_patches(bgr)
        if self.ends is None:
            self.ends = [p.copy() for p in patches]
        else:
            for old, new in zip(self.ends, patches):
                cv2.accumulateWeighted(new, old, 0.05)

    def bar_visible(self, bgr):
        if self.ends is None:
            return False
        scores = [cv2.matchTemplate(new, old, cv2.TM_CCOEFF_NORMED)[0, 0]
                  for new, old in zip(self._end_patches(bgr), self.ends)]
        return max(scores) >= 0.7


class PointerTracker:
    """記錄指針位置，看不見時用「最後位置 + 速度 x 經過時間」推算"""
    MAX_PREDICT = 5.0   # 技能大約持續 5 秒，再久誤差太大
    WINDOW = 0.6        # 用最近幾秒的位置計算速度

    def __init__(self, width):
        self.width = width
        self.samples = deque()
        # 指針折返的位置，先假設在兩端，實際看到折返後再修正
        self.lo, self.hi = width * 0.05, width * 0.95
        self.wraps = False   # True: 跑到底後從另一端重新開始
        self.last_v = None   # 折返後資料還不夠時，先沿用折返前的速度
        self.rest_x = None   # 指針停住的位置與開始時間，用來判斷冰凍
        self.rest_since = 0
        self.moved = False   # 開場指針還沒動之前不算停住

    def still_for(self, now):
        """指針動過之後，已經停住多久 (秒)"""
        return now - self.rest_since if self.moved else 0

    def _track_rest(self, t, x):
        if self.rest_x is None:
            self.rest_x, self.rest_since = x, t
        elif abs(x - self.rest_x) > max(1.5, self.width * 0.004) or t - self.samples[-1][0] > 0.15:
            if abs(x - self.rest_x) > self.width * 0.004:
                if t - self.rest_since > 0.15:
                    self._restart(None)       # 停住之後又開始動，速度要重新計算
                self.moved = True
            self.rest_x, self.rest_since = x, t

    def update(self, t, x):
        self._track_rest(t, x)
        if self.samples:
            last_t, last_x = self.samples[-1]
            step, dt = x - last_x, t - last_t
            v = self.velocity()
            if dt > 0.15:
                self._restart(None)           # 剛重新看到，之前的速度不能混在一起算
            elif v and abs(step) > self.width * 0.5:
                # 從另一端重新開始。兩個畫面之間也有移動，要一起算進去
                self.wraps = True
                edge = last_x + v * dt / 2
                span = abs(self._incoming(t, v) - x)
                self.lo, self.hi = (edge - span, edge) if v > 0 else (edge, edge + span)
                self._restart(v)
            elif v and step * v < 0 and abs(step) >= 1:
                # 折返點在兩個畫面之間：沒折返時應該到的位置，和實際位置的中點
                turn = (self._incoming(t, v) + x) / 2
                # 只有在兩端附近才當成邊界，中途折返是反彈壁
                if v > 0 and turn > self.width * 0.8:
                    self.hi = turn
                elif v < 0 and turn < self.width * 0.2:
                    self.lo = turn
                self._restart(-v)
        self.samples.append((t, x))
        while t - self.samples[0][0] > self.WINDOW:
            self.samples.popleft()

    def _incoming(self, t, v):
        """照原本方向繼續走，時間 t 會到的位置 (最後一筆可能已經折返，不採用)"""
        used = list(self.samples)[:-1] or list(self.samples)
        return sum(x + v * (t - st) for st, x in used) / len(used)

    def _restart(self, v):
        self.samples.clear()
        self.last_v = v

    def _fit(self):
        """用最近的位置算出 (參考時間, 參考位置, 每秒移動像素)，資料不足回傳 None"""
        if not self.samples:
            return None
        if len(self.samples) < 6:
            return (*self.samples[-1], self.last_v) if self.last_v else None
        t = np.array([s[0] for s in self.samples])
        x = np.array([s[1] for s in self.samples])
        if len(x) > 6 and (x[-1] - x[-2]) * (x[-2] - x[0]) <= 0:
            t, x = t[:-1], x[:-1]   # 最後一筆可能剛折返，先不列入計算
        mt, mx = float(t.mean()), float(x.mean())
        spread = float(((t - mt) ** 2).sum())
        if spread <= 0:
            return None
        return mt, mx, float(((t - mt) * (x - mx)).sum() / spread)

    def velocity(self):
        fit = self._fit()
        return fit[2] if fit else None

    def predict(self, now):
        """推算目前位置，無法推算時回傳 None"""
        fit = self._fit()
        span = self.hi - self.lo
        if not fit or abs(fit[2]) < self.width * 0.05 or span <= 0:
            return None
        if now - self.samples[-1][0] > self.MAX_PREDICT:
            return None
        t0, x0, v = fit
        pos = x0 + v * (now - t0) - self.lo
        if self.wraps:
            return self.lo + pos % span
        pos %= 2 * span
        return self.lo + (pos if pos <= span else 2 * span - pos)

    def margin(self, now):
        """推算越久誤差越大，命中區兩側要多留的比例 (0.15 ~ 0.4)"""
        return min(0.4, 0.15 + 0.05 * (now - self.samples[-1][0]))
