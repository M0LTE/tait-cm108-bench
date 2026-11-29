"""WebSDR waterfall capture.

The waterfall is a second websocket connection, separate from the audio
stream. It sends one spectrum row per message. This module opens the
connection, decodes the row format, and writes a CSV per audio file.

The protocol was derived from the served websdr-waterfall.js and checked
against the live server. See PROTOCOL.md.
"""

import datetime
import socket
import threading
import time

from wsdr import BANDS, band_for_freq


WIDTH = 1024
FORMAT = 1
MAXZOOM_DEFAULT = 7


def _utc_iso(when):
    return when.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


class WaterfallSink:
    """Thread-safe CSV writer shared by the audio and waterfall threads."""

    def __init__(self):
        self.lock = threading.Lock()
        self.metadata = {}
        self.path = None
        self.rows = 0
        self.file = None
        self.buffer = []

    def set_metadata(self, metadata):
        with self.lock:
            self.metadata = metadata

    def open(self, base, audio_start_utc):
        with self.lock:
            self._close_locked()
            self.path = base + ".waterfall.csv"
            self.file = open(self.path, "w", newline="")
            self.file.write("# audio_start_utc %s\n" % _utc_iso(audio_start_utc))
            self.file.write(
                "# center_khz %.6f span_khz %.6f zoom %d start %d\n" % (
                    self.metadata.get("effcenter", 0.0),
                    self.metadata.get("effsamplerate", 0.0),
                    self.metadata.get("zoom", 0),
                    self.metadata.get("start", 0)))
            self.file.write(
                "utc,start_khz,stop_khz,khz_per_pixel,pixels\n")
            for when, row in self.buffer:
                self._write_locked(when, row)
            self.buffer = []
            self.rows = 0

    def write_row(self, when, row):
        with self.lock:
            if self.file is None:
                # Keep a small backlog until the audio file opens.
                self.buffer.append((when, row))
                if len(self.buffer) > 200:
                    self.buffer.pop(0)
                return
            self._write_locked(when, row)

    def _write_locked(self, when, row):
        m = self.metadata
        pixels = "".join("%x" % v for v in row)
        self.file.write("%s,%.6f,%.6f,%.6f,%s\n" % (
            _utc_iso(when),
            m.get("start_khz", 0.0),
            m.get("stop_khz", 0.0),
            m.get("khz_per_pixel", 0.0),
            pixels))
        self.rows += 1

    def close(self):
        with self.lock:
            self._close_locked()

    def _close_locked(self):
        if self.file is not None:
            self.file.close()
            self.file = None


class Waterfall(threading.Thread):
    """Second websocket connection carrying the waterfall rows."""

    def __init__(self, args, sink, log):
        threading.Thread.__init__(self)
        self.daemon = True
        self.args = args
        self.sink = sink
        self.log = log
        self.stop = threading.Event()
        self.metadata = {}
        self._configure()

    def _configure(self):
        band = band_for_freq(self.args.freq_khz)
        b = BANDS[band]
        centerfreq = b["centerfreq"]
        samplerate = b["samplerate"]
        maxzoom = b.get("maxzoom", MAXZOOM_DEFAULT)
        zoom = maxzoom
        effsamplerate = samplerate / float(1 << zoom)
        start = int(round(
            (self.args.freq_khz - centerfreq + samplerate / 2.0
             - effsamplerate / 2.0) * 1024.0
            / (samplerate / float(1 << maxzoom))))
        effcenter = (centerfreq - samplerate / 2.0
                     + start * (samplerate / float(1 << maxzoom)) / 1024.0
                     + effsamplerate / 2.0)
        self.metadata = {
            "band": band,
            "centerfreq": centerfreq,
            "samplerate": samplerate,
            "maxzoom": maxzoom,
            "zoom": zoom,
            "start": start,
            "effcenter": effcenter,
            "effsamplerate": effsamplerate,
            "start_khz": effcenter - effsamplerate / 2.0,
            "stop_khz": effcenter + effsamplerate / 2.0,
            "khz_per_pixel": effsamplerate / float(WIDTH),
        }
        self.sink.set_metadata(self.metadata)

    def _path(self):
        m = self.metadata
        return "/~~waterstream%d?format=%d&width=%d&zoom=%d&start=%d" % (
            m["band"], FORMAT, WIDTH, m["zoom"], m["start"])

    def _query(self):
        m = self.metadata
        return "GET /~~waterparam?band=%d&zoom=%d&start=%d" % (
            m["band"], m["zoom"], m["start"])

    def _recompute(self):
        m = self.metadata
        centerfreq = m["centerfreq"]
        samplerate = m["samplerate"]
        maxzoom = m["maxzoom"]
        zoom = m["zoom"]
        start = m["start"]
        effsamplerate = samplerate / float(1 << zoom)
        effcenter = (centerfreq - samplerate / 2.0
                     + start * (samplerate / float(1 << maxzoom)) / 1024.0
                     + effsamplerate / 2.0)
        m["effsamplerate"] = effsamplerate
        m["effcenter"] = effcenter
        m["start_khz"] = effcenter - effsamplerate / 2.0
        m["stop_khz"] = effcenter + effsamplerate / 2.0
        m["khz_per_pixel"] = effsamplerate / float(WIDTH)
        self.sink.set_metadata(m)

    def _control(self, msg):
        if len(msg) < 8 or msg[1] != 1:
            return
        zoom = msg[2]
        start = msg[3] | (msg[4] << 8) | (msg[5] << 16) | (msg[6] << 24)
        if zoom < 128:
            self.metadata["zoom"] = zoom
        self.metadata["start"] = start
        self._recompute()

    def _handle(self, msg):
        if not msg:
            return
        if msg[0] == 0xFF:
            if len(msg) > 1 and msg[1] == 0xFF:
                msg = msg[1:]
            else:
                self._control(msg)
                return
        row = msg[:WIDTH // 2]
        if len(row) < WIDTH // 2:
            return
        pixels = []
        for byte in row:
            pixels.append(byte & 0x0F)
            pixels.append((byte >> 4) & 0x0F)
        self.sink.write_row(
            datetime.datetime.now(datetime.timezone.utc), pixels)

    def run(self):
        from wsdr import WebSocket
        backoff = 10.0
        while not self.stop.is_set():
            ws = None
            started = time.monotonic()
            try:
                ws = WebSocket(self.args.host, self.args.port,
                               self._path(), tls=self.args.tls)
                ws.connect()
                ws.send_text(self._query())
                self.log("waterfall connected %s" % self._path())
                while not self.stop.is_set():
                    try:
                        msg = ws.recv_binary(timeout=1.0)
                    except socket.timeout:
                        continue
                    except TimeoutError:
                        continue
                    self._handle(msg)
            except Exception as e:
                self.log("waterfall error %s" % e.__class__.__name__)
            finally:
                if ws is not None:
                    try:
                        ws.close()
                    except Exception:
                        pass
            if self.stop.is_set():
                break
            if time.monotonic() - started >= 60.0:
                backoff = 10.0
            self.log("waterfall reconnect in %.0fs" % backoff)
            if self.stop.wait(backoff):
                break
            backoff = min(backoff * 2.0, 300.0)
