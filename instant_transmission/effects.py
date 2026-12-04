"""Vertical filament and silhouette effects modeled on the supplied recording."""
import math

import cv2
import numpy as np

from .segmentation import bounds


def _clamp(value):
    return max(0.0, min(1.0, value))


class Burst:
    def __init__(self, frame, mask, entering, snap, seed):
        self.frame = frame
        self.mask = mask
        self.entering = entering
        self.snap = snap
        self.random = np.random.default_rng(seed)
        self.height, self.width = mask.shape
        self.scale = self.height / 720
        self.region = bounds(mask, round(self.height * 0.19))
        x, _, w, _ = cv2.boundingRect(mask)
        self.left, self.right = x, x + w
        self.streaks = self.random.random((98, 5))
        self.outline_cache = None
        if self.region:
            width = mask[self.region].shape[1]
            band = max(2, round(self.scale * 3.1))
            self.bands = [(x, min(x + band, width), self.random.uniform(-1, 1), self.random.random())
                          for x in range(0, width, band)]

    def draw(self, base, progress, snapped, settings):
        if self.region is None:
            return base
        frame = base.copy()
        patch = frame[self.region]
        snap = self.snap
        if progress < snap:
            outline_gain = 0.39 + 0.61 * progress / snap
        else:
            tail = (progress - snap) / (1.0 - snap)
            outline_gain = (1.0 - tail) ** 1.5
        streak_gain = (0.72 + 0.28 * progress / snap if progress < snap
                       else (1 - (progress - snap) / (1 - snap)) ** 1.65)
        if settings.distortion > 0 and streak_gain > 0:
            self._displace(patch, progress, streak_gain, snapped, settings.distortion)
            self._lines(frame, progress, streak_gain, settings.distortion)
        self._outline(patch, progress, outline_gain, settings)
        return frame

    def _displace(self, patch, progress, gain, snapped, intensity):
        absent = self.entering != snapped
        direction = 1 if self.entering else -1
        amount = self.height * (0.07 if absent else 0.026) * intensity * gain
        strength = min(1.0, intensity) * gain * (0.38 if absent else 0.86)
        if absent:
            strength *= 1.0 - _clamp(abs(progress - self.snap) / 0.24)
        if strength < 0.02:
            return
        source = self.frame[self.region]
        silhouette = self.mask[self.region]
        height = patch.shape[0]
        threshold = 0.90 if absent else 0.69
        for x0, x1, offset, density in self.bands:
            if density <= threshold:
                continue
            shift = round((offset * 0.78 + direction * 0.36) * amount)
            if not shift:
                continue
            source_y = slice(max(0, -shift), min(height, height - shift))
            dest_y = slice(max(0, shift), min(height, height + shift))
            dest = patch[dest_y, x0:x1]
            matte = silhouette[source_y, x0:x1]
            pixels = source[source_y, x0:x1]
            blend = cv2.addWeighted(dest, 1 - strength, pixels, strength, 0)
            cv2.copyTo(blend, matte, dest)

    def _lines(self, frame, progress, gain, intensity):
        # Mix bright wire-thin lines and darker cuts, concentrated near the body.
        left = max(0, self.left - self.width * 0.105)
        right = min(self.width - 1, self.right + self.width * 0.105)
        count = min(len(self.streaks), round((44 + (right - left) / self.width * 49) * intensity))
        width = max(1, round(self.scale * 0.75))
        for u, start, length, strength, tone in self.streaks[:count]:
            x = round(left + (right - left) * u + math.sin(progress * 4 + u * 18) * self.scale)
            x = max(0, min(self.width - 1, x))
            movement = (0.075 if self.entering else -0.075) * progress
            y0 = max(0, round((start * 0.78 - 0.16 + movement) * self.height))
            y1 = min(self.height, y0 + round((0.13 + 0.79 * length) * self.height))
            strip = frame[y0:y1, x:x + width]
            if not strip.size:
                continue
            alpha = min(0.62, gain * (0.10 + 0.48 * strength) * intensity)
            color = 243 if tone > 0.24 else 14
            strip[:] = cv2.convertScaleAbs(strip, alpha=1 - alpha, beta=color * alpha)

    def _outline(self, patch, progress, gain, settings):
        radius = max(1, round(settings.thickness * self.scale * 0.60))
        key = radius, settings.glow
        if self.outline_cache is None or self.outline_cache[0] != key:
            kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * radius + 1, 2 * radius + 1))
            contour = cv2.morphologyEx(self.mask[self.region], cv2.MORPH_GRADIENT, kernel)
            alpha = contour.astype(np.float32) * 0.86
            if settings.glow:
                bloom = cv2.GaussianBlur(contour, (0, 0), max(1.3, self.scale * 4.2))
                alpha += bloom * settings.glow
            rows, cols = np.nonzero(alpha >= 1.2)
            self.outline_cache = key, rows, cols, alpha[rows, cols, None] / 255
        _, rows, cols, alpha = self.outline_cache
        shift = round(math.sin(progress * 22) * self.scale * settings.distortion * 1.9)
        x = np.clip(cols + shift, 0, patch.shape[1] - 1) if shift else cols
        weight = np.minimum(alpha * gain, 1.0)
        tint = np.asarray(settings.bgr, dtype=np.float32)
        patch[rows, x] = np.rint(patch[rows, x] * (1 - weight) + tint * weight).astype(np.uint8)
