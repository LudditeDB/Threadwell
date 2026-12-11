# Tablelight: product, UX, and repository brief

Prepared 11 December 2026. All screens and app behavior in this document are proposals. The only reported implemented component is the developer's `meetingkit` Mac CLI prototype. No project source, repository URL, or builder-program rubric was supplied or reviewed.

## Positioning and naming

Recommended working name: **Tablelight**. Descriptor: **Private meeting capture for iPhone + Mac.**

The name suggests a visible presence at the table and leaves room for a distinctive identity. It is a creative proposal, not a verified available name. Retaining Meeting Capture as a descriptive repository name is reasonable while the product name is being decided.

Suggested GitHub description:

> Local Mac meeting-transcription prototype, with a native iPhone capture app in design. Named-speaker review, offline queue, and optional Grok summaries planned.

Suggested application pitch:

> I'm building a meeting recorder for conversations that happen away from a video call. The Mac transcription and speaker-matching pipeline is prototyped in Swift. Next I am turning it into a native iPhone-to-Mac workflow with durable offline capture, visible recording disclosure, and optional, explicitly approved cloud summaries.

Avoid unmeasured accuracy percentages, guaranteed identification, "100% offline" across the whole product, "never touches the cloud", guaranteed locked recording, or shipped-app badges before those claims are established.

## What the research suggests

Apple's Design Awards recognize interaction, innovation, inclusivity, visual craft, and other qualities. The useful lesson for this product is to make the central task effortless, use native platform behavior, and treat accessibility as part of the initial design. A glass-heavy render alone is not evidence of product quality. This is a design recommendation, not an assertion about a particular builder program's scoring rubric. [1]

Apple's materials guidance places Liquid Glass primarily in navigation and controls, above readable content. Use glass for the tab capsule, toolbar, segmented controls, and recording controls. Keep long transcript passages on quiet surfaces. Support light mode, Reduce Transparency, Increase Contrast, Dynamic Type, VoiceOver, and Reduce Motion even though this concept set shows dark mode. [2]

GitHub recommends a README explaining purpose, usefulness, getting started, help, and maintainership. Its community checklist includes licensing, contribution guidance, and other community files. Strong developer-facing examples pair product evidence with practical setup and dependency attribution: VoiceInk separates download/build/contribution paths; FluidAudio exposes examples, model documentation, benchmarks, and third-party licenses. Borrow that structure without inheriting their performance claims. [3][4][5][6]

For an unspecified grant or builder program, the recommendation is to make value, authorship, current evidence, and the next technical milestone easy to assess. This is an editorial judgment; the program's actual requirements remain unknown.

## Product principles

1. A fast start must still produce a visible, unambiguous recording state.
2. Captured audio is precious: connection failure must not destroy it.
3. "Who spoke" and "who that person is" are separate inference problems.
4. The user should be able to see which device holds the audio and which service receives any shared text.
5. Corrections, interruptions, and recovery deserve as much care as the happy path.

## Navigation and visual system

Three persistent destinations: Capture, Library, People. Transcript is a Library detail. Consent, cloud sharing, retention, and device controls are accessible through People & privacy, with relevant shortcuts in Capture and Library.

Use near-black navy surfaces, mint as an action accent, amber for attention, and red with an explicit Recording label during capture. Pair every status color with text or an icon. Apply native semantic text styles and layouts that reflow at accessibility sizes. Target at least 44-point touch areas. Waveforms are secondary feedback and never the only indication that recording is active.

The generated images are visual direction, not pixel-exact specifications or native SwiftUI output. Layout and accessibility require implementation testing.

## Screen 1: instant capture and Lock Screen activity

### Structured wireframe, top to bottom

| Region | Content | Behavior |
| --- | --- | --- |
| Header | Tablelight; local-save status | Show paired-device/setup access before capture |
| Disclosure | Before capture: "Tell everyone before recording. Obtain required consent." | Persistent plain-language reminder |
| Primary state | Recording label, red dot, elapsed time | Only claim recording after the audio session is actually writing |
| Feedback | Waveform and input-health text | No live transcript implied; detect silence/unavailable input |
| Controls | Large Record, or Pause and Finish while active | Finish saves; discard is a separate confirmed action |
| Setup cue | Configure Action Button / Ready | Explain the supported press-and-hold gesture and Shortcut setup |
| Navigation | Capture / Library / People | Recording remains obvious after navigation |

First-run setup is completed while unlocked: microphone permission, notification of recording obligations, pairing, and Action Button configuration. An acknowledgement records the user's understanding, not other participants' consent. The user must notify participants and obtain required consent before each recording, including quick starts. A stricter mode can require a per-session confirmation in the app; document that this adds friction and may require unlocking.

Proposed quick start: a configured press-and-hold of the hardware Action Button invokes the recording intent after setup, subject to platform permissions and supported lock states. Haptic feedback confirms a real start, not merely that an intent fired. A second trigger must be idempotent or have a documented stop/pause mapping, never create overlapping recorders.

Lock Screen Live Activity: app mark, red dot plus "Recording", elapsed time, small "Notify everyone" cue, one Stop control. Keep meeting names, people, transcript, and summaries out of this public surface. Expanded in-app disclosure remains prominent; the compact cue does not represent verified participant consent. Dynamic Island should show recording status with readable compact/expanded variants. [7]

Apple's `AudioRecordingIntent` documentation requires an active Live Activity for the duration of recording on the relevant platforms. Handle disabled/unavailable Live Activities explicitly, and do not silently fall back to invisible recording. A user can disable system Live Activities; "Always on" in the concept expresses an app requirement, not the ability to override system settings. Locked initiation, first unlock after reboot, app termination, permission denial, and OS support must be tested before release. [8]

Interruption states: phone call, audio route change, Bluetooth loss, microphone denial, storage full, low storage, and app/process termination. Show the true state, preserve recoverable audio, and distinguish Paused, Interrupted, Recovering, and Saved. Do not display an advancing capture timer while no audio is being written.

## Screen 2: offline queue and Mac sync

### Structured wireframe, top to bottom

| Region | Content | Behavior |
| --- | --- | --- |
| Header | Library; local recording count | Search and filters can follow the MVP |
| Destination | Home Mac mini; last contact | Separate network reachability from receiver health |
| Connectivity | Mac reachable/unreachable; Tailscale connection check | Explain actionable failure without exposing private network details |
| Queue list | Title, duration, size, status | Each item opens details and retry/pause controls |
| Processing list | Received on Mac, Transcribing, Ready | Transfer completion and inference completion are different |
| Footer | "Saved on this iPhone" / "Verified on Mac" | Give precise custody and retention information |
| Action | Check connection / Sync now | Foreground retry; never promise a guaranteed start time |

Suggested item states: Saved locally, Waiting for network, Waiting for Mac, Waiting for iOS, Uploading, Verified on Mac, Processing on Mac, Ready, Needs attention. Show byte progress only when actually known. Hide completion estimates until backed by useful measurements.

The prototype should use a persistent manifest with stable recording IDs and bounded audio chunks, upload file-backed data over HTTPS to a paired receiver, verify hashes and durable receipt on the Mac, and make retries idempotent. Keep the phone copy until verification and the user's retention policy allow removal. Result retrieval back to the phone needs its own persistent status and retry behavior.

Tailscale is a connectivity layer, not a file queue or receiver. Direct and relayed connections are encrypted, but encrypted traffic may pass through relay infrastructure. Use an authenticated app receiver and least-privilege tailnet access; do not equate being on the same tailnet with app-level authorization. [9]

iOS background transfers support HTTP(S) and require file-backed uploads for survival after the app exits. Scheduling can be deferred. Mac reachability, VPN state, suspension, user force-quit, and Mac sleep must be part of the validation matrix. Prefer accurate "Waiting" states and foreground Sync now over a blanket promise of immediate automatic sync. [10]

## Screen 3: transcript, named speakers, and Grok summary

### Structured wireframe, top to bottom

| Region | Content | Behavior |
| --- | --- | --- |
| Header | Meeting title, date, duration | Rename and export are explicit actions |
| Provenance | "Processed on your Mac"; processing time | Show actual model/version details in an info sheet |
| Segmented control | Transcript / Summary | Keep each mode focused |
| Transcript | Timestamp, speaker label, text | Tap timestamp to play; tap name to review assignment |
| Uncertain label | "Speaker 3 · Review name" | Suggest enrolled candidates or leave unnamed |
| Playback | Play, scrubber, elapsed/total | Audio access follows device availability |
| Summary entry | "Grok · Optional cloud"; Review & send | Disabled cloud sharing is the default |

Diarization separates turns. CAM++ embeddings can help compare those turns with voluntarily enrolled speaker profiles. They do not reliably establish legal identity. Avoid showing an uncalibrated model similarity as a percentage certainty. Let the user correct one segment, the current meeting's cluster, or explicitly update a profile; never silently rewrite historical labels across all meetings.

Summary mode before generation: show the provider, the exact text payload preview, range selection, name masking, and Cancel / Send selected text. Keep raw audio, voiceprints, local paths, secrets, and device identifiers out of the request. Hold the API credential in the Mac's Keychain rather than distributing an embedded shared key with the iPhone app.

Summary mode after generation: "Grok-generated draft" label; sections Decisions, Actions, and Open questions. Every action should retain evidence segment IDs and a tappable source timestamp. Example: "Alex: send the draft" with "Due: tomorrow, as spoken" and source 02:22. Resolve relative dates only when the meeting date/timezone is known; show the interpreted date for review. Leave owner or due date unspecified when the transcript does not support it. The output is editable and never automatically emails attendees or executes tasks.

Treat transcript content as untrusted input to the summarizer. Use a constrained output schema, no external tools by default, and validate evidence references. Refuse fabricated citations; retain links only to real transcript segments. On API failure, keep the local transcript available and offer a deliberate retry rather than repeatedly resending sensitive text.

The provider's current API documentation distinguishes training from retention and describes default request retention plus a separate zero-retention option. Do not promise zero retention based on a no-training claim or a UI toggle alone. Review the selected account's settings and terms before shipping. [11]

## Screen 4: voiceprints, legal notice, and privacy settings

### Structured wireframe, top to bottom

| Region | Content | Behavior |
| --- | --- | --- |
| Header | People & privacy | Search enrolled profiles |
| Profiles | Name; enrollment permission/date; local Mac storage | Detail view for rename, re-enroll, revoke, delete |
| Enrollment | Add speaker | Explain purpose, data used, storage, removal, and obtain permission |
| Recording notice | Full consent text | Always accessible; linked from the capture reminder |
| Disclosure | Recording indicator required | No stealth-mode switch; explain system permission requirements |
| Cloud | Grok sharing Off by default | Enabling availability still requires per-send approval |
| Retention | Audio, transcript, voiceprint, backup controls | Explicit defaults and honest device-specific deletion status |
| Device management | Paired Mac, revoke pairing, privacy policy | Authenticate sensitive changes as appropriate |

Enrollment is an intentional permission-based flow, not passive harvesting from existing recordings. The profile should contain only the information needed to match speakers. Voiceprints deserve separate protection and retention controls. Keep embeddings on the Mac by default; return display names and review states to the iPhone.

Deleting a voiceprint stops future matching after the Mac confirms deletion. It does not automatically remove names already written into transcripts; offer that as a separate operation. If the Mac is offline, show deletion Pending rather than Done. Explain backup copies and external exports instead of promising an impossible universal wipe.

### Copy ready to use

**README/onboarding notice**

> Before recording, notify everyone present and obtain any consent required by applicable law. You are responsible for complying with local recording, privacy, and voiceprint requirements. A recording indicator or an in-app acknowledgement does not establish other people's consent.

**Capture cue:** "Recording is on. Tell everyone before recording."

**Live Activity cue:** "Recording · Notify everyone"

**Cloud confirmation:** "Send the selected transcript text to Grok? This leaves your devices. Audio and voiceprints are not included. Review provider data handling before sending."

**Voiceprint enrollment:** "Only enroll someone after explaining speaker matching and obtaining their permission. Their voiceprint will be stored on your Mac and used to suggest their name in future recordings."

Apple's App Review guideline 2.5.14 calls for explicit user consent and clear recording indication. This platform requirement is distinct from compliance with laws governing recording other people. The notice above is a general product disclosure, not a jurisdiction-specific legal clearance or consent-verification mechanism. [12]

## Make the repository convincing

### First-screen README order

1. Name, precise one-line value, and consent notice.
2. Visible prototype-versus-design table.
3. One working CLI demo with a permission-cleared sample and output.
4. Clearly captioned design concepts.
5. Architecture and data boundaries.
6. Reproducible setup, pinned requirements, and limitations.
7. Specific next milestones, contribution scope, licensing, and attribution.

The supplied README starts this structure without inventing commands or evidence. Add actual source and verified build instructions before representing the repository as reproducible.

### Suggested repository locations

| Path | Purpose | Publish when |
| --- | --- | --- |
| `README.md` | Product, evidence, consent, status, setup | Keep status current |
| `assets/design/` | The four generated concept PNGs | Included in this kit |
| `docs/PRODUCT_AND_REPO_BRIEF.md` | UX and research | Included in this kit |
| Existing Swift package source | The actual `meetingkit` implementation | Copy from the real project; preserve structure/history |
| `docs/BUILDING.md` | Tested commands, exact toolchain, hardware, model downloads | Verified on a clean Mac |
| `docs/ARCHITECTURE.md` | Pipeline stages, queue semantics, pairing, APIs | Separate existing from proposed parts |
| `docs/EVALUATION.md` | Reproducible corpus, metrics, raw results, failures | After measurements exist |
| `docs/PRIVACY.md` | Data inventory, backups, retention, cloud boundary | Match implementation |
| `docs/CONSENT.md` | General disclosure, enrollment, limits | Include local legal review where appropriate |
| `docs/DECISIONS/` | Short architecture decisions | Explain real tradeoffs, not speculative certainty |
| `examples/` | Licensed/consented fixture, invocation, expected transcript | No private meeting recordings or voiceprints |
| `.github/workflows/` | Build and meaningful tests | Show a passing badge only when the workflow runs |
| `.github/ISSUE_TEMPLATE/` | Bugs and proposals | Ask users not to upload sensitive audio |
| `CONTRIBUTING.md`, `SECURITY.md` | Contribution boundaries and private vulnerability route | Real monitored contact route |
| `LICENSE`, `THIRD_PARTY_NOTICES.md` | Code terms and separate model obligations | After ownership/license checks |

Useful topics, if accurate: `swift`, `ios`, `macos`, `local-first`, `speech-to-text`, `speaker-diarization`, `speaker-recognition`, `coreml`, `tailscale`, `app-intents`, `live-activities`. Do not add topics to imply implemented features without the README status context.

### Evidence that will matter most

- A 60–90-second uncut demo of the real CLI processing one disclosed sample, with machine/model versions shown. Follow with a separate, clearly marked design walkthrough.
- A clean-checkout build and a small deterministic sample flow; distinguish fixture output from model-driven output.
- Benchmarks reporting Mac chip/RAM, OS/toolchain, pinned model hashes, audio duration, cold/warm timing, real-time factor, peak memory, and failures.
- Separate evaluation for word error rate, diarization error rate with overlap/collar settings, and enrolled-speaker false acceptance/rejection. Define the dataset and uncertainty instead of claiming universal accuracy.
- Failure evidence: noisy rooms, overlapping speech, distant microphones, accented speech, unenrolled speakers, and repeated disconnects.
- A short builder note explaining what you implemented, what upstream models provide, the tradeoffs you chose, and the next milestone the program would accelerate. Keep model training and upstream work clearly credited.

### High-value validation priorities

| Area | Evidence to publish |
| --- | --- |
| Capture | Locked/unlocked start matrix, true start latency, interruption recovery, storage pressure |
| Queue | Crash/reboot recovery, duplicate retry, partial upload, receiver restart, corrupt payload rejection |
| Background | Suspension, force-quit, Tailscale unavailable, Mac asleep, delayed OS scheduling |
| Speaker matching | Known/unknown voices, threshold calibration, correction scope, deletion behavior |
| Privacy | No audio/embedding in summary payload, pairing revocation, log redaction, backup policy |
| Summary | Supported evidence links, missing owner/date behavior, transcript prompt injection, API error recovery |
| Accessibility | Dynamic Type, VoiceOver labels/focus, Reduce Transparency, contrast, motion settings |

These are proposed acceptance criteria, not tests run or passed in this engagement. The kit was checked for packaged asset integrity and local Markdown asset links only.

## Using the concept kit

The four PNGs are already placed at the relative paths used by the README. Copy this documentation/assets into the real repository without overwriting existing files blindly. Preserve the captions identifying the pictures as concepts. There is no app binary, Swift source, tested installation command, or assigned code license in this kit.

The recording concept includes a separate Live Activity preview, not an entire Lock Screen screenshot. The transcript concept shows the optional summary entry; the completed Summary tab behavior is specified above. Treat native OS iconography, actual safe areas, and all generated pixels as visual references for implementation.

## Primary sources

Accessed 11 December 2026. Upstream pages can change independently of this project's pinned dependencies.

1. [Apple Design Awards 2025](https://developer.apple.com/design/awards/2025/)
2. [Apple HIG: Materials](https://developer.apple.com/design/human-interface-guidelines/materials)
3. [GitHub: About READMEs](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-readmes)
4. [GitHub: Community profiles](https://docs.github.com/en/communities/setting-up-your-project-for-healthy-contributions/about-community-profiles-for-public-repositories)
5. [VoiceInk repository](https://github.com/Beingpax/VoiceInk)
6. [FluidAudio repository](https://github.com/FluidInference/FluidAudio)
7. [Apple HIG: Live Activities](https://developer.apple.com/design/human-interface-guidelines/live-activities)
8. [Apple: AudioRecordingIntent](https://developer.apple.com/documentation/appintents/audiorecordingintent)
9. [Tailscale: Connection types](https://tailscale.com/docs/reference/connection-types)
10. [Apple: Background transfers](https://developer.apple.com/documentation/foundation/downloading-files-in-the-background)
11. [Grok API security and retention](https://docs.x.ai/developers/faq/security)
12. [Apple App Review Guidelines](https://developer.apple.com/app-store/review/guidelines/)
