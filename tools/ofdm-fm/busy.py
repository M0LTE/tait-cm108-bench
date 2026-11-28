#!/usr/bin/env python3
# busy.py LOG_A LOG_B : for each station, busy spells ("Channel busy" other than its own sending)
# and the longest stretch inside each with nothing from the other station on the air.
# The other station's air time is its "this station is sending" spell (to its next "Channel clear"),
# padded by 0.3 s before and 1.5 s after for receive latency.
import sys, re

def sec(t):
    h, m, s = t.split(':'); return int(h) * 3600 + int(m) * 60 + float(s)

def fmt(x):
    return f"{int(x//3600):02d}:{int(x%3600//60):02d}:{x%60:05.2f}"

def parse(path):
    lines = []
    for l in open(path, errors='replace'):
        m = re.match(r'(\d\d:\d\d:\d\d\.\d\d)\s+(.*)', l.rstrip())
        if m: lines.append((sec(m.group(1)), m.group(2)))
    return lines

def spells(lines):
    tx, busy = [], []
    state, start, why = None, None, None
    for t, msg in lines:
        if msg.startswith('Channel busy'):
            sending = 'this station is sending' in msg
            kind = 'tx' if sending else 'busy'
            if state != kind:
                if state == 'tx': tx.append((start, t))
                if state == 'busy': busy.append((start, t, why))
                state, start, why = kind, t, msg
        elif msg.startswith('Channel clear') or msg.startswith('Nothing came of the signal checked'):
            if state == 'tx': tx.append((start, t))
            if state == 'busy': busy.append((start, t, why))
            state = None
    if state == 'tx': tx.append((start, lines[-1][0]))
    if state == 'busy': busy.append((start, lines[-1][0], why))
    return tx, busy

def quiet(s, e, air):
    pts, cur, best = sorted(air), s, 0.0
    for a, b in pts:
        if b <= cur or a >= e: continue
        best = max(best, a - cur); cur = max(cur, b)
    return max(best, e - cur)

paths = sys.argv[1:3]
data = [parse(p) for p in paths]
sp = [spells(d) for d in data]
for i in (0, 1):
    other_tx = [(a - 0.3, b + 1.5) for a, b in sp[1 - i][0]]
    nothing = sum(1 for _, m in data[i] if m.startswith('Nothing came of the signal checked'))
    res = [(quiet(s, e, other_tx), s, e) for s, e, _ in sp[i][1]]
    over = [r for r in res if r[0] > 2]
    longest = max(res) if res else (0, 0, 0)
    print(f"{paths[i].split('/')[-1]}: busy spells {len(res)}, quiet>2s {len(over)}, longest quiet {longest[0]:.1f} s "
          f"(spell {fmt(longest[1])}-{fmt(longest[2])}), 'Nothing came' {nothing}, own tx spells {len(sp[i][0])}")
    for q, s, e in over:
        print(f"    {fmt(s)}-{fmt(e)} busy {e-s:.1f} s, quiet {q:.1f} s")
