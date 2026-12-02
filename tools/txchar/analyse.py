#!/usr/bin/env python3
"""Analyse a transmitter characterisation run from an OpenWebRX+ IQ recording.

Demodulates the IQ with a plain phase discriminator (after a +/-BW filter), so no
receiver de-emphasis, audio filter or AGC is in the result, then reports:
  - carrier level over noise and carrier offset
  - transmit audio response from the -6 dBFS sweep, 200 Hz to 8 kHz, relative to 1 kHz
  - peak deviation, modulation index and THD at each 1 kHz drive step
Usage: analyse.py IQ.wav INDEX.csv SCHEDULE.json SWEEPS_AUDIO_START_UTC TONES_AUDIO_START_UTC [BW_HZ]
The start times only need to be within about 3 s: each is refined by correlating the
demodulated audio with the transmitted WAV (CALL_sweeps.wav, CALL_tones.wav, beside SCHEDULE.json).
Needs numpy.
"""
import csv, datetime, json, sys, wave
import numpy as np


def utc(s):
    return datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))


def main():
    iq_path, index_path, sched_path, t_sweeps, t_tones = sys.argv[1:6]
    bw = float(sys.argv[6]) if len(sys.argv) > 6 else 9000.0
    w = wave.open(iq_path); fs = w.getframerate()
    x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).reshape(-1, 2).astype(float)
    z = x[:, 0] + 1j * x[:, 1]
    row = [r for r in csv.DictReader(open(index_path)) if iq_path.endswith(r["file"])][0]
    t0 = utc(row["first_sample_utc"])
    sched = json.load(open(sched_path))
    off_s = (utc(t_sweeps) - t0).total_seconds()
    off_t = (utc(t_tones) - t0).total_seconds()
    print(f"IQ {fs} Hz, file start {row['first_sample_utc']} (+/- {row['utc_accuracy_ms']} ms); sweeps at +{off_s:.2f} s, tones at +{off_t:.2f} s")

    Z = np.fft.fft(z); f = np.fft.fftfreq(len(z), 1 / fs); Z[np.abs(f) > bw] = 0; zl = np.fft.ifft(Z)
    d = np.angle(zl[1:] * np.conj(zl[:-1])) * fs / (2 * np.pi)

    def span(a, b):
        return slice(int(max(0, a) * fs), int(b * fs))

    last = sched["tones"][-1]
    keyed = span(off_s + 1, off_s + sched["sweeps"][-1]["start"] + 6)
    idle = span(off_t + last["start"] + 3, off_t + last["start"] + 8)
    cn = 20 * np.log10(np.mean(np.abs(z[keyed])) / np.mean(np.abs(z[idle])))
    offset = np.median(d[keyed])
    print(f"carrier about {cn:.1f} dB over the noise (mean IQ magnitude, keyed against idle); offset {offset:+.0f} Hz")
    d = d - offset

    import os
    base = os.path.dirname(os.path.abspath(sched_path))

    def refine(off, name):
        a = wave.open(os.path.join(base, f"{sched['call']}_{name}.wav"))
        ref = np.frombuffer(a.readframes(a.getnframes()), dtype=np.int16).astype(float)
        lo = int(max(0, off - 3) * fs); seg = d[lo: lo + len(ref) + 6 * fs]
        nn = 1 << int(np.ceil(np.log2(len(seg) + len(ref))))
        c = np.fft.irfft(np.fft.rfft(seg, nn) * np.conj(np.fft.rfft(ref, nn)), nn)[: len(seg) - len(ref)]
        return (lo + int(np.argmax(c))) / fs

    off_s = refine(off_s, "sweeps"); off_t = refine(off_t, "tones")
    print(f"aligned by correlation: sweeps at +{off_s:.3f} s, tones at +{off_t:.3f} s")

    # Response: follow the -6 dBFS sweep's known frequency and read the discriminator amplitude there.
    sw = [s for s in sched["sweeps"] if s["dbfs"] == -6][0]
    k = np.log(sw["f1"] / sw["f0"]); n = 2048; hop = 256; win = np.hanning(n); fr = np.fft.rfftfreq(n, 1 / fs)
    pts = []
    a0 = off_s + sw["start"]
    for i in range(0, int(sw["seconds"] * fs) - n, hop):
        tc = (i + n / 2) / fs
        fe = sw["f0"] * np.exp(k * tc / sw["seconds"])
        seg = d[int(a0 * fs) + i: int(a0 * fs) + i + n]
        S = np.abs(np.fft.rfft(seg * win)) * 2 / np.sum(win)
        m = (fr > fe * 0.85) & (fr < fe * 1.15)
        if m.any():
            pts.append((fe, S[m].max()))
    pts = np.array(pts)

    def at(fq):
        m = (pts[:, 0] > fq * 0.95) & (pts[:, 0] < fq * 1.05)
        return np.median(pts[m, 1]) if m.any() else np.nan

    ref = at(1000)
    print(f"transmit audio response, sweep at -6 dBFS, relative to 1 kHz ({ref:.0f} Hz peak there):")
    print("  " + "  ".join(f"{fq}:{20*np.log10(at(fq)/ref):+.1f}" for fq in (200, 300, 500, 700, 1000, 1500, 2000, 2500, 3000, 3500, 4000, 5000, 6000, 7000, 8000)))

    # Deviation and THD at each tone step.
    print("1 kHz drive steps: drive dBFS, peak deviation Hz, modulation index, THD % (falls with level = noise; rises = distortion)")
    n = 9600; win = np.hanning(n); fr = np.fft.rfftfreq(n, 1 / fs)
    for t in sched["tones"]:
        a = off_t + t["start"] + 0.3
        seg = d[int(a * fs): int(a * fs) + n]
        S = np.abs(np.fft.rfft(seg * win)) * 2 / np.sum(win)
        pk = lambda h: S[(fr > h * 1000 - 15) & (fr < h * 1000 + 15)].max()
        f1 = pk(1); harm = np.sqrt(sum(pk(h) ** 2 for h in (2, 3, 4, 5)))
        print(f"  {t['dbfs']:>4}  {f1:6.0f}  {f1/1000:5.2f}  {100*harm/f1:5.1f}")


if __name__ == "__main__":
    main()
