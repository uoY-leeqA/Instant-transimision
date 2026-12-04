"""Optional PyVirtualCam publisher with its own paced worker."""
import platform
from threading import Event, Thread
from time import monotonic

import cv2


class VirtualCamera:
    def __init__(self):
        self.frame = None
        self.request = (False, "obs", 30, 0)
        self.status = ""
        self.closed = Event()
        self.thread = Thread(target=self._run, name="virtual-camera", daemon=True)
        self.thread.start()

    def configure(self, enabled, backend, fps, revision):
        self.request = enabled, backend, fps, revision

    def publish(self, frame):
        self.frame = (monotonic(), frame)

    def close(self):
        self.closed.set()
        self.thread.join(timeout=2)

    def _run(self):
        device = None
        active = None
        attempted = None
        retry_at = 0.0
        try:
            while not self.closed.is_set():
                enabled, backend, fps, revision = self.request
                latest = self.frame
                current = latest is not None and monotonic() - latest[0] < 0.7
                if not enabled or not current:
                    if device is not None:
                        device.close()
                        device = None
                    active = attempted = None
                    self.status = "Waiting for webcam frames…" if enabled else ""
                    self.closed.wait(0.045)
                    continue
                _, frame = latest
                height, width = frame.shape[:2]
                key = backend, fps, width, height, revision
                if key != active and (key != attempted or monotonic() >= retry_at):
                    if device is not None:
                        device.close()
                        device = None
                    attempted = key
                    try:
                        import pyvirtualcam

                        system = platform.system()
                        driver = "v4l2loopback" if system == "Linux" else backend
                        if driver == "unitycapture" and system != "Windows":
                            raise RuntimeError("Unity Capture requires Windows. Select the OBS driver.")
                        device = pyvirtualcam.Camera(width, height, fps, fmt=pyvirtualcam.PixelFormat.BGR,
                                                     backend=driver)
                        active = key
                        self.status = f"Select {device.device} in Meet or Zoom · {width}×{height} at {fps} fps"
                    except (ImportError, RuntimeError, ValueError, OSError, KeyError) as exc:
                        retry_at = monotonic() + 3.0
                        self.status = f"Virtual camera unavailable · {exc}"
                if device is None:
                    self.closed.wait(0.04)
                    continue
                try:
                    device.send(frame)
                    device.sleep_until_next_frame()
                except (RuntimeError, ValueError, OSError, cv2.error) as exc:
                    self.status = f"Virtual camera disconnected · {exc}"
                    device.close()
                    device = None
                    active = None
                    retry_at = monotonic() + 1.25
        finally:
            if device is not None:
                device.close()
