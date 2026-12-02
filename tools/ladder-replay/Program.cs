using System.Globalization;
using System.Text;
using M0LTE.OfdmFm;

namespace LaneA10;

/// <summary>
/// Item 10's replay: finds the bursts in a raw 48 kHz float discriminator recording, reads their headers, receives
/// them through the library and writes one row per burst plus the per-carrier quality of each.
/// Also renders bursts to measure what level the host puts on the wire.
/// </summary>
internal static class Program
{
    private const int Rate = 48000;

    private static int Main(string[] args)
    {
        if (args.Length < 2)
        {
            Console.Error.WriteLine("usage: Replay scan <raw.f32> <out-prefix> [start-s end-s]");
            Console.Error.WriteLine("       Replay levels <out.csv>");
            return 2;
        }

        switch (args[0])
        {
            case "scan":
                Scan(args[1], args[2], args.Length > 4
                    ? (double.Parse(args[3], CultureInfo.InvariantCulture), double.Parse(args[4], CultureInfo.InvariantCulture))
                    : (0.0, double.PositiveInfinity));
                return 0;
            case "levels":
                Levels(args[1]);
                return 0;
            case "candidates":
                Candidates(args[1], args.Length > 3
                    ? (double.Parse(args[2], CultureInfo.InvariantCulture), double.Parse(args[3], CultureInfo.InvariantCulture))
                    : (0.0, double.PositiveInfinity));
                return 0;
            default:
                Console.Error.WriteLine($"unknown command {args[0]}");
                return 2;
        }
    }

    private static float[] ReadRaw(string path)
    {
        byte[] bytes = File.ReadAllBytes(path);
        if (bytes.Length % 4 != 0)
        {
            throw new InvalidDataException($"{path} is not a whole number of float32 samples.");
        }

        var samples = new float[bytes.Length / 4];
        Buffer.BlockCopy(bytes, 0, samples, 0, bytes.Length);
        return samples;
    }

    private static void Candidates(string audioPath, (double From, double To) window)
    {
        float[] audio = ReadRaw(audioPath);
        var found = new List<(int Index, FormatOpening Opening, double Peak)>();
        foreach (FormatOpening opening in new[] { FormatOpening.Full, FormatOpening.UpTo3000Hz, FormatOpening.UpTo1500Hz })
        {
            foreach (BurstCandidate c in BurstFinder.Find(audio, opening, out _))
            {
                found.Add((c.Index, opening, c.Peak));
            }
        }

        found.Sort((a, b) => a.Index.CompareTo(b.Index));
        var reader = new HeaderReader();
        foreach ((int index, FormatOpening opening, double peak) in found)
        {
            double t = index / (double)Rate;
            if (t < window.From || t >= window.To)
            {
                continue;
            }

            bool read = reader.TryRead(audio, index, opening, out BurstHeader header);
            Console.WriteLine(string.Create(CultureInfo.InvariantCulture,
                $"{t:0.000} {index} {opening} peak {peak:0.0000} read {read} {(read ? $"fmt {header.Format} kind {header.Kind} symbols {header.PayloadSymbols}" : "")}"));
        }
    }

    private static void Scan(string audioPath, string outPrefix, (double From, double To) window)
    {
        float[] audio = ReadRaw(audioPath);
        Console.WriteLine($"# {audioPath}: {audio.Length} samples, {audio.Length / (double)Rate:0.000} s");

        var found = new List<(int Index, FormatOpening Opening, double Peak)>();
        foreach (FormatOpening opening in new[] { FormatOpening.Full, FormatOpening.UpTo3000Hz, FormatOpening.UpTo1500Hz })
        {
            List<BurstCandidate> list = BurstFinder.Find(audio, opening, out double threshold);
            Console.WriteLine($"# {opening}: {list.Count} candidates, threshold {threshold:0.0000}");
            foreach (BurstCandidate c in list)
            {
                found.Add((c.Index, opening, c.Peak));
            }
        }

        found.Sort((a, b) => a.Index != b.Index ? a.Index.CompareTo(b.Index) : b.Peak.CompareTo(a.Peak));

        var reader = new HeaderReader();
        var tracked = new TrackedReceiver();
        var openingReceiver = new PayloadReceiver();
        var rows = new List<string>();
        var qualityRows = new List<(int Seq, string[] Rows)>();
        int fromSample = (int)Math.Max(0, window.From * Rate);
        int toSample = (int)Math.Min(audio.Length, window.To * Rate);
        var seen = new List<(int Start, int End)>();
        int seq = 0;

        int cursor = 0;
        while (cursor < found.Count)
        {
            int groupStart = found[cursor].Index;
            var group = new List<(int Index, FormatOpening Opening, double Peak)>();
            while (cursor < found.Count && found[cursor].Index - groupStart < BurstRenderer.SymbolSamples)
            {
                group.Add(found[cursor]);
                cursor++;
            }

            group.Sort((a, b) => b.Peak.CompareTo(a.Peak));
            int index = group[0].Index;
            if (index < fromSample || index >= toSample)
            {
                continue;
            }

            if (seen.Any(s => index >= s.Start && index < s.End))
            {
                continue;
            }

            bool got = false;
            BurstHeader header = default;
            FormatOpening opening = group[0].Opening;
            foreach ((int gi, FormatOpening go, double gp) in group)
            {
                if (reader.TryRead(audio, gi, go, out header))
                {
                    index = gi;
                    opening = go;
                    got = true;
                    break;
                }
            }

            if (!got)
            {
                continue;
            }

            int known = HeaderReader.TrainingSymbolCount(StandardFormats.Describe(header.Format).Opening)
                + HeaderReader.HeaderSymbolCount(StandardFormats.Describe(header.Format).Opening);
            int end = index + (known + Math.Max(header.PayloadSymbols, 0)) * BurstRenderer.SymbolSamples;
            seen.Add((index, end));

            if (header.Kind is not (BurstKind.Data or BurstKind.Identification) || header.PayloadSymbols <= 0)
            {
                rows.Add(Row(seq++, index, header, false, false, false, double.NaN, double.NaN, 0, false));
                continue;
            }

            if (index + (known + header.PayloadSymbols) * BurstRenderer.SymbolSamples > audio.Length)
            {
                rows.Add(Row(seq++, index, header, false, false, true, double.NaN, double.NaN, 0, false));
                continue;
            }

            int room = PayloadReceiver.PayloadRoom(header);
            byte[] payload = new byte[Math.Max(room, 0)];
            PayloadReceiveResult result = tracked.Receive(audio, index, header, reader.Bits, payload);
            bool decoded = result.Accepted && result.CheckPassed;
            double[]? quality = null;
            var openingQuality = new double[StandardFormats.FullBandCarriers];
            bool haveOpening = openingReceiver.MeasureOpening(audio, index, header, reader.Bits, openingQuality);
            double[]? liftedOpening = haveOpening ? openingQuality : null;
            if (decoded && tracked.HasResult)
            {
                quality = tracked.Quality.ToArray();
            }
            else if (haveOpening)
            {
                quality = openingQuality;
            }

            bool sudden = decoded && tracked.HasResult && tracked.Sudden;
            int guarded = decoded && tracked.HasResult ? tracked.GuardedCarriers : 0;
            double margin = double.NaN;
            double meanQuality = double.NaN;
            double meanSnr = double.NaN;
            double slope = double.NaN;
            double tilt = double.NaN;
            double required = RequiredSnrDb(header.Format);
            double openingSnr = double.NaN;
            double openingMargin = double.NaN;
            double payloadMinusOpening = double.NaN;
            if (quality is not null)
            {
                FormatSpec spec = StandardFormats.Describe(header.Format);
                double lift = (double)StandardFormats.FullBandCarriers / spec.Carriers * Math.Pow(10, spec.DriveDb / 10);
                qualityRows.Add((seq, QualityRows(index, header, quality, lift, required)));
                (meanQuality, meanSnr, slope, tilt, margin) = Summarise(header.Format, quality, lift);
                if (liftedOpening is not null)
                {
                    (_, openingSnr, _, _, openingMargin) = Summarise(header.Format, liftedOpening, lift);
                    double sum = 0;
                    int n = 0;
                    for (int c = 0; c < spec.Carriers; c++)
                    {
                        if (double.IsFinite(quality[c]) && quality[c] > 0 && double.IsFinite(liftedOpening[c]) && liftedOpening[c] > 0)
                        {
                            sum += 10 * Math.Log10(quality[c]) - 10 * Math.Log10(liftedOpening[c]);
                            n++;
                        }
                    }

                    payloadMinusOpening = n > 0 ? sum / n : double.NaN;
                }
            }

            rows.Add(Row(seq, index, header, decoded, result.Accepted, true, meanQuality, meanSnr, guarded, sudden,
                margin, required, slope, tilt, openingSnr, openingMargin, payloadMinusOpening));
            seq++;
        }

        rows.Insert(0, "seq,index,time_s,kind,format,kbps,carriers,payload_symbols,sender,dest,decoded,accepted,guarded,sudden,quality_mean_db,snr_mean_db,required_snr_db,margin_db,slope_db_per_khz,tilt_db,opening_snr_db,opening_margin_db,payload_minus_opening_db");
        File.WriteAllLines(outPrefix + ".bursts.csv", rows);
        foreach ((int s, string[] r) in qualityRows)
        {
            File.WriteAllLines($"{outPrefix}.q{s:000}.csv", r);
        }

        Console.WriteLine($"# {rows.Count} rows, {qualityRows.Count} quality sets written to {outPrefix}");
    }

    private static string Row(
        int seq, int index, BurstHeader header, bool decoded, bool accepted, bool isData,
        double meanQuality, double meanSnr, int guarded, bool sudden,
        double margin = double.NaN, double required = double.NaN, double slope = double.NaN, double tilt = double.NaN,
        double openingSnr = double.NaN, double openingMargin = double.NaN, double payloadMinusOpening = double.NaN)
    {
        FormatSpec spec = StandardFormats.Describe(header.Format);
        var sb = new StringBuilder();
        sb.Append(CultureInfo.InvariantCulture, $"{seq},{index},{index / (double)Rate:0.000},{header.Kind},{header.Format},{spec.KbitPerSecond:0.000},{spec.Carriers},{header.PayloadSymbols},{header.Sender},{header.Destination},");
        sb.Append(CultureInfo.InvariantCulture, $"{(isData ? (decoded ? 1 : 0) : -1)},{accepted},{guarded},{sudden},");
        sb.Append(CultureInfo.InvariantCulture, $"{meanQuality:0.00},{meanSnr:0.00},{required:0.00},{margin:0.00},{slope:0.000},{tilt:0.00},");
        sb.Append(CultureInfo.InvariantCulture, $"{openingSnr:0.00},{openingMargin:0.00},{payloadMinusOpening:0.00}");
        return sb.ToString();
    }

    private static string[] QualityRows(int index, BurstHeader header, double[] quality, double lift, double required)
    {
        FormatSpec spec = StandardFormats.Describe(header.Format);
        var rows = new List<string> { "carrier,hz,used,quality_db,snr_db,canonical_db,margin_db" };
        for (int c = 0; c < quality.Length; c++)
        {
            double q = quality[c];
            bool used = c < spec.Carriers;
            if (!double.IsFinite(q))
            {
                rows.Add(string.Create(CultureInfo.InvariantCulture, $"{c},{(9 + c) * Rate / 2048.0:0.0},{used},,,"));
                continue;
            }

            double snr = 10 * Math.Log10(Math.Max(q, 1e-12));
            double canonical = snr - 10 * Math.Log10(lift);
            rows.Add(string.Create(CultureInfo.InvariantCulture, $"{c},{(9 + c) * Rate / 2048.0:0.0},{used},{snr:0.00},{snr:0.00},{canonical:0.00},{snr - required:0.00}"));
        }

        return rows.ToArray();
    }

    private static (double MeanQuality, double MeanSnr, double Slope, double Tilt, double Margin) Summarise(int format, double[] quality, double lift)
    {
        FormatSpec spec = StandardFormats.Describe(format);
        int used = spec.Carriers;
        double sumQ = 0, sumS = 0, sumX = 0, sumY = 0, sumXX = 0, sumXY = 0;
        int n = 0;
        for (int c = 0; c < used; c++)
        {
            double q = quality[c];
            if (!double.IsFinite(q) || q <= 0)
            {
                continue;
            }

            double snr = 10 * Math.Log10(q);
            double hz = (9 + c) * Rate / 2048.0 / 1000.0;
            sumQ += 10 * Math.Log10(Math.Max(q, 1e-12));
            sumS += Math.Pow(10, snr / 10);
            sumX += hz;
            sumY += snr;
            sumXX += hz * hz;
            sumXY += hz * snr;
            n++;
        }

        if (n == 0)
        {
            return (double.NaN, double.NaN, double.NaN, double.NaN, double.NaN);
        }

        double meanQ = sumQ / n;
        double meanS = 10 * Math.Log10(sumS / n);
        double slope = (n * sumXY - sumX * sumY) / (n * sumXX - sumX * sumX);
        int quarter = Math.Max(1, used / 4);
        double low = 0, high = 0;
        int nl = 0, nh = 0;
        for (int c = 0; c < quarter; c++)
        {
            if (double.IsFinite(quality[c]) && quality[c] > 0)
            {
                low += 10 * Math.Log10(quality[c] * lift);
                nl++;
            }
        }

        for (int c = used - quarter; c < used; c++)
        {
            if (double.IsFinite(quality[c]) && quality[c] > 0)
            {
                high += 10 * Math.Log10(quality[c] * lift);
                nh++;
            }
        }

        double tilt = (nh > 0 ? high / nh : double.NaN) - (nl > 0 ? low / nl : double.NaN);
        var canonicalQuality = new double[quality.Length];
        for (int c = 0; c < quality.Length; c++)
        {
            canonicalQuality[c] = double.IsFinite(quality[c]) ? quality[c] / lift : double.NaN;
        }

        double margin = StandardFormats.MarginDb(format, canonicalQuality);
        return (meanQ, meanS, slope, tilt, margin);
    }

    /// <summary>The per-carrier SNR a flat path needs for the format to hold with no margin, in the canonical full-band full-drive scale.</summary>
    private static double RequiredSnrDb(int format)
    {
        FormatSpec spec = StandardFormats.Describe(format);
        double lift = (double)StandardFormats.FullBandCarriers / spec.Carriers * Math.Pow(10, spec.DriveDb / 10);
        var q = new double[StandardFormats.FullBandCarriers];
        double lo = -20, hi = 60;
        for (int i = 0; i < 24; i++)
        {
            double mid = (lo + hi) / 2;
            Array.Fill(q, Math.Pow(10, mid / 10) / lift);
            if (StandardFormats.MarginDb(format, q) > 0)
            {
                hi = mid;
            }
            else
            {
                lo = mid;
            }
        }

        return (lo + hi) / 2;
    }

    private static void Levels(string outPath)
    {
        int[] formats = { 180, 184, 186, 188, 189, 190, 191, 118, 120, 122, 124, 126, 84, 87, 90, 93, 192 };
        var rows = new List<string>
        {
            "format,kbps,carriers,drive_db,symbols,rms_dbfs,peak_dbfs,crest_db,limited_samples,limited_share,rms_dev_hz,peak_dev_hz"
        };
        var renderer = new BurstRenderer();
        var rand = new Random(12345);
        foreach (int format in formats)
        {
            FormatSpec spec = StandardFormats.Describe(format);
            int symbols = 4;
            var header = BurstHeader.Data(1, 2, format, symbols, 0);
            int capacity = PayloadCodec.Capacity(format, symbols);
            var payload = new byte[capacity];
            rand.NextBytes(payload);
            int total = renderer.SamplesFor(format, symbols);
            var samples = new float[total];
            int written = renderer.RenderData(header, payload, samples);
            int lead = BurstRenderer.DefaultLeadSamples;
            double sum = 0, peak = 0;
            int n = written - lead;
            for (int i = lead; i < written; i++)
            {
                double v = samples[i];
                sum += v * v;
                peak = Math.Max(peak, Math.Abs(v));
            }

            double rms = Math.Sqrt(sum / n);
            int limited = renderer.LimitedSamples;
            rows.Add(string.Create(CultureInfo.InvariantCulture,
                $"{format},{spec.KbitPerSecond:0.000},{spec.Carriers},{spec.DriveDb:0.0},{symbols},{20 * Math.Log10(rms):0.00},{20 * Math.Log10(peak):0.00},{20 * Math.Log10(peak / rms):0.00},{limited},{(double)limited / n:0.000000},{rms * 5200:0},{peak * 5200:0}"));
        }

        File.WriteAllLines(outPath, rows);
        Console.WriteLine(string.Join(Environment.NewLine, rows));
    }
}
