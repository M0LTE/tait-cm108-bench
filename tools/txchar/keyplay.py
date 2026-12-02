#!/usr/bin/env python3
"""Key a CM108 GPIO PTT, play a WAV, always unkey. Prints the UTC time the audio started.
Usage: keyplay.py HIDRAW GPIO ALSADEV WAV
"""
import datetime, subprocess, sys, time

hid, gpio, dev, wav = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4]
mask = 1 << (gpio - 1)


def ptt(on):
    with open(hid, "wb", buffering=0) as f:
        f.write(bytes([0, 0, mask if on else 0, mask, 0]))


ptt(False)
try:
    ptt(True); time.sleep(0.15)
    print("audio_start_utc", datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds"), flush=True)
    subprocess.run(["aplay", "-q", "-D", dev, wav], timeout=40, check=False)
    time.sleep(0.1)
finally:
    ptt(False)
    print("PTT off", flush=True)
