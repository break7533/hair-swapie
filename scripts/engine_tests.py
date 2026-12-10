"""Engine robustness tests: reversed order, high-res landscape + tilted head, forced shell mode, no face.

Usage: .venv/bin/python scripts/engine_tests.py PHOTO_A PHOTO_B   (outputs in work/tests/)
"""
import os
import sys
import time
import cv2

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "engine"))
from core import Models, EngineError  # noqa: E402
from pipeline import swap_pair  # noqa: E402

T = os.path.join(ROOT, "work", "tests")
os.makedirs(T, exist_ok=True)
if len(sys.argv) != 3:
    sys.exit(__doc__)
p1, p2 = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
a, b = cv2.imread(p1), cv2.imread(p2)
big = cv2.resize(a, (1600, 1600), interpolation=cv2.INTER_CUBIC)
big = cv2.copyMakeBorder(big, 0, 0, 300, 300, cv2.BORDER_CONSTANT, value=(128, 128, 128))  # 2200x1600, head intact
cv2.imwrite(f"{T}/p1_big_landscape.jpg", big, [cv2.IMWRITE_JPEG_QUALITY, 92])
cv2.imwrite(f"{T}/p1_headcut.jpg", a[40:, :])
M = cv2.getRotationMatrix2D((256, 110), 12, 1.0)
cv2.imwrite(f"{T}/p2_tilt.jpg", cv2.warpAffine(b, M, (512, 512), borderMode=cv2.BORDER_REFLECT), [cv2.IMWRITE_JPEG_QUALITY, 95])
cv2.imwrite(f"{T}/noface.jpg", a[300:512, 0:200])

models = Models()
cases = [("rev", p2, p1, None), ("bigtilt", f"{T}/p1_big_landscape.jpg", f"{T}/p2_tilt.jpg", None),
         ("shell", p1, p2, "shell"), ("headcut", f"{T}/p1_headcut.jpg", p2, None), ("noface", f"{T}/noface.jpg", p2, None)]
for name, x, y, mode in cases:
    t = time.time()
    try:
        r = swap_pair(x, y, f"{T}/{name}", models, force_mode=mode)
        print(name, "modes", r["modes"], "uncovered", r["uncovered"], "notes", r["notes"], f"{time.time() - t:.1f}s")
    except EngineError as e:
        print(name, "EngineError:", e)
