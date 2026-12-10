"""Shared helpers + lazily loaded models (MediaPipe landmarks/segmentation, LaMa inpainting)."""
import os
import numpy as np
import cv2
from scipy.interpolate import RBFInterpolator

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODELS = os.path.join(ROOT, "models")

FACE_OVAL = [10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377,
             152, 148, 176, 149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109]
INNER = [33, 133, 362, 263, 1, 168, 6, 61, 291, 105, 334, 70, 300]
JAW = [234, 93, 132, 58, 172, 136, 150, 149, 176, 148, 152, 377, 400, 378, 379, 365, 397, 288, 361, 323, 454]
BROWS = [70, 63, 105, 66, 107, 336, 296, 334, 293, 300]
BG, HAIR, BODY, FACE, CLOTH, OTHER = range(6)


class EngineError(Exception):
    """Error with a message meant for the user."""


# ---------------------------------------------------------------- image helpers
def K(r):
    r = max(1, int(round(r)))
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))


def blur(img, sigma):
    return cv2.GaussianBlur(img, (0, 0), sigma) if sigma > 0.05 else img


def dilate(m, r):
    return cv2.dilate(m.astype(np.float32), K(r))


def erode(m, r):
    return cv2.erode(m.astype(np.float32), K(r))


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def lerp(a, b, alpha):
    if alpha.ndim == 2 and a.ndim == 3:
        alpha = alpha[..., None]
    return a * (1 - alpha) + b * alpha


def poly_mask(pts, shape):
    m = np.zeros(shape, np.float32)
    cv2.fillPoly(m, [np.round(pts).astype(np.int32)], 1.0)
    return m


def unsharp(img, sigma=1.0, amount=0.5):
    return np.clip(img + amount * (img - cv2.GaussianBlur(img, (0, 0), sigma)), 0, 1)


def tps_backward_map(dst_pts, src_pts, shape, smoothing=5.0):
    """For each pixel of the dst image, its coordinates in the src image (thin-plate spline)."""
    h, w = shape
    rbf = RBFInterpolator(dst_pts.astype(np.float64), src_pts.astype(np.float64),
                          kernel="thin_plate_spline", smoothing=smoothing, degree=1)
    gy, gx = np.mgrid[0:h, 0:w]
    m = rbf(np.stack([gx.ravel(), gy.ravel()], 1).astype(np.float64)).reshape(h, w, 2).astype(np.float32)
    return np.ascontiguousarray(m[..., 0]), np.ascontiguousarray(m[..., 1])


def control_points(lm):
    return lm[FACE_OVAL + INNER]


def remap(img, mx, my):
    if img.ndim == 3:
        return cv2.remap(img, mx, my, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    return cv2.remap(img, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)


def trimap_from_conf(conf, fg_thr, bg_thr, grow, shrink):
    fg = cv2.erode((conf > fg_thr).astype(np.uint8), K(shrink))
    bg = cv2.erode((conf < bg_thr).astype(np.uint8), K(grow))
    tri = np.full(conf.shape, 0.5, np.float64)
    tri[fg > 0] = 1.0
    tri[bg > 0] = 0.0
    return tri


def matte(bgr, conf, fg_thr=0.9, bg_thr=0.1, grow=4, shrink=3):
    """Closed-form alpha matte guided by a soft segmentation; returns alpha, foreground colours."""
    from pymatting import estimate_alpha_cf, estimate_foreground_ml
    tri = trimap_from_conf(conf, fg_thr, bg_thr, grow, shrink)
    if not (tri == 1).any():
        return np.zeros(conf.shape, np.float32), bgr.copy()
    rgb = bgr[..., ::-1].astype(np.float64)
    alpha = np.clip(estimate_alpha_cf(rgb, tri), 0, 1)
    fg = estimate_foreground_ml(rgb, alpha)
    return alpha.astype(np.float32), np.ascontiguousarray(fg[..., ::-1]).astype(np.float32)


def lab_transfer(src_bgr, src_mask, ref_bgr, ref_mask):
    """Function mapping bgr->bgr so masked src Lab stats match masked ref stats (identity if masks empty)."""
    sm, rm = src_mask > 0.5, ref_mask > 0.5
    if sm.sum() < 30 or rm.sum() < 30:
        return lambda img: img
    s = cv2.cvtColor(src_bgr.astype(np.float32), cv2.COLOR_BGR2LAB)
    r = cv2.cvtColor(ref_bgr.astype(np.float32), cv2.COLOR_BGR2LAB)
    ms, ss = s[sm].mean(0), s[sm].std(0) + 1e-6
    mr, sr = r[rm].mean(0), r[rm].std(0) + 1e-6
    gain = np.clip(sr / ss, 0.6, 1.6)

    def f(img):
        x = cv2.cvtColor(img.astype(np.float32), cv2.COLOR_BGR2LAB)
        y = (x - ms) * gain + mr
        return np.clip(cv2.cvtColor(y.astype(np.float32), cv2.COLOR_LAB2BGR), 0, 1)
    return f


# ---------------------------------------------------------------- models
class Models:
    def __init__(self):
        self._lmk = self._seg = self._lama = None

    def _mp(self):
        import mediapipe as mp
        from mediapipe.tasks import python as mpt
        from mediapipe.tasks.python import vision
        return mp, mpt, vision

    def landmarks_all(self, bgr_u8):
        """List of (478,2) landmark arrays in pixels, one per detected face."""
        mp, mpt, vision = self._mp()
        if self._lmk is None:
            opts = vision.FaceLandmarkerOptions(
                base_options=mpt.BaseOptions(model_asset_path=os.path.join(MODELS, "face_landmarker.task")),
                num_faces=4, min_face_detection_confidence=0.4)
            self._lmk = vision.FaceLandmarker.create_from_options(opts)
        h, w = bgr_u8.shape[:2]
        img = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(bgr_u8[..., ::-1]))
        return [np.array([[p.x * w, p.y * h] for p in f], np.float32) for f in self._lmk.detect(img).face_landmarks]

    def segment(self, bgr_u8):
        """HxWx6 class confidences: bg, hair, body-skin, face-skin, clothes, accessories."""
        mp, mpt, vision = self._mp()
        if self._seg is None:
            opts = vision.ImageSegmenterOptions(
                base_options=mpt.BaseOptions(model_asset_path=os.path.join(MODELS, "selfie_multiclass_256x256.tflite")),
                output_confidence_masks=True, output_category_mask=False)
            self._seg = vision.ImageSegmenter.create_from_options(opts)
        img = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(bgr_u8[..., ::-1]))
        r = self._seg.segment(img)
        return np.stack([np.squeeze(m.numpy_view()) for m in r.confidence_masks], -1).astype(np.float32)

    def lama(self, bgr, mask):
        """Inpaint (bgr float [0,1], 512x512; mask 1 = fill)."""
        import onnxruntime as ort
        if self._lama is None:
            so = ort.SessionOptions()
            so.log_severity_level = 3
            self._lama = ort.InferenceSession(os.path.join(MODELS, "lama_fp32.onnx"), so,
                                              providers=["CPUExecutionProvider"])
        assert mask.shape == (512, 512), mask.shape
        m = (mask > 0.5).astype(np.float32)
        if not m.any():
            return bgr.copy()
        rgb = bgr[..., ::-1].transpose(2, 0, 1)[None].astype(np.float32)
        out = self._lama.run(None, {"image": rgb * (1 - m[None, None]), "mask": m[None, None]})[0][0]
        out = out.transpose(1, 2, 0)[..., ::-1]
        if out.max() > 2.0:
            out = out / 255.0
        return lerp(bgr, np.clip(out, 0, 1).astype(np.float32), m)

    def warmup(self):
        """Load everything + JIT-compile pymatting so the first real swap is fast."""
        z = np.zeros((64, 64, 3), np.uint8)
        self.landmarks_all(z)
        self.segment(z)
        self.lama(np.zeros((512, 512, 3), np.float32), np.zeros((512, 512), np.float32))
        conf = np.zeros((32, 32), np.float32)
        conf[8:24, 8:24] = 1
        matte(np.random.rand(32, 32, 3).astype(np.float32), conf, grow=1, shrink=1)
