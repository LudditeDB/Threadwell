# Q1 Regional Hardware & Field Operations Rollout Review — Working Brief

> **Meeting ID:** `mtg-2026-12-08-q1-field-rollout` | **Recorded:** 2026-12-08T09:30:00Z (UTC) | **Duration:** 24:00
> **Tier:** `working` (~3,000 tokens max) | **Token Estimate:** 2,278 tokens (`cl100k-approx`) | **Raw Baseline:** 3,742 tokens | **Compression:** 1.64x (39.1% reduction)
> **Languages:** en, es, fr, de | **Engine:** `deterministic-local` | **Consent:** notified=yes, recording=yes, speaker-matching=yes, working-style-memory=yes

## Executive Context

Participants (Elena Vargas, Kenji Takahashi, Camille Laurent, Lukas Brenner) covered 44 turns across 24:00: 6 decision(s), 11 action item(s), 15 risk/dissent item(s), and 12 open question(s).

## Decisions

- **[u009 @ 03:55]** Decision: we will split the Q1 rollout into Wave 1 with 110 ambient-bay units on January 12, and Wave 2 with 70 cold-bay units on January 26 once the thermal... *(confirmed by Elena Vargas, `en`)*
- **[u015 @ 06:57]** Decision: we will expand gateway offline buffering from 512 MB to 2 GB and block auto-prune until Mac receipt hash verification completes. *(confirmed by Kenji Takahashi, `en`)*
- **[u020 @ 09:17]** Let's lock this cleanly: Decision: speaker matching and working-style memory remain off by default on every depot kit until explicit participant consent is... *(confirmed by Elena Vargas, `en`)*
- **[u026 @ 12:17]** Decision: we will maintain a 10% hot-spare pool of 18 units across the three depots by reallocating 6 burn-in-certified lab gateways. *(confirmed by Kenji Takahashi, `en`)*
- **[u034 @ 16:13]** Wir legen fest: Alle 110 Halterungen für Welle eins müssen bis 22. *(confirmed by Lukas Brenner, `de`)*
- **[u035 @ 16:45]** To keep that crystal clear in English as well: Decision: we will cap Wave 1 physical mount delivery at 110 units arriving by December 22, while Wave 2 invoicing... *(confirmed by Lukas Brenner, `en`)*

## Owners & Action Items

| Owner | Action | Due | Dependency | Evidence |
| --- | --- | --- | --- | --- |
| Kenji Takahashi | I will run the 48-hour cold-chamber soak test and publish the telemetry report by Wednesday at 16:00 UTC so everyone can... | by Wednesday | None stated | `u007` @ 02:56 |
| Lukas Brenner | I will file the revised supplier SLA addendum and three-bullet variance summary by Friday, once legal confirms the... | by Friday | once legal confirms the late-delivery credit wording | `u012` @ 05:25 |
| Camille Laurent | I will update the one-page depot onboarding sheet and bilingual Spanish/French quick-reference cards by next Tuesday, after... | next Tuesday | after Kenji shares the finalized status state names | `u017` @ 07:57 |
| Kenji Takahashi | I will run the 24-hour burn-in suite on those 6 validation units and upload the signed calibration certificates before... | before Thursday | None stated | `u026` @ 12:17 |
| Elena Vargas | Yo me encargo de coordinar la ventana de instalación de la Ola 1 con los tres jefes de turno antes del jueves, después de... | antes del jueves | después de revisar el informe térmico de Kenji | `u027` @ 12:47 |
| Kenji Takahashi | I will draft the two-tier escalation runbook and failure-mode matrix by Wednesday. | by Wednesday | None stated | `u028` @ 13:19 |
| Camille Laurent | I will send the updated site-readiness checklist to the North and Central depot leads tomorrow once Elena confirms the... | tomorrow | once Elena confirms the shift-window slots | `u029` @ 13:47 |
| Elena Vargas | I will schedule the 15-minute offline-queue walkthrough with the two North depot supervisors by Friday and verify that both... | by Friday | None stated | `u030` @ 14:17 |
| Lukas Brenner | I will check the regional retention standard with compliance legal and publish a written 30-vs-90-day recommendation by Friday. | by Friday | None stated | `u039` @ 18:39 |
| Kenji Takahashi | Wednesday 16:00 UTC for the thermal soak telemetry and runbook, Thursday noon for the burn-in certificates, and I will check... | Unspecified | None stated | `u041` @ 19:41 |

## Risks, Tradeoffs & Dissent

- **[Risk | u002 @ 00:29]** Kenji Takahashi: However, on cold-storage battery bays below two degrees Celsius, we observed an unexpected 18% battery drain spike during continuous Bluetooth scanning.
- **[Risk | u003 @ 00:59]** Lukas Brenner: That battery drain matters immediately for the Q1 budget cap.
- **[Risk | u003 @ 00:59]** Lukas Brenner: Before we approve any depot expansion, I prefer a three-bullet variance summary with unit economics and downside exposure.
- **[Risk | u004 @ 01:25]** Camille Laurent: They do not want another firmware delay like October, when three crews waited four hours on-site for a manual recovery flash.
- **[Risk | u009 @ 03:55]** Elena Vargas: Camille is right about the shift-handoff bottleneck, and that lines up with what our Valencia crew flagged last month.
- **[Dissent | u010 @ 04:26]** Lukas Brenner: Einwand bleibt jedoch bei der Lieferantenklausel für Ersatzakkus, weil der aktuelle Vertrag keine Pönale bei verspäteter Lieferung enthält.

## Open Questions & Review Flags

- **[Question | u004 @ 01:25]** Camille Laurent: Can we isolate the cold-storage firmware issue without holding back the ambient-temperature warehouses?
- **[Question | u006 @ 02:26]** Elena Vargas: ¿Cuánto tiempo de prueba necesitamos para validar ese parche térmico?
- **[Question | u009 @ 03:55]** Elena Vargas: Does anyone see a compliance or staffing conflict with splitting into two waves?
- **[Question | u011 @ 04:59]** Elena Vargas: What is the exact lead time risk if the battery supplier misses their January 15 delivery window?
- **[Question | u014 @ 06:29]** Camille Laurent: How should the depot tablet display queued data so staff know not to power-cycle the gateway before Mac receipt is verified?
- **[Question | u016 @ 07:29]** Elena Vargas: Who owns updating the status indicator spec and one-page depot recovery sheet so crews do not unplug a gateway that is still waiting to sync?
- **[Review: `low_confidence`]** Low ASR confidence (0.77) from Kenji Takahashi at 08:27 (u018).
- **[Review: `low_confidence`]** Low ASR confidence (0.74) from Lukas Brenner at 08:52 (u019).

## Key Figures & Constraints

- **`99.5%`** (u002 @ 00:29, Kenji Takahashi): Overall packet delivery stayed at 99.5% when nodes ran on mains power, and p95 sync latency settled around 320 ms.
- **`320 ms`** (u002 @ 00:29, Kenji Takahashi): Overall packet delivery stayed at 99.5% when nodes ran on mains power, and p95 sync latency settled around 320 ms.
- **`18%`** (u002 @ 00:29, Kenji Takahashi): However, on cold-storage battery bays below two degrees Celsius, we observed an unexpected 18% battery drain spike...

## Verbatim Key Quotes

- **[u004 @ 01:25] Camille Laurent (`en`):** "On the customer onboarding side, two regional depot managers already scheduled training windows for January 12. They do not want another firmware delay like October, when three crews waited four hours on-site for a..."
- **[u009 @ 03:55] Elena Vargas (`en`):** "Camille is right about the shift-handoff bottleneck, and that lines up with what our Valencia crew flagged last month. Decision: we will split the Q1 rollout into Wave 1 with 110 ambient-bay units on January 12, and..."

_Evidence link: see [full.md](full.md) for the complete speaker-attributed transcript._
_Budget trim: omitted 49 lower-priority items to fit the 3,000-token working cap._
