#!/usr/bin/env python3
"""Make the transmitter characterisation test files.

Writes, for CALL, two 48 kHz mono WAVs and a JSON schedule of where each
segment sits in them (seconds from the first sample of each file):
  CALL_sweeps.wav  Morse ID, log sweep 150-8000 Hz at -12 dBFS, then at -6 dBFS
  CALL_tones.wav   Morse ID, 1 kHz tone 1.5 s at -24 -18 -12 -9 -6 -3 -1 dBFS
Each file is under 20 s, so each key-up stays well inside a radio's TX timer.
Usage: gen.py CALL [OUTDIR]
"""
import json, math, struct, sys, wave

FS = 48000
MORSE = {c: m for c, m in zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/",
    ".- -... -.-. -.. . ..-. --. .... .. .--- -.- .-.. -- -. --- .--. --.- .-. ... - ..- ...- .-- -..- -.-- --.. ----- .---- ..--- ...-- ....- ..... -.... --... ---.. ----. -..-.".split())}
DRIVES = [-24, -18, -12, -9, -6, -3, -1]


def tone(f, d, a):
    n = int(d * FS)
    return [a * math.sin(2 * math.pi * f * i / FS) * min(1, i / 480, (n - i) / 480) for i in range(n)]


def sweep(f0, f1, d, a):
    n = int(d * FS); k = math.log(f1 / f0)
    return [a * math.sin(2 * math.pi * f0 * d / k * (math.exp(k * i / n) - 1)) * min(1, i / 480, (n - i) / 480) for i in range(n)]


def morse(text, wpm=20, f=800, a=0.3):
    u = 1.2 / wpm; out = []
    for ch in text.upper():
        if ch == " ":
            out += [0.0] * int(4 * u * FS); continue
        for s in MORSE[ch]:
            out += tone(f, u if s == "." else 3 * u, a) + [0.0] * int(u * FS)
        out += [0.0] * int(2 * u * FS)
    return out


def save(path, s):
    w = wave.open(path, "wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(FS)
    w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, x)) * 32767)) for x in s)); w.close()


def main():
    call = sys.argv[1]; out = sys.argv[2] if len(sys.argv) > 2 else "."
    g = lambda db: 10 ** (db / 20)
    sched = {"call": call, "sweeps": [], "tones": []}
    s = morse(call) + [0.0] * int(0.5 * FS)
    for db in (-12, -6):
        sched["sweeps"].append({"start": len(s) / FS, "seconds": 6.0, "f0": 150, "f1": 8000, "dbfs": db})
        s += sweep(150, 8000, 6.0, g(db)) + [0.0] * int(0.5 * FS)
    save(f"{out}/{call}_sweeps.wav", s)
    t = morse(call) + [0.0] * int(0.5 * FS)
    for db in DRIVES:
        sched["tones"].append({"start": len(t) / FS, "seconds": 1.5, "hz": 1000, "dbfs": db})
        t += tone(1000, 1.5, g(db)) + [0.0] * int(0.2 * FS)
    save(f"{out}/{call}_tones.wav", t)
    json.dump(sched, open(f"{out}/{call}_schedule.json", "w"), indent=1)
    print(f"{call}: sweeps {len(s)/FS:.1f} s, tones {len(t)/FS:.1f} s")


if __name__ == "__main__":
    main()
