"""專案檔案的位置。以程式所在的資料夾為準，從哪裡啟動都找得到"""
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "settings.json"
TEMPLATE_DIR = ROOT / "resources" / "images" / "templates"


def load_template(filename, flags=cv2.IMREAD_COLOR):
    """讀取圖示，讀不到回傳 None (cv2.imread 不支援中文路徑，改用 numpy 讀檔再解碼)"""
    try:
        data = np.fromfile(TEMPLATE_DIR / filename, dtype=np.uint8)
    except OSError:
        return None
    return cv2.imdecode(data, flags) if len(data) else None
