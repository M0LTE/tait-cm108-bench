# 6 m trial: Reading to Winchester

Both ends are dedicated to the trial; settings may be changed freely. Winchester may transmit as GB7WIN as the trial requires (Tom, 2026-11-29). Reading may transmit as M0LTE as the trial requires (Tom, 2026-11-29). Keep this file current as settings change.

## Reading (RDG)

- Host: `pi@radio3` (Pi, Debian 13 arm64). `sudo` needs a password, so mixer settings are set at the start of each session (not stored).
- Radio: Yaesu FT-450D, 50.675 MHz FM (50.660 until 2026-12-02). Power limit 20 W (set on the radio; never change it).
- Sound card: CM108 ("USB Audio Device", ALSA card `Device`), `/dev/hidraw0`.
- CAT: CP2102 cable, `/dev/serial/by-id/usb-Silicon_Labs_CP2102_USB_to_UART_Bridge_Controller_0001-if00-port0`. 4800 baud, 8 data bits, no parity, 2 stop bits, **DTR held low** (it does not answer with DTR high), RTS/CTS either way. Radio menu: CAT RATE 4800, CAT TOT 100, CAT RTS disable. `ID;` answers `ID0244;`.
- Mixer (per session): `amixer -c Device sset "Auto Gain Control" off; amixer -c Device sset Mic capture 12 cap; amixer -c Device sset Mic playback 0 mute`. Speaker (transmit level) not yet set.
- Receive audio, squelch open, no signal: hiss about -29 dBFS rms, -17 dBFS peak at capture 12 (0 dB). AGC on clipped it to full scale.

## Winchester (WIN)

- Host: `ssh gb7win` (`pi@10.0.108.99`, dedicated key; internet 10/1 Mbit/s, keep transfers small). Debian 12 arm64, 8 GB, NVMe.
- Radio: Alinco on 6 m. Control interfaces: MCP2221 `gb7win-6m` (this trial) and `gb7win-2m-ext` (not ours: never touch).
- Sound card: CM108 (card `Device`), `/dev/hidraw2`.
- Mixer (stored with `alsactl store`): AGC off, Mic capture 0 (-12 dB, since 2026-12-02: the receive audio came up about 25 dB after the site visit; was 12, 0 dB), Mic playback muted (it was at full volume, which fed received audio straight to the transmit output), Speaker 37 (100%, transmit level not yet set).
- Receive audio, no signal: hiss about -33 dBFS rms.
- Other services on the box (mosquitto, nginx, temps, watchdog) are left alone.

## Independent receiver

Wessex WebSDR, http://wessex.hopto.org:8070/ (6 m). Hears Winchester; may hear Reading. Recorder: `tools/websdr/websdr_rec.py` (one audio and one waterfall connection; 8 kHz demodulated audio, no IQ; first-sample times to about 0.1 s; waterfall rows at 15.625 Hz per pixel covering 16 kHz around the tuned frequency). Its audio response is flat within about 1.1 dB from 200 to 4000 Hz, so Winchester's transmit filter can be read from it directly up to 4 kHz.

## Second independent receiver

The Reading Amateur Radio Club OpenWebRX+ receiver, https://sdr.radarc.org/ (50.660 MHz, NFM), across town from RDG: it hears RDG's transmissions (Tom, 2026-12-01) where WIN and the Wessex WebSDR do not. Use it for RDG's transmit response and as a record of RDG's side.

## Receive audio response (from the hiss, level relative to 1 kHz)

| Hz | 200 | 300 | 500 | 1000 | 1500 | 2000 | 2500 | 3000 | 3500 | 4000 | 5000 | 6000 | 8000 | 10000 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| RDG | -41 | -11 | -3 | 0 | +1 | +2 | -7 | -32 | -46 | -48 | -50 | -47 | -60 | -54 |
| WIN | +6 | +5 | +4 | 0 | -3 | -7 | -10 | -13 | -16 | -19 | -23 | -28 | -38 | -48 |

RDG passes about 300 to 2600 Hz with steep edges. WIN slopes down about 6 dB an octave. Neither passes hiss above 10 kHz, so the modem's carrier sense from the audio does not work at either end; detection (and, at RDG, CAT) are what is left. The modem adapting to this is pdn-soundmodem#886 (lane A item 3).

## pdn-ofdm on the trial Pis

Built on precision3660-wsl from pdn-soundmodem main at `a24b23ed` ("Move to library 0.3.13", M0LTE.OfdmFm 0.3.13):

```sh
dotnet publish tools/Packet.SoundModem.OfdmFmTool -c Release -r linux-arm64 --self-contained true -p:PublishReadyToRun=true
```

The publish was packed once as `pdn-ofdm-0.3.13-a24b23ed-linux-arm64.tar.gz` (41,832,787 bytes, sha256 `2be898768c7db270e21ef5227d44ebde873844489bb669f46acd7c8162fd1993`) and copied once to each Pi.

Both ends are installed the same way:

- `/opt/pdn-ofdm/` holds the published files and a `BUILD.txt` naming the source commit, the library version and the publish command.
- `/usr/local/bin/pdn-ofdm` is a symlink to `/opt/pdn-ofdm/pdn-ofdm`.
- `pdn-ofdm --version` prints `pdn-ofdm 0.0.0-dev, M0LTE.OfdmFm 0.3.13` on both. The tool's own version is the repository default; `BUILD.txt` is what names the build.

To update it, publish again from the commit wanted, make the tarball, copy it to the Pi once, then:

```sh
sudo mkdir /opt/pdn-ofdm.new
sudo tar -xzf pdn-ofdm-<version>-<commit>-linux-arm64.tar.gz -C /opt/pdn-ofdm.new
sudo mv /opt/pdn-ofdm /opt/pdn-ofdm.old
sudo mv /opt/pdn-ofdm.new /opt/pdn-ofdm
sudo rm -rf /opt/pdn-ofdm.old
```

The symlink stays as it is. Nothing else on either Pi was changed.

### Moving to the package (not done yet)

`pdn-ofdm` is being packaged as a .deb for arm64 and amd64, built on a release tag and published beside `pdn-soundmodem` in the packet-net apt repository. Releases are Tom's. Until a release carries `pdn-ofdm_<version>_arm64.deb`, the tarball procedure above still applies.

When it does, each Pi moves to apt in one pass. The package installs `/usr/bin/pdn-ofdm` as a symlink into `/usr/lib/pdn-ofdm/`, so the old manual install has to go first: `/usr/local/bin` comes before `/usr/bin` in PATH, and the old symlink would keep the tarball's binary in front of the package's.

On each Pi, once:

```sh
sudo rm /usr/local/bin/pdn-ofdm
sudo rm -rf /opt/pdn-ofdm
```

Then the repository, if the Pi does not already have it for pdn-soundmodem:

```sh
curl -fsSL https://packet-net.github.io/apt/pubkey.asc | sudo gpg --dearmor -o /usr/share/keyrings/packet-net.gpg
echo "deb [signed-by=/usr/share/keyrings/packet-net.gpg] https://packet-net.github.io/apt ./" | sudo tee /etc/apt/sources.list.d/packet-net.list
sudo apt update
sudo apt install pdn-ofdm
```

`command -v pdn-ofdm` should then print `/usr/bin/pdn-ofdm`, and `pdn-ofdm --version` should print the tool version and the library version, the same library `/usr/lib/pdn-ofdm/BUILD.txt` names. From then on `sudo apt update && sudo apt upgrade` updates it with everything else.

The package has no service, no config file and no system user, so the command lines below and the PTT forcing do not change; only the path does. Nothing has been installed on either Pi from the package yet.

### Receive-only check

Before and after each run the PTT line was forced low with the CM108 HID report for GPIO3: `python3 -c "open('/dev/hidrawN','wb',buffering=0).write(bytes([0,0,0,4,0]))"` with N = 0 at Reading, 2 at Winchester. No command used `--ptt`, so the tool opened no PTT and the channel refused every transmission.

| | Reading | Winchester |
|---|---|---|
| command | `pdn-ofdm listen --device plughw:CARD=Device,DEV=0 --call M0LTE-1 --detail --record /var/tmp/pdn-ofdm/rdg-rx.wav` | the same with `--call GB7WIN-1` and `/var/tmp/pdn-ofdm/win-rx.wav` |
| card opened | `plughw:CARD=Device,DEV=0`, 48 kHz, AGC off | same |
| run | 2 min 4 s | 2 min 4 s |
| occupancy | 0% busy, 0% own, 0% others, 0% unreadable | same |
| recorded audio | -71.7 dBFS rms, -56.9 dBFS peak | -33.0 dBFS rms, -22.0 dBFS peak |

Neither log has a hiss-floor line. The station reads its floor from 10 to 16 kHz; measured from the first 20 s of each recording, that band carries -84.2 dBFS rms at Reading and -85.2 dBFS rms at Winchester. The library trusts a floor only at -46 dBFS or above, so no floor is announced and the audio carrier sense does not run at either end. That is what the measured receive curves predicted. The detector still printed occasional `Channel busy: a signal is being checked` and `Nothing came of the signal checked` lines from noise; none was a burst.

Reading's recording is 43 dB below the -29 dBFS hiss in the notes above, with Mic capture at 12 (0 dB, on), Mic playback off and AGC off. That was the FT-450D being off: it was powered on at 22:45 UTC the same evening (see the log) and the item 6 check read -28.7 dBFS, matching its notes. Winchester's -33 dBFS matches its notes.

Recordings and logs are at `/var/tmp/pdn-ofdm/{rdg,win}-rx.{wav,log}` (12 MB each, 48 kHz mono).

### Build of 2026-12-02 with `--level` (library 0.3.15)

Built from pdn-soundmodem branch `lane-a/item11-level` at `519e249c` (PR #997), library M0LTE.OfdmFm 0.3.15, on precision3660-wsl with the same publish command. The publish was packed once as `pdn-ofdm-0.3.15-519e249c-linux-arm64.tar.gz` (41,843,007 bytes, sha256 `f84c814684f90ffe515472246164119bd5f126a9c4898eca400e0966bef1aed0`) and copied once to each Pi; both were installed by the update procedure above. `pdn-ofdm --version` prints `pdn-ofdm 0.0.0-dev, M0LTE.OfdmFm 0.3.15` at both ends, and `--help` has the new `--level DB` line. On the installed binary at Reading, `--level 1` is refused with "would take the modem's 0.95 peak over full scale; the most is +0.4 dB" and `--level -61` with "held to -60 dB or more", both exit 2.

Receive-only check: 95 s of `listen` at each end, no `--ptt`, the PTT line forced low before and after, nothing keyed, occupancy 0% throughout. Reading's recording is -28.6 dBFS rms and -16.1 dBFS peak, the same as the item 6 check. Winchester's is -7.8 dBFS rms and 0.0 peak: it clips, 25 dB hotter than the -33.1 of the item 6 check, and the log now announces a hiss floor of -21 dBFS, so the audio carrier sense runs there where it did not before. Nothing at Winchester was changed for this build, so the receive path's level has moved since item 6; the level pot at maximum is the obvious candidate. The build is not the cause, but Winchester's next receive run should have its capture level brought down. The `--level` start-up line prints only when the tool can transmit, so a receive-only run does not show it; the unit tests cover the scaling.

### Build of 2026-12-04 (library 0.5.5)

Built from pdn-soundmodem main `e942c9f2` ("Move to library 0.5.5", PR #1007, M0LTE.OfdmFm 0.5.5) on the grid box with the same publish command. The publish was packed once as `pdn-ofdm-0.5.5-e942c9f2-linux-arm64.tar.gz` (41,945,899 bytes, sha256 `29d36b6f6f84359cddf86d0cd585c1cd4315f08b43dc635a60188acabccbc28d`) and copied once to each Pi; both were installed by the update procedure above. `pdn-ofdm --version` prints `pdn-ofdm 0.0.0-dev, M0LTE.OfdmFm 0.5.5` at both ends, and `BUILD.txt` names the commit and library. Before installing, the tool classes (190), station classes (146) and `RealTimeGuardTests` (42) passed against the published package on the grid box, one process each.

0.5.5 makes a learned band edge narrow only when two measured bursts at least 2 s apart agree, so one fade or interferer no longer narrows the band for the session. There is no API or on-air change.

Receive-only check: 19 s of `listen` at each end with `--detail`, no `--ptt`, the PTT line forced low with the GPIO3 report before and after, nothing keyed, occupancy 0% throughout. Reading's log showed two noise "signal is being checked" lines with nothing under them; Winchester announced a hiss floor of -33 dBFS at the top of the band, so audio carrier sense runs there.

### Commands that can key the transmitter

`send`, `ping`, `call` and `answer` always transmit and refuse without `--ptt`. `listen --ptt` answers pings. `listen` without `--ptt` is receive-only: the tool never opens a PTT and the channel refuses every transmission. `--txdelay` only sets silence before a burst when transmitting. `--carrier tait:DEVICE` asks a Tait's control port for carrier changes and sends nothing else; it is not used here.

### The runs

No `--txdelay`: the host lead-in is the default 0, on top of the renderer's own 88 ms.

Ping, Reading to Winchester:

```sh
# Reading
pdn-ofdm ping --device plughw:CARD=Device,DEV=0 --ptt cm108:/dev/hidraw0:3 --call M0LTE-1 --to GB7WIN-1 --count 10 --size 32 --detail --record /var/tmp/pdn-ofdm/rdg-ping.wav

# Winchester
pdn-ofdm listen --device plughw:CARD=Device,DEV=0 --ptt cm108:/dev/hidraw2:3 --call GB7WIN-1 --detail --record /var/tmp/pdn-ofdm/win-ping.wav
```

AX.25, Winchester answering and Reading calling for 20,000 bytes:

```sh
# Winchester
pdn-ofdm answer --device plughw:CARD=Device,DEV=0 --ptt cm108:/dev/hidraw2:3 --call GB7WIN-1 --once --detail --record /var/tmp/pdn-ofdm/win-ax25.wav

# Reading
pdn-ofdm call --device plughw:CARD=Device,DEV=0 --ptt cm108:/dev/hidraw0:3 --call M0LTE-1 --to GB7WIN-1 --get 20000 --detail --record /var/tmp/pdn-ofdm/rdg-ax25.wav
```

Either end can take either role; the callsigns are the link addresses. `cm108:/dev/hidrawN` alone means GPIO3, and `:3` is added to say so. The tool writes the five-byte C-Media report {report-id 0, 0, io-data, io-mask, 0} to hidraw, with mask 4 for GPIO3, and de-asserts the pin when it opens the device and when it exits. It can key a CM108 on GPIO3 as it stands; no change was needed.

### The rate ladder (item 6)

The tool was rebuilt from pdn-soundmodem branch `lane-a-formats` at `7433c022` (PR #994), library M0LTE.OfdmFm 0.3.14, on precision3660-wsl with the same publish command, and installed at both ends by the update procedure above (`BUILD.txt` names the branch, commit and library). `pdn-ofdm --version` prints `pdn-ofdm 0.0.0-dev, M0LTE.OfdmFm 0.3.14` on both.

The ladder is listed with:

```sh
pdn-ofdm formats --size 64
```

which prints every standard format, slowest first, with its number, band top, rate and the airtime of a 64-byte datagram, and ends:

```
A 2 kHz band (top 2000 Hz or lower) takes formats 160 to 255.
A 3 kHz band (top 3000 Hz or lower) takes formats 128 to 255.
```

The receiving end passes about 300 to 2600 Hz, so formats 160 to 255 (the 2 kHz band and below) are the ones it can hear; a 3 kHz format's top carriers sit in the roll-off above 2600 Hz.

One rung at a time, Winchester transmitting and Reading listening, no `--txdelay`:

```sh
# Reading
pdn-ofdm listen --device plughw:CARD=Device,DEV=0 --call M0LTE-1 --detail --record /var/tmp/pdn-ofdm/rdg-ladder.wav

# Winchester, once per rung, N from the listing
pdn-ofdm send --device plughw:CARD=Device,DEV=0 --ptt cm108:/dev/hidraw2:3 --call GB7WIN-1 --to M0LTE-1 --format N --detail --record /var/tmp/pdn-ofdm/win-ladder-N.wav "ladder N"
```

`send --format N` puts the datagram in format N whatever the link knows. With no reports coming back the address is not located, so the burst goes to everyone with a For item naming M0LTE-1; Reading's station decodes it like any other and prints the datagram. A number outside 0 to 255 is refused. The identification before it is unchanged and goes at the first-contact format.

Receive-only check at both ends for this build: `--version`, the formats listing, and 90 s of `listen` with recording, no `--ptt`, the PTT line forced low with the GPIO3 report before and after. Occupancy was 0% throughout and nothing was transmitted. Reading's recording was -28.7 dBFS rms and Winchester's -33.1; the 10 to 16 kHz band is still -81.5 and -85.5 dBFS, so no hiss floor is announced and audio carrier sense still does not run at either end.

## Analysis of 2026-11-30

The recordings were replayed offline on precision3660-wsl through the library's `BenchRecording` (`SM_BENCH_WAV`, library 0.3.14); the WebSDR sweep was measured on the supervising machine. Nothing was transmitted and neither Pi was changed. Reading's ladder recording is 1193 s; its WAV header had not been finalised when it was copied (the listener was still running), so the copy's header was repaired before replay. The audio is intact.

### Winchester's transmit response

The WebSDR sweep recording (`websdr_20261129T190208Z_50.660MHz_FM.wav`) holds two key-ups, 19:02:13-19:02:38 and 19:02:54-19:03:18 UTC, five log sweeps each from about 160 to 4000 Hz. Ten sweeps were folded; each frequency's level is the median, relative to 1 kHz, with the analysis's own chirp bias removed by running a synthetic sweep of the same law through the same process:

| Hz | 200 | 300 | 500 | 1000 | 1500 | 2000 | 2500 | 3000 | 3500 | 4000 |
|---|---|---|---|---|---|---|---|---|---|---|
| WIN TX | +1.7 | +1.1 | +0.7 | 0 | -0.5 | -0.3 | -0.6 | -1.0 | -2.0 | -2.0 |

The sweep is 16 dB above the local noise at 1 kHz and 11 to 13 dB at 3 to 4 kHz, and the ten sweeps agree within 0.1 to 0.4 dB at each frequency. The WebSDR's audio response is flat within 1.1 dB to 4 kHz, so the row is Winchester's transmit response up to 4 kHz: flat to 2 kHz, 1 dB down at 3 kHz and 2 dB at 4 kHz. The uncertainty is about 1 dB to 2.5 kHz and 2 dB at 3.5 to 4 kHz. The under-deviation seen at the WebSDR is a level matter, not a filter one. The transmitter's spectrum is the same for every ladder format: the WebSDR's 0.25 to 2 kHz buckets for 174, 175, 176 and 180 agree within about 3 dB.

### The ladder replay

All 17 bursts in `rdg-ladder.wav` (16 datagrams and one identification) were found and their headers read. Eleven datagrams decoded; the five failures were both 176s, both 180s and the second 175. The send order was 160, 164, 168, 172, 176, 180, 174, 175, not ladder order. The replay is `/home/tf/trialtx-7/ladder/rdg-ladder.busy.txt` (stock diagnostic) and `rdg-ladder.wav.calls.txt` (per-carrier qualities) on precision3660-wsl. The per-carrier figures come from a local harness that plays the same recording through a `Station` and reads each burst's quality from the adaptation hook; it is not checked in.

| format | kbit/s | decoded | signal dB | margin dB | 0.5-1 kHz | 1-1.5 kHz | 1.5-2 kHz | recommended after |
|---|---|---|---|---|---|---|---|---|
| 160 | 0.35 | 2/2 | 4.1 to 4.4 | 14.2 to 14.4 | -4.6 | -8.9 | -11.2 | 209 |
| 164 | 0.57 | 2/2 | 4.6 to 5.0 | 11.1 to 11.7 | -3.9 | -8.6 | -10.9 | 209/210 |
| 168 | 0.94 | 2/2 | 4.3 to 4.5 | 8.8 to 9.1 | -4.8 | -8.2 | -11.2 | 209 |
| 172 | 1.55 | 2/2 | 4.6 to 5.2 | 5.8 to 6.2 | -3.8 | -8.2 | -10.9 | 209/210 |
| 174 | 1.98 | 2/2 | 4.6 to 4.8 | 3.8 to 4.2 | -4.1 | -8.0 | -11.5 | 209/210 |
| 175 | 2.24 | 1/2 | 5.3 / -2.2* | 3.1 / -2.3* | -4.3 / -10.6* | -7.9 / -14.2* | -9.9 / -14.6* | 210 / 235 |
| 176 | 2.54 | 0/2 | -2.4 to -2.8* | -3.8 to -4.2* | -10.7* | -13.4* | -15.8* | 198 |
| 180 | 4.17 | 0/2 | -1.9 to -2.1* | -6.9 to -7.0* | -10.1* | -11.8* | -16.2* | 199/236 |
| 192 (ID) | 0.25 | 1/1 | 7.2 | 16.9 | -4.5 | -8.6 | -11.7 | 209 |

`*` measured from the opening only, which reads 4 to 5 dB low (below).

The ceiling is 174 (1.98 kbit/s). 175 (2.24) is marginal: one try decoded with 3.1 dB margin, the other failed. 176 (2.54) failed both, its opening-only margin -3.8 to -4.2 dB; 180 (4.17, 16-QAM) failed both at -6.9 to -7.0 dB. This is not the detector or the opening being missed: every burst was found and every header read. It is not the transmitter either: at the WebSDR every ladder burst is -17.5 to -17.7 dB rms against a quieted noise of about -24.5 dB, and the 0.25 to 2 kHz spectrum of 174, 175, 176 and 180 agrees within about 3 dB.

The 2 kHz top is not the filter edge. Reading's receive response is flat to 2 kHz (+2 dB at 2 kHz in the hiss table), and Winchester's transmit response is flat to 2 kHz (above). What the per-carrier quality shows is a path tilt: on every burst the 0.5 to 1 kHz carriers are about -4 dB, 1 to 1.5 kHz about -8 dB and 1.5 to 2 kHz about -11 dB, a 7 to 8 dB slope. The 1.5 kHz band avoids the weakest quarter, and that is why the library's own recommendation after the 174 successes is 209/210 (1.5 kHz, 2.09/2.37 kbit/s). On the same 174 burst the margin is 4.2 dB for 174 and 4.7 dB for 209; on the 175 success it is 3.1 for 175 and 4.4 for 209. The 1.5 kHz band is worth about 1 dB at the same rate, and the library's recommendation moves to 2.09-2.37 kbit/s; the 209/210 rungs were not tested on air. The 3 kHz band would not help: on the failed bursts 139 (2.13 kbit/s, 3 kHz) is 0.5 to 1.9 dB worse than 209, Reading is 7 dB down at 2.5 kHz and 32 dB down at 3 kHz, and the 3 kHz opening is one training symbol, inside the ramp below.

The one surprise is the opening measurement. On every burst that decoded, the same capture's opening-only quality is 3.0 to 6.1 dB below its payload quality (2 kHz openings 4.3 to 6.1 dB, the 1.5 kHz opening 3.0 dB). The cause is Reading's receive audio: the first four symbols of every burst are ramped, symbol rms about -40, -39, -37 and -34.5 dB against a steady -33.5 dB. The 2 kHz opening is five symbols and averages the ramp; the 1.5 kHz opening is nine, so it is less affected. For the 2 kHz formats the payload starts at symbol five, at full level, so this is not why the payloads fail: a clean-burst bench with the measured ramp (32 seeds) puts the 50% decode point at about 3.0/3.7/4.7 dB for 174/175/176 without the ramp and 3.3/3.9/5.0 with it, about 0.3 dB. The formats are 1 to 1.7 dB apart; the failing ones are 1 to 2 dB short of what their formats need, plain SNR at the coding threshold, with the path tilt deciding the 1.5 kHz band.

The ramp does break the failure response. A failed burst's signal and margin are measured from the ramped opening, so they read 4 to 5 dB low, and the 3 dB CoarseDb deduction makes the estimate 7 to 8 dB below the payload. One failed 176 turns the recommendation into 198 (0.54 kbit/s), one failed 175 into 235 (0.60), although 174 was decoding with 3.8 to 4.2 dB margin seconds earlier. Issue #995 records this; the suggested fix is to measure the opening from the header symbols (past the ramp) or not to apply the coarse deduction to a short opening.

The first one-way recording is the control: 10 of 10 datagrams at 192 (0.25 kbit/s) decoded, signal 7.0 to 7.6 dB, margin 16.6 to 17.3 dB. The first-contact format is safe on this path.

What the modem should take from this: (1) at a given rate the 1.5 kHz band is worth about 1 dB on this path, and the 2 kHz band's top 500 Hz should be avoided when a 1.5 kHz rung can carry the rate; (2) an opening-only measurement of a failed burst is not a path measurement on a receiver that ramps, and the header symbols, not the training symbols, are the ones past the attack; (3) the 3 kHz band is unusable while Reading's receive filter stops at about 2.6 kHz, which the band learning (#886) should record; (4) the 2 kHz opening's three training symbols are all inside the ramp, so its channel estimate is made from low symbols; a longer training, or an estimate that includes the header, would make it less dependent on the receiver's attack.

## Analysis of 2026-12-02

GB7WIN-1 sent the 2 kHz-band ladder at 08:49 to 08:55 UTC on 2026-12-02 (`send --format N`, formats 160, 164, 168, 172, 176, 180, 184, 188 and 191, two sends each, text "radarc ladder format N try K") while the radarc OpenWebRX+ receiver's IQ was recorded. The record is a 520 s, 48 kHz complex WAV at 50.660 MHz with its index, S-meter and waterfall CSVs, and WIN's send log and send times, all kept on the supervising machine under `/home/tf/trial-recordings/2026-12-02-ladder-radarc/`. Nothing was transmitted for this analysis and neither Pi was changed.

The IQ was demodulated offline with openwebrx-client's flat discriminator (`FmFlatDemodulator`, the `--demod fm-flat` path: phase difference only, full scale 24 kHz so one unit is 24 kHz of deviation, no de-emphasis, filter, limiter, AGC or DC block), giving 48 kHz mono audio. That audio was replayed through the library's `BenchRecording` on precision3660-wsl (library 0.3.15). The bursts were found from the audio, not from the send times: all 18 data bursts and the identification were found, and every one of their headers read. The replay saw 106 candidates and 95 header reads in all.

| format | kbit/s | decoded | signal dB | margin dB | recommended after |
|---|---|---|---|---|---|
| 160 | 0.35 | 2/2 | 22.1 to 23.0 | 31.1 to 33.0 | 49 / 84 |
| 164 | 0.57 | 2/2 | 21.6 to 22.4 | 27.3 to 28.1 | 84 |
| 168 | 0.94 | 2/2 | 21.3 to 21.8 | 25.2 to 25.6 | 49 / 83 |
| 172 | 1.55 | 2/2 | 21.3 | 22.0 | 49 / 83 |
| 176 | 2.54 | 2/2 | 21.0 to 21.5 | 17.5 to 18.1 | 49 |
| 180 | 4.17 | 2/2 | 21.0 to 21.5 | 14.1 to 14.5 | 49 |
| 184 | 6.84 | 2/2 | 18.2 to 18.3 | 5.6 to 5.8 | 49 / 84 |
| 188 | 11.22 | 0/2 | 15.5 to 16.2* | -3.6 to -3.0* | 83 |
| 191 | 16.28 | 0/2 | 16.0 to 16.3* | -12.8 to -12.0* | 49 |

`*` measured from the opening only. The margin is the burst's own: how many decibels its measured quality could fall before its format no longer holds, from the library's `MarginDb` with the burst's footing. The last column is the format the receiver recommended after that burst: 49, 83 and 84 are 6.5 kHz at 10.0 kbit/s, 5 kHz at 9.8 and 5 kHz at 11.1.

The ceiling is format 184 (6.84 kbit/s), decoded twice with 5.6 to 5.8 dB in hand. Format 188 (11.22 kbit/s) failed both sends with a margin of -3.0 to -3.6 dB, and 191 (16.28) failed both at -12 to -13 dB. This is plain SNR at the coding threshold: every burst was found and every header read, so neither detection nor the opening is the limit, and the per-carrier quality falls by about 4 to 7 dB across the 2 kHz band, a little less than Reading's 7 to 8 dB tilt.

Compared with the same ladder received by Reading on 2026-11-30 (the log entry above and the analysis branch `lane-a-trial-analysis`): the 2 kHz rungs 160, 164, 168 and 172 decoded 2/2 at both ends; 176 (2.54) and 180 (4.17) failed 0/2 at Reading and decoded 2/2 at radarc; 184 (6.84) was not sent at Reading and decoded 2/2 here. The signal is 18 to 23 dB on the decoded rungs against Reading's 4 to 5 dB, about 15 dB more. At 176 the margin is +17.5 to +18.1 dB here against Reading's -3.8 to -4.2 dB from the opening; at 180 it is +14.1 to +14.5 against -6.9 to -7.0. The ceiling is 6.84 kbit/s against 1.98, about 3.5 times, or ten rungs up a ladder whose steps are 13 percent.

That gain is the path and the receiver, not the waveform. Reading's antenna is at about 3:1 SWR and its FT-450D audio stops at about 2.6 kHz; radarc is across town on a better path and its IQ is tapped before any audio filter. The ladder only tested the 2 kHz band, so Reading's 2.6 kHz cut is not what separates the two results. The receiver's own recommendation after every rung is a wider format, 49 (6.5 kHz, 10.0 kbit/s) or 84 (5 kHz, 11.1 kbit/s), faster than the proven 6.84 kbit/s; that is extrapolated above 2 kHz from bursts that did not reach there, and WIN is under-deviated (0.86 kHz peak at full drive), so it is not evidence that those bands work. The measured ceiling is 184 until a wide-band rung is sent.

The replay also found a tool fault. `pdn-ofdm listen --device pipe:FILE,/dev/null,48000` aborted within a second on this audio with `System.ArithmeticException: Function does not accept floating point Not-a-Number values` at `Math.Sign` in `FmShapeBusyDetector.Block()`. A `pipe:` input is raw 32-bit float samples and the file was a 16-bit WAV, so the bytes read as samples held 1.8 million NaN bit patterns; the spectrum, level and shape were NaN and the warm-up took the NaN into its reference. The detector now declines a block whose shape or level is not finite, as it already declined digital silence (packet-net/pdn-soundmodem#996). A raw float copy of the demodulated audio then replays through the tool correctly. A regular file stands in for the capture FIFO at its own pace and holds silence after its end, as a capture device does, so the run is stopped by the operator.

## Analysis of the 2026-12-02 13:54 ladder

After the WIN level pot went to maximum, GB7WIN-1 sent the three-band ladder twice per rung between 13:54 and 14:02 UTC and the radarc OpenWebRX+ receiver's IQ recorded it (the full-power run; the 5 W run is compared below). The IQ was demodulated with openwebrx-client's flat discriminator (phase difference only, full scale 24 kHz, no de-emphasis, filter, limiter, AGC or DC block) and replayed through the library's `BurstFinder`, `HeaderReader` and `TrackedReceiver` (0.3.15). All 18 data bursts and the identification were found and every header read; nothing was transmitted and neither Pi was changed. The replay tool and the receive-chain checks are `tools/iqchain.py` here and `tools/ladder-replay/` in this repository.

The per-carrier quality is the receiver's measured signal-to-noise ratio on each of the format's carriers, in dB; the required column is the per-carrier SNR at which the library's GMI sum equals the format's information bits on a flat channel; the margin is `StandardFormats.MarginDb`, how many decibels the quality could fall before the format no longer holds. Bottom, middle and top are the medians of the first, second and last third of the format's carriers. Each row is the range over the two sends.

| format | kbit/s | decoded | per-carrier SNR, dB | required, dB | margin, dB | bottom / middle / top, dB |
|---|---|---|---|---|---|---|
| 180 | 4.17 | 2/2 | 34.1 to 35.3 | 7.0 | +26.7 to +27.5 | 34 / 34 / 33 |
| 184 | 6.84 | 2/2 | 31.6 to 32.0 | 12.6 | +18.3 to +18.8 | 32 / 32 / 29 |
| 186 | 8.76 | 2/2 | 28.6 to 29.8 | 16.5 | +11.6 to +12.5 | 30 / 29 / 26 |
| 188 | 11.22 | 2/2 | 28.5 to 29.1 | 21.1 | +6.9 to +7.3 | 30 / 29 / 26 |
| 189 | 12.70 | 1/2 | 29.3 to 29.4 | 23.5 | +5.0 | 31 / 30 / 25 |
| 190 | 14.38 | 0/2 | 28.2 to 29.1 | 26.3 | +1.6 to +1.9 | 31 / 29 / 25 |
| 191 | 16.28 | 0/2 | 28.7 to 30.2 | 29.9 | -1.9 to -1.2 | 32 / 29 / 26 |
| 118 | 11.23 | 2/2 | 26.7 to 26.8 | 9.7 | +14.5 to +14.8 | 29 / 25 / 21 |
| 120 | 14.39 | 2/2 | 26.2 to 26.9 | 12.6 | +11.7 to +12.2 | 29 / 25 / 20 |
| 122 | 18.43 | 2/2 | 23.2 to 23.8 | 16.5 | +4.8 to +5.3 | 26 / 21 / 17 |
| 124 | 23.62 | 0/2 | 19.4 to 19.7 | 21.1 | -2.5 to -2.0 | 22 / 19 / 16 |
| 126 | 30.25 | 0/2 | 19.8 to 20.1 | 26.3 | -7.0 to -6.9 | 22 / 20 / 17 |
| 84 | 11.09 | 2/2 | 27.2 to 28.1 | 7.0 | +17.8 to +18.1 | 30 / 24 / 20 |
| 87 | 16.09 | 2/2 | 24.3 to 24.6 | 11.2 | +10.8 to +11.1 | 27 / 21 / 17 |
| 90 | 23.33 | 0/2 | 19.6 to 19.7 | 16.5 | +2.2 | 22 / 18 / 16 |
| 93 | 33.82 | 0/2 | 19.1 to 19.8 | 23.5 | -5.3 to -5.2 | 22 / 19 / 15 |

The ceiling is set by plain SNR, not by detection, distortion or timing. Every burst was found and every header read; none was flagged sudden, so nothing came on top of one. The last rung that decoded, 122 (18.4 kbit/s), had 4.8 to 5.3 dB in hand, and the one decoding 189 had 5.0; the first failures were 190 at 1.6 to 1.9 dB and 90 at 2.2 dB. The boundary is not sharp (a 5 W 186 decoded at 1.7 dB and one full-power 189 failed at 5.0), so the library's zero is about 2 to 3 dB optimistic for these 4-symbol bursts; call the working threshold 2 to 5 dB. On that basis 190 and 90 are 3 to 4 dB short and 124 about 7 dB short.

The shortfall is not even across the band. Every rung is a smooth tilt: the top of the band is 2 to 11 dB below the bottom, and the wide bands are the worst. On 122 the bottom third is 26 dB, the middle 21 and the top 17; on 90 it is 22, 18 and 16; on 124, 22, 19 and 16. On the 5 kHz band the carrier at 4.9 kHz is 12.8 dB below the peak at 0.9 kHz, about a sixth of that the transmitter's response (-2.0 dB at 5 kHz) and the rest the discriminator's noise rising with frequency. After a smooth trend is removed the per-carrier values scatter by 0.3 to 2.3 dB and are uncorrelated between the two sends of the same rung (correlation -0.1 to 0.5), so there is no fixed comb, notch or spur in the path; there is no in-band spur in the no-signal IQ either (the only narrow peaks are at -6.9 and -6.3 kHz, outside every band).

The failing rungs are not clipping or timing. The 190, 90 and 124 bursts are drive 0: the renderer clips 0 to 7 samples of them, and their crest factor is 10.9 to 12.4 dB. The two 189 sends straddle the threshold, and the two 90s and the two 190s both fail, so it is a level, not a one-off timing slip. There is no sign of the third-order pattern a limiter makes; the tilt is smooth and the scatter is random.

The receive chain is not what sets the level. The IQ arrives as raw complex 16-bit at 48 kHz after the server's complex AGC: the IMA ADPCM recurrence dies within 1 to 6 samples at every offset tried, so the server is sending uncompressed IQ, not the client's ADPCM default. One 16-bit LSB is -90.3 dBFS and the no-signal noise is -10.5 dBFS rms (peak -0.95), so the conversion is 80 dB below the noise and the AGC's normalisation is transparent to phase. The noise during a strong carrier is the path's: comparing the 5 W run with the full-power one on the same rungs, the in-band deviation is identical (the discriminator's 0.3 to 1.8 kHz power is the same), but the noise at 6 to 10 kHz is 5.7 to 7.6 dB higher and the per-carrier SNR is 5 to 12 dB lower (180 22.1 against 34.7, 184 21.0 against 31.8, 122 15.6 against 23.5, 90 12.0 against 19.7). The 5 W ceiling is 120 (14.4 kbit/s, 1 of 2) against 122 (18.4, 2 of 2): one rung, because the ladder is coarse, not because the path is irrelevant. So the "nearly the same ceiling" reading was the ladder's resolution; the 5 W path is 5 to 8 dB weaker and its ceiling is correspondingly lower. A different receiver might recover a few decibels if its own phase noise contributes, but the data does not show a fixed receiver floor at the full-power ceiling.

The transmit side is peak-normalised, not RMS-normalised. The renderer scales a burst to -12.8 dBFS rms at drive 0, or -6.8 dBFS at the +6 dB drive of the robust formats, and holds samples at the 0.95 peak limit. At the 5.2 kHz peak deviation measured for a -1 dBFS tone (5.85 kHz at full scale), a drive-0 burst is 1.34 kHz rms and 4.7 to 5.6 kHz peak; a +6 dB burst is 2.6 kHz rms with its peaks at the limit. The drive-0 formats crest at 10.9 to 12.4 dB and clip 0 to 7 samples; the +6 dB formats (180, 84, 192) clip 3.6 percent of their samples and the +3 dB ones 0.3 to 0.4 percent. The top rungs are therefore not under-driven in peak and not clipping, but they are 12.8 dB below full scale in rms: the peak headroom is used and the rms headroom is not. In FM the rms deviation is what buys SNR, so the only way to turn that into signal is to reduce the crest by clipping, which is what `--level` will sweep.

The plain verdict: the ladder stops where the per-carrier SNR at the top of the band meets the format's required SNR, about 3 to 4 dB short on the 2 kHz and 5 kHz rungs and 7 dB on 124. The limit is the path's signal-to-noise ratio shaped by the discriminator's rising noise (and the transmitter's roll-off above 4 kHz), not distortion, clipping, timing or the receiver's quantisation. The 4 kHz band is the best today (122, 18.4 kbit/s); more drive is the lever that would raise it, at the cost of a few percent clipping, and the 4 kHz 124 (23.6 kbit/s) is the next rung it might buy. More RF power would help but the radio is at its 20 W limit; a quieter path or a lower-phase-noise receiver could also help, by a few dB. Less drive would be worse. Nothing here is a fault, so no issue was filed.

## Log

- 2026-11-29: both ends checked receive-only. CAT working at RDG. AGC off both ends, WIN monitor path muted. No transmission yet.
- 2026-11-29 18:38-18:42 UTC: first transmissions, WIN only (GB7WIN, CM108 GPIO3 PTT, 10 s key-ups: 1 kHz tone, 150-5000 Hz sweep, Morse ID; drive -20, -12, -6, -3 dBFS). WebSDR: carrier about 12 dB over its noise (S-meter -85 to -73 dB), tone faint (24 to 30 dB over the audio noise at -12 to -3 dBFS drive), so WIN is under-deviated and weak at the WebSDR. RDG: nothing at all, S-meter 0 throughout and no quieting in the audio. RDG cannot key yet: /dev/hidraw0 is root-only and sudo needs a password.
- 2026-11-30: pdn-ofdm installed on both Pis from main a24b23ed (library 0.3.13), receive-only check at both ends, no transmission. RDG /dev/hidraw0 is now writable by the audio group and sudo is passwordless. RDG's receive audio is 43 dB below its notes; see above.
- 2026-11-30 22:45-22:49 UTC: first modem traffic, one way WIN to RDG. FT-450D had been off (CAT answered `PS0;`); powered on over CAT with `PS1;` twice (first wakes it). GB7WIN-1 ran `pdn-ofdm send` ten times (each a cold start: identification, Morse ID, one 26 or 27 byte datagram at the first-contact format, 0.25 kbit/s, 2.07 s on air), 12 s apart. M0LTE-1 `pdn-ofdm listen`, receive only: identification heard, **10 of 10 datagrams received**, signal 7 to 8 dB; the receiver's estimate put the path good for 2.09 kbit/s. Logs and recordings: `/var/tmp/pdn-ofdm/{rdg,win}-1way.*` on the Pis; WebSDR copy on the supervising machine under `/tmp/trialtx/websdr-1way`.
- 2026-11-30 23:41 UTC: item 6 build installed on both Pis (branch lane-a-formats 7433c022, library 0.3.14), receive-only check at both ends, no transmission. RDG audio back at -28.7 dBFS with the FT-450D on; the formats listing and `send --format N` are ready for a one-way ladder.
- 2026-11-30 23:52-00:00 UTC: rate ladder by hand, WIN to RDG one way (`send --format N`, two datagrams per rung, each send a cold start with identification and Morse ID; RDG `listen` only). 2 kHz band: 160 (0.35 kbit/s) 2/2, 164 (0.57) 2/2, 168 (0.94) 2/2, 172 (1.55) 2/2, 174 (1.98) 2/2, 175 (2.24) 1/2, 176 (2.54) 0/2, 180 (4.17) 0/2. Signal 4 to 5 dB throughout (RDG antenna about 3:1 SWR). The ceiling is about 2 kbit/s on this path as it stands, which matches the receiver's own estimate on the first one-way run (good for 2.09 kbit/s). An earlier attempt at 23:3x sent the same ladder with RDG's listener not running (supervisor error); only the WebSDR recorded it.
- 2026-12-01 19:33 and 19:45 UTC: RDG transmitted CW ID (M0LTE) and 15 s of log sweeps 150 to 5000 Hz, CM108 GPIO3 PTT, Speaker 31 (-6 dB), file at -3 dBFS, ATU on. CAT during a test key-up: TX2 (transmitting), PC020 (20 W), RM6 008, RM5 107, RM4 173 (meter meanings unconfirmed). WIN heard nothing (hiss flat at -33 dBFS) and the WebSDR's meter did not move. The radarc OpenWebRX+ across town heard it. So RDG radiates, but RDG to WIN is far weaker than WIN to RDG.
- 2026-12-02 07:46-07:47 UTC: WIN transmitter characterised through the radarc OpenWebRX+ receiver's IQ (openwebrx-client `--mod iq`, 48 kHz, demodulated locally with a plain discriminator after a +/-9 kHz filter; no receiver de-emphasis, filter or AGC in the path). Two key-ups: log sweeps 150 to 8000 Hz at -12 and -6 dBFS, then 1 kHz tones stepping -24 to -1 dBFS, each with Morse ID; CM108 Speaker at 37 (0 dB, its maximum). Results: carrier about 8 dB over the IQ noise at radarc and 360 Hz above the receiver's tuning. **Transmit audio response** (sweep at -6 dBFS, relative to 1 kHz, from `tools/txchar/analyse.py` with the sweep located by correlation; a first hand analysis that day read the top end low and is superseded): +1.5 dB at 200 Hz, flat within 0.7 dB from 300 Hz to 3.5 kHz (no pre-emphasis), -1.3 dB at 4 kHz, -2.0 at 5 kHz, -2.9 at 6 kHz, -3.3 at 7 kHz, -3.9 at 8 kHz. **Deviation against drive** (1 kHz): -24 dBFS 62 Hz peak, -18 121, -12 244, -9 344, -6 487, -3 684, -1 859 Hz; each 3 dB step is +3 dB, so it is linear to full scale with no limiting or clipping (the 4 to 16 percent THD falls as the level rises, so it is noise, not distortion). Full sound-card drive gives only about 0.86 kHz peak deviation (modulation index 0.86 at 1 kHz). Procedure and scripts: `tools/txchar/README.md`. The interface pot at WIN can be turned up: about +9 dB would bring full drive to about 2.5 kHz peak; recheck distortion after.
- 2026-12-02 08:49-08:55 UTC: GB7WIN-1 sent the 2 kHz ladder for the radarc OpenWebRX+ receiver's IQ (`send --format N`, two sends per rung, formats 160 to 191). Offline decode of the IQ, through openwebrx-client's flat discriminator and the library replay: 160 to 184 decoded 2/2, 188 and 191 failed 0/2, ceiling 184 (6.84 kbit/s), signal 18 to 23 dB and margin 5.6 dB at the top rung. The same replay exposed the NaN crash of the tool on a WAV fed to `pipe:`, fixed in packet-net/pdn-soundmodem#996. See Analysis of 2026-12-02. Nothing was transmitted for the analysis and neither Pi was changed.
- 2026-12-02: both ends moved to 50.675 MHz FM (Tom). RDG retuned over CAT (`FA50675000;`, reads back FA50675000, MD04 = FM); WIN's Alinco retuned at the site. Baseline before the WIN level pot was touched, on 50.660 through radarc IQ: 882 Hz peak deviation at full drive (1 kHz, -1 dBFS), THD 3.9 percent, agreeing with the morning's 859 Hz. Pot-step script: `/home/tf/trial-recordings/2026-12-02-pot/step.sh` (supervising machine).
- 2026-12-02 13:4x-14:02 UTC, 50.675 MHz, WIN level pot at maximum (5.2 kHz peak at full drive): WIN to radarc ladders, two sends per rung, radarc IQ demodulated with a plain discriminator (+/-14 kHz) and decoded by `pdn-ofdm listen --device pipe:` on radio3. Full power (13:54-14:02): 2 kHz band 180 (4.17 kbit/s), 184 (6.84), 186 (8.76), 188 (11.22) 2/2, 189 (12.70) 1/2, 190 and 191 0/2; 4 kHz band 118 (11.23), 120 (14.39), 122 (18.43) 2/2, 124 (23.62) and 126 0/2; 5 kHz band 84 (11.09), 87 (16.09) 2/2, 90 and 93 0/2. **Best: format 122, 18.4 kbit/s**, against 6.84 kbit/s before the pot change. Signal reported 22 to 34 dB on decoded bursts. The 5 W run before it (13:43-13:52, WIN power had dropped after the 20 s blast) reached the same rungs except 87 (1/2) and 190 (1/2): power made little difference, so the limit may be the receiving chain (the web SDR's IQ path) rather than the path. Its early rungs overlap the full-power run in the recording and are not counted. Recordings: `/home/tf/trial-recordings/2026-12-02-ladder{2-maxpot,3-fullpower}/`.
- 2026-12-02 13:54-14:02 UTC analysis: the full-power ladder replayed through the library (all 18 data bursts and the identification found, every header read, per-carrier quality from `TrackedReceiver`). Ceiling 122 at 18.4 kbit/s 2/2 with 4.8 to 5.3 dB in hand; 189 1/2 at 5.0 dB; 190, 90 and 124 fail 3 to 7 dB short. The shortfall is a smooth tilt, the top of each band 2 to 11 dB below the bottom, not a fixed notch or a clipping pattern; the 5 W run has the same in-band deviation but 5.7 to 7.6 dB more out-of-band noise and 5 to 12 dB lower per-carrier SNR, so its one-rung-lower ceiling is the path, and the top rungs are peak-normalised and 12.8 dB below full scale in rms. Nothing transmitted; no PR. See Analysis of the 2026-12-02 13:54 ladder.
- 2026-12-02 15:45-15:49 UTC: item 11 build 0.3.15 installed on both Pis (branch lane-a/item11-level 519e249c, PR #997), receive-only check at both ends, nothing keyed. `--level` is in the help and both refusals work on the installed binary. Winchester's receive audio now clips at -7.8 dBFS rms and announces a -21 dBFS hiss floor, 25 dB hotter than the item 6 check; Reading is unchanged at -28.6. See the 0.3.15 build note.
- 2026-12-02 afternoon: at the end of the site visit WIN's receive audio was switched from the radio's filtered output to its flat (discriminator) output. Band noise, squelch open, no signal, level relative to 1 kHz (recordings `/home/tf/trial-recordings/win-{filteredrx-noise-20261129,flatrx-noise-20261202}.wav` on the supervising machine):

  | Hz | 200 | 500 | 1000 | 2000 | 3000 | 4000 | 6000 | 8000 | 10000 | 12000 | 16000 | 20000 |
  |---|---|---|---|---|---|---|---|---|---|---|---|---|
  | filtered (before) | +6 | +4 | 0 | -7 | -13 | -19 | -28 | -38 | -48 | -57 | -57 | -59 |
  | flat (now) | 0 | 0 | 0 | -1 | -3 | -4 | -7 | -10 | -13 | -16 | -21 | -26 |

  The flat output is level to 2 kHz and falls only gently (about -10 dB at 8 kHz, -21 at 16 kHz), where the filtered output fell about 6 dB an octave (de-emphasis) and was gone by 10 kHz. With no carrier the discriminator noise is flat rather than rising; it rises with frequency only once a carrier is present. The flat output is about 24 dB hotter at 1 kHz, so WIN's capture gain is now at its minimum (-12 dB): -19.9 dBFS rms, peaks about -12. The 10 to 16 kHz band now carries -34.6 dBFS rms, above the library's -46 dBFS minimum, so carrier sense from the hiss should now work at WIN (it never could before). WIN's receive passband is now wide, so the RDG to WIN direction can use wide formats once RDG's antenna allows.
- 2026-12-02 22:58 UTC: pdn-ofdm updated on both Pis to pdn-soundmodem main 10a7ce96 (the PTT safety fixes of #1000: PTT released first on every exit and on SIGHUP, a 30 s stuck-key-up cut-off, `--level` no longer scales the Morse ID; library 0.3.15). Installed as before under /opt/pdn-ofdm with BUILD.txt; receive-only check at both ends, PTT forced off before and after.
- 2026-12-04 14:40 UTC: pdn-ofdm updated on both Pis to pdn-soundmodem main e942c9f2 (library M0LTE.OfdmFm 0.5.5, PR #1007: a learned band edge narrows only when two measured bursts agree). Installed as before under /opt/pdn-ofdm with BUILD.txt; receive-only check at both ends, PTT forced off before and after, 0% occupancy, nothing keyed.
