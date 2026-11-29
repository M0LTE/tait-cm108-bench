# websdr-rec report

websdr-rec connects to the Wessex WebSDR, tunes to 50.660 MHz FM with the widest filter, and writes the decoded audio to 8 kHz WAV files without resampling or processing. The decoder is a port of the served websdr-sound.js and matches it sample for sample; the unit test against a 12-message live capture passes. Files split at the configured length and reconnects use 10 s to 300 s backoff and always start a new file, never stitching across a gap. The first-sample timestamps are accurate to about 0.1 s, limited by the 48 ms audio block and the server's buffering; the sample count is exact. The measured audio response is flat within about 1.1 dB from 200 to 4000 Hz, with the 3000-3500 Hz region about 1 dB down. A second websocket records the waterfall, one row per file, covering 16 kHz around the tuned frequency.

## What was built

Files in this directory:

- `websdr_rec.py`: the recorder. Python 3 standard library only.
- `wsdr.py`: the WebSocket client and the audio decoder port.
- `waterfall.py`: the waterfall client and CSV writer.
- `measure_response.py`: the band-noise spectrum measurement. Requires numpy.
- `test_decoder.py`: the decoder unit test.
- `test_fm_filter.py`: the FM filter default and query unit test.
- `testdata/capture.bin`: 12 live websocket messages, 3187 bytes.
- `testdata/expected.raw`: the same messages decoded by the served websdr-sound.js, 9216 bytes.
- `PROTOCOL.md`: the protocol notes, so it is not reverse-engineered twice.

## Usage

    python3 websdr_rec.py

Defaults: 50.660 MHz, FM, filter edges -15 to +15 kHz, 10 minute files, output in `recordings`, client name `websdr-rec`, host `wessex.hopto.org:8070`, path `/~~stream?v=11`.

Useful options:

    python3 websdr_rec.py --out /path/to/recordings
    python3 websdr_rec.py --freq-khz 50660 --mode FM --lo -15 --hi 15 --minutes 10
    python3 websdr_rec.py --duration 60 --minutes 1 --out /tmp/test

`--duration` stops after that many seconds; 0 means forever. `--backoff` and `--backoff-max` set the reconnect delays. `--quiet` suppresses the event log. `--tls` uses wss://. `--name` changes the client name sent to the receiver. The waterfall is recorded by default; `--no-waterfall` records audio only.

The recorder opens one audio connection and one waterfall connection to the same receiver. A global lock in the system temporary directory prevents a second recorder from connecting, even with a different output directory. The lock is released when the process exits.

## Output

Each connection writes one or more WAV files. A file is named with its UTC start time, frequency and mode, for example:

    websdr_20261129T175910Z_50.660MHz_FM.wav

`index.csv` has one row per completed file: file name, UTC start, start accuracy in seconds, exact sample count, sample rate, duration, frequency, mode, filter edges, S-meter at start and end, the gap before the file, the waterfall file name and its row count. `smeter.csv` has one row per second with the UTC time, the raw S-meter value and the dB value. Both are appended to if the output directory is reused.

The WAV is mono, 16-bit signed, 8000 Hz, which is the stream's native rate. The code does not resample, apply AGC or otherwise process the audio. The only processing is the decoder's own predictor, which is part of the wire format.

## Timestamp accuracy

The first sample's UTC time is the message arrival time minus half the measured handshake round trip and minus the 48 ms audio block duration. The reported accuracy adds a 50 ms allowance for the server's internal buffering. The measured handshake round trip was about 0.05 to 0.13 s on this machine, so the reported accuracy is about 0.10 to 0.13 s. The 50 ms allowance is an estimate, not a measurement; the server's true buffering is not visible from the protocol. The sample count is exact. The gap between files is computed from the timestamps and is accurate to the same order as the timestamps.

## Audio response

I recorded 30 s of band noise at 50.660 MHz FM and 30 s at 50.640 MHz FM with no signal present. The 50.660 recording had an S-meter of about -85.6 dB; the 50.640 recording was quieter at about -95.9 dB. The spectrum was computed with a Hann window over the whole recording and averaged in a 10 Hz band around each frequency. The levels are relative to 1 kHz.

| Frequency (Hz) | 50.660 MHz (dB) | 50.640 MHz (dB) |
| ---: | ---: | ---: |
| 200 | -0.11 | -0.67 |
| 300 | -0.76 | 0.13 |
| 500 | -0.15 | -0.56 |
| 1000 | 0.00 | 0.00 |
| 1500 | -0.55 | -0.28 |
| 2000 | -0.49 | -0.48 |
| 2500 | -0.06 | -0.56 |
| 3000 | -0.93 | -0.89 |
| 3500 | -0.90 | -1.29 |
| 4000 | -0.51 | -0.93 |

The response is flat within about 1.1 dB. The two channels agree within about 0.9 dB at every point. The 3000-3500 Hz region is about 1 dB down. The measurement's own scatter is about 0.3 to 0.5 dB, so these differences are near the noise floor of the measurement. The measurement covers the whole audio chain, including the FM demodulator and the server's audio filter; it is not a separate measurement of the filter alone.

## Reconnect test

I tested the reconnect path against a local server that speaks the same websocket protocol and sends one audio frame before closing. The recorder opened a file, lost the connection, waited 10 s, reconnected, opened a second file, lost the connection again, waited 20 s and would have continued. The second file's `gap_before_s` was 11.953 s and the first file's was 0.000 s. No audio was stitched across the gap. The live server's own behaviour on a dropped connection was not tested; the local server exercises the same client path.

## Waterfall

The waterfall is a second websocket connection to the same receiver, opened
alongside the audio connection. The server permits one audio and one waterfall
connection at the same time. The client sends the band, zoom and start pixel
from the served `bandinfo.js`; at the default zoom of 7 the row spans 16 kHz,
8 kHz either side of the tuned frequency, at 15.625 Hz per pixel. Rows arrive
at about 8 per second. Each row is saved as 1024 hex nibbles, the raw pixel
values before the browser's display scaling.

One CSV is written per audio file, named `<audio base>.waterfall.csv`. The
first three lines are comments giving the audio file's start time and the
initial geometry; the fourth line is the column header. Each row is
`utc,start_khz,stop_khz,khz_per_pixel,pixels`. A 25 s test produced 194 rows
for one audio file. The row's UTC time is its arrival time, accurate to a few
milliseconds plus the network delay; it is not the time the spectrum was
measured. If another user changes the zoom or centre while the recorder is
running, the server sends a control message and the per-row geometry columns
follow it, but the comment header keeps the geometry at file open.

The waterfall connection reconnects independently of the audio connection,
with the same 10 s to 300 s backoff. A row that arrives before the audio file
is open is buffered, up to 200 rows, and written when the file opens.

## FM filter and sweep

The Wessex page starts FM at -3 to 3 kHz and its bandwidth buttons widen the
passband to a hard clamp of -15 to 15 kHz. The recorder asks for the full
-15 to 15 and now widens any narrower `--lo`/`--hi` request, so the passband
is always the widest the page allows.

I checked the saved 19:02 recording rather than a live repeat, since GB7WIN
was not transmitting during this session. The saved audio does contain the
sweeps: a high resolution spectrogram of 11 to 14 s shows the curved chirp,
and the audio's spectral centroid swings by more than 1 kHz during the
carrier bursts. In a fresh 12 s comparison the wide passband gave a centroid
swing of 667 Hz against 234 Hz for -3 to 3, so the wide passband preserves
more of the sweep than the page's default. The sweeps appear only while the
carrier is present, which matches the S-meter: the carrier is present
19:02:13-19:02:38 and 19:02:54-19:03:18, and absent in between. During the
absent periods the audio is noise, not a sweep.

The remaining limitation is that the audio is sampled at 8 kHz, so the
demodulated deviation above 4 kHz is clipped. The waterfall shows the RF
sweep reaching beyond its 16 kHz span, so part of the sweep is outside the
audio band by construction. That is a property of the stream, not of the
recorder.

## Limitations

- The S-meter dB value is the receiver's raw scale, `raw / 10 - 127`. It is not calibrated in dBm and no correction for the receiver's antenna or front end was applied.
- The timestamp's 50 ms server-buffering allowance is an estimate. The true first-sample time could be a few tens of milliseconds away from the reported value.
- The audio response was measured on band noise, not on a calibrated signal. The band noise is assumed flat over 200 to 4000 Hz; the two channels' agreement supports that, but the measurement is not traceable.
- The recorder sets the frequency and mode at connection time. Changing them means restarting the recorder.
- The recorder does not save the IQ or any other stream data.
- The decoder's 0x80 A-law path is implemented from the served JavaScript but was not exercised by the live capture; the live server used the compressed path only.

## Dependencies

The recorder and the unit tests use only the Python 3 standard library. The response measurement needs numpy. Install it with:

    python3 -m pip install numpy

Run the unit tests with:

    python3 -m unittest test_decoder test_fm_filter

The capture and expected output are in `testdata/`. The test checks the full 4608-sample output against the served JavaScript decoder, the 8000 Hz sample rate and the final S-meter value.
