"""MediaPipe person matte and calibrated clean-plate compositing."""
from math import ceil

import cv2
import numpy as np


class PersonSegmenter:
    def __init__(self, mediapipe):
        # The square model resolves more vertical silhouette detail than landscape.
        self.model = mediapipe.solutions.selfie_segmentation.SelfieSegmentation(model_selection=0)

    def process(self, rgb):
        probabilities = self.model.process(rgb).segmentation_mask
        if probabilities is None:
            return np.zeros(rgb.shape[:2], np.uint8)
        hard = cv2.compare(probabilities, 0.52, cv2.CMP_GE)
        return cv2.morphologyEx(hard, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))

    def close(self):
        self.model.close()


class Calibration:
    def __init__(self):
        self.background = None
        self.room_mask = None
        self.force = False
        self.deadline = None
        self.timeout = 0.0
        self.samples = []
        self.sequence = -1
        self.last_tick = None

    def begin(self, now, delay):
        self.force = False
        self.deadline = now + delay
        self.timeout = self.deadline + 8
        self.samples.clear()
        self.sequence = -1
        self.last_tick = None

    def tick(self, now):
        remaining = ceil(self.deadline - now) if self.deadline is not None else 0
        if remaining <= 0 or remaining == self.last_tick:
            return None
        self.last_tick = remaining
        return "final" if remaining == 1 else "tick"

    def update(self, now, observation):
        if self.deadline is None:
            return ""
        if now < self.deadline:
            return f"Step out of frame · {ceil(self.deadline - now)}s"
        if now >= self.timeout:
            self.samples.clear()
            self.deadline = None
            return "Calibration timed out. Clear the frame and press B."
        if observation is None or observation.timestamp < self.deadline:
            return "Waiting for an empty frame…"
        if observation.sequence == self.sequence:
            return "Capturing empty room…"
        self.sequence = observation.sequence
        if observation.present and not self.force:
            self.samples.clear()
            return "Person detected. Stay out of frame. If the room is empty, press B again to capture it."
        self.samples.append(observation.frame)
        if len(self.samples) < 5:
            return "Capturing empty room…"
        self.background = cv2.convertScaleAbs(
            sum((frame.astype(np.uint16) for frame in self.samples)), alpha=0.2
        )
        self.room_mask = observation.mask
        self.deadline = None
        self.samples.clear()
        return "Room captured"


def bounds(mask, padding):
    x, y, w, h = cv2.boundingRect(mask)
    if not w:
        return None
    height, width = mask.shape
    return (slice(max(0, y - padding), min(height, y + h + padding)),
            slice(max(0, x - padding), min(width, x + w + padding)))


def composite(base, replacement, alpha):
    """Blend a patch using an 8-bit single-channel matte."""
    weights = cv2.cvtColor(alpha, cv2.COLOR_GRAY2BGR)
    foreground = cv2.multiply(replacement, weights, scale=1 / 255)
    background = cv2.multiply(base, cv2.bitwise_not(weights), scale=1 / 255)
    return cv2.add(foreground, background)


def conceal(frame, background, mask, offset=(0, 0, 0, 0)):
    if mask is None:
        return background.copy()
    radius = max(5, round(frame.shape[0] * 0.017))
    region = bounds(mask, radius * 3)
    if region is None:
        return frame.copy()
    roi = mask[region]
    height, width = roi.shape
    reduced = cv2.resize(roi, ((width + 1) // 2, (height + 1) // 2), interpolation=cv2.INTER_AREA)
    radius = (radius + 1) // 2
    inner = cv2.dilate(reduced, cv2.getStructuringElement(
        cv2.MORPH_RECT, (2 * radius + 1, 2 * radius + 1)))
    feather = cv2.GaussianBlur(inner, (0, 0), max(0.9, radius * 0.50))
    matte = cv2.resize(feather, (width, height), interpolation=cv2.INTER_LINEAR)
    result = frame.copy()
    replacement = cv2.add(background[region], offset) if any(offset) else background[region]
    result[region] = composite(frame[region], replacement, matte)
    return result
