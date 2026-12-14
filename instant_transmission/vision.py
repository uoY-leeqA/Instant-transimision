"""Latest-frame inference worker. Capturing, display and publishing do not wait for ML."""
from dataclasses import dataclass
from threading import Condition, Thread

import cv2
import numpy as np

from .gesture import crow_seal, landmarks, matches
from .segmentation import PersonSegmenter


@dataclass
class Matte:
    epoch: int
    sequence: int
    timestamp: float
    frame: object
    mask: object


@dataclass
class Observation(Matte):
    present: bool
    pose: object
    eyes: tuple = ()
    style: str | None = None


class Vision:
    def __init__(self):
        self.condition = Condition()
        self.pending = None
        self.gesture_pending = None
        self.matte = None
        self.result = None
        self.closed = False
        self.status = "Loading tracking models…"
        self.thread = Thread(target=self._run, name="person-matte", daemon=True)
        self.gesture_thread = Thread(target=self._run_gesture, name="gesture", daemon=True)
        self.thread.start()
        self.gesture_thread.start()

    def submit(self, packet):
        with self.condition:
            self.pending = packet
            self.condition.notify_all()

    def close(self):
        with self.condition:
            self.closed = True
            self.condition.notify_all()
        self.thread.join(timeout=2)
        self.gesture_thread.join(timeout=2)

    def _run(self):
        try:
            import mediapipe as mp

            segmentation = PersonSegmenter(mp)
            active_epoch = None
            try:
                while True:
                    with self.condition:
                        self.condition.wait_for(lambda: self.pending is not None or self.closed)
                        if self.closed:
                            return
                        packet, self.pending = self.pending, None
                    epoch, sequence, timestamp, frame, settings = packet
                    if active_epoch is not None and epoch != active_epoch:
                        segmentation.model.reset()
                    active_epoch = epoch
                    height, width = frame.shape[:2]
                    tracking_width = min(width, settings.tracking_width)
                    size = tracking_width, round(height * tracking_width / width)
                    reduced = cv2.resize(frame, size, interpolation=cv2.INTER_AREA)
                    rgb = cv2.cvtColor(reduced, cv2.COLOR_BGR2RGB)
                    rgb.flags.writeable = False
                    mask = segmentation.process(rgb)
                    matte = Matte(epoch, sequence, timestamp, frame, mask)
                    self.matte = matte
                    with self.condition:
                        self.gesture_pending = matte, settings, reduced, rgb, width / height
                        self.condition.notify_all()
            finally:
                segmentation.close()
        except Exception as exc:
            self.status = f"Person tracking unavailable · {exc}"

    def _run_gesture(self):
        try:
            import mediapipe as mp

            with mp.solutions.hands.Hands(
                max_num_hands=2, model_complexity=0,
                min_detection_confidence=0.56, min_tracking_confidence=0.53
            ) as hands, mp.solutions.face_mesh.FaceMesh(
                max_num_faces=1, refine_landmarks=False,
                min_detection_confidence=0.58, min_tracking_confidence=0.52
            ) as face, mp.solutions.face_mesh.FaceMesh(
                static_image_mode=True, max_num_faces=1,
                refine_landmarks=False, min_detection_confidence=0.52
            ) as focused_face, mp.solutions.hands.Hands(
                static_image_mode=True, max_num_hands=2,
                model_complexity=0, min_detection_confidence=0.44
            ) as close_hands:
                if self.status == "Loading tracking models…":
                    self.status = ""
                self._process_gesture(hands, face, focused_face, close_hands)
        except Exception as exc:
            if not self.status.startswith("Person tracking unavailable"):
                self.status = f"Gesture tracking unavailable · {exc}"

    def _process_gesture(self, hands, face, focused_face, close_hands):
        active_epoch = None
        mirror_first = False
        while True:
            with self.condition:
                self.condition.wait_for(lambda: self.gesture_pending is not None or self.closed)
                if self.closed:
                    return
                packet, self.gesture_pending = self.gesture_pending, None
            matte, settings, reduced, rgb, aspect = packet
            epoch, frame, mask = matte.epoch, matte.frame, matte.mask
            if epoch != active_epoch:
                if active_epoch is not None:
                    hands.reset()
                    face.reset()
                active_epoch = epoch
                mirror_first = False
            hand_results = hands.process(rgb).multi_hand_landmarks or []
            face_results = face.process(rgb).multi_face_landmarks or []
            head = landmarks(face_results[0].landmark, aspect) if face_results else None
            if head is None:
                head = _find_distant_face(frame, mask, focused_face)
            pose = False
            if head is not None:
                pose = any(matches(landmarks(hand.landmark, aspect), head, settings.sensitivity)
                           for hand in hand_results)
                if settings.effect_style == "crows":
                    pose = crow_seal([landmarks(hand.landmark, aspect) for hand in hand_results],
                                     head, settings.sensitivity)
                elif not pose:
                    pose, mirror_first = _near_forehead(
                        frame, reduced, head, close_hands, settings.sensitivity, mirror_first
                    )
                if settings.effect_style != "crows" and not pose and face_results and abs(head[356, 0] - head[127, 0]) < 0.19:
                    refined = _find_distant_face(frame, mask, focused_face)
                    if refined is not None:
                        pose, mirror_first = _near_forehead(
                            frame, reduced, refined, close_hands, settings.sensitivity, mirror_first
                        )
            elif hand_results:
                pose = None
            present = bool(head is not None or hand_results or cv2.countNonZero(mask) > mask.size * 0.055)
            height = frame.shape[0]
            eyes = () if head is None else tuple(
                tuple(np.rint((head[a, :2] + head[b, :2]) * .5 * height).astype(int))
                for a, b in ((33, 133), (362, 263))
            )
            self.result = Observation(epoch, matte.sequence, matte.timestamp, frame, mask, present,
                                      pose, eyes, settings.effect_style)


def _crop_bgr(frame, x0, y0, x1, y1, minimum):
    height, width = frame.shape[:2]
    x0, y0 = max(0, round(x0)), max(0, round(y0))
    x1, y1 = min(width, round(x1)), min(height, round(y1))
    native_width, native_height = x1 - x0, y1 - y0
    if min(native_width, native_height) < 12:
        return None
    crop = frame[y0:y1, x0:x1]
    if min(native_width, native_height) < minimum:
        scale = minimum / min(native_width, native_height)
        crop = cv2.resize(crop, (round(native_width * scale), round(native_height * scale)),
                          interpolation=cv2.INTER_CUBIC)
    return cv2.cvtColor(crop, cv2.COLOR_BGR2RGB), (x0, y0, native_width, native_height)


def _full_coordinates(points, crop, height, mirrored=False):
    x, y, w, h = crop
    result = landmarks(points, w / h) * (h / height)
    if mirrored:
        result[:, 0] = w / height - result[:, 0]
    result[:, :2] += (x / height, y / height)
    return result


def _find_distant_face(frame, mask, detector):
    # Use the person's upper body to narrow the search without enlarging the entire frame.
    if cv2.countNonZero(mask) < mask.size * 0.0025:
        return None
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    if count < 2:
        return None
    x, y, w, h, _ = max(stats[1:], key=lambda row: row[cv2.CC_STAT_AREA])
    height, width = frame.shape[:2]
    scale_x, scale_y = width / mask.shape[1], height / mask.shape[0]
    crop = _crop_bgr(frame, (x - w * 0.20) * scale_x, (y - h * 0.18) * scale_y,
                     (x + w * 1.20) * scale_x, (y + h * 0.58) * scale_y, minimum=256)
    if crop is None:
        return None
    image, transform = crop
    faces = detector.process(image).multi_face_landmarks or []
    return _full_coordinates(faces[0].landmark, transform, height) if faces else None


def _near_forehead(frame, reduced, head, detector, sensitivity, mirror_first):
    # Try native detail first and preserve the legacy reduced framing as a fallback.
    passes = ((frame, 1.39, 0.95, 1.15, 144),
              (reduced, 1.39, 0.95, 1.15, 0),
              (reduced, 1.55, 1.08, 1.24, 144))
    for picture, side, top, bottom, minimum in passes:
        height = picture.shape[0]
        brow_x, brow_y = head[168, :2] * height
        face_width = abs(head[356, 0] - head[127, 0]) * height
        if face_width < 8:
            continue
        crop = _crop_bgr(picture, brow_x - side * face_width, brow_y - top * face_width,
                         brow_x + side * face_width, brow_y + bottom * face_width, minimum)
        if crop is None:
            continue
        region, transform = crop
        for mirrored in (mirror_first, not mirror_first):
            image = cv2.flip(region, 1) if mirrored else region
            hands = detector.process(image).multi_hand_landmarks or []
            if any(matches(_full_coordinates(hand.landmark, transform, height, mirrored), head, sensitivity)
                   for hand in hands):
                return True, mirrored
    return False, mirror_first
