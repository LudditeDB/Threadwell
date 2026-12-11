// meetingkit: local meeting transcription helpers on top of FluidAudio.
//   meetingkit run <audio> --out <file.json> [--asr v3|ultra|none] [--diar offline|fast32|fast128|none] [--embed yes|no]
//   meetingkit embed <audio> [--start s --end s]   -> prints JSON {"embedding":[...]} (CAM++ 192-d)
import Foundation
import FluidAudio
import Darwin

func peakRSSMB() -> Double {
    var u = rusage(); getrusage(RUSAGE_SELF, &u)
    return Double(u.ru_maxrss) / 1_048_576.0   // macOS reports bytes
}
func opt(_ args: [String], _ name: String, _ def: String) -> String {
    if let i = args.firstIndex(of: name), i + 1 < args.count { return args[i + 1] }
    return def
}
func log(_ s: String) { FileHandle.standardError.write((s + "\n").data(using: .utf8)!) }

struct Word: Codable { var word: String; var start: Double; var end: Double; var confidence: Double }
struct Seg: Codable { var speaker: Int; var start: Double; var end: Double }

func mergeTokens(_ toks: [TokenTiming]) -> [Word] {
    var out: [Word] = []
    var cur = ""; var s = 0.0; var e = 0.0; var confs: [Float] = []
    func flush() {
        let w = cur.trimmingCharacters(in: .whitespacesAndNewlines)
        if !w.isEmpty { out.append(Word(word: w, start: s, end: e, confidence: Double(confs.reduce(0,+)) / Double(max(confs.count,1)))) }
        cur = ""; confs = []
    }
    for t in toks {
        var tok = t.token.replacingOccurrences(of: "\u{2581}", with: " ")
        if tok.hasPrefix(" ") || cur.isEmpty {
            flush(); s = t.startTime
            tok = String(tok.drop(while: { $0 == " " }))
        }
        cur += tok; e = t.endTime; confs.append(t.confidence)
    }
    flush()
    return out
}

func speakerEmbeddings(samples: [Float], segs: [Seg], embedder: CampPlusEmbedder) async throws -> [String: [Float]] {
    // For each speaker: use segments where only that speaker talks, longest first, up to 60 s total.
    var result: [String: [Float]] = [:]
    let speakers = Set(segs.map { $0.speaker })
    for spk in speakers.sorted() {
        let own = segs.filter { $0.speaker == spk }
        let others = segs.filter { $0.speaker != spk }
        var pieces: [(Double, Double)] = []
        for sg in own {
            // subtract overlaps with other speakers
            var parts = [(sg.start, sg.end)]
            for o in others {
                parts = parts.flatMap { p -> [(Double, Double)] in
                    if o.end <= p.0 || o.start >= p.1 { return [p] }
                    var r: [(Double, Double)] = []
                    if o.start > p.0 { r.append((p.0, o.start)) }
                    if o.end < p.1 { r.append((o.end, p.1)) }
                    return r
                }
            }
            pieces += parts.filter { $0.1 - $0.0 >= 1.0 }
        }
        pieces.sort { ($0.1 - $0.0) > ($1.1 - $1.0) }
        var buf: [Float] = []; var total = 0.0
        for p in pieces {
            let a = max(0, Int(p.0 * 16000)), b = min(samples.count, Int(p.1 * 16000))
            if b > a { buf += samples[a..<b]; total += p.1 - p.0 }
            if total >= 60 { break }
        }
        if total >= 2 { result["SPEAKER_\(spk + 1)"] = try embedder.embed(audio: buf) }
    }
    return result
}

let args = Array(CommandLine.arguments.dropFirst())
guard let cmd = args.first, args.count >= 2 else {
    log("usage: meetingkit run <audio> --out <json> [--asr v3|ultra|none] [--diar offline|fast32|none] [--embed yes|no]\n       meetingkit embed <audio> [--start s] [--end s]")
    exit(2)
}
let audioURL = URL(fileURLWithPath: args[1])
do {
    let t0 = Date()
    var samples = try AudioConverter(sampleRate: 16_000).resampleAudioFile(audioURL)
    let duration = Double(samples.count) / 16000.0
    if cmd == "embed" {
        let st = Double(opt(args, "--start", "0")) ?? 0
        let en = Double(opt(args, "--end", "\(duration)")) ?? duration
        samples = Array(samples[max(0, Int(st * 16000))..<min(samples.count, Int(en * 16000))])
        let emb = try await CampPlusEmbedder.load()
        let v = try emb.embed(audio: samples)
        let data = try JSONSerialization.data(withJSONObject: ["model": "campplus", "seconds": Double(samples.count) / 16000.0, "embedding": v])
        FileHandle.standardOutput.write(data)
        exit(0)
    }
    guard cmd == "run" else { log("unknown command \(cmd)"); exit(2) }
    let outPath = opt(args, "--out", "out.json")
    let asrName = opt(args, "--asr", "v3")
    let diarName = opt(args, "--diar", "offline")
    let doEmbed = opt(args, "--embed", "yes") == "yes"
    var out: [String: Any] = ["audio": audioURL.path, "duration": duration]
    var timings: [String: Double] = ["load_audio": Date().timeIntervalSince(t0)]

    if asrName != "none" {
        let version: AsrModelVersion = asrName == "ultra" ? .ultra : .v3
        let tl = Date()
        let models = try await AsrModels.downloadAndLoad(version: version)
        let mgr = AsrManager(config: .default)
        try await mgr.loadModels(models)
        timings["asr_load"] = Date().timeIntervalSince(tl)
        let ta = Date()
        var state = TdtDecoderState.make(decoderLayers: await mgr.decoderLayerCount)
        let r = try await mgr.transcribe(samples, decoderState: &state)
        timings["asr"] = Date().timeIntervalSince(ta)
        let words = mergeTokens(r.tokenTimings ?? [])
        out["asr"] = ["engine": "parakeet-tdt-\(asrName)", "text": r.text,
                      "words": words.map { ["word": $0.word, "start": $0.start, "end": $0.end, "confidence": $0.confidence] }]
        log("asr done: \(words.count) words in \(String(format: "%.1f", timings["asr"]!)) s")
    }
    var segs: [Seg] = []
    if diarName != "none" {
        guard let cfg = Nemotron3Config.preset(named: diarName) else { log("unknown diar preset"); exit(2) }
        let tl = Date()
        let models = try await Nemotron3Models.loadFromHuggingFace(config: cfg)
        let diar = Nemotron3Diarizer(config: cfg, models: models)
        timings["diar_load"] = Date().timeIntervalSince(tl)
        let td = Date()
        let (probs, frames) = try diar.processComplete(samples)
        let raw = Nemotron3Diarizer.segments(probabilities: probs, frameCount: frames)
        timings["diar"] = Date().timeIntervalSince(td)
        segs = raw.map { Seg(speaker: $0.speakerIndex, start: Double($0.startSeconds), end: Double($0.endSeconds)) }.sorted { $0.start < $1.start }
        out["diarization"] = ["engine": "nemotron3-\(diarName)",
                              "segments": segs.map { ["speaker": "SPEAKER_\($0.speaker + 1)", "start": $0.start, "end": $0.end] }]
        log("diarization done: \(segs.count) segments, \(Set(segs.map{$0.speaker}).count) speakers")
        if doEmbed && !segs.isEmpty {
            let te = Date()
            let emb = try await CampPlusEmbedder.load()
            let embs = try await speakerEmbeddings(samples: samples, segs: segs, embedder: emb)
            timings["embed"] = Date().timeIntervalSince(te)
            out["speaker_embeddings"] = ["model": "campplus-192", "vectors": embs]
        }
    }
    timings["total"] = Date().timeIntervalSince(t0)
    out["timings"] = timings
    out["peak_rss_mb"] = peakRSSMB()
    let data = try JSONSerialization.data(withJSONObject: out, options: [.prettyPrinted, .sortedKeys])
    try data.write(to: URL(fileURLWithPath: outPath))
    log(String(format: "done in %.1f s, peak RSS %.0f MB", timings["total"]!, peakRSSMB()))
} catch {
    log("ERROR: \(error)")
    exit(1)
}
