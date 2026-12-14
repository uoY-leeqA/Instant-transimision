import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path
import re
import os

ROOT = Path(__file__).resolve().parents[1]
DEFAULTS = ROOT / "config.json"
SETTINGS_DIR = Path(os.environ.get("INSTANT_TRANSMISSION_DATA_DIR", ROOT))
PREFERENCES = SETTINGS_DIR / "settings.local.json"
RESOLUTIONS = {"720p": (1280, 720), "1080p": (1920, 1080)}


@dataclass(frozen=True)
class Settings:
    camera_index: int = 0
    resolution: str = "720p"
    fps: int = 30
    virtual_backend: str = "obs"
    sound_enabled: bool = True
    volume: float = 0.75
    out_sound: str = ""
    in_sound: str = ""
    sensitivity: float = 0.55
    effect_style: str = "crows"
    crow_duration: float = 3.2
    duration: float = 0.24
    thickness: int = 2
    outline_color: str = "#F9FDFF"
    glow: float = 0.65
    distortion: float = 1.0
    calibration_delay: float = 5.0
    live_background: bool = False
    auto_update: bool = True
    tracking_width: int = 640

    @property
    def camera_mode(self):
        return self.camera_index, *RESOLUTIONS[self.resolution], self.fps

    @property
    def bgr(self):
        return tuple(bytes.fromhex(self.outline_color[1:])[::-1])


def _read(path):
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} must contain a JSON object")
    return data


def load(use_preferences=True):
    data = _read(DEFAULTS)
    if use_preferences:
        data.update(_read(PREFERENCES))
    fallback = Settings()
    valid = {}
    ranges = {
        "camera_index": (0, 31), "volume": (0, 1), "sensitivity": (0, 1),
        "duration": (0.12, 0.70), "crow_duration": (1.6, 4.6), "thickness": (1, 6),
        "glow": (0, 1.5), "distortion": (0, 2),
        "calibration_delay": (5, 15), "tracking_width": (320, 960),
    }
    choices = {"resolution": RESOLUTIONS, "fps": (30, 60), "virtual_backend": ("obs", "unitycapture"),
               "effect_style": ("crows", "transmission")}
    for field in fields(Settings):
        default = getattr(fallback, field.name)
        value = data.get(field.name, default)
        if type(default) is float and type(value) is int:
            value = float(value)
        if type(value) is not type(default):
            continue
        if field.name in ranges:
            low, high = ranges[field.name]
            if not low <= value <= high:
                continue
        if field.name in choices and value not in choices[field.name]:
            continue
        if field.name == "outline_color" and not re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
            continue
        valid[field.name] = value
    return Settings(**valid)


def save(settings):
    temporary = PREFERENCES.with_suffix(".tmp")
    temporary.write_text(json.dumps(asdict(settings), indent=2) + "\n", encoding="utf-8")
    temporary.replace(PREFERENCES)
