"""
遊戲視窗與座標換算

區域 (ROI) 以「佔遊戲畫面的比例」儲存：[x, y, w, h]，每個值介於 0~1。
使用時再依遊戲視窗「目前」的位置與大小換算成螢幕座標，
因此遊戲視窗移動或改變大小後不需要重新框選。
"""
import win32gui


def find_game_window(title):
    """依標題尋找遊戲視窗，找不到回傳 None"""
    hwnd = win32gui.FindWindow(None, title)
    return hwnd or None


def get_game_rect(title):
    """取得遊戲畫面 (不含標題列/邊框) 的螢幕座標 [x, y, w, h]；找不到或最小化時回傳 None"""
    hwnd = find_game_window(title)
    if not hwnd or win32gui.IsIconic(hwnd):
        return None
    try:
        x, y = win32gui.ClientToScreen(hwnd, (0, 0))
        _, _, w, h = win32gui.GetClientRect(hwnd)
    except Exception:
        return None
    if w <= 0 or h <= 0:
        return None
    return [x, y, w, h]


def is_relative(roi):
    """判斷 ROI 是否為比例格式 (舊版設定檔存的是螢幕像素座標)"""
    return bool(roi) and len(roi) == 4 and all(0 <= float(v) <= 1.0 for v in roi)


def to_screen(rel_roi, game_rect):
    """比例 ROI -> 螢幕座標 [x, y, w, h] (整數)"""
    gx, gy, gw, gh = game_rect
    fx, fy, fw, fh = rel_roi
    return [int(round(gx + fx * gw)), int(round(gy + fy * gh)),
            max(1, int(round(fw * gw))), max(1, int(round(fh * gh)))]


def to_relative(screen_roi, game_rect):
    """螢幕座標 ROI -> 比例 ROI，並裁切在遊戲畫面範圍內"""
    gx, gy, gw, gh = game_rect
    x, y, w, h = screen_roi
    x1, y1 = max(gx, x), max(gy, y)
    x2, y2 = min(gx + gw, x + w), min(gy + gh, y + h)
    if x2 <= x1 or y2 <= y1:
        return None  # 完全在遊戲畫面外
    return [round((x1 - gx) / gw, 4), round((y1 - gy) / gh, 4),
            round((x2 - x1) / gw, 4), round((y2 - y1) / gh, 4)]


def format_roi(rel_roi):
    """介面顯示用文字"""
    if not is_relative(rel_roi):
        return "未設定"
    fx, fy, fw, fh = (v * 100 for v in rel_roi)
    return f"位置 {fx:.1f}%, {fy:.1f}%  大小 {fw:.1f}% × {fh:.1f}%"
