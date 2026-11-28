#!/usr/bin/env python3
# overlap.py LOG_A LOG_B : list each station's key-ups (start, length) and any that overlap the other's.
import sys, re
def sec(t): h, m, s = t.split(':'); return int(h)*3600+int(m)*60+float(s)
def fmt(x): return f"{int(x//3600):02d}:{int(x%3600//60):02d}:{x%60:05.2f}"
def keyups(path):
    L = []
    for l in open(path, errors='replace'):
        m = re.match(r'(\d\d:\d\d:\d\d\.\d\d)\s+(.*)', l.rstrip())
        if m: L.append((sec(m.group(1)), m.group(2)))
    out = []
    for i, (t, msg) in enumerate(L):
        if msg.startswith('Channel busy: this station is sending'):
            dur, what = 0.35, 'report'
            for t2, m2 in L[i+1:i+4]:
                mm = re.search(r'^Sent (.*?), ([\d.]+) s on air', m2)
                if mm: dur, what = float(mm.group(2)), mm.group(1)[:45]; break
            if what.startswith('identification'):
                for t2, m2 in L[i+1:]:
                    if m2.startswith('Identified in Morse'): dur = t2 - t; what += ' + Morse'; break
            out.append((t - 0.35, dur + 0.35, what))
    return out
a, b = keyups(sys.argv[1]), keyups(sys.argv[2])
for name, mine, other in ((sys.argv[1], a, b), (sys.argv[2], b, a)):
    print(f"{name.split('/')[-1]}: {len(mine)} key-ups")
    for t, d, w in mine:
        for t2, d2, w2 in other:
            if t2 >= t and t2 < t + d:
                print(f"   other keyed {t2-t:.2f} s into our {fmt(t)} {w} ({d:.2f} s); theirs: {w2}")
