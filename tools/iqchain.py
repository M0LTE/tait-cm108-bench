#!/usr/bin/env python3
"""Read a radarc OpenWebRX+ IQ recording and check the receive chain.

The IQ is complex 16-bit at 48 kHz (I left, Q right). The discriminator is
openwebrx-client's FmFlatDemodulator: phase difference only, full scale 24 kHz,
no de-emphasis, filter, limiter, AGC or DC block.

  iqchain.py inspect WAV                 noise floor, resolution, amplitude
  iqchain.py audio WAV OUT.f32           write the discriminated audio for the replay
  iqchain.py burst WAV T0 T1             deviation and crest of one keyed burst
  iqchain.py spectrum WAV T0 T1          discriminator noise spectrum in 100 ms blocks
  iqchain.py adpcm WAV                   test whether the IQ is raw PCM or IMA ADPCM

The ADPCM test is the IMA decoder's recurrence: with predictor x[n-1] and a step
from the 89-entry table, x[n] must equal x[n-1] plus one of eight signed multiples
of the step. A raw PCM recording cannot satisfy it for more than a few samples; an
ADPCM recording must satisfy it for every sample. The test reports how long the
set of possible step indices survives.
"""
import sys
import wave

import numpy as np

IMA_STEP = (
    7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45,
    50, 55, 60, 66, 73, 80, 88, 97, 107, 118, 130, 143, 157, 173, 190, 209, 230,
    253, 279, 307, 337, 371, 408, 449, 494, 544, 598, 658, 724, 796, 876, 963,
    1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066, 2272, 2499, 2749, 3024, 3327,
    3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845, 8630, 9493, 10442,
    11487, 12635, 13899, 15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794,
    32767)
IMA_INDEX = (-1, -1, -1, -1, 2, 4, 6, 8, -1, -1, -1, -1, 2, 4, 6, 8)


def read_iq(path):
    w = wave.open(path)
    if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (2, 2, 48000):
        raise SystemExit(f"{path}: expected 2 channels, 16 bit, 48 kHz; got "
                         f"{w.getnchannels()} {w.getsampwidth() * 8} {w.getframerate()}")
    a = np.frombuffer(w.readframes(w.getnframes()), dtype='<i2').reshape(-1, 2)
    return a[:, 0] / 32768.0, a[:, 1] / 32768.0


def discriminator(i, q, rate=48000.0, full_scale_hz=24000.0):
    z = i + 1j * q
    out = np.empty(len(z), dtype=np.float64)
    out[0] = 0.0
    out[1:] = np.angle(z[1:] * np.conj(z[:-1])) * (rate / (2.0 * np.pi * full_scale_hz))
    return out


def db(x):
    return 20 * np.log10(np.maximum(x, 1e-20))


def inspect(path):
    i, q = read_iq(path)
    z = i + 1j * q
    n = len(z)
    print(f"samples {n} ({n / 48000:.1f} s)")
    print(f"IQ rms {db(np.sqrt(np.mean(i * i))):.2f} / {db(np.sqrt(np.mean(q * q))):.2f} dBFS, "
          f"peak {db(np.abs(z).max()):.2f} dBFS")
    head = z[:10 * 48000]
    print(f"first 10 s: rms {db(np.sqrt(np.mean(np.abs(head) ** 2))):.2f} dBFS, "
          f"peak {db(np.abs(head).max()):.2f} dBFS, "
          f"one 16-bit LSB is {db(1 / 32768):.1f} dBFS")
    r = np.abs(head)
    print(f"noise modulus mean {r.mean():.5f}, std {r.std():.5f}, max {r.max():.5f}")
    b = 480
    pdb = 10 * np.log10((np.abs(z[:n // b * b].reshape(-1, b)) ** 2).mean(axis=1) + 1e-30)
    order = np.argsort(pdb)
    print("10 ms block power: min %.1f, 1%% %.1f, median %.1f, max %.1f dB"
          % (pdb[order[0]], pdb[order[len(pdb) // 100]], np.median(pdb), pdb.max()))


def audio(path, out):
    i, q = read_iq(path)
    a = discriminator(i, q)
    a.astype('<f4').tofile(out)
    print(f"{len(a)} samples, rms {a.std():.5f} ({a.std() * 24000:.0f} Hz), "
          f"peak {np.abs(a).max():.5f} ({np.abs(a).max() * 24000:.0f} Hz), written {out}")


def burst(path, t0, t1):
    i, q = read_iq(path)
    a = discriminator(i, q)
    s = a[int(float(t0) * 48000):int(float(t1) * 48000)]
    s = s - s.mean()
    peak = np.abs(s).max()
    print(f"{float(t1) - float(t0):.3f} s: mean deviation {a[int(float(t0) * 48000):int(float(t1) * 48000)].mean() * 24000:+.0f} Hz, "
          f"rms {s.std() * 24000:.0f} Hz, peak {peak * 24000:.0f} Hz, "
          f"99.9% {np.percentile(np.abs(s), 99.9) * 24000:.0f} Hz, "
          f"crest {20 * np.log10(peak / max(s.std(), 1e-12)):.1f} dB")


def spectrum(path, t0, t1):
    i, q = read_iq(path)
    a = discriminator(i, q)
    s = a[int(float(t0) * 48000):int(float(t1) * 48000)]
    s = s - s.mean()
    n = 4096
    seg = s[:len(s) // n * n].reshape(-1, n)
    p = (np.abs(np.fft.rfft(seg * np.hanning(n), axis=1)) ** 2).mean(0)
    f = np.fft.rfftfreq(n, 1 / 48000)
    ref = p[(f > 100) & (f < 300)].mean()
    for hz in (100, 200, 300, 500, 1000, 2000, 3000, 4000, 5000, 6000, 8000, 12000, 16000, 20000):
        k = np.argmin(np.abs(f - hz))
        print(f"{hz:6d} Hz {10 * np.log10(p[k] / ref):+6.1f} dB")


def _mags(step):
    return [(step >> 3) + ((k & 1) * (step >> 2)) + ((k & 2) * (step >> 1)) + ((k & 4) * step)
            for k in range(8)]


def adpcm(path, n=600):
    w = wave.open(path)
    raw = np.frombuffer(w.readframes(w.getnframes()), dtype='<i2').reshape(-1, 2)
    for name, x in (('I', raw[:, 0]), ('Q', raw[:, 1])):
        for off_s in (1, 5, 10, 30, 60, 120, 300):
            off = int(off_s * 48000)
            states = set(range(89))
            survived = n
            for k in range(1, n):
                d = int(x[off + k]) - int(x[off + k - 1])
                nxt = set()
                for s in states:
                    ms = _mags(IMA_STEP[s])
                    for j in range(8):
                        m = ms[j]
                        if m == d:
                            nxt.add(max(0, min(88, s + IMA_INDEX[j])))
                        elif -m == d:
                            nxt.add(max(0, min(88, s + IMA_INDEX[j | 8])))
                states = nxt
                if not states:
                    survived = k
                    break
            print(f"{name} at {off_s:3d} s: recurrence survives {survived} of {n} samples")


if __name__ == '__main__':
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    cmd = sys.argv[1]
    if cmd == 'inspect':
        inspect(sys.argv[2])
    elif cmd == 'audio':
        audio(sys.argv[2], sys.argv[3])
    elif cmd == 'burst':
        burst(sys.argv[2], sys.argv[3], sys.argv[4])
    elif cmd == 'spectrum':
        spectrum(sys.argv[2], sys.argv[3], sys.argv[4])
    elif cmd == 'adpcm':
        adpcm(sys.argv[2])
    else:
        raise SystemExit(__doc__)
