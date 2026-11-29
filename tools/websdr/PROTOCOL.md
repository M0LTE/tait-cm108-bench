# Wessex WebSDR protocol notes

These notes describe the audio protocol used by the Wessex WebSDR at
`http://wessex.hopto.org:8070/`. They were derived from the page's served
JavaScript (`websdr-base.js`, `websdr-sound.js`, `websdr-waterfall.js`) and
from the live server. The recorder in this directory implements the audio
path only.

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

The waterfall is a separate websocket and a separate protocol
(`websdr-waterfall.js`). The recorder does not open it: the brief limits the
tool to one connection at a time to the public receiver, and the waterfall is
optional. The audio path does not need it.

## Licence

The served JavaScript is Copyright 2013-2014, pa3fwm@websdr.org. The Python
code here is an independent reimplementation written for interoperability
with the receiver; it is not a copy of the JavaScript. No code under an
incompatible licence was used. The protocol facts above are recorded so the
work does not have to be reverse-engineered twice.
