# 6 m trial: Reading to Winchester

Both ends are dedicated to the trial; settings may be changed freely. Winchester may transmit as GB7WIN as the trial requires (Tom, 2026-11-29). Reading may transmit as M0LTE as the trial requires (Tom, 2026-11-29). Keep this file current as settings change.

## Reading (RDG)

- Host: `pi@radio3` (Pi, Debian 13 arm64). `sudo` needs a password, so mixer settings are set at the start of each session (not stored).
- Radio: Yaesu FT-450D, 50.660 MHz FM. Power limit 20 W (set on the radio; never change it).
- Sound card: CM108 ("USB Audio Device", ALSA card `Device`), `/dev/hidraw0`.
- CAT: CP2102 cable, `/dev/serial/by-id/usb-Silicon_Labs_CP2102_USB_to_UART_Bridge_Controller_0001-if00-port0`. 4800 baud, 8 data bits, no parity, 2 stop bits, **DTR held low** (it does not answer with DTR high), RTS/CTS either way. Radio menu: CAT RATE 4800, CAT TOT 100, CAT RTS disable. `ID;` answers `ID0244;`.
- Mixer (per session): `amixer -c Device sset "Auto Gain Control" off; amixer -c Device sset Mic capture 12 cap; amixer -c Device sset Mic playback 0 mute`. Speaker (transmit level) not yet set.
- Receive audio, squelch open, no signal: hiss about -29 dBFS rms, -17 dBFS peak at capture 12 (0 dB). AGC on clipped it to full scale.

## Winchester (WIN)

- Host: `ssh gb7win` (`pi@10.0.108.99`, dedicated key; internet 10/1 Mbit/s, keep transfers small). Debian 12 arm64, 8 GB, NVMe.
- Radio: Alinco on 6 m. Control interfaces: MCP2221 `gb7win-6m` (this trial) and `gb7win-2m-ext` (not ours: never touch).
- Sound card: CM108 (card `Device`), `/dev/hidraw2`.
- Mixer (stored with `alsactl store`): AGC off, Mic capture 12 (0 dB), Mic playback muted (it was at full volume, which fed received audio straight to the transmit output), Speaker 37 (100%, transmit level not yet set).
- Receive audio, no signal: hiss about -33 dBFS rms.
- Other services on the box (mosquitto, nginx, temps, watchdog) are left alone.

## Independent receiver

Wessex WebSDR, http://wessex.hopto.org:8070/ (6 m). Hears Winchester; may hear Reading. Recorder: `tools/websdr/websdr_rec.py` (one audio and one waterfall connection; 8 kHz demodulated audio, no IQ; first-sample times to about 0.1 s; waterfall rows at 15.625 Hz per pixel covering 16 kHz around the tuned frequency). Its audio response is flat within about 1.1 dB from 200 to 4000 Hz, so Winchester's transmit filter can be read from it directly up to 4 kHz.

## Receive audio response (from the hiss, level relative to 1 kHz)

| Hz | 200 | 300 | 500 | 1000 | 1500 | 2000 | 2500 | 3000 | 3500 | 4000 | 5000 | 6000 | 8000 | 10000 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| RDG | -41 | -11 | -3 | 0 | +1 | +2 | -7 | -32 | -46 | -48 | -50 | -47 | -60 | -54 |
| WIN | +6 | +5 | +4 | 0 | -3 | -7 | -10 | -13 | -16 | -19 | -23 | -28 | -38 | -48 |

RDG passes about 300 to 2600 Hz with steep edges. WIN slopes down about 6 dB an octave. Neither passes hiss above 10 kHz, so the modem's carrier sense from the audio does not work at either end; detection (and, at RDG, CAT) are what is left. The modem adapting to this is pdn-soundmodem#886 (lane A item 3).

## Log

- 2026-11-29: both ends checked receive-only. CAT working at RDG. AGC off both ends, WIN monitor path muted. No transmission yet.
- 2026-11-29 18:38-18:42 UTC: first transmissions, WIN only (GB7WIN, CM108 GPIO3 PTT, 10 s key-ups: 1 kHz tone, 150-5000 Hz sweep, Morse ID; drive -20, -12, -6, -3 dBFS). WebSDR: carrier about 12 dB over its noise (S-meter -85 to -73 dB), tone faint (24 to 30 dB over the audio noise at -12 to -3 dBFS drive), so WIN is under-deviated and weak at the WebSDR. RDG: nothing at all, S-meter 0 throughout and no quieting in the audio. RDG cannot key yet: /dev/hidraw0 is root-only and sudo needs a password.
