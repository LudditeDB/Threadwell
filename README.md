# Threadwell (working name)

[![CI](https://github.com/LudditeDB/Threadwell/actions/workflows/ci.yml/badge.svg)](https://github.com/LudditeDB/Threadwell/actions/workflows/ci.yml)

**Turn conversations into context your AI can use.**

A private productivity amplifier for professionals who want their AI tools to understand the conversation, the people involved, and the work that comes next. Record on iPhone. Process on your own Mac. Keep a full transcript, build reviewable stakeholder context over time, and export the right amount of evidence for an email, brief, proposal, or AI agent.

> **Recording and voiceprint consent:** Before recording, notify everyone present and obtain any consent required by applicable law. Explain ongoing speaker matching and working-style memory, and obtain required permission before enabling them. You are responsible for complying with local recording, privacy, and voiceprint requirements. A recording indicator or an in-app acknowledgement does not establish other people's consent.

> **Status: early open-source milestone.** The local-first Python CLI and local web UI (`threadwell`: transcript schema validation, token-tiered brief generation, incremental living stakeholder context notes, optional local Ollama adapter, and an Apple Liquid Glass PWA accessible on Mac and iPhone over local Wi-Fi) are implemented and covered by `pytest`. The Swift Mac transcription prototype (`mac/meetingkit`) and AMI benchmark prep scripts exist in the repo; the native iPhone app is in design (concept mockups below). Working name candidates also include Tablelight, Workweave, Carryforward, and Context Loom (availability not checked).

## Quickstart

Run Threadwell completely offline with zero cloud API keys:

```bash
pip install -e ".[dev]"
threadwell brief examples/sample-meeting/transcript.json --tier all --out ./out && threadwell context examples/sample-meeting/transcript.json --store ./out/stakeholder-context
threadwell ui
```

Run tests anytime with `pytest`, or validate any transcript JSON file directly with `threadwell validate examples/sample-meeting/transcript.json`.

### Local Web UI (`threadwell ui` for Mac & iPhone Wi-Fi)

Launch the interactive 4-screen web workspace (`0.0.0.0:8765` by default):

```bash
threadwell ui
```

When started, `threadwell ui` prints both your Mac URL (`http://localhost:8765`) and your local Wi-Fi URL (`http://<local-lan-ip>:8765`) for iPhone Safari (with "Add to Home Screen" PWA support). All uploaded transcripts, audio clips, briefs, and living stakeholder context notes stay locally inside `.threadwell-local/` (gitignored), pre-seeded with the anonymized sample meeting so you can explore Capture, Queue, Transcript & 4-Tier Briefs, and People & Privacy immediately.

### Optional local model on Apple Silicon (Ollama)

Threadwell runs deterministically offline by default. If you want local Mac LLM synthesis on Apple Silicon via [Ollama](https://ollama.com) (`http://localhost:11434`, zero cloud API calls), pull a local model such as `qwen3.5:9b` and pass `--ollama-model`:

```bash
ollama pull qwen3.5:9b
threadwell brief examples/sample-meeting/transcript.json --tier working --out ./out --ollama-model qwen3.5:9b
threadwell context examples/sample-meeting/transcript.json --store ./out/stakeholder-context --ollama-model qwen3.5:9b
```

If Ollama is not running or returns invalid JSON, Threadwell logs a warning and falls back cleanly to the deterministic offline engine without losing transcript access. Override the endpoint with `--ollama-url` or `OLLAMA_HOST`.

## Sample Outputs

Inspect real CLI outputs generated from the synthetic, anonymized 44-turn multilingual sample meeting ([`examples/sample-meeting/transcript.json`](examples/sample-meeting/transcript.json) — fictional speakers; zero real audio or personal data):

| Output | Tier Budget | Measured Tokens (`cl100k-approx`) | vs. Raw Transcript (`3,742` tokens) | Committed File |
| --- | --- | --- | --- | --- |
| Full evidence transcript | Unbounded | `7,721` | `0.48x` (`+106.3%` anchor/metadata expansion) | [`full.md`](examples/sample-meeting/outputs/full.md) |
| Working brief | `<= 3,000` tokens | `2,278` | `1.64x` (`39.1%` reduction) | [`working.md`](examples/sample-meeting/outputs/working.md) |
| Task execution pack | `<= 1,000` tokens | `941` | `3.98x` (`74.9%` reduction) | [`task.md`](examples/sample-meeting/outputs/task.md) |
| Pocket brief | `<= 300` tokens | `275` | `13.61x` (`92.7%` reduction) | [`pocket.md`](examples/sample-meeting/outputs/pocket.md) |

**Living stakeholder context notes** generated from the same run (working-style memory with dated evidence pointers):

- Index: [`examples/sample-meeting/outputs/stakeholder-context/INDEX.md`](examples/sample-meeting/outputs/stakeholder-context/INDEX.md)
- Speakers: [`elena-vargas.md`](examples/sample-meeting/outputs/stakeholder-context/elena-vargas.md) · [`kenji-takahashi.md`](examples/sample-meeting/outputs/stakeholder-context/kenji-takahashi.md) · [`camille-laurent.md`](examples/sample-meeting/outputs/stakeholder-context/camille-laurent.md) · [`lukas-brenner.md`](examples/sample-meeting/outputs/stakeholder-context/lukas-brenner.md)

## What it does vs value it creates

| What it does | Value it creates |
|---|---|
| Captures spontaneous conversations and queues them for local processing | Reduces lost context and repeated manual briefing |
| Complete, timestamped transcripts with reviewable speaker names | Attributable evidence for users and AI tools |
| Aims to maintain speaker identity across supported languages and meetings | Continuity when conversations change language or continue later |
| Builds stakeholder context around priorities, commitments, stated working preferences | Helps tailor emails and deliverables to each person and situation |
| Local Mac models for light synthesis and context maintenance | No cloud API token charges for those local steps |
| Full-evidence and compressed, task-specific exports | Fits relevant context into frontier-model budgets |

**Local by default. Cloud by choice.** Planned transcription, light synthesis, and context preparation run on your Mac. Optional Grok processing or exporting to another cloud model sends approved text outside your devices and may incur provider charges.

## Planned architecture

```mermaid
flowchart LR
    A["Action Button<br/>(instant start)"] --> B["iPhone app<br/>record + offline queue"]
    B -- "Tailscale (private network)" --> C["Mac Mini<br/>local pipeline"]
    C --> D["Speech-to-text<br/>Parakeet TDT"]
    C --> E["Speaker diarization<br/>Nemotron 3"]
    C --> F["Speaker embeddings<br/>CAM++ voiceprints"]
    D --> G["Transcript with<br/>named speakers"]
    E --> G
    F --> G
    G --> H["Local stakeholder<br/>context + export tiers"]
    G -. "optional, approved text" .-> I["Grok<br/>summary"]
    G --> J["Transcript back<br/>in the iPhone app"]
    H --> J
    I -.-> J
```

| Stage | Plan | Status |
|---|---|---|
| Capture | Action Button starts recording instantly; works offline; visible consent cue | Design |
| Sync | Recordings queue on the phone and upload to the Mac Mini over Tailscale once online | Design |
| Transcription | Parakeet TDT (v3 or Ultra) via [FluidAudio](https://github.com/FluidInference/FluidAudio), on-device on Apple silicon | Prototype CLI (`mac/meetingkit`) |
| Diarization | NVIDIA Nemotron 3 Diarization via FluidAudio | Prototype CLI (`mac/meetingkit`) |
| Speaker names | CAM++ speaker embeddings per diarized speaker, matched against enrolled voiceprints | Embeddings produced by the CLI; matching not built yet |
| Stakeholder context | Local working-style memory (priorities, commitments, preferences) with consent gate and incremental merge | Working CLI (`threadwell context`) |
| Token-optimized exports | Full evidence transcript plus token-budgeted working (`<=3,000`), task (`<=1,000`), and pocket (`<=300`) packs | Working CLI (`threadwell brief`) |
| Summaries | Optional Grok summaries from approved transcript text | Planned, not wired yet |
| Return path | Transcript (and later summary / context pack) sent back to the iPhone app | Planned |

## Design concepts

Generated visual direction for the iPhone app (not screenshots of a shipped product). Full UX brief: [`docs/PRODUCT_AND_REPO_BRIEF.md`](docs/PRODUCT_AND_REPO_BRIEF.md). ChatGPT research notes: [`docs/CHATGPT_DESIGN_BRIEF.md`](docs/CHATGPT_DESIGN_BRIEF.md).

| Capture and Lock Screen | Offline queue |
| --- | --- |
| ![Design concept: visible recording timer, disclosure reminder, stop control and Lock Screen Live Activity](assets/design/capture.png) | ![Design concept: recordings saved locally while the paired Mac is unavailable](assets/design/queue.png) |

| Transcript and optional Grok entry | People and privacy |
| --- | --- |
| ![Design concept: named speakers, uncertain speaker needing review, optional cloud sharing](assets/design/transcript.png) | ![Design concept: enrolled speakers, recording disclosure, Grok sharing disabled](assets/design/people-privacy.png) |

## What is in this repo

```
.
├── README.md
├── LICENSE                      MIT
├── pyproject.toml               Python package metadata and `threadwell` CLI entry point
├── .github/workflows/ci.yml     GitHub Actions CI (ruff + pytest + CLI smoke checks)
├── threadwell/                  Local-first Python package (schema, briefs, context, Ollama, local web UI)
│   └── web/static/              Apple Liquid Glass PWA frontend and icons
├── tests/                       pytest unit, integration, fallback, and hygiene suite
├── examples/sample-meeting/     Anonymized multilingual sample transcript and committed CLI outputs
├── assets/design/               iPhone app concept mockups
├── docs/                        Product/UX brief and design research notes
├── mac/
│   └── meetingkit/              Swift command-line tool for the Mac Mini pipeline
│       ├── Package.swift
│       └── Sources/meetingkit/main.swift
└── benchmarks/
    └── ami/                     Scripts to benchmark against the public AMI meeting corpus
        ├── fetch_ami.sh         Downloads AMI ES2004a audio + annotations (not committed)
        └── prep.py              Builds a 10-minute clip and reference transcript / speaker segments
```

The iPhone app will live under `ios/` once its design is settled.

### `meetingkit` (Mac)

A small Swift CLI on top of FluidAudio. It resamples audio to 16 kHz and can run:

- **speech-to-text** with Parakeet TDT v3 or Ultra, with word-level timestamps and confidence;
- **speaker diarization** with Nemotron 3 (presets such as `offline` and `fast32`);
- **speaker embeddings** (CAM++, 192 dimensions), one per detected speaker, computed from parts where only that speaker talks.

It writes a JSON file with the transcript, words, speaker segments, embeddings, timings and peak memory use.

```bash
cd mac/meetingkit
swift build -c release

# Transcribe + diarize + compute speaker embeddings
.build/release/meetingkit run path/to/meeting.wav --out meeting.json \
  --asr v3 --diar offline --embed yes

# Embedding for one clip (for example, to enrol a voiceprint)
.build/release/meetingkit embed path/to/clip.wav --start 5 --end 25
```

Requires macOS 14 or later on Apple silicon. Models are downloaded by FluidAudio on first run.

Changes from the original working copy: the package now depends on FluidAudio from GitHub (from 0.17.0) instead of a local checkout, and two stray `await` keywords on the synchronous `CampPlusEmbedder.embed(audio:)` call were removed. The tool has not been compiled from this staged copy yet.

### Benchmarks (AMI)

`benchmarks/ami` holds scripts to prepare a public test meeting, ES2004a from the [AMI Meeting Corpus](https://groups.inf.ed.ac.uk/ami/corpus/), so transcription and diarization accuracy can be measured against human annotations. The corpus data itself (audio, annotations and derived reference files) is **not** included in this repo.

```bash
cd benchmarks/ami
./fetch_ami.sh
python3 prep.py          # default: first 10 minutes
```

No benchmark results are published yet.

## Roadmap

- [x] Prototype Mac CLI: Parakeet transcription, Nemotron 3 diarization, CAM++ speaker embeddings
- [x] Benchmark prep scripts for AMI ES2004a
- [x] iPhone app design concepts and consent-first UX brief
- [x] Local stakeholder context engine, token-tiered export CLI (`threadwell`), optional Ollama adapter, and `pytest` CI
- [x] Interactive local web UI + PWA (`threadwell ui`) for Mac and iPhone Wi-Fi across all 4 screens
- [ ] Run and publish benchmark results (word error rate, diarization error rate, speed, memory)
- [ ] Voiceprint enrolment and matching, so regular speakers get real names
- [ ] Pipeline orchestration on the Mac Mini: receive upload, process, store transcript
- [ ] iPhone app: Action Button instant recording, offline queue, Tailscale sync, transcript view
- [ ] Optional Grok summaries from approved transcript text
- [ ] Send transcripts and context packs back to the iPhone app

## Privacy

Meeting recordings can contain confidential conversations. The design keeps audio and transcripts on the user's own devices (iPhone and Mac Mini, connected over a private Tailscale network). Optional cloud summaries only send text the user has reviewed and approved. This repository contains no recordings, transcripts, voiceprints, network addresses or credentials, and none should ever be committed.

## Credits and licences

- Project code: [MIT](LICENSE).
- [FluidAudio](https://github.com/FluidInference/FluidAudio): Apache-2.0.
- NVIDIA Parakeet and Nemotron models, and the CAM++ speaker model, are downloaded by FluidAudio at runtime and keep their own licences.
- [AMI Meeting Corpus](https://groups.inf.ed.ac.uk/ami/corpus/): CC BY 4.0. Used only as a downloadable benchmark; not redistributed here.
- Design mockups and positioning brief were prepared with ChatGPT (GPT-6.1 Sol High) as research and visual direction, not as verified product claims.
