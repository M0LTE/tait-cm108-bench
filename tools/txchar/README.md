# Transmitter characterisation through a web SDR's IQ

Measures a station's transmit audio response (200 Hz to 8 kHz), its deviation against sound-card drive, the modulation index, and where distortion starts, using an OpenWebRX+ receiver that hears it (for the 6 m trial: https://sdr.radarc.org/, 50.660 MHz). The receiver's IQ is demodulated here with a plain discriminator, so its de-emphasis, audio filter and AGC are not in the result.

First used 2026-12-02 on GB7WIN; results in `TRIAL-6M.md`.

## What you need

- On the supervising machine: Python 3 with [openwebrx-client](https://github.com/M0LTE/openwebrx-client) (`pip install git+https://github.com/M0LTE/openwebrx-client`), for the recording.
- Somewhere with numpy for the analysis (studybox has it).
- On the transmitting Pi: `keyplay.py` from this directory, `aplay`, and write access to the CM108's hidraw device.
- The station must be cleared to transmit. Each key-up is under 20 s with a Morse ID at the start; leave at least 15 s between them.

## Steps

1. Make the test files for the transmitting station's callsign (sweeps at -12 and -6 dBFS; 1 kHz at -24, -18, -12, -9, -6, -3, -1 dBFS; plus a schedule):

   ```sh
   python3 gen.py GB7WIN /tmp/txc
   scp /tmp/txc/GB7WIN_sweeps.wav /tmp/txc/GB7WIN_tones.wav keyplay.py gb7win:/tmp/
   ```

2. Note the sound card's output level, and set it to what you want to measure (on the 2026-12-02 run: `amixer -c Device sset Speaker 37`, its maximum, 0 dB). Do not change it during the run.

3. Start the IQ recording, then wait about 10 s:

   ```sh
   openwebrx-rec https://sdr.radarc.org/ --freq 50.660M --mod iq --squelch off --duration 75 --out /tmp/txc/iq &
   ```

4. Transmit the two files, 15 s apart, and note the two `audio_start_utc` lines (the hidraw device and GPIO are the station's PTT: GB7WIN is `/dev/hidraw2` GPIO 3, Reading `/dev/hidraw0` GPIO 3):

   ```sh
   ssh gb7win 'python3 /tmp/keyplay.py /dev/hidraw2 3 plughw:CARD=Device /tmp/GB7WIN_sweeps.wav; sleep 15; python3 /tmp/keyplay.py /dev/hidraw2 3 plughw:CARD=Device /tmp/GB7WIN_tones.wav'
   ```

   `keyplay.py` always releases PTT, even on an error. Check afterwards that it is off.

5. When the recording has finished (its `index.csv` has a row), analyse it, with the schedule and both WAVs in the same directory:

   ```sh
   python3 analyse.py /tmp/txc/iq/<file>_iq.wav /tmp/txc/iq/index.csv /tmp/txc/GB7WIN_schedule.json <sweeps audio_start_utc> <tones audio_start_utc>
   ```

   The start times need only be within about 3 s: each segment is found by correlating the demodulated audio with the WAV that was sent.

## Reading the result

- **Carrier over noise** is the mean IQ magnitude keyed against idle. Below about 6 dB the discriminator clicks and the figures become noisy.
- **Response** is from the -6 dBFS sweep, relative to 1 kHz. Above about 7 kHz the analysis's +/-9 kHz IQ filter starts to take some of the sidebands; treat the last point or two as a lower bound.
- **Drive steps**: deviation should rise 3 dB for each 3 dB of drive. If it stops rising, the radio is limiting. If THD rises with level, the audio path is distorting. If THD falls as the level rises, it is just noise. A healthy narrowband FM data path wants about 2.5 kHz peak at full drive (modulation index 2.5 at 1 kHz). If full drive gives much less, turn the interface's level pot up and run the steps again.
