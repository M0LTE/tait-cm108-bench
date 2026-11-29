#!/usr/bin/env python3
"""Measure the WebSDR audio response from a band-noise recording.

Reads a mono 16-bit WAV recorded by websdr_rec.py, computes the power
spectrum, and prints the level at the requested frequencies relative to
1 kHz. The audio is 8 kHz, so 4 kHz is the Nyquist edge.

Usage:
    python3 measure_response.py FILE.wav [FILE.wav ...]

Requires numpy. The recorder itself does not need numpy.
"""

import sys
import wave

import numpy as np

FREQS = [200, 300, 500, 1000, 1500, 2000, 2500, 3000, 3500, 4000]
HALF_BAND_HZ = 5.0


def read_wav(path):
    with wave.open(path, "rb") as w:
        if w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise SystemExit("%s: expected mono 16-bit WAV" % path)
        rate = w.getframerate()
        raw = w.readframes(w.getnframes())
    samples = np.frombuffer(raw, dtype="<i2").astype(np.float64)
    return rate, samples


def band_power(freqs, power, center, half):
    lo = center - half
    hi = center + half
    mask = (freqs >= lo) & (freqs <= hi)
    if not mask.any():
        # At the Nyquist edge the band may be one bin wide; fall back to the
        # nearest bin.
        idx = np.argmin(np.abs(freqs - center))
        return float(power[idx])
    return float(power[mask].mean())


def measure(path):
    rate, samples = read_wav(path)
    if len(samples) < rate:
        raise SystemExit("%s: too short" % path)
    # Remove DC and apply a Hann window to reduce leakage.
    samples = samples - samples.mean()
    window = np.hanning(len(samples))
    spectrum = np.fft.rfft(samples * window)
    power = (np.abs(spectrum) ** 2) / (np.sum(window ** 2))
    freqs = np.fft.rfftfreq(len(samples), 1.0 / rate)

    ref = band_power(freqs, power, 1000.0, HALF_BAND_HZ)
    rows = []
    for f in FREQS:
        p = band_power(freqs, power, float(f), HALF_BAND_HZ)
        rel = 10.0 * np.log10(p / ref) if p > 0 and ref > 0 else float("nan")
        rows.append((f, p, rel))
    return rate, len(samples), rows


def main(argv):
    if len(argv) < 2:
        raise SystemExit("usage: measure_response.py FILE.wav [FILE.wav ...]")
    for path in argv[1:]:
        rate, n, rows = measure(path)
        print("%s: %d Hz, %d samples (%.3f s)" % (
            path, rate, n, n / float(rate)))
        print("freq_hz,power,rel_db")
        for f, p, rel in rows:
            print("%d,%.6g,%.2f" % (f, p, rel))
        print("")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
