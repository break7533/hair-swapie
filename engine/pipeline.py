"""Hair swap pipeline for two arbitrary photos.

Each photo: find face -> square head crop -> work at WORK px -> paste edits back at full resolution.
Per direction (src gives hair, dst receives), two modes:
  overlay: src hair is laid over dst (src hair covers dst hair, e.g. curly -> short)
  shell:   src upper head (hair + scalp + ears) replaces dst's; dst hair removed via inpainting
All lengths below are fractions of face height (fh), tuned on 512px photos, so they scale with the photo.
"""
import os
import numpy as np
import cv2
from core import *

WORK = 512
OVERLAY_MAX_UNCOVERED = 0.08  # fraction of dst hair not hidden by src hair that still allows overlay mode


def face_height(lm):
    return float(np.linalg.norm(lm[10] - lm[152]))


class Frame:
    """Face-aligned coords: U along eye axis (right), V down the face, origin at eye midpoint."""

    def __init__(self, lm, shape):
        self.o = (lm[33] + lm[263]) / 2
        u = lm[263] - lm[33]
        self.u = u / (np.linalg.norm(u) + 1e-6)
        self.v = np.array([-self.u[1], self.u[0]], np.float32)
        if np.dot(lm[152] - self.o, self.v) < 0:
            self.v = -self.v
        h, w = shape
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        self.U = (xx - self.o[0]) * self.u[0] + (yy - self.o[1]) * self.u[1]
        self.V = (xx - self.o[0]) * self.v[0] + (yy - self.o[1]) * self.v[1]

    def uv(self, p):
        d = np.atleast_2d(p) - self.o
        return d @ self.u, d @ self.v


def head_extent(lm, hair, fh):
    """Bounding box of face + attached hair, relative to face centre, in fh units."""
    c = lm[FACE_OVAL].mean(0)
    near = dilate(poly_mask(lm[FACE_OVAL], hair.shape), 0.8 * fh) > 0
    hm = (hair > 0.5).astype(np.uint8)
    _, lab = cv2.connectedComponents(hm)
    ids = np.unique(lab[near & (hm > 0)])
    pts = [lm[FACE_OVAL]]
    if len(ids):
        pts.append(np.argwhere(np.isin(lab, ids) & (hm > 0))[:, ::-1].astype(np.float32))
    p = np.vstack(pts)
    (x0, y0), (x1, y1) = p.min(0), p.max(0)
    return np.array([(x0 - c[0]) / fh, (y0 - c[1]) / fh, (x1 - c[0]) / fh, (y1 - c[1]) / fh])


class Subject:
    def __init__(self, name, path, models):
        self.name, self.models = name, models
        u8 = cv2.imread(path, cv2.IMREAD_COLOR)  # applies EXIF orientation
        if u8 is None:
            raise EngineError(f"Couldn't read {name}'s photo. Use JPG, PNG or WebP.")
        if min(u8.shape[:2]) < 128:
            raise EngineError(f"{name}'s photo is too small (needs at least 128 px).")
        self.full = u8
        H, W = u8.shape[:2]
        s = min(1.0, 1600 / max(H, W))
        small = cv2.resize(u8, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else u8
        faces = models.landmarks_all(small)
        if not faces:
            raise EngineError(f"No face found in {name}'s photo. Use a photo where the face is clearly visible.")
        self.n_faces = len(faces)
        self.lm_full = max(faces, key=lambda p: np.ptp(p[:, 0]) * np.ptp(p[:, 1])) / s
        fh = face_height(self.lm_full)
        s2 = min(1.0, 768 / max(H, W))
        small2 = cv2.resize(u8, None, fx=s2, fy=s2, interpolation=cv2.INTER_AREA) if s2 < 1 else u8
        self.ext = head_extent(self.lm_full * s2, models.segment(small2)[..., HAIR], fh * s2)
        c = self.lm_full[FACE_OVAL].mean(0)
        x0, y0, x1, y1 = c[0] + self.ext[0] * fh, c[1] + self.ext[1] * fh, c[0] + self.ext[2] * fh, c[1] + self.ext[3] * fh
        m = 3 / s2
        self.cut = [n for n, hit in (("top", y0 <= m), ("left", x0 <= m), ("right", x1 >= W - 1 - m)) if hit]
        self._cache = {}

    # ---- crop -----------------------------------------------------------------
    def make_crop(self, other_ext):
        H, W = self.full.shape[:2]
        fh = face_height(self.lm_full)
        c = self.lm_full[FACE_OVAL].mean(0)
        a, b = self.ext, other_ext
        e = np.array([min(a[0], b[0], -1.2), min(a[1], b[1], -1.5), max(a[2], b[2], 1.2), max(a[3], b[3], 1.6)])
        e = np.clip(e + [-0.2, -0.2, 0.2, 0.2], [-2.2, -2.0, -9, -9], [9, 9, 2.2, 3.4])
        x0, y0, x1, y1 = c[0] + e[0] * fh, c[1] + e[1] * fh, c[0] + e[2] * fh, c[1] + e[3] * fh
        S = int(round(min(max(x1 - x0, y1 - y0), W, H)))
        bx = int(round(np.clip((x0 + x1) / 2 - S / 2, 0, W - S)))
        by = int(round(np.clip((y0 + y1) / 2 - S / 2, 0, H - S)))
        self.box = (bx, by, S)
        crop = self.full[by:by + S, bx:bx + S]
        w8 = cv2.resize(crop, (WORK, WORK), interpolation=cv2.INTER_AREA if S > WORK else cv2.INTER_CUBIC)
        expect = (self.lm_full - [bx, by]) * (WORK / S)
        faces = self.models.landmarks_all(w8)
        if faces:
            ec = expect.mean(0)
            self.lm = min(faces, key=lambda p: np.linalg.norm(p.mean(0) - ec)).astype(np.float32)
        else:
            self.lm = expect.astype(np.float32)
        self.img = w8.astype(np.float32) / 255.0
        self.seg = self.models.segment(w8)
        self.fh = face_height(self.lm)
        self.F = Frame(self.lm, (WORK, WORK))

    # ---- per-subject derived data (cached) -----------------------------------
    def beard(self):
        """Soft mask of jaw/beard area: jaw outline pushed ~0.2 fh down the face (beards are 'hair' to the segmenter)."""
        if "beard" not in self._cache:
            lm, fh, F = self.lm, self.fh, self.F
            jaw = lm[JAW].astype(np.float32).copy()
            ear_v = F.uv(lm[[234, 454]])[1].mean()
            d = F.uv(jaw)[1] - ear_v
            jaw += F.v[None, :] * (0.2 * fh * np.clip(d / (0.36 * fh), 0, 1))[:, None]
            m = poly_mask(np.vstack([jaw, lm[[6]]]), (WORK, WORK))
            m = blur(erode(m, 0.011 * fh), 0.017 * fh)
            mouth_v = F.uv(lm[[13, 14]])[1].mean()
            self._cache["beard"] = m * smoothstep(mouth_v - 0.23 * fh, mouth_v - 0.09 * fh, F.V)
        return self._cache["beard"]

    def glasses(self):
        """(present, erase_mask): accessories class + aligned dark thin lines in the temple bands."""
        if "glasses" not in self._cache:
            lm, fh, F, seg = self.lm, self.fh, self.F, self.seg
            other = seg[..., OTHER]
            bu, bv = F.uv(lm[[70, 105, 300, 334]])
            v_top, v_bot = bv.min() - 0.08 * fh, 0.16 * fh
            ear_u = F.uv(lm[[234, 454]])[0]
            band = (F.V > v_top) & (F.V < v_bot) & (F.U > ear_u[0] - 0.15 * fh) & (F.U < ear_u[1] + 0.15 * fh)
            present = (other[band] > 0.3).sum() > 0.005 * fh * fh
            erase = np.zeros((WORK, WORK), np.float32)
            if present:
                eye_u = F.uv(lm[[33, 263]])[0]
                lateral = band & ((F.U < eye_u[0] - 0.04 * fh) | (F.U > eye_u[1] + 0.04 * fh))
                acc = other > 0.25
                # dark thin structures at the same height as the detected frame
                g = cv2.cvtColor(self.img, cv2.COLOR_BGR2GRAY)
                bh = cv2.morphologyEx(g, cv2.MORPH_BLACKHAT, K(0.035 * fh))
                fv = F.V[acc & band]
                lines = (bh > 0.07) & (F.V > fv.min() - 0.03 * fh) & (F.V < fv.max() + 0.03 * fh)
                erase = (dilate(acc, 0.02 * fh) > 0) | lines
                erase = dilate(erase & lateral, 0.015 * fh)
            self._cache["glasses"] = (bool(present), erase)
        return self._cache["glasses"]

    def accessory_keep(self):
        """Soft mask of own glasses frame (accessory class in the eye band): stays on top of new hair/head."""
        if "acc" not in self._cache:
            lm, fh, F = self.lm, self.fh, self.F
            bu, bv = F.uv(lm[[70, 105, 300, 334]])
            ear_u = F.uv(lm[[234, 454]])[0]
            band = ((F.V > bv.min() - 0.08 * fh) & (F.V < 0.16 * fh) &
                    (F.U > ear_u[0] - 0.15 * fh) & (F.U < ear_u[1] + 0.15 * fh)).astype(np.float32)
            acc = smoothstep(0.3, 0.6, self.seg[..., OTHER]) * blur(band, 0.02 * fh) if self.glasses()[0] else 0 * band
            self._cache["acc"] = blur(acc, 0.006 * fh)
        return self._cache["acc"]

    def clean_img(self):
        """Image with glasses temples/arms inpainted away (only used as hair/head source)."""
        if "clean" not in self._cache:
            present, erase = self.glasses()
            self._cache["clean"] = self.models.lama(self.img, erase) if present and erase.any() else self.img
        return self._cache["clean"]

    def hair_matte(self):
        if "hair" not in self._cache:
            fh, seg = self.fh, self.seg
            beard = self.beard()
            conf = seg[..., HAIR] * (1 - beard)
            a, fg = matte(self.clean_img(), conf, 0.9, 0.1, grow=0.05 * fh, shrink=0.04 * fh)
            not_hair = np.clip(seg[..., FACE] + seg[..., BODY] + seg[..., CLOTH], 0, 1)
            a = a * (1 - smoothstep(0.6, 0.95, not_hair)) * (1 - beard)
            self._cache["hair"] = (a, fg)
        return self._cache["hair"]

    def head_matte(self):
        if "head" not in self._cache:
            conf = np.clip(self.seg[..., HAIR] + self.seg[..., FACE], 0, 1)
            a, _ = matte(self.clean_img(), conf, 0.9, 0.1, grow=0.03 * self.fh, shrink=0.03 * self.fh)
            self._cache["head"] = a
        return self._cache["head"]

    def skin_ref(self):
        """Forehead + cheek patches for skin-tone statistics."""
        if "skin" not in self._cache:
            lm, fh, F = self.lm, self.fh, self.F
            top = lm[[67, 109, 10, 338, 297]] - F.v * 0.06 * fh
            bot = lm[[296, 334, 105, 66]] - F.v * 0.03 * fh
            m = poly_mask(np.vstack([top, bot]), (WORK, WORK))
            m += poly_mask(lm[[118, 119, 120, 47, 126, 142, 203, 206, 207, 147, 123, 117]], (WORK, WORK))
            m += poly_mask(lm[[347, 348, 349, 277, 355, 371, 423, 426, 427, 376, 352, 346]], (WORK, WORK))
            lum = cv2.cvtColor(self.img, cv2.COLOR_BGR2GRAY)
            self._cache["skin"] = np.clip(m, 0, 1) * (self.seg[..., FACE] > 0.8) * (lum > 0.35)
        return self._cache["skin"]

    def person_plate(self):
        """Background with the whole person removed (LaMa does object removal well; a head-only
        hole makes it re-invent a head)."""
        if "plate" not in self._cache:
            person = dilate(self.seg[..., BG] < 0.6, 0.125 * self.fh)
            self._cache["plate"] = self.models.lama(self.img, np.clip(person + self.hair_zone(), 0, 1))
        return self._cache["plate"]

    def hair_zone(self):
        """Generous mask of own hair + face area (what may need replacing when the head changes)."""
        if "zone" not in self._cache:
            seg, fh, F = self.seg, self.fh, self.F
            chin_v = F.uv(self.lm[152])[1][0]
            m_hair = dilate(seg[..., HAIR] > 0.04, 0.125 * fh)
            neck_top = (seg[..., BODY] > 0.3) & (F.V < chin_v + 0.14 * fh)
            m_face = dilate((seg[..., FACE] > 0.15) | neck_top, 0.07 * fh)
            self._cache["zone"] = np.clip(m_hair + m_face, 0, 1)
        return self._cache["zone"]


def brow_curve(T):
    """Per-pixel V of the brow line (interpolated along U)."""
    u, v = T.F.uv(T.lm[BROWS])
    o = np.argsort(u)
    return np.interp(T.F.U, u[o], v[o]).astype(np.float32)


def remove_hair(T, region):
    """Replace `region` of T: background plate near the head, local inpaint lower down (hair over clothes)."""
    F, fh = T.F, T.fh
    chin_v = F.uv(T.lm[152])[1][0]
    low = smoothstep(chin_v + 0.3 * fh, chin_v + 0.6 * fh, F.V)
    out = lerp(T.img, T.person_plate(), region * (1 - low))
    lo = region * low
    if (lo > 0.5).sum() > 20:
        out = lerp(out, T.models.lama(T.img, lo > 0.2), lo)
    return out


def transfer(S, T, force_mode=None):
    """Put S's hair on T (both cropped). Returns (out image, mode)."""
    fh2, F = T.fh, T.F
    mx, my = tps_backward_map(control_points(T.lm), control_points(S.lm), (WORK, WORK), smoothing=5.0)
    r = S.fh / T.fh  # >1: src is downsampled when warped
    pre = 0.45 * np.sqrt(max(0.0, r * r - 1))
    hair_a1, hair_fg1 = S.hair_matte()
    hair_a = remap(hair_a1, mx, my)

    beard2 = T.beard()
    t_hair = (T.seg[..., HAIR] > 0.5) & (beard2 < 0.5)
    uncovered = t_hair & (hair_a < 0.3)
    frac = uncovered.sum() / max(1, t_hair.sum())
    mode = force_mode or ("overlay" if frac < OVERLAY_MAX_UNCOVERED else "shell")
    chin_v = F.uv(T.lm[152])[1][0]
    face2 = T.seg[..., FACE]

    if mode == "overlay":
        hair_rgb = remap(blur(hair_fg1, pre), mx, my)
        hair_rgb = unsharp(hair_rgb, 1.0, float(np.clip(0.25 + 0.9 * (1 / r - 1), 0.25, 0.6)))
        # leftover dst hair not hidden by the new hair -> remove
        left = cv2.morphologyEx(uncovered.astype(np.uint8), cv2.MORPH_OPEN, K(0.01 * fh2))
        base = T.img
        if left.sum() > 0.002 * fh2 * fh2:
            base = remove_hair(T, blur(dilate(left, 0.04 * fh2) * (1 - beard2), 0.01 * fh2))
        # hair goes behind dst face below the brows and behind the beard
        bl = brow_curve(T)
        protect = smoothstep(0.4, 0.8, face2) * smoothstep(bl - 0.032 * fh2, bl + 0.048 * fh2, F.V)
        oval = blur(dilate(poly_mask(T.lm[FACE_OVAL], (WORK, WORK)), 0.03 * fh2), 0.01 * fh2)
        protect = np.maximum(np.maximum(blur(protect, 0.0096 * fh2), beard2), T.accessory_keep() * oval)
        hair_a = hair_a * (1 - protect)
        skin2 = np.clip(face2 + T.seg[..., HAIR], 0, 1)
        shadow = np.clip(blur(hair_a, 0.028 * fh2) - hair_a, 0, 1) * skin2 * 0.35
        out = lerp(base * (1 - shadow[..., None]), hair_rgb, hair_a)
        return out, mode, frac

    # ---- shell mode
    tone = lab_transfer(S.clean_img(), S.skin_ref(), T.img, T.skin_ref())
    shell = tone(remap(blur(S.clean_img(), pre), mx, my))
    head_a = remap(S.head_matte(), mx, my)
    hair_frac = remap(smoothstep(0.5, 0.8, S.seg[..., HAIR]) * (1 - S.beard()), mx, my)
    shell_a = np.maximum(head_a * (1 - smoothstep(chin_v - 0.11 * fh2, chin_v + 0.02 * fh2, F.V)),
                         head_a * hair_frac)
    # remove dst hair/face area
    zone = T.hair_zone()
    hair2 = T.seg[..., HAIR]
    lower_hair = dilate((hair2 > 0.5) & (beard2 < 0.5), 0.06 * fh2) * (F.V >= chin_v + 0.34 * fh2)
    region = blur(np.maximum(zone * (F.V < chin_v + 0.34 * fh2), lower_hair), 0.011 * fh2)
    fill = remove_hair(T, region)
    restore = smoothstep(0.35, 0.85, T.seg[..., BODY] + T.seg[..., CLOTH]) * (1 - smoothstep(0.1, 0.4, hair2))
    fill = lerp(fill, T.img, blur(restore, 0.009 * fh2))
    # keep dst face below a seam above the brows, and dst beard
    bl = brow_curve(T)
    seam = smoothstep(bl - 0.27 * fh2, bl - 0.14 * fh2, F.V)
    face_a = blur(erode(smoothstep(0.25, 0.85, face2), 0.011 * fh2), 0.011 * fh2) * seam
    out = lerp(fill, shell, shell_a)
    out = lerp(out, T.img, face_a)
    out = lerp(out, T.img, beard2)
    out = lerp(out, T.img, T.accessory_keep())
    return out, mode, frac


def paste_back(subject, out_crop):
    """Blend the edited WORK-res crop into the full-res photo, only where pixels changed."""
    bx, by, S = subject.box
    d = np.abs(out_crop - subject.img).max(-1)
    e = blur(dilate(smoothstep(1.5 / 255, 5 / 255, d), 2), 1.5)
    up = cv2.resize(np.clip(out_crop, 0, 1), (S, S), interpolation=cv2.INTER_AREA if S < WORK else cv2.INTER_CUBIC)
    eu = cv2.resize(e, (S, S), interpolation=cv2.INTER_LINEAR)[..., None]
    full = subject.full.astype(np.float32) / 255.0
    region = full[by:by + S, bx:bx + S]
    full[by:by + S, bx:bx + S] = region * (1 - eu) + np.clip(up, 0, 1) * eu
    return np.clip(full * 255 + 0.5, 0, 255).astype(np.uint8)


def swap_pair(path1, path2, out_dir, models, progress=lambda m: None, force_mode=None):
    progress("Finding faces")
    p1 = Subject("Person 1", path1, models)
    p2 = Subject("Person 2", path2, models)
    progress("Reading hair and face shapes")
    p1.make_crop(p2.ext)
    p2.make_crop(p1.ext)
    notes = []
    for p in (p1, p2):
        if p.n_faces > 1:
            notes.append(f"{p.name}'s photo has {p.n_faces} faces; used the largest.")
        if p.cut:
            notes.append(f"{p.name}'s head touches the {' and '.join(p.cut)} edge of the photo, "
                         f"so the hair given away may look cut off.")
        if p.glasses()[0]:
            notes.append(f"Glasses detected on {p.name}; temple arms erased from the transferred hair.")
    progress("Person 1 gets Person 2's hair")
    out1, mode1, f1 = transfer(p2, p1, force_mode)
    progress("Person 2 gets Person 1's hair")
    out2, mode2, f2 = transfer(p1, p2, force_mode)
    progress("Blending into full-size photos")
    os.makedirs(out_dir, exist_ok=True)
    o1 = os.path.join(out_dir, "person1_with_person2_hair.png")
    o2 = os.path.join(out_dir, "person2_with_person1_hair.png")
    cv2.imwrite(o1, paste_back(p1, out1))
    cv2.imwrite(o2, paste_back(p2, out2))
    return {"out1": o1, "out2": o2, "notes": notes,
            "modes": [mode1, mode2], "uncovered": [round(float(f1), 3), round(float(f2), 3)]}
