"""Generate original teleport and camera cues. Run from any directory."""
from pathlib import Path
import wave

import numpy as np

RATE = 48000
DESTINATION = Path(__file__).resolve().parent / "assets"


def write(name, samples):
    samples = np.clip(samples, -0.98, 0.98)
    stereo = np.column_stack((samples, samples))
    with wave.open(str(DESTINATION / f"{name}.wav"), "wb") as output:
        output.setparams((2, 2, RATE, 0, "NONE", "not compressed"))
        output.writeframes((stereo * 32767).astype("<i2").tobytes())


def synthesize(entering):
    rng = np.random.default_rng(8402 if entering else 2810)
    t = np.arange(round(RATE * 0.039)) / RATE
    freq = 960 + (3000 if entering else 1900) * (t / t[-1]) ** 1.4
    phase = 2 * np.pi * np.cumsum(freq) / RATE
    noise = rng.normal(0, 1, t.size)
    lead = (0.16 * np.sin(phase + 0.65 * np.sin(phase * 0.47))
            + 0.07 * np.diff(noise, prepend=0))
    lead *= np.sin(np.pi * (t / t[-1]) ** 0.52) ** 1.3

    t = np.arange(round(RATE * 0.23)) / RATE
    noise = rng.normal(0, 1, t.size)
    freq = 570 + 4150 * np.exp(-t * (31 if entering else 45))
    phase = 2 * np.pi * np.cumsum(freq) / RATE
    zing = np.sin(phase + 1.8 * np.sin(phase * 0.61)) * np.exp(-t * 27)
    whip = np.diff(noise, prepend=0) * np.exp(-t * 95)
    crack = np.sin(2 * np.pi * (194 * t + 30 * (1 - np.exp(-t * 44)) / 44)) * np.exp(-t * 50)
    ring = np.sin(2 * np.pi * (1180 if entering else 870) * t) * np.exp(-t * 34)
    hit = (0.42 * zing + 0.16 * whip + 0.20 * crack + 0.10 * ring)
    hit *= np.minimum(1, t * 4200) * np.minimum(1, (t[-1] - t) * 500)
    return lead, hit


def countdown(frequency):
    t = np.arange(round(RATE * 0.125)) / RATE
    tone = np.sin(2 * np.pi * frequency * t) + 0.23 * np.sin(2 * np.pi * frequency * 2 * t)
    return 0.48 * tone * np.exp(-t * 23) * np.minimum(1, t * 330)


def shutter():
    rng = np.random.default_rng(7316)
    t = np.arange(round(RATE * 0.16)) / RATE
    sound = np.zeros_like(t)
    for delay, peak, frequency, decay in ((0.003, 0.62, 1180, 215), (0.043, 0.44, 755, 138)):
        click_t = t[t >= delay] - delay
        noise = np.diff(rng.normal(size=click_t.size), prepend=0)
        vibration = np.sin(2 * np.pi * frequency * click_t)
        sound[t >= delay] += peak * (0.46 * noise + 0.54 * vibration) * np.exp(-click_t * decay)
    return sound


def main():
    DESTINATION.mkdir(parents=True, exist_ok=True)
    for side in ("out", "in"):
        lead, hit = synthesize(side == "in")
        write(f"{side}_lead", lead)
        write(f"{side}_hit", hit)
    write("calibration_tick", countdown(840))
    write("calibration_final", countdown(1120))
    write("calibration_shutter", shutter())


if __name__ == "__main__":
    main()
