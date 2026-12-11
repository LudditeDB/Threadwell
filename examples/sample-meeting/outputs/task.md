# Q1 Regional Hardware & Field Operations Rollout Review — Task Execution Pack

> **Meeting ID:** `mtg-2026-12-08-q1-field-rollout` | **Recorded:** 2026-12-08T09:30:00Z (UTC) | **Duration:** 24:00
> **Tier:** `task` (~1,000 tokens max) | **Token Estimate:** 941 tokens (`cl100k-approx`) | **Raw Baseline:** 3,742 tokens | **Compression:** 3.98x (74.9% reduction)
> **Languages:** en, es, fr, de | **Engine:** `deterministic-local` | **Consent:** notified=yes, recording=yes, speaker-matching=yes, working-style-memory=yes

## Execution Summary

11 action item(s), 6 decision(s), and 15 risk/blocker signal(s) extracted for execution.

## Action Items & Owners

| Owner | Task | Due | Evidence |
| --- | --- | --- | --- |
| Kenji Takahashi | I will run the 48-hour cold-chamber soak test and publish the telemetry report by Wednesday at 16:00 UTC... | by Wednesday | `u007` @ 02:56 |
| Lukas Brenner | I will file the revised supplier SLA addendum and three-bullet variance summary by Friday, once legal... | by Friday | `u012` @ 05:25 |
| Camille Laurent | I will update the one-page depot onboarding sheet and bilingual Spanish/French quick-reference cards by... | next Tuesday | `u017` @ 07:57 |
| Kenji Takahashi | I will run the 24-hour burn-in suite on those 6 validation units and upload the signed calibration... | before Thursday | `u026` @ 12:17 |
| Elena Vargas | Yo me encargo de coordinar la ventana de instalación de la Ola 1 con los tres jefes de turno antes del... | antes del jueves | `u027` @ 12:47 |
| Kenji Takahashi | I will draft the two-tier escalation runbook and failure-mode matrix by Wednesday. | by Wednesday | `u028` @ 13:19 |

## Dependencies & Sequencing

- **Lukas Brenner** (`u012` @ 05:25): once legal confirms the late-delivery credit wording
- **Camille Laurent** (`u017` @ 07:57): after Kenji shares the finalized status state names
- **Elena Vargas** (`u027` @ 12:47): después de revisar el informe térmico de Kenji

## Blockers & Risks

- **[Risk | u002 @ 00:29]** However, on cold-storage battery bays below two degrees Celsius, we observed an unexpected 18% battery drain spike during...
- **[Risk | u003 @ 00:59]** That battery drain matters immediately for the Q1 budget cap.

## Governing Decisions

- **[u009 @ 03:55]** Decision: we will split the Q1 rollout into Wave 1 with 110 ambient-bay units on January 12, and Wave 2 with 70 cold-bay units...
- **[u015 @ 06:57]** Decision: we will expand gateway offline buffering from 512 MB to 2 GB and block auto-prune until Mac receipt hash...

## Open Questions

- **[u004 @ 01:25]** Camille Laurent: Can we isolate the cold-storage firmware issue without holding back the ambient-temperature warehouses?

_See [working.md](working.md) for stakeholder quotes and [full.md](full.md) for raw evidence._
_Budget trim: omitted 33 lower-priority items to fit the 1,000-token task cap._
