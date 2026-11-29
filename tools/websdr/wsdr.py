"""WebSDR audio protocol client and decoder.

This is a clean Python implementation of the protocol used by the PA3FWM
WebSDR server's HTML5 client. It was derived from the served JavaScript
(websdr-base.js and websdr-sound.js) and verified against the live server.

No third-party dependencies: Python 3 standard library only.

The decoder is a port of the audio decoder in websdr-sound.js. The original
JavaScript is Copyright 2013-2014, pa3fwm@websdr.org. This file is an
independent reimplementation for interoperability with the trial receiver.
"""

import array
import base64
import hashlib
import os
import socket
import ssl
import struct
import time

# ---------------------------------------------------------------------------
# Band table, copied from the receiver's served tmp/bandinfo.js.
# Index is the band number used in the ~~param query.
# ---------------------------------------------------------------------------

BANDS = [
    {"name": "8m", "centerfreq": 40500.0, "samplerate": 2048.0,
     "tuningstep": 0.03125, "maxlinbw": 8.0, "vfo": 40510.0},
    {"name": "6m", "centerfreq": 50985.0, "samplerate": 2048.0,
     "tuningstep": 0.03125, "maxlinbw": 8.0, "vfo": 50995.0},
    {"name": "4m", "centerfreq": 71000.0, "samplerate": 2048.0,
     "tuningstep": 0.03125, "maxlinbw": 8.0, "vfo": 71010.0},
    {"name": "2m", "centerfreq": 145000.0, "samplerate": 2048.0,
     "tuningstep": 0.03125, "maxlinbw": 8.0, "vfo": 145010.0},
    {"name": "70cm (1)", "centerfreq": 433000.0, "samplerate": 2048.0,
     "tuningstep": 0.03125, "maxlinbw": 8.0, "vfo": 433010.0},
    {"name": "70cm (2)", "centerfreq": 435000.0, "samplerate": 2048.0,
     "tuningstep": 0.03125, "maxlinbw": 8.0, "vfo": 435010.0},
    {"name": "3cm", "centerfreq": 10369000.0, "samplerate": 2048.0,
     "tuningstep": 0.03125, "maxlinbw": 8.0, "vfo": 10369010.0},
]

MODE_NUMBER = {"usb": 0, "lsb": 0, "cw": 0, "am": 1, "fm": 4}

# Filter edges in kHz, matching the receiver's set_mode() defaults.
MODE_FILTER = {
    "usb": (0.3 + 0.091 / 2.0, 2.7 - 0.091 / 2.0),
    "lsb": (-2.7 + 0.091 / 2.0, -0.3 - 0.091 / 2.0),
    "cw": (-0.95, -0.55),
    "am": (-4.0, 4.0),
    "fm": (-15.0, 15.0),
}


def band_for_freq(freq_khz):
    """Return the band index whose 2 MHz waterfall window contains freq_khz."""
    for i, b in enumerate(BANDS):
        half = b["samplerate"] / 2.0
        if b["centerfreq"] - half <= freq_khz <= b["centerfreq"] + half:
            return i
    return 0


def tune_query(freq_khz, band, lo_khz, hi_khz, mode, name):
    """Build the GET /~~param? query sent as a text frame."""
    m = MODE_NUMBER[mode.lower()]
    # The page sends two decimal places for the filter edges.
    lo = ("%.2f" % lo_khz)
    hi = ("%.2f" % hi_khz)
    # The name is a short client identifier; keep it URL-safe.
    safe_name = "".join(c if c.isalnum() or c in "-_." else "_" for c in name)
    return "GET /~~param?f=%.3f&band=%d&lo=%s&hi=%s&mode=%d&name=%s" % (
        freq_khz, band, lo, hi, m, safe_name)


# ---------------------------------------------------------------------------
# WebSocket client (RFC 6455), standard library only.
# ---------------------------------------------------------------------------

class WebSocketError(Exception):
    pass


class ConnectionClosed(WebSocketError):
    pass


class WebSocket:
    """Minimal RFC 6455 client for the WebSDR audio stream."""

    GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

    def __init__(self, host, port, path, origin=None, user_agent="websdr-rec/0.1",
                 tls=False, timeout=30.0):
        self.host = host
        self.port = port
        self.path = path
        self.origin = origin if origin is not None else "http://%s:%d" % (host, port)
        self.user_agent = user_agent
        self.tls = tls
        self.timeout = timeout
        self.sock = None
        self.handshake_rtt = None
        self._buf = b""

    def connect(self):
        t0 = time.monotonic()
        raw = socket.create_connection((self.host, self.port), timeout=10.0)
        if self.tls:
            ctx = ssl.create_default_context()
            raw = ctx.wrap_socket(raw, server_hostname=self.host)
        raw.settimeout(10.0)
        self.sock = raw

        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            "GET %s HTTP/1.1\r\n"
            "Host: %s:%d\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            "Sec-WebSocket-Key: %s\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            "Origin: %s\r\n"
            "User-Agent: %s\r\n"
            "\r\n"
        ) % (self.path, self.host, self.port, key, self.origin, self.user_agent)
        self.sock.sendall(req.encode("ascii"))

        # Read the HTTP response headers.
        while b"\r\n\r\n" not in self._buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise WebSocketError("connection closed during handshake")
            self._buf += chunk
        head, self._buf = self._buf.split(b"\r\n\r\n", 1)
        lines = head.decode("iso-8859-1").split("\r\n")
        status = lines[0]
        if "101" not in status:
            raise WebSocketError("handshake failed: %s" % status)
        headers = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()
        accept = headers.get("sec-websocket-accept", "")
        expect = base64.b64encode(
            hashlib.sha1((key + self.GUID).encode("ascii")).digest()).decode("ascii")
        if accept != expect:
            raise WebSocketError("bad Sec-WebSocket-Accept")
        self.handshake_rtt = time.monotonic() - t0
        self.sock.settimeout(self.timeout)
        return self.handshake_rtt

    def _recv_exact(self, n):
        while len(self._buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionClosed("socket closed")
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def _read_frame(self):
        b1, b2 = self._recv_exact(2)
        fin = bool(b1 & 0x80)
        opcode = b1 & 0x0F
        masked = bool(b2 & 0x80)
        length = b2 & 0x7F
        if length == 126:
            length = struct.unpack(">H", self._recv_exact(2))[0]
        elif length == 127:
            length = struct.unpack(">Q", self._recv_exact(8))[0]
        mask = self._recv_exact(4) if masked else None
        payload = self._recv_exact(length)
        if masked:
            payload = bytes(c ^ mask[i % 4] for i, c in enumerate(payload))
        return fin, opcode, payload

    def _send_frame(self, opcode, payload):
        mask = os.urandom(4)
        n = len(payload)
        header = bytearray()
        header.append(0x80 | opcode)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header += struct.pack(">H", n)
        else:
            header.append(0x80 | 127)
            header += struct.pack(">Q", n)
        header += mask
        masked = bytes(c ^ mask[i % 4] for i, c in enumerate(payload))
        self.sock.sendall(bytes(header) + masked)

    def send_text(self, text):
        self._send_frame(0x1, text.encode("utf-8"))

    def send_ping(self, payload=b""):
        self._send_frame(0x9, payload)

    def recv_binary(self, timeout=None):
        """Return the next binary message payload, handling ping/pong/close."""
        if timeout is not None:
            self.sock.settimeout(timeout)
        while True:
            fin, opcode, payload = self._read_frame()
            if opcode == 0x8:
                raise ConnectionClosed("server sent close")
            if opcode == 0x9:
                self._send_frame(0xA, payload)
                continue
            if opcode == 0xA:
                continue
            if opcode == 0x1:
                # Text frame: not expected on the audio stream, ignore.
                continue
            if opcode == 0x2:
                if fin:
                    return payload
                # Fragmented binary message: collect continuations.
                buf = payload
                while True:
                    fin2, op2, p2 = self._read_frame()
                    if op2 == 0x8:
                        raise ConnectionClosed("server sent close")
                    if op2 == 0x9:
                        self._send_frame(0xA, p2)
                        continue
                    if op2 == 0xA:
                        continue
                    buf += p2
                    if fin2:
                        return buf
            # Other opcodes are ignored.

    def close(self):
        try:
            if self.sock is not None:
                try:
                    self._send_frame(0x8, b"")
                except Exception:
                    pass
                self.sock.close()
        finally:
            self.sock = None


# ---------------------------------------------------------------------------
# Audio decoder, ported from websdr-sound.js.
# ---------------------------------------------------------------------------

def _alaw_table():
    """G.711 A-law 8-bit to 16-bit linear decode table."""
    table = []
    for i in range(256):
        a = i ^ 0x55
        t = (a & 0x0F) << 4
        seg = (a & 0x70) >> 4
        if seg == 0:
            t += 8
        elif seg == 1:
            t += 0x108
        else:
            t += 0x108
            t <<= (seg - 1)
        table.append(t if (a & 0x80) else -t)
    return table


ALAW = _alaw_table()


def _i32(x):
    """JavaScript ToInt32: wrap to signed 32-bit."""
    x &= 0xFFFFFFFF
    if x >= 0x80000000:
        x -= 0x100000000
    return x


class Decoder:
    """Incremental decoder for the WebSDR audio websocket.

    feed() takes one binary websocket message and returns an array('h') of
    native-rate 16-bit samples. Attributes:
      sample_rate  - last sample rate announced by command 0x81 (Hz)
      smeter_raw   - last 12-bit S-meter value, or None
      last_commands - list of (offset, command byte) for debugging
    """

    def __init__(self):
        self.sample_rate = 8000
        self.smeter_raw = None
        self.last_commands = []
        self._reset_filter()

    def _reset_filter(self):
        self.J = [0] * 20
        self.A = [0] * 20
        self.M = 0

    def feed(self, data, verbose=False):
        out = array.array("h")
        raw = bytes(data)
        buf = raw + b"\x00\x00\x00\x00"
        n = len(raw)
        c = 0
        self.last_commands = []
        while c < n:
            cmd = buf[c]
            self.last_commands.append((c, cmd))
            if verbose:
                print("cmd 0x%02x at %d" % (cmd, c))
            if (cmd & 0xF0) == 0xF0:
                # S-meter: 0xF0 | high nibble, then low byte.
                self.smeter_raw = 256 * (cmd & 0x0F) + buf[c + 1]
                c += 2
                continue
            if cmd == 0x80:
                # Raw 128-sample A-law block.
                for d in range(128):
                    out.append(ALAW[buf[c + 1 + d]])
                c += 129
                self._reset_filter()
                continue
            h = 0
            if 0x90 <= cmd <= 0xDF:
                h = 4
                v = 14 - (cmd >> 4)
            elif (cmd & 0x80) == 0:
                h = 1
                # v keeps its previous value for continuation blocks.
                v = getattr(self, "_v", 5)
            else:
                # Control commands.
                if cmd == 0x81:
                    self.sample_rate = 256 * buf[c + 1] + buf[c + 2]
                    c += 3
                    continue
                if cmd == 0x82:
                    self._ia = 256 * buf[c + 1] + buf[c + 2]
                    c += 3
                    continue
                if cmd == 0x83:
                    self._filter = buf[c + 1]
                    c += 2
                    continue
                if cmd == 0x84:
                    for _ in range(128):
                        out.append(0)
                    c += 1
                    self._reset_filter()
                    continue
                # 0x85..0x8F and 0xE0..0xEF are not defined by the client.
                c += 1
                continue
            self._v = v
            # Decode one compressed block of 128 samples.
            ia = getattr(self, "_ia", 0)
            filt = getattr(self, "_filter", 0)
            fshift = 12 if (filt & 16) else 14
            e = 0
            while e < 128:
                d = (buf[c + 3] & 0xFF) | ((buf[c + 2] & 0xFF) << 8) | \
                    ((buf[c + 1] & 0xFF) << 16) | ((buf[c] & 0xFF) << 24)
                d = _i32(d << h)
                p = 0
                j = 15 - v
                if d != 0:
                    while (d & 0x80000000) == 0 and p < j:
                        d = _i32(d << 1)
                        p += 1
                if p < j:
                    j = p
                    p += 1
                    d = _i32(d << 1)
                else:
                    j = (d >> 24) & 0xFF
                    p += 8
                    d = _i32(d << 8)
                nbits = 0
                if j >= [999, 999, 8, 4, 2, 1, 99, 99][v]:
                    nbits += 1
                if j >= [999, 999, 8, 4, 2, 1, 99, 99][v - 1]:
                    nbits += 1
                if nbits > v - 1:
                    nbits = v - 1
                s = ((d >> 16) & 0xFFFF) >> (17 - v)
                s &= (-1 << nbits)
                s += j << (v - 1)
                if d & (1 << (32 - v + nbits)):
                    s |= (1 << nbits) - 1
                    s = ~s
                h += p + v - nbits
                while h >= 8:
                    c += 1
                    h -= 8
                # 20-tap adaptive predictor, matching the JS integer maths.
                acc = 0
                for idx in range(20):
                    acc += self.J[idx] * self.A[idx]
                acc = _i32(int(acc))
                if acc >= 0:
                    acc >>= 12
                else:
                    acc = (acc + 4095) >> 12
                k = s * ia + ia / 2.0
                s2 = _i32(int(k)) >> 4
                for idx in range(19, -1, -1):
                    self.J[idx] += -(_i32(self.J[idx]) >> 7) + (
                        _i32(int(self.A[idx] * s2)) >> fshift)
                    if idx == 0:
                        break
                    self.A[idx] = self.A[idx - 1]
                self.A[0] = acc + k
                k = self.A[0] + (_i32(self.M) >> 4)
                if (filt & 16) == 16:
                    self.M = 0
                else:
                    self.M = self.M + (_i32(_i32(int(self.A[0])) << 4) >> 3)
                out.append(_i16(k))
                e += 1
            if h != 0:
                c += 1
        return out


def _i16(x):
    """JavaScript ToInt16: wrap to signed 16-bit."""
    x = int(x)
    x &= 0xFFFF
    if x >= 0x8000:
        x -= 0x10000
    return x
