# Ladder replay

Finds the bursts in a discriminated 6 m trial recording, reads their headers, receives them through M0LTE.OfdmFm and writes one row per burst plus the per-carrier quality of each. It is the harness behind the analysis of the 2026-12-02 13:54 ladder in `TRIAL-6M.md`.

## Making the audio

The recordings are 48 kHz complex 16-bit IQ WAVs from the radarc OpenWebRX+ receiver. Demodulate one with the flat discriminator and write raw float32:

```sh
python3 tools/iqchain.py audio /path/to/20261202T135332Z_50.675MHz_iq.wav full.f32
```

## Running the replay

Build it on a machine with the .NET 10 SDK, with the trial repository and `M0LTE.OfdmFm` beside each other under the same parent (the project reference is `../../../M0LTE.OfdmFm/...`):

```sh
cd tools/ladder-replay
dotnet build -c Release
dotnet bin/Release/net10.0/Replay.dll scan full.f32 out/full
```

`scan` writes `out/full.bursts.csv` (one row per burst) and `out/full.qNNN.csv` (one row per carrier of each burst). The columns are documented by the header lines. `levels out/levels.csv` renders a burst of each format in the table and reports its rms, peak, crest factor, clipped samples and the deviation at the 5.2 kHz measured for a -1 dBFS tone. `candidates full.f32 160 205` lists every detector candidate in that window with its header read, which is how a missing burst is diagnosed.

The replay is not a test: it reads a recording and allocates freely. It was run with the recorder's WAV start time from `index.csv` set against the send log; the burst times in the CSV are from the start of the recording.
