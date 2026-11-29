# Wessex WebSDR protocol notes

These notes describe the audio and waterfall protocols used by the Wessex
WebSDR at `http://wessex.hopto.org:8070/`. They were derived from the page's
served JavaScript (`websdr-base.js`, `websdr-sound.js`,
`websdr-waterfall.js`) and from the live server. The recorder in this
directory implements both.

## Connect and tune

The audio stream is a websocket:

    ws://wessex.hopto.org:8070/~~stream?v=11

After the websocket handshake the client sends one text frame with the tune
query:

    GET /~~param?f=50660.000&band=1&lo=-15.00&hi=15.00&mode=4&name=websdr-rec

Parameters:

- `f`: tuned frequency in kHz. The 6 m band is 50 to 52 MHz.
- `band`: band index from the served `tmp/bandinfo.js`. 6 m is index 1.
- `lo`, `hi`: filter edges in kHz relative to the tuned frequency. For FM the
  page's default is -3 to 3; the server accepts up to -15 to 15. The recorder
  defaults to -15 to 15, the widest the server allows.
- `mode`: 0 for SSB/CW, 1 for AM, 4 for FM. The page's `set_mode()` maps the
  text names to these numbers.
- `name`: client name. The recorder sends `websdr-rec`.

The page's FM mode starts at -3 to 3 and its `updbw()` clamps the passband to
-15 to 15. A narrower FM passband clips the sweep deviation: in a 12 s
comparison the wide passband gave an audio spectral centroid swing of 667 Hz
against 234 Hz for -3 to 3. The recorder therefore never asks for less than
-15 to 15, and `--lo`/`--hi` narrower than that are widened.

The server sends binary frames. There is no separate subscription message and
no acknowledgement; the first binary frame arrives after the tune query.

## Binary frame format

The frame is a sequence of commands and compressed audio blocks. The decoder
is a direct port of the audio decoder in `websdr-sound.js`; the code in
`wsdr.py` is the authority. The commands are:

- `0x81` + 2 bytes: sample rate, big-endian. The server sends 8000.
- `0x82` + 2 bytes: filter scale (`ia`), big-endian. The server sends 40.
- `0x83` + 1 byte: filter flags. Bit 4 (`0x10`) selects the 12-bit shift
  instead of the 14-bit shift in the 20-tap predictor.
- `0x84`: reset the predictor and emit 128 zero samples.
- `0x80` + 128 bytes: raw 128-sample A-law block. The server did not use this
  in the capture, but the browser decoder handles it.
- `0x90` to `0xDF`: compressed audio block. The high nibble of the command
  gives the block's `v` value: `v = 14 - (cmd >> 4)`.
- `0x00` to `0x7F`: continuation of a compressed block. The previous `v` is
  reused. The block is 128 samples.
- `0xF0` to `0xFF`: S-meter. The high nibble is `0xF`; the low nibble is the
  high 4 bits of the raw value. The next byte is the low 8 bits. The raw value
  is `256 * (cmd & 0x0F) + next_byte`. The displayed dB value is
  `raw / 10 - 127`, so the raw value is tenths of a dB above the receiver's
  -127 dB floor. The capture's last value is 416, or -85.4 dB.
- `0x85` to `0x8F` and `0xE0` to `0xEF`: not defined by the browser client.
  The recorder skips them.

The compressed audio is a bit-packed adaptive-predictor stream. The decoder
maintains 20 predictor coefficients and a 20-sample history, and reconstructs
signed 16-bit samples. The port uses integer arithmetic at the same points as
the JavaScript, including the JavaScript `ToInt32` wrap, so the output is
sample-for-sample identical to the browser decoder.

## Audio

The stream's native rate is 8000 samples per second, mono, signed 16-bit. The
recorder writes this rate directly to WAV without resampling, AGC or any other
processing. The FM filter edges are RF passband edges; the audio itself is
demodulated by the server at 8 kHz.

## Capture and test

`testdata/capture.bin` is 12 binary messages captured from the live stream on
2026-11-29. Each message is stored as a 4-byte big-endian length followed by
the payload. `testdata/expected.raw` is the same 12 messages decoded by the
served `websdr-sound.js` in Node. `test_decoder.py` checks the Python port
against that output. Run it with:

    python3 -m unittest test_decoder

## Waterfall

The waterfall is a second websocket connection, separate from the audio
stream. The Wessex server permits one audio connection and one waterfall
connection at the same time; the recorder opens both. The protocol is in
`websdr-waterfall.js`.

Connect to:

    ws://wessex.hopto.org:8070/~~waterstream<band>?format=1&width=1024&zoom=<zoom>&start=<start>

`band` is the band index (1 for 6 m). `format=1` is the 4-bit-per-pixel
format. `width=1024` is the pixel count. `zoom` is 0 to `maxzoom` from
`bandinfo.js`; for every band here `maxzoom` is 7. `start` is the pixel
offset at maximum zoom, computed as:

    start = (f - centerfreq + samplerate/2 - effsamplerate/2) * 1024
            / (samplerate / (1 << maxzoom))

where `effsamplerate = samplerate / (1 << zoom)`. After the websocket
handshake the client sends one text frame:

    GET /~~waterparam?band=<band>&zoom=<zoom>&start=<start>

The server then sends binary frames. Each frame is one row.

Frame format (`format=1`):

- A frame starting with `0xFF 0xFF` is a row: the leading `0xFF` is dropped
  and the rest is the row. A frame starting with `0xFF` but not `0xFF 0xFF`
  is a control message:
  - `0xFF 0x01`: `start` in bytes 3-6 little-endian, `zoom` in byte 2 if
    byte 2 is below 128. Recompute the geometry from these.
  - `0xFF 0x02`: row width in bytes 2-3 little-endian; the rest of the row
    is zeroed.
- A row is 512 bytes for width 1024. Each byte packs two pixels: the low
  nibble is the even pixel and the high nibble is the odd pixel. The browser
  scales the even pixel to 8 bits as `16 * nibble + 2` and leaves the odd
  pixel as `nibble << 4`; the recorder stores the raw nibbles, which are the
  same values before the browser's display scaling.

The rows arrive at roughly 8 per second. The recorder timestamps each row
with its arrival time, which is accurate to a few milliseconds plus the
network delay; it is not the time the spectrum was measured.

The recorder saves one CSV per audio file, named `<audio base>.waterfall.csv`.
The first three lines are comments giving the audio file's start time and the
initial geometry; the fourth line is the column header. Each row is:

    utc,start_khz,stop_khz,khz_per_pixel,pixels

`pixels` is 1024 hex digits, one per pixel. At zoom 7 the span is 16 kHz, so
a row covers 8 kHz either side of the tuned frequency.

## Licence

The served JavaScript is Copyright 2013-2014, pa3fwm@websdr.org. The Python
code here is an independent reimplementation written for interoperability
with the receiver; it is not a copy of the JavaScript. No code under an
incompatible licence was used. The protocol facts above are recorded so the
work does not have to be reverse-engineered twice.
