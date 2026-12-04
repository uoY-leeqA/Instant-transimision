"""Capture the newest camera frame without blocking display or inference."""
from dataclasses import dataclass
import platform
from threading import Event, Thread
from time import monotonic

import cv2


@dataclass
class CameraFrame:
    epoch: int
    sequence: int
    timestamp: float
    frame: object
    mode: tuple
    geometry: tuple


class Camera:
    def __init__(self, mode):
        self.mode = mode
        self.latest = None
        self.status = "Opening webcam…"
        self.closed = Event()
        self.thread = Thread(target=self._run, name="webcam", daemon=True)
        self.thread.start()

    def close(self):
        self.closed.set()
        self.thread.join(timeout=1)

    def _open(self, mode):
        index, width, height, fps = mode
        system = platform.system()
        if system == "Darwin":
            backends = (cv2.CAP_AVFOUNDATION,)
        elif system == "Windows":
            backends = (cv2.CAP_DSHOW, cv2.CAP_MSMF)
        else:
            backends = (cv2.CAP_V4L2, cv2.CAP_ANY)
        for backend in backends:
            device = cv2.VideoCapture(index, backend)
            if not device.isOpened():
                device.release()
                continue
            if system != "Darwin":
                device.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
            device.set(cv2.CAP_PROP_FRAME_WIDTH, width)
            device.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
            device.set(cv2.CAP_PROP_FPS, fps)
            device.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            ok, frame = device.read()
            if ok and frame is not None:
                return device, frame
            device.release()
        return None, None

    def _run(self):
        epoch = 0
        sequence = 0
        while not self.closed.is_set():
            mode = self.mode
            device = None
            self.latest = None
            self.status = f"Opening webcam {mode[0]}…"
            try:
                device, frame = self._open(mode)
                if device is not None:
                    epoch += 1
                    self.status = ""
                    width, height = mode[1:3]
                    while not self.closed.is_set() and mode == self.mode:
                        stamp = monotonic()
                        source_height, source_width = frame.shape[:2]
                        if (source_width, source_height) != (width, height):
                            # Center crop the requested aspect before resizing.
                            cropped_width = min(source_width, round(source_height * width / height))
                            cropped_height = min(source_height, round(source_width * height / width))
                            x, y = (source_width - cropped_width) // 2, (source_height - cropped_height) // 2
                            frame = cv2.resize(frame[y:y + cropped_height, x:x + cropped_width], (width, height),
                                               interpolation=cv2.INTER_LINEAR)
                            self.status = f"Webcam {source_width}×{source_height} · scaled to {width}×{height}"
                        sequence += 1
                        self.latest = CameraFrame(epoch, sequence, stamp, frame, mode, (source_width, source_height))
                        ok, frame = device.read()
                        if not ok or frame is None:
                            break
            except cv2.error:
                pass
            finally:
                if device is not None:
                    device.release()
            self.latest = None
            if not self.closed.is_set() and mode == self.mode:
                self.status = f"Webcam {mode[0]} unavailable · retrying"
                self.closed.wait(0.8)
