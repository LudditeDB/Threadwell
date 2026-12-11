# Design Brief Response

Summary of AI-assisted design exploration for Threadwell's iPhone capture and Mac transcription experience.

## Turn 1 (brief sent as specified)

I'd position this as "Capture on iPhone. Understand on your own Mac." My suggested working name is **Tablelight** ("Private meeting capture for iPhone + Mac"). Availability not checked.

Deliverables: Tablelight_Concept_Kit.zip (4 PNGs + README.md + PRODUCT_AND_REPO_BRIEF.md; extracted in tablelight-concept-kit/).

### What will make it stand out
Apple's design examples reward interaction, innovation, accessibility, visual craft; Liquid Glass belongs primarily in navigation/controls with content legible underneath. Strong repos make the product understandable and claims inspectable (GitHub: clear purpose, getting-started, support, licensing, contribution guidance; VoiceInk and FluidAudio as examples).

Repo upgrades:
- Status table near top: meetingkit prototyped; iPhone app in design; queue/sync and Grok planned.
- Lead with working evidence: short CLI demo, permission-cleared sample audio, expected output, reproducible build.
- Report separate measurements: transcription accuracy, diarization quality, enrolled-speaker matching.
- Explain your contribution vs upstream model capabilities.
- Publish failure cases: overlapping speakers, unknown voices, interrupted recording, unavailable Mac, interrupted uploads.
- Honest privacy language: local transcription, separate optional cloud-summary boundary.

### Four-screen UX
| Screen | Layout | Defining behavior |
|---|---|---|
| 1. Capture + Live Activity | Local-save status > disclosure cue > timer/waveform > Pause/Finish > nav | Clear recording state. Lock Screen shows elapsed time, "Notify everyone," Stop; no names/transcript text. |
| 2. Offline queue | Paired Mac status > connectivity > queue > processing states > Check connection | States: Saved locally / Waiting for Mac / Verified on Mac / Processing. Audio retained until verified receipt. |
| 3. Transcript + Summary | Metadata > Transcript/Summary switch > timestamped speaker passages > playback > optional Grok entry | Uncertain voices stay "Speaker 3 - Review name." Summary sharing previews selected text; actions link to transcript evidence. |
| 4. People & privacy | Enrolled profiles > Add speaker > consent notice > recording controls > cloud/retention/device settings | Permission-based enrollment, voiceprint deletion, Grok sharing off by default, no stealth-recording setting. |

### Technical promises to keep precise
- Locked recording is a validation target. AudioRecordingIntent requires a Live Activity throughout recording; background transfers are subject to iOS scheduling. Describe Action Button capture as a configured gesture on supported devices; don't promise immediate sync.
- Tailscale gives encrypted connectivity; the app still needs durable queueing, authenticated pairing, integrity checks, acks, retries.
- Grok summaries send approved transcript text off-device; keep boundary visible; "not used for training" != "not retained."

### Consent notice (in README and UX brief)
> Before recording, notify everyone present and obtain any consent required by applicable law. You are responsible for complying with local recording, privacy, and voiceprint requirements. A recording indicator or an in-app acknowledgement does not establish other people's consent.

## Turn 2 (positioning refinement)

The bigger proposition is a private context engine that gives AI-assisted work a head start. Three outputs: full transcript, living stakeholder context, task-specific context packs.

### Name ideas
| Name | Conveys | Tagline |
|---|---|---|
| Threadwell | Continuity across conversations, people, work | Turn conversations into context your AI can use. |
| Workweave | Connecting fragmented discussions | Connect conversations. Improve what comes next. |
| Carryforward | Bringing knowledge/commitments into next task | Every conversation gives your next task a head start. |
| Context Loom | Engine that assembles useful context | Private context for better AI-assisted work. |

Preference: Threadwell for the product, meetingkit kept as engine; Context Loom makes dev-tool value most explicit. Availability unchecked.

### README positioning block
**Turn conversations into context your AI can use.**

Threadwell is being built as a private productivity amplifier for professionals who want their AI tools to understand the conversation, the people involved, and the work that comes next. Record on iPhone. Process on your own Mac. Keep a full transcript, build reviewable stakeholder context over time, and export the right amount of evidence for an email, brief, proposal, or AI agent.

| What it does | Value it creates |
|---|---|
| Captures spontaneous conversations and queues them for local processing | Reduces lost context and repeated manual briefing |
| Complete, timestamped transcripts with reviewable speaker names | Attributable evidence for users and AI tools |
| Aims to maintain speaker identity across supported languages and meetings | Continuity when conversations change language or continue later |
| Builds stakeholder context around priorities, commitments, stated working preferences | Helps tailor emails/deliverables to recipient and situation |
| Local Mac models for light synthesis and context maintenance | No cloud API token charges for those local steps |
| Full-evidence and compressed, task-specific exports | Fits relevant context into frontier-model budgets |

**Local by default. Cloud by choice.** Planned transcription, light synthesis, and context preparation run on your Mac. Optional Grok processing or exporting to another cloud model sends approved text outside your devices and may incur provider charges.

**Recording and voiceprint consent:** Before recording, notify everyone present and obtain any consent required by applicable law. Explain ongoing speaker matching and working-style memory, and obtain required permission before enabling them. You are responsible for complying with local recording, privacy, and voiceprint requirements. A recording indicator or an in-app acknowledgement does not establish other people's consent.

### Honest roadmap
| Stage | Status/scope |
|---|---|
| Mac foundation | meetingkit transcription, diarization, matching prototyped as reported; reproducible builds and measured accuracy still to publish |
| Reliable capture | Planned iPhone app, Action Button, Live Activity, durable queue, verified Mac handoff |
| Multilingual continuity | Planned validation of languages, code-switching, speaker matching within/across meetings |
| Local context engine | Planned local synthesis and user-reviewed stakeholder memory with evidence, freshness, correction, deletion controls |
| Context packs and integrations | Planned tiered exports first; optional Grok and scoped agent connectors after |

Multilingual transcription and cross-language speaker recognition need separate evaluation; FluidAudio provides building blocks, not proof of app accuracy.

### Quick screen updates
| Screen | Refinement |
|---|---|
| Capture | Keep focused: disclosure, state, timer, Finish. No memory/agent config. |
| Library | Separate "Transcript ready", "Context needs review", "Context pack ready". Synthesis failure must leave transcript available. |
| Meeting workspace | Transcript / Brief / Context views; suggested memory updates with Accept/Edit/Dismiss and timestamps. |
| Stakeholder context | Responsibilities, current priorities, commitments, confirmed working preferences; distinguish stated vs observed-pending-review vs user instruction. |
| Export sheet | Choose task, recipient, included history, destination, token budget; preview before sharing. |

Export tiers (illustrative): Full evidence (variable); Working brief (~3,000 tokens: decisions, commitments, risks, stakeholder context); Task pack (~1,000 tokens); Pocket brief (~300 tokens: essential facts, actions, open questions). Show destination-specific token counts or estimates; preserve owners, dates, amounts, uncertainty, dissent; flag too-small budgets; link to fuller evidence with controlled access.

Reviewer demo idea: compare the same deliverable from a generic prompt, full transcript, and compressed task pack, reporting factual quality and token usage.

(ChatGPT also saved Meeting_Context_Positioning_v2.md in the chat; not downloadable via browser, content summarized above.)
