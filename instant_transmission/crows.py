"""Procedural crow silhouettes, feathers and a reversible person dissolve."""
import math

import cv2
import numpy as np

from .segmentation import bounds, composite


def _ease(value):
    value = max(0.0, min(1.0, value))
    return value * value * (3.0 - 2.0 * value)


def _bird(phase):
    # Top-down body, forked tail, beak, and two articulated, fingered wings.
    lift = math.sin(phase)
    span = 0.56 + 0.44 * abs(math.cos(phase))
    wing = np.array([
        (0.06, -0.13), (0.34, -0.27), (0.70, -0.34), (1.00, -0.24),
        (0.79, -0.13), (0.98, -0.12), (0.72, 0.00), (0.87, 0.04),
        (0.63, 0.09), (0.72, 0.17), (0.50, 0.17), (0.55, 0.25),
        (0.31, 0.19), (0.08, 0.15),
    ], dtype=np.float32)
    wing[:, 1] += lift * wing[:, 0] ** 1.55 * 0.53
    wing[:, 0] *= span
    body = np.array([
        (-0.07, -0.22), (-0.05, -0.37), (0.01, -0.49), (0.05, -0.39),
        (0.08, -0.24), (0.12, -0.03), (0.08, 0.24), (0.15, 0.49),
        (0.00, 0.40), (-0.15, 0.49), (-0.08, 0.24), (-0.12, -0.03),
    ], dtype=np.float32)
    return wing, wing * (-1, 1), body


_BIRDS = tuple(_bird(phase * math.tau / 24) for phase in range(24))
_FEATHER = (np.array([(0, -1), (.23, -.65), (.29, -.22), (.18, .51),
                     (0, 1), (-.17, .58), (-.26, .10), (-.22, -.51)]),)


class CrowBurst:
    def __init__(self, frame, mask, plate, entering, seed, eyes=()):
        self.plate = plate
        self.entering, self.eyes = entering, eyes
        self.height, self.width = mask.shape
        self.work_width = min(640, self.width)
        self.work_height = round(self.height * self.work_width / self.width)
        self.scale = self.work_width / self.width
        rng = np.random.default_rng(seed)
        sample = mask[::4, ::4]
        y, x = np.nonzero(sample)
        picks = rng.integers(0, len(x), 87) if len(x) else np.zeros(87, dtype=int)
        self.origins = np.column_stack((x[picks], y[picks])) * (4 * self.scale) if len(x) else np.zeros((87, 2))
        self.random = rng.random((87, 7))
        bx, by, bw, bh = cv2.boundingRect(mask)
        center = np.array((bx + bw * .5, by + bh * .5))
        direction = self.origins - center * self.scale
        direction[:, 0] += (self.random[:, 0] - .50) * self.work_width * .26
        direction[:, 1] -= self.work_height * (.16 + .20 * self.random[:, 1])
        self.heading = direction / np.maximum(1, np.linalg.norm(direction, axis=1, keepdims=True))
        self.initial_box = np.asarray((bx, by, max(bw, 1), max(bh, 1)), dtype=np.float32)
        self.particle_origins = (self.origins - self.initial_box[:2] * self.scale) / self.initial_box[2:]
        self.noise = rng.random((max(2, bh // 15), max(2, bw // 15)), dtype=np.float32)
        self.frame, self.region = frame, None
        self.retarget(frame, mask)
        dx = np.linspace(-1, 1, self.work_width, dtype=np.float32)[None, :]
        dy = np.linspace(-1, 1, self.work_height, dtype=np.float32)[:, None]
        self.vignette = np.uint8(np.clip((dx * dx + dy * dy - .15) * 100, 0, 255))

    def retarget(self, frame, mask):
        """Attach the flock and dissolve to the current tracked silhouette."""
        region = bounds(mask, 3)
        if not region:
            return
        box = np.asarray(cv2.boundingRect(mask), dtype=np.float32)
        self.origins = self.particle_origins * box[2:] + box[:2] * self.scale
        self.frame, self.region = frame, region
        patch = mask[region]
        height, width = patch.shape
        noise = cv2.resize(self.noise, (width, height), interpolation=cv2.INTER_CUBIC)
        self.threshold = np.clip(noise * .72 + np.linspace(.17, 0, height, dtype=np.float32)[:, None], 0, 1)
        self.soft_mask = cv2.GaussianBlur(patch, (5, 5), 0.9)

    def draw(self, base, progress, snapped, settings):
        timeline = 1.0 - progress if self.entering else progress
        frame = base.copy()
        if self.region:
            if .20 < timeline < .44:
                matte = np.clip((self.threshold - (timeline - .20) / .24) * 6 + .5, 0, 1)
                if self.entering == snapped:
                    background = self.plate[self.region]
                    alpha = np.uint8(self.soft_mask * (1 - matte))
                    frame[self.region] = composite(frame[self.region], background, alpha)
                else:
                    alpha = np.uint8(self.soft_mask * matte)
                    frame[self.region] = composite(frame[self.region], self.frame[self.region], alpha)

        atmosphere = _ease(timeline / .16) * (1 - _ease((timeline - .76) / .24))
        if atmosphere > .003:
            small = cv2.resize(frame, (self.work_width, self.work_height), interpolation=cv2.INTER_AREA)
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            gray = cv2.subtract(gray, cv2.convertScaleAbs(self.vignette, alpha=.22))
            tint = cv2.merge((gray, gray, cv2.add(gray, 16)))
            tint = cv2.resize(tint, (self.width, self.height), interpolation=cv2.INTER_LINEAR)
            frame = cv2.addWeighted(frame, 1 - atmosphere * .52, tint, atmosphere * .52, 0)

        eye_gain = _ease(timeline / .12) * (1 - _ease((timeline - .18) / .10))
        if eye_gain and (self.entering == snapped):
            self._eyes(frame, eye_gain)

        ink = np.zeros((self.work_height, self.work_width), dtype=np.uint8)
        for index, (origin, heading, random) in enumerate(zip(self.origins, self.heading, self.random)):
            feather = index >= 27
            start = (.25 if feather else .19) + random[2] * (.27 if feather else .13)
            life = (.48 + .23 * random[3]) if feather else (.32 + .22 * random[3])
            time = (timeline - start) / life
            if not 0 < time < 1:
                continue
            strength = _ease(time * 7) * (1 - _ease((time - .68) / .32))
            travel = self.work_width * (.14 + random[0] * .44) * max(.45, settings.distortion)
            distance = travel * (time ** 1.12)
            point = origin + heading * distance
            if feather:
                point = point + ((math.sin(time * 10 + random[1] * 7) * 22 * time),
                                 self.work_height * .36 * time * time)
                size = self.work_height * (.010 + random[4] ** 2 * .043)
                angle = random[5] * math.tau + time * (4 + random[6] * 9)
                self._stamp(ink, _FEATHER, point, size, angle, round(220 * strength))
            else:
                size = self.work_height * (.035 + random[4] ** 2 * .16) * (.57 + .74 * time)
                angle = math.atan2(heading[0], -heading[1]) + math.sin(time * 9 + random[5] * 6) * .24
                phase = int((time * (81 + 44 * random[6]) + random[1] * 24)) % 24
                self._stamp(ink, _BIRDS[(phase - 2) % 24], point - heading * size * .31,
                            size, angle, round(61 * strength))
                self._stamp(ink, _BIRDS[phase], point, size, angle, round(243 * strength))

        if cv2.countNonZero(ink):
            alpha = cv2.resize(cv2.GaussianBlur(ink, (3, 3), .53),
                               (self.width, self.height), interpolation=cv2.INTER_LINEAR)
            frame = cv2.multiply(frame, cv2.cvtColor(cv2.bitwise_not(alpha), cv2.COLOR_GRAY2BGR),
                                 scale=1 / 255)
        return frame

    @staticmethod
    def _stamp(canvas, polygons, point, size, angle, alpha):
        if alpha < 2:
            return
        cos, sin = math.cos(angle), math.sin(angle)
        rotation = np.asarray(((cos, sin), (-sin, cos))) * size
        vertices = [np.rint(polygon @ rotation + point).astype(np.int32) for polygon in polygons]
        for polygon in vertices:
            cv2.fillPoly(canvas, [polygon], alpha, lineType=cv2.LINE_AA)

    def _eyes(self, frame, gain):
        radius = max(2, round(self.height * .01))
        for x, y in self.eyes:
            if not (radius * 3 < x < self.width - radius * 3 and
                    radius * 3 < y < self.height - radius * 3):
                continue
            patch = frame[y-radius*3:y+radius*3+1, x-radius*3:x+radius*3+1]
            layer = np.zeros_like(patch)
            center = (radius * 3, radius * 3)
            cv2.circle(layer, center, radius, (10, 20, round(218 * gain)), -1, cv2.LINE_AA)
            cv2.add(patch, cv2.GaussianBlur(layer, (0, 0), radius * .67), dst=patch)
            cv2.circle(patch, center, max(1, radius // 3), (30, 45, round(165 + 70 * gain)), -1, cv2.LINE_AA)
