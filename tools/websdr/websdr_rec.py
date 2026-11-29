#!/usr/bin/env python3
"""websdr-rec: record audio from a PA3FWM WebSDR to WAV.

The recorder connects to the WebSDR audio websocket, tunes to a frequency and
mode, and writes the decoded audio at the stream's native rate. It does not
resample, AGC or otherwise process the audio. Files are split at a fixed
length. Reconnects use exponential backoff and never stitch across a gap.

Plain ASCII output, one line per event. See PROTOCOL.md for the wire format.
"""

import argparse
import csv
import datetime
import errno
import fcntl
import os
import signal
import sys
import tempfile
import time
import wave

from wsdr import Decoder, MODE_FILTER, WebSocket, band_for_freq, tune_query
from waterfall import Waterfall, WaterfallSink


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc)


def utc_iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def utc_stamp(dt):
    return dt.strftime("%Y%m%dT%H%M%SZ")


class Log:
    def __init__(self, quiet=False):
        self.quiet = quiet

    def __call__(self, msg):
        if self.quiet:
            return
        line = "%s %s" % (utc_iso(utc_now()), msg)
        print(line, flush=True)


class Lock:
    """One recorder per output directory."""

    def __init__(self, path):
        self.path = path
        self.fh = None

    def acquire(self):
        self.fh = open(self.path, "a+")
        try:
            fcntl.flock(self.fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.fh.close()
            self.fh = None
            return False
        self.fh.seek(0)
        self.fh.truncate()
        self.fh.write("%d\n" % os.getpid())
        self.fh.flush()
        return True

    def release(self):
        if self.fh is not None:
            try:
                fcntl.flock(self.fh.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
            self.fh.close()
            self.fh = None


class IndexCsv:
    """One row per completed WAV file."""

    HEADER = [
        "file", "utc_start", "utc_start_accuracy_s", "samples", "sample_rate",
        "seconds", "freq_khz", "mode", "lo_khz", "hi_khz",
        "smeter_db_start", "smeter_db_end", "gap_before_s",
        "waterfall", "waterfall_rows",
    ]

    def __init__(self, path):
        self.path = path
        self.new = not os.path.exists(path) or os.path.getsize(path) == 0
        self.fh = open(path, "a", newline="")
        self.writer = csv.writer(self.fh)
        if self.new:
            self.writer.writerow(self.HEADER)
            self.fh.flush()

    def write(self, row):
        self.writer.writerow([row.get(k, "") for k in self.HEADER])
        self.fh.flush()

    def close(self):
        self.fh.close()


class SmeterCsv:
    HEADER = ["utc", "raw", "db"]

    def __init__(self, path):
        self.path = path
        self.new = not os.path.exists(path) or os.path.getsize(path) == 0
        self.fh = open(path, "a", newline="")
        self.writer = csv.writer(self.fh)
        if self.new:
            self.writer.writerow(self.HEADER)
            self.fh.flush()

    def write(self, when, raw):
        if raw is None:
            db = ""
        else:
            db = "%.1f" % (raw / 10.0 - 127.0)
        self.writer.writerow([utc_iso(when), "" if raw is None else raw, db])
        self.fh.flush()

    def close(self):
        self.fh.close()


class WavFile:
    def __init__(self, path, sample_rate):
        self.path = path
        self.sample_rate = sample_rate
        self.samples = 0
        self.wav = wave.open(path, "wb")
        self.wav.setnchannels(1)
        self.wav.setsampwidth(2)
        self.wav.setframerate(sample_rate)

    def write(self, samples):
        if not samples:
            return
        data = samples.tobytes()
        if sys.byteorder == "big":
            # WAV is little-endian; the array is native-endian.
            swapped = samples[:]
            swapped.byteswap()
            data = swapped.tobytes()
        self.wav.writeframes(data)
        self.samples += len(samples)

    def close(self):
        try:
            self.wav.close()
        except Exception:
            pass


class Session:
    """One websocket connection: decode, write files, log S-meter."""

    def __init__(self, ws, args, rtt, log, index, smeter_csv, out_dir,
                 prev_file_end_utc=None, deadline=None, stop=None, sink=None):
        self.ws = ws
        self.args = args
        self.rtt = rtt
        self.log = log
        self.index = index
        self.smeter_csv = smeter_csv
        self.out_dir = out_dir
        self.deadline = deadline
        self.stop = stop
        self.sink = sink
        self.decoder = Decoder()
        self.wav = None
        self.file_start_utc = None
        self.file_start_accuracy = None
        self.file_samples = 0
        self.file_limit = 0
        self.file_smeter_start = None
        self.file_smeter_end = None
        self.file_gap_before = 0.0
        self.last_smeter_raw = None
        self.last_smeter_log = 0.0
        self.last_status_log = 0.0
        self.connection_start = time.monotonic()
        self.prev_file_end_utc = prev_file_end_utc
        self.duration_reached = False
        self.sample_rate = None
        self.started = False

    def _file_name(self, when):
        base = "websdr_%s_%.3fMHz_%s" % (
            utc_stamp(when), self.args.freq_khz / 1000.0, self.args.mode.upper())
        name = base + ".wav"
        n = 1
        while os.path.exists(os.path.join(self.out_dir, name)):
            name = "%s_%d.wav" % (base, n)
            n += 1
        return os.path.join(self.out_dir, name)

    def _open_file(self, first_utc, accuracy, gap_before):
        path = self._file_name(first_utc)
        self.wav = WavFile(path, self.decoder.sample_rate)
        if self.sink is not None:
            self.sink.open(path[:-4], first_utc)
        self.file_start_utc = first_utc
        self.file_start_accuracy = accuracy
        self.file_samples = 0
        self.file_limit = int(round(self.args.minutes * 60.0 * self.wav.sample_rate))
        self.file_smeter_start = self.last_smeter_raw
        self.file_smeter_end = self.last_smeter_raw
        self.file_gap_before = gap_before
        self.log("file open %s utc_start=%s accuracy=%.2fs" % (
            os.path.basename(path), utc_iso(first_utc), accuracy))

    def _close_file(self):
        if self.wav is None:
            return
        path = self.wav.path
        seconds = self.file_samples / float(self.wav.sample_rate)
        self.wav.close()
        wf_rows = 0
        if self.sink is not None:
            self.sink.close()
            wf_rows = self.sink.rows
        row = {
            "file": os.path.basename(path),
            "utc_start": utc_iso(self.file_start_utc),
            "utc_start_accuracy_s": "%.2f" % self.file_start_accuracy,
            "samples": self.file_samples,
            "sample_rate": self.wav.sample_rate,
            "seconds": "%.3f" % seconds,
            "freq_khz": "%.3f" % self.args.freq_khz,
            "mode": self.args.mode.upper(),
            "lo_khz": "%.2f" % self.args.lo,
            "hi_khz": "%.2f" % self.args.hi,
            "smeter_db_start": "" if self.file_smeter_start is None else "%.1f" % (self.file_smeter_start / 10.0 - 127.0),
            "smeter_db_end": "" if self.file_smeter_end is None else "%.1f" % (self.file_smeter_end / 10.0 - 127.0),
            "gap_before_s": "%.3f" % self.file_gap_before,
            "waterfall": "" if self.sink is None else (
                os.path.basename(path)[:-4] + ".waterfall.csv"),
            "waterfall_rows": wf_rows,
        }
        self.index.write(row)
        self.log("file close %s samples=%d seconds=%.3f" % (
            os.path.basename(path), self.file_samples, seconds))
        # The next file starts at the end of this one, unless a gap intervenes.
        self.prev_file_end_utc = self.file_start_utc + datetime.timedelta(
            seconds=seconds)
        self.wav = None
        self.file_samples = 0

    def _start_new_file(self, arrival_utc, samples):
        """Open the first file of a connection, estimating its first sample time."""
        rate = self.decoder.sample_rate
        msg_duration = len(samples) / float(rate)
        # The first sample is at the start of the first audio block. The message
        # arrived after the block was produced. Subtract the network one-way
        # delay and the block duration. The 50 ms allowance is for server
        # buffering; it is an estimate, not a measurement.
        first_utc = arrival_utc - datetime.timedelta(
            seconds=self.rtt / 2.0 + msg_duration)
        accuracy = self.rtt / 2.0 + msg_duration + 0.05
        if self.prev_file_end_utc is not None:
            gap = (first_utc - self.prev_file_end_utc).total_seconds()
        else:
            gap = 0.0
        self._open_file(first_utc, accuracy, gap)
        self.sample_rate = rate

    def _split_file(self):
        """Close the current file and start the next one with no gap."""
        seconds = self.file_samples / float(self.wav.sample_rate)
        next_utc = self.file_start_utc + datetime.timedelta(seconds=seconds)
        accuracy = self.file_start_accuracy
        self._close_file()
        self._open_file(next_utc, accuracy, 0.0)

    def _log_smeter(self, now):
        if self.last_smeter_raw is None:
            return
        if now - self.last_smeter_log >= 1.0:
            self.smeter_csv.write(utc_now(), self.last_smeter_raw)
            self.last_smeter_log = now

    def run(self):
        deadline = self.deadline
        try:
            while True:
                if self.stop is not None and self.stop():
                    break
                now = time.monotonic()
                if deadline is not None and now >= deadline:
                    self.duration_reached = True
                    break
                wait = 30.0
                if deadline is not None:
                    wait = min(wait, max(0.1, deadline - time.monotonic()))
                try:
                    msg = self.ws.recv_binary(timeout=wait)
                except Exception as e:
                    self.log("stream error %s" % (e.__class__.__name__,))
                    break
                arrival = utc_now()
                samples = self.decoder.feed(msg)
                if self.decoder.smeter_raw is not None:
                    self.last_smeter_raw = self.decoder.smeter_raw
                if not self.started:
                    if not samples:
                        # Setup-only message; keep waiting for audio.
                        continue
                    self._start_new_file(arrival, samples)
                    self.started = True
                elif self.decoder.sample_rate != self.wav.sample_rate:
                    # Sample rate changed mid-stream; do not mix rates.
                    self.log("sample rate changed %d -> %d" % (
                        self.wav.sample_rate, self.decoder.sample_rate))
                    self._close_file()
                    self._start_new_file(arrival, samples)
                if samples:
                    self.wav.write(samples)
                    self.file_samples += len(samples)
                    self.file_smeter_end = self.last_smeter_raw
                self._log_smeter(time.monotonic())
                if self.file_samples >= self.file_limit:
                    self._split_file()
                now = time.monotonic()
                if now - self.last_status_log >= 60.0:
                    self.last_status_log = now
                    db = "" if self.last_smeter_raw is None else "%.1f" % (
                        self.last_smeter_raw / 10.0 - 127.0)
                    self.log("status samples=%d smeter_db=%s" % (
                        self.file_samples, db))
        finally:
            self._close_file()
            try:
                self.ws.close()
            except Exception:
                pass


def parse_args(argv=None):
    p = argparse.ArgumentParser(
        description="Record audio from a PA3FWM WebSDR to WAV.")
    p.add_argument("--host", default="wessex.hopto.org")
    p.add_argument("--port", type=int, default=8070)
    p.add_argument("--path", default="/~~stream?v=11")
    p.add_argument("--tls", action="store_true", help="use wss://")
    p.add_argument("--freq-khz", type=float, default=50660.0,
                   help="tuned frequency in kHz (default 50660.0 = 50.660 MHz)")
    p.add_argument("--mode", default="FM", choices=["FM", "AM", "USB", "LSB", "CW"])
    p.add_argument("--lo", type=float, default=None,
                   help="filter lower edge in kHz (default: mode default)")
    p.add_argument("--hi", type=float, default=None,
                   help="filter upper edge in kHz (default: mode default)")
    p.add_argument("--name", default="websdr-rec",
                   help="client name sent to the receiver")
    p.add_argument("--out", default="recordings",
                   help="output directory (default recordings)")
    p.add_argument("--minutes", type=float, default=10.0,
                   help="file length in minutes (default 10)")
    p.add_argument("--duration", type=float, default=0.0,
                   help="stop after this many seconds (0 = forever)")
    p.add_argument("--backoff", type=float, default=10.0,
                   help="first reconnect delay in seconds (default 10)")
    p.add_argument("--backoff-max", type=float, default=300.0,
                   help="maximum reconnect delay in seconds (default 300)")
    p.add_argument("--waterfall", dest="waterfall", action="store_true",
                   default=True,
                   help="also record the waterfall (default on)")
    p.add_argument("--no-waterfall", dest="waterfall", action="store_false",
                   help="record audio only")
    p.add_argument("--quiet", action="store_true")
    args = p.parse_args(argv)

    mode = args.mode.upper()
    if args.lo is None or args.hi is None:
        dlo, dhi = MODE_FILTER[mode.lower()]
        if args.lo is None:
            args.lo = dlo
        if args.hi is None:
            args.hi = dhi
    if args.lo >= args.hi:
        p.error("--lo must be less than --hi")
    if mode == "FM":
        # The page clamps the FM passband to +/-15 kHz. Anything narrower
        # loses part of the sweep deviation and buries it in the noise, so
        # the recorder never asks for less than the widest the page allows.
        if args.lo > -15.0:
            args.lo = -15.0
        if args.hi < 15.0:
            args.hi = 15.0
    if args.minutes <= 0:
        p.error("--minutes must be positive")
    args.mode = mode
    return args


def main(argv=None):
    args = parse_args(argv)
    log = Log(args.quiet)
    os.makedirs(args.out, exist_ok=True)
    # One connection to the public receiver at a time, enforced across all
    # output directories, not just this one.
    lock_path = os.path.join(tempfile.gettempdir(), "websdr-rec.lock")
    lock = Lock(lock_path)
    if not lock.acquire():
        log("another recorder holds the lock %s" % lock_path)
        return 2

    index = IndexCsv(os.path.join(args.out, "index.csv"))
    smeter_csv = SmeterCsv(os.path.join(args.out, "smeter.csv"))
    backoff = args.backoff
    stop = False

    def on_signal(signum, frame):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGTERM, on_signal)

    band = band_for_freq(args.freq_khz)
    query = tune_query(args.freq_khz, band, args.lo, args.hi, args.mode, args.name)
    log("tune %s" % query)
    prev_file_end_utc = None
    deadline = None
    if args.duration > 0:
        deadline = time.monotonic() + args.duration

    sink = None
    waterfall = None
    if args.waterfall:
        sink = WaterfallSink()
        waterfall = Waterfall(args, sink, log)
        waterfall.start()

    try:
        while not stop:
            if deadline is not None and time.monotonic() >= deadline:
                log("duration reached")
                break
            ws = None
            started = time.monotonic()
            try:
                ws = WebSocket(args.host, args.port, args.path, tls=args.tls)
                rtt = ws.connect()
                log("connected rtt=%.3fs" % rtt)
                ws.send_text(tune_query(args.freq_khz, band, args.lo, args.hi,
                                        args.mode, args.name))
                session = Session(ws, args, rtt, log, index, smeter_csv,
                                  args.out, prev_file_end_utc, deadline,
                                  lambda: stop, sink)
                session.run()
                prev_file_end_utc = session.prev_file_end_utc
                if session.duration_reached:
                    log("duration reached")
                    break
                if stop:
                    break
                log("connection ended")
            except Exception as e:
                log("connect error %s: %s" % (e.__class__.__name__, e))
            finally:
                if ws is not None:
                    try:
                        ws.close()
                    except Exception:
                        pass
            if stop:
                break
            # Reset backoff after a connection that ran for a while.
            if time.monotonic() - started >= 60.0:
                backoff = args.backoff
            delay = min(backoff, args.backoff_max)
            log("reconnect in %.0fs" % delay)
            end = time.monotonic() + delay
            while time.monotonic() < end and not stop:
                if deadline is not None and time.monotonic() >= deadline:
                    stop = True
                    break
                time.sleep(min(1.0, end - time.monotonic()))
            backoff = min(backoff * 2.0, args.backoff_max)
    finally:
        if waterfall is not None:
            waterfall.stop.set()
            waterfall.join(timeout=15.0)
        if sink is not None:
            sink.close()
        index.close()
        smeter_csv.close()
        lock.release()
    return 0


if __name__ == "__main__":
    sys.exit(main())
