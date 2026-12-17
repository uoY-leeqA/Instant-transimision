"""Geometry for two fingers together at either side of a head-aligned forehead."""
import numpy as np

WRIST = 0
INDEX = (5, 6, 7, 8)
MIDDLE = (9, 10, 11, 12)
RING = (13, 14, 15, 16)
PINKY = (17, 18, 19, 20)


def landmarks(points, aspect):
    return np.array([(p.x * aspect, p.y, p.z * aspect) for p in points], dtype=np.float32)


def _unit(vector):
    return vector / max(float(np.linalg.norm(vector)), 1e-6)


def _reach(hand, indices):
    finger = hand[list(indices)]
    segments = np.diff(finger, axis=0)
    length = np.linalg.norm(segments, axis=1).sum()
    return float(np.linalg.norm(finger[-1] - finger[0]) / max(length, 1e-6))


def matches(hand, face, sensitivity):
    palm = max(float(np.linalg.norm(hand[MIDDLE[0]] - hand[WRIST])), 0.008)
    extension = 0.90 - 0.13 * sensitivity
    for finger in (INDEX, MIDDLE):
        if _reach(hand, finger) < extension:
            return False
        if np.linalg.norm(hand[finger[-1]] - hand[finger[0]]) < palm * 0.59:
            return False
    for finger in (RING, PINKY):
        tip_distance = np.linalg.norm(hand[finger[-1]] - hand[WRIST])
        joint_distance = np.linalg.norm(hand[finger[1]] - hand[WRIST])
        folded = _reach(hand, finger) < 0.78 + 0.13 * sensitivity
        if not folded or tip_distance > joint_distance + palm * (0.08 + 0.15 * sensitivity):
            return False

    thumb_tip_distance = np.linalg.norm(hand[4] - hand[MIDDLE[0]])
    thumb_joint_distance = np.linalg.norm(hand[2] - hand[MIDDLE[0]])
    if thumb_tip_distance > thumb_joint_distance + palm * (0.21 + 0.19 * sensitivity):
        return False

    index_tip, middle_tip = hand[8], hand[12]
    if np.linalg.norm(index_tip - middle_tip) > palm * (0.34 + 0.29 * sensitivity):
        return False
    parallel = np.dot(_unit(index_tip - hand[5]), _unit(middle_tip - hand[9]))
    if parallel < 0.94 - 0.13 * sensitivity:
        return False

    eye_axis = _unit(face[263, :2] - face[33, :2])
    brow = face[168, :2]
    top = face[10, :2]
    upward = top - brow
    upward -= eye_axis * np.dot(upward, eye_axis)
    brow_height = float(np.linalg.norm(upward))
    face_width = abs(float(np.dot(face[356, :2] - face[127, :2], eye_axis)))
    if brow_height < 0.003 or face_width < 0.012:
        return False
    up_axis = upward / brow_height
    midpoint = (index_tip[:2] + middle_tip[:2]) * 0.5
    for tip in (index_tip[:2], middle_tip[:2]):
        horizontally = abs(np.dot(tip - brow, eye_axis)) / face_width
        vertically = np.dot(tip - brow, up_axis) / brow_height
        if horizontally > 0.46 + 0.16 * sensitivity:
            return False
        if not -0.04 - 0.34 * sensitivity <= vertically <= 1.12 + 0.22 * sensitivity:
            return False
    # The wrist must sit outside the brow target. This rejects two upright
    # fingers placed directly in front of the nose while permitting either side.
    wrist = hand[0, :2]
    return (
        abs(np.dot(wrist - midpoint, eye_axis)) >= face_width * (0.18 - 0.08 * sensitivity)
        or np.dot(wrist - midpoint, up_axis) > brow_height * 0.55
    )


class GestureGate:
    """Debounce consecutive observations and emit one event per held pose."""

    def __init__(self, armed=True):
        self.armed = armed
        self.since = None
        self.last = None
        self.count = 0
        self.last_match = None
        self.candidate = None

    def observe(self, pose, timestamp, sensitivity, accept=True):
        matching = bool(pose) if self.armed else pose is False
        repeated = matching and pose == self.candidate
        recent = self.last_match is not None and timestamp - self.last_match <= 0.085
        stale = self.last is None or timestamp - self.last > 0.25
        # A brief dropout can preserve a hold. A different gesture starts a new one.
        interrupted = (matching and not repeated) or (not matching and not (self.armed and recent))
        if stale or interrupted:
            self.since = None
            self.count = 0
            self.candidate = None
        self.last = timestamp
        if not matching:
            return None
        self.last_match = timestamp
        self.candidate = pose
        if self.since is None:
            self.since = timestamp
        self.count += 1
        hold = (0.24 - 0.15 * sensitivity) if self.armed else 0.18
        if self.count < 2 or timestamp - self.since < hold:
            return None
        self.since = self.last_match = self.candidate = None
        self.count = 0
        was_armed = self.armed
        self.armed = not was_armed
        return pose if was_armed and accept else None

    @property
    def status(self):
        if not self.armed:
            return "Release gesture"
        return "Hold pose…" if self.since is not None else "Ready"


def crow_seal(hands, face, sensitivity):
    """Read the centered hand seal, including the overlap of clasped hands."""
    if not hands or face is None:
        return False
    eye_axis = _unit(face[263, :2] - face[33, :2])
    up = np.array([eye_axis[1], -eye_axis[0]])
    chin = face[152, :2]
    width = abs(float(np.dot(face[356, :2] - face[127, :2], eye_axis)))
    if width < .012:
        return False

    def upright(hand):
        tip = (hand[8, :2] + hand[12, :2]) * .5
        delta = tip - chin
        palm = max(.008, np.linalg.norm(hand[9] - hand[0]))
        level = float(delta @ up)
        return (-width * 1.58 <= level <= width * .60
                and abs(delta @ eye_axis) <= width * .68
                and (tip - hand[0, :2]) @ up > palm * .77
                and _reach(hand, INDEX) > .83 - .10 * sensitivity)

    first = hands[0]
    if len(hands) >= 2:
        second = hands[1]
        if (upright(first) and upright(second)
                and np.linalg.norm(first[8, :2] - second[8, :2]) < width * (.37 + .26 * sensitivity)
                and np.linalg.norm(first[0, :2] - second[0, :2]) < width * 1.22):
            return True

    # When the hands cover each other, the detector often tracks only the near
    # hand. Require a narrow, centered pair of upright fingers in that case.
    for hand in hands:
        palm = max(.008, np.linalg.norm(hand[9] - hand[0]))
        tip = (hand[8, :2] + hand[12, :2]) * .5
        close_tips = np.linalg.norm(hand[8, :2] - hand[12, :2]) < palm * (.34 + .15 * sensitivity)
        side_on = np.linalg.norm(hand[5, :2] - hand[17, :2]) < palm * (.67 + .20 * sensitivity)
        if (upright(hand) and close_tips and side_on and _reach(hand, MIDDLE) > .80
                and abs((tip - chin) @ eye_axis) < width * .30):
            return True
    return False
