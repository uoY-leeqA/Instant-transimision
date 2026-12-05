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


class LiveRoom:
    """Track the covered part of the clean plate at low resolution."""

    def __init__(self):
        self.plate = None
        self.small_plate = None
        self.size = None
        self.reset_tracking()

    def set_plate(self, plate):
        self.plate = plate
        height, width = plate.shape[:2]
        work_width = min(320, width)
        self.size = work_width, max(1, round(height * work_width / width))
        self.small_plate = cv2.resize(plate, self.size, interpolation=cv2.INTER_AREA)
        self.reset_tracking()

    def reset_tracking(self):
        self.sequence = None
        self.observed_at = 0.0
        self.mask_at = 0.0
        self.empty_since = None
        self.mask = None
        self.previous = None
        self.offset = np.zeros(3, dtype=np.float32)
        self.safe = None
        self.paused = False

    def observe(self, mask, sequence, timestamp):
        self.sequence = sequence
        self.observed_at = timestamp
        reduced = cv2.resize(mask, self.size, interpolation=cv2.INTER_AREA)
        reduced = cv2.compare(reduced, 96, cv2.CMP_GE)
        if cv2.countNonZero(reduced) >= max(8, reduced.size * 0.0015):
            self.previous = self.mask if timestamp - self.mask_at < 0.115 else None
            self.mask = reduced
            self.mask_at = timestamp
            self.empty_since = None
        elif self.empty_since is None:
            self.empty_since = timestamp

    def render(self, frame, now, empty_confirmed=False):
        if self.sequence is None or now - self.observed_at > 0.65:
            self.paused = True
            return self.safe if self.safe is not None else self.plate
        self.paused = False
        if self.mask is None:
            self.safe = frame
            return frame

        mask = self.mask
        if self.previous is not None and now - self.mask_at < 0.080:
            mask = cv2.bitwise_or(mask, self.previous)
        small = cv2.resize(frame, self.size, interpolation=cv2.INTER_AREA)
        padding = max(4, round(self.size[1] * 0.040))
        delay = max(0, now - self.mask_at - 0.035)
        reach = padding + min(18, round(delay * 36))
        near = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * reach + 1,) * 2))

        # Estimate camera exposure from room pixels well outside the person's mask.
        samples = near[::6, ::6] == 0
        if np.count_nonzero(samples) >= 80:
            delta = small[::6, ::6][samples].astype(np.int16) - self.small_plate[::6, ::6][samples]
            correction = np.clip(np.median(delta, axis=0), -28, 28)
            self.offset += 0.18 * (correction.astype(np.float32) - self.offset)
        offset = (*map(float, np.rint(self.offset)), 0.0)
        blue, green, red = cv2.split(cv2.absdiff(small, cv2.add(self.small_plate, offset)))
        difference = cv2.max(cv2.max(blue, green), red)
        changed = cv2.compare(difference, 26, cv2.CMP_GT)
        if self.empty_since is not None and now - self.empty_since > 0.22:
            covered_change = cv2.countNonZero(cv2.bitwise_and(changed, mask))
            if empty_confirmed or covered_change < cv2.countNonZero(mask) * 0.18:
                self.mask = self.previous = None
                self.safe = frame
                return frame

        # Only absorb changes connected to the silhouette. A separate moving
        # object beside the person should remain part of the live room.
        core = cv2.dilate(mask, np.ones((5, 5), np.uint8))
        nearby_change = cv2.bitwise_and(changed, near)
        nearby_change = cv2.morphologyEx(nearby_change, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        _, labels = cv2.connectedComponents(cv2.bitwise_or(core, nearby_change), connectivity=8)
        connected = np.zeros(labels.max() + 1, dtype=np.uint8)
        connected[labels[core != 0]] = 255
        cover = cv2.dilate(connected[labels], np.ones((5, 5), np.uint8))
        patch = bounds(cover, 6)
        if patch is None:
            self.safe = frame
            return frame

        rows, cols = patch
        height, width = frame.shape[:2]
        sx, sy = width / self.size[0], height / self.size[1]
        target = (slice(round(rows.start * sy), round(rows.stop * sy)),
                  slice(round(cols.start * sx), round(cols.stop * sx)))
        alpha = cv2.GaussianBlur(cover[patch], (7, 7), 1.65)
        alpha = cv2.resize(alpha, (target[1].stop - target[1].start, target[0].stop - target[0].start),
                           interpolation=cv2.INTER_LINEAR)
        output = frame.copy()
        replacement = cv2.add(self.plate[target], offset)
        output[target] = composite(frame[target], replacement, alpha)
        self.safe = output
        return output
