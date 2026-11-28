# The OFDM-FM test rig: how to run it

Written 28 November 2026 for whoever picks the work up next. It covers the bench (two radios on two Pis), the tool that drives the modem on it, the machines to build on, and the traps already found. The radio and board facts behind it are in [README.md](README.md); the helper scripts are in [tools/ofdm-fm/](tools/ofdm-fm/).

## What the rig is

Two Tait TM8110 radios joined by coax through attenuators, no antenna. Each has a tait-cm108 board inside (sound card, PTT, control port) and hangs off its own Raspberry Pi (Debian 13 arm64, user `pi`, passwordless sudo, ssh by key from the session machine).

| | radio1 | radio2 |
|---|---|---|
| Host | `pi@radio1` | `pi@radio2` |
| Board serial | 20000005 | 20000002 |
| Radio serial | 19925369 (physically the bottom radio) | 19924394 (physically the top radio) |
| Sound card | `plughw:CARD=Tait20000005,DEV=0` | `plughw:CARD=Tait20000002,DEV=0` |
| PTT | `cm108:/dev/tait-ptt-20000005` | `cm108:/dev/tait-ptt-20000002` |
| Control port (RSSI, carrier) | `/dev/serial/by-id/usb-M9TWM_TaitInterface_20000005-I-if00-port0` | the same with `20000002` |
| Old modem service | `pdn-soundmodem@tait-top` | `pdn-soundmodem@tait-bottom` |
| Bench callsign | `M0LTE-1` | `M0LTE-2` |

- Channel 146.500 MHz, Wide, Very Low power (1 W). Transmit tap T12, receive tap R2, unsquelched: with no carrier the modem hears loud hiss (about -21 dBFS), with a carrier it hears quieting.
- Pad chain: 6 dB, 50 dB, a manual step attenuator (0 to 80 dB), 30 dB, 6 dB. Level at a receiver is about -60.5 dBm minus the attenuator's setting. On 28 November it read -78 dBm both ways (setting about 17.5). Only Tom can turn the knob; read RSSI to learn where it is.
- The names "top" and "bottom" in service and script names are historical and the wrong way round. Name a radio by its Pi.
- radio1 cannot ssh to radio2. Drive both from the session machine.
- The pair is a test rig, not a service. Leave the old modem services stopped. They are still enabled, so a reboot of a Pi starts them and they take the sound card: check first.

## Safety rules

These are Tom's, and absolute.

- Transmit only into the pad chain, at Very Low power (1 W). Never change the radios' power, channel or codeplug. Programming needs Tom's lead in a mic socket: ask him if a codeplug change is truly needed.
- Keep each key-up under 240 s (the radios' transmit timer is 250 s) and leave gaps. The tool's longest key-up is about 15 s (an identification with Morse). If a key-up runs past 30 s, stop and release PTT.
- PTT must always be released. Run anything that can key under `timeout`. Force PTT off on both radios at the start and end of every session and confirm it by RSSI.
- The transmit path has no limiter: never exceed the sound card's full scale, and do not touch the mixer (stored state: PCM 0 dB, Mic -12 dB, AGC off).
- Check which PTT device belongs to which radio, by USB serial, before keying, every session. Use the pinned names above.
- Receive first: start and confirm the listening side before the transmitting side.
- Never loop the `^` command on a control port: it is the radio's reset. Read RSSI only with the one framed `q5064` query (`tools/ofdm-fm/rig.sh rssi`).
- If Tom says he is adjusting something on the bench, do not key until he says he is done.
- The old services' config files on the Pis hold an API key. Never print or copy them.
- Nothing heavy on the Pis, and no builds there.

## A session, start to finish

From the session machine, in `tools/ofdm-fm/`:

```sh
./rig.sh status     # services inactive? no pdn-ofdm left running? PTT devices and cards present?
./rig.sh stop       # only if a service is active
./rig.sh pttoff     # force PTT off both, then read RSSI: both about -124 to -128 dBm
./rig.sh stamp      # new log names for this session
```

RSSI replies look like `q5064 -> b'.j08064-12419F\r.'`: the figure is tenths of dBm, so -124.1 dBm.

Then the runs. Each script starts the listening end first under `timeout`, waits until it is up, runs the other end under `timeout`, samples CPU, and waits for both to exit. `pingrun.sh` also samples RSSI during the run; `ax25run.sh` does not.

```sh
./pingrun.sh s2 r2 r1 3          # radio2 listens, radio1 sends 3 pings
./pingrun.sh s3 r1 r2 5          # the other way
./ax25run.sh s4a r2 r1 2000      # radio2 answers, radio1 calls and fetches 2000 bytes over AX.25
./ax25run.sh s4b r1 r2 2000
./pingrun.sh s5a r2 r1 10 200    # 10 pings of 200 bytes
```

Variants, same arguments:

- `ax25run-long.sh`: longer timeouts (answerer 360 s, caller 320 s) for transfers of 20000 bytes.
- `pingrun-carrier.sh`, `ax25run-carrier.sh`: add `--carrier tait:<control port>` on both ends and make no RSSI reads. While a tool holds a radio's control port, nothing else may read RSSI from that radio: two programs on one serial port corrupt both.
- `busy.py`: reads a pair of logs and lists each busy spell with whether anything was on the air.
- `overlap.py`: reads a pair of logs and lists the times both radios were keyed at once.

Things that change what a run shows:

- **Every start of the tool has a false busy of about 6.5 s** (see Known faults). Nothing is sent in that time.
- **The answering end runs until its timeout**, so an AX.25 run takes four to six minutes. Stations identify again after ten minutes, and a run that includes an identification (with its Morse) is much slower than one that does not. Note which runs identified. To force a cold start on purpose, delete `~/.local/state/pdn-ofdm/` on both Pis first.
- **A busy spell that came to nothing ends with "Nothing came of the signal checked"**, not "Channel clear". Count both when measuring spells.
- **To line a recording up with a log**, a recording from session 3 on starts when the tool starts and runs in real time. `lvl.py` runs on the session machine; pipe the WAV to it or copy the file back.
- **RSSI replies may carry extra `p02...` lines.** They are the radio's carrier reports, switched on by the tool's `--carrier` (and by the old service before it) and held until the radio is power-cycled. Harmless; read the `j` line.

Finish:

```sh
./rig.sh pttoff     # and confirm both RSSI readings are back at the floor
./rig.sh status     # no pdn-ofdm processes, services inactive
```

Logs and recordings land in `~/ofdm-bench/` on each Pi, named `<stamp>-<tag>-<r1|r2>-<what>.log` and `.wav`. Copy the logs back (they are small); leave the recordings on the Pis and list them (they are 2 to 22 MB each). Logs of the three sessions are on the session machine in `/home/tf/ofdm-bench-logs/2026-11-28/`, `2026-11-28b/` and `2026-11-28c/`.

`lvl.py WAV START FROM TO` prints the level of a recording every half second, which shows whether a carrier was on the air at a given time (a carrier quiets the hiss).

## The tool

`pdn-ofdm` lives in packet-net/pdn-soundmodem under `tools/Packet.SoundModem.OfdmFmTool/` (its README has the commands). It runs the soundmodem core, the OFDM-FM station and, for `answer` and `call`, packet.net's AX.25 stack, in one process. No KISS, no daemon, no config file.

```
pdn-ofdm listen --device SPEC [--ptt SPEC] --call CALL
pdn-ofdm send   --device SPEC --ptt SPEC --call CALL --to ADDRESS TEXT...
pdn-ofdm ping   --device SPEC --ptt SPEC --call CALL --to ADDRESS [--count N] [--size BYTES]
pdn-ofdm answer --device SPEC --ptt SPEC --call CALL
pdn-ofdm call   --device SPEC --ptt SPEC --call CALL --to CALL [--get BYTES]
common: [--carrier tait:DEVICE] [--detail] [--log FILE] [--record FILE.wav]
```

- Without `--ptt`, `listen` cannot key at all.
- Every line is stamped with UTC time, then the modem's own trace (the library's `docs/trace.md` lists every line). `--detail` adds the measurements and the reasons for each decision; use it on the bench.
- `--record` writes the audio the modem was given, 48 kHz mono, as long as the run: silence while the station itself transmits. (Recordings from sessions 1 and 2 leave the transmit time out.) The silence begins about 0.35 s before the log's "this station is sending" line: that line marks the start of the audio, and the radio keys about 0.35 s earlier. That bare-carrier lead-in is what the other station's detector checks and dismisses.
- The tool remembers when each callsign and device last identified, under `~/.local/state/pdn-ofdm/` on the Pi, and does not identify again within ten minutes. Delete the file to force a cold start.
- `--carrier tait:<control port>` gives the modem the radio's own carrier indication. It asks the radio once to report carrier changes (a setting held in RAM, the same one the old service sent) and otherwise only listens. First run on the hardware on 28 November (session 2): it works, and it cures the long false busy.

### Building and installing it

Never run `dotnet` on the session machine or on a Pi. Build on a build box and copy the result:

```sh
rsync -a --delete --exclude .git --exclude bin --exclude obj --exclude .claude /home/tf/src/pdn-soundmodem/ tf@hyperv-gha:/home/tf/bench-pub/
ssh tf@hyperv-gha 'export DOTNET_ROOT=/usr/lib/dotnet; cd /home/tf/bench-pub && dotnet publish tools/Packet.SoundModem.OfdmFmTool -c Release -r linux-arm64 --self-contained -o out && dotnet build-server shutdown'
# then copy /home/tf/bench-pub/out/ to ~/pdn-ofdm/ on each Pi (through the session machine) and check the first line of: timeout 4 ~/pdn-ofdm/pdn-ofdm listen --device <card> --call <call>   (no --ptt, so it cannot key)
# the same commands work on studybox (use ~/work/bench-pub there) when hyperv-gha is building
```

The tool prints `pdn-ofdm <version>, M0LTE.OfdmFm <version>` as the first line of any command (not in `--help`): check it on each Pi after installing. At start-up it also sets the sound card's AGC off, which is the stored state already.

The build boxes are small and shared, and both run CI for pdn-soundmodem. A CI job runs as another user, so `pgrep -u tf` does not show it: also look at `uptime` and `ps -eo user,args | grep -c "[R]unner.Worker"`, and use the other box if one is building. Twice on 28 November too many test runs on `hyperv-gha` (7 GB) made the kernel kill a CI job. Before any build or test run there or on `studybox`: `free -g` shows at least 3 GB available, no other test run is in progress (`pgrep -u tf -fa "dotnet|Tests"`), one process at a time, and `dotnet build-server shutdown` afterwards. Long or memory-hungry runs (the library's gated tier, simulations) go to `studybox` with `-maxThreads 2`, never to `hyperv-gha`. Never stop a process by name pattern.

## What a good run looks like

From the three sessions of 28 November (libraries 0.3.1, 0.3.2 and 0.3.3, -78 dBm). Session 3, on 0.3.3 with no carrier indication, is the one to compare against:

- From cold: identification burst (about 1.4 s), the callsign in Morse, then the first datagram at 0.25 kbit/s (about 2.2 s). The other station does the same before it answers, so the first ping takes 20 to 28 s.
- The rate climbs over the first few bursts: 29.6, 54.9, then 62.2 kbit/s both ways.
- Later pings: about 3 s round trip.
- Signal figures of 36 to 40 dB on identification bursts and 30 to 33 dB on data.
- A Pi's CPU: 7 to 18 percent of one core idle, 40 to 88 percent of one core in traffic. No "audio lost" lines.
- Pings: all answered in sessions 1 and 3; in session 2 three of twenty were lost, each a single burst at the top rate that arrived strong and did not decode (packet-net/pdn-soundmodem#969). A lost ping is not resent and costs 60 s.
- AX.25 `--get 20000` from cold, session 3: 5.0 and 9.6 kbit/s on a link the modem rates at 62 (sessions 1 and 2: 3 or less). The steady cycle is about 5.5 s for a 1.4 s burst of 32 frames. Simulation gives 21.
- With `--carrier`: the tool names the control port, says "available" at the radio's first carrier edge (10 to 20 s in), then "Carrier from the radio: present" and "gone" around each of the other station's bursts.

## Known faults and traps

- **False "channel busy" on open-squelch hiss (packet-net/pdn-soundmodem#961): fixed in library 0.3.3.** Sessions 1 and 2 show it (19 to 30 s holds after an identification, 6.5 s at every start); session 3 has no busy spell without a signal over half a second. A sender still waits 5.5 to 7 s before its first key-up: that is the modem's own start-up listen and random wait, not a fault. If long spells come back, check the library version on the tool's first line.
- **An identification burst that is found and does not decode (packet-net/pdn-soundmodem#981).** Once in session 3: the first key-up of a station's run, strong, at the slowest format, logged "Heard station N but could not decode it". The receiver's recording reproduces it offline and is in the library's tests. The sound card's playback clock is unsettled at the start of a run, which is the first suspect. Note that a log line about a burst is printed when its header has been read, up to a second after the burst began: do not read that as the burst being noticed late.
- **Collisions without a carrier indication (packet-net/pdn-soundmodem#966).** A station notices the other's key-up only when its detector finds the burst, about 0.65 s after the transmitter keys (0.01 s with `--carrier`), and can key into it in that time. Three bursts lost that way in session 2 and three in session 3. The transmitter keys about 0.35 s before its audio (packet-net/pdn-soundmodem#826), which makes the window longer.
- **The top rate is marginal at this level** (packet-net/pdn-soundmodem#969).
- **The capture clock wanders for some minutes after a board is plugged in or a Pi boots.** Check `uptime` before trusting a run.
- **A board can drop off USB** (seen once, 15 November). `rig.sh status` shows a missing card.
- **Path loss changes if a pad joint is disturbed.** A 14 dB hole on 17 November was a bad SMA joint. Read RSSI with the far radio keyed before blaming the modem.
- **Background jobs over ssh need `nohup` or they die with the session.** The scripts here avoid the problem by keeping the ssh open.

## Other things on this network that the work uses

- **2 m listening station** (container `airwatch`, `root@10.45.0.87`): listens to 144.800 and the UK packet frequencies through the Reading club's public web receiver, two connections at most, and records how busy and how lossy real channels are. `/opt/airwatch/report` prints the figures; `/opt/airwatch/README.md` explains the rest. It is a guest on someone else's receiver.
- **The 6 m field trial** (packet-net/pdn-soundmodem#917): Reading to Winchester. Neither end's radio is connected yet. Nothing may be transmitted at either site without Tom's say-so.
