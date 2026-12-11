// Threadwell local-first PWA frontend (zero external dependencies)

const AVATAR_PALETTE = [
  "#5EEAD4",
  "#7DD3FC",
  "#FCD34D",
  "#F9A8D4",
  "#A7F3D0",
  "#C4B5FD",
];

const SECTION_LABELS = [
  ["communication_style", "Communication Style & Working Preferences"],
  ["priorities", "Recurring Priorities"],
  ["decision_criteria", "Decision Criteria"],
  ["open_commitments", "Open Commitments"],
  ["evidence_log", "Dated Meeting Evidence Log"],
];

const state = {
  activeNav: "capture",
  activePane: "transcript",
  activeTier: "working",
  showRawMarkdown: false,
  status: null,
  meetings: [],
  activeMeetingId: null,
  activeMeetingDetail: null,
  speakerFilter: "ALL",
  searchQuery: "",
  stakeholders: [],
  activeStakeholderSlug: null,
  stagedAudio: null,
  mediaRecorder: null,
  recStream: null,
  recChunks: [],
  recStartedAt: 0,
  recElapsedMs: 0,
  recTimerHandle: null,
  recPaused: false,
};

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function formatDuration(seconds) {
  const total = Math.max(0, Math.round(Number(seconds) || 0));
  const hrs = Math.floor(total / 3600);
  const mins = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  if (hrs > 0) {
    return `${hrs}:${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  }
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

function initialsFor(name) {
  const parts = String(name || "?")
    .trim()
    .split(/\s+/);
  if (parts.length >= 2) {
    return (parts[0][0] + parts[1][0]).toUpperCase();
  }
  return parts[0].slice(0, 2).toUpperCase() || "?";
}

function colorForSpeaker(key) {
  let hash = 0;
  const text = String(key || "");
  for (let i = 0; i < text.length; i += 1) {
    hash = (hash * 31 + text.charCodeAt(i)) >>> 0;
  }
  return AVATAR_PALETTE[hash % AVATAR_PALETTE.length];
}

let toastTimer = null;
function showToast(message) {
  const el = $("#toast");
  el.textContent = message;
  el.hidden = false;
  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    el.hidden = true;
  }, 2800);
}

async function apiJson(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || `Request failed (${res.status})`);
  }
  return data;
}

// Lightweight, XSS-safe Markdown renderer for Threadwell briefs
function renderMarkdownSafe(mdText) {
  const lines = String(mdText || "").split(/\r?\n/);
  const out = [];
  let inList = false;
  let inTable = false;

  const inlineFmt = (raw) => {
    let s = escapeHtml(raw);
    s = s.replace(/`([^`]+)`/g, "<code>$1</code>");
    s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    s = s.replace(/\*([^*]+)\*/g, "<em>$1</em>");
    s = s.replace(/\[([^\]]+)\]\([^)]+\)/g, "<span>$1</span>");
    return s;
  };

  const closeBlocks = () => {
    if (inList) {
      out.push("</ul>");
      inList = false;
    }
    if (inTable) {
      out.push("</tbody></table>");
      inTable = false;
    }
  };

  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i];
    const trimmed = line.trim();

    if (!trimmed) {
      closeBlocks();
      continue;
    }

    if (/^#{1,3}\s+/.test(trimmed)) {
      closeBlocks();
      const level = trimmed.match(/^#+/)[0].length;
      const body = trimmed.slice(level).trim();
      out.push(`<h${level}>${inlineFmt(body)}</h${level}>`);
      continue;
    }

    if (trimmed.startsWith("> ")) {
      closeBlocks();
      out.push(`<blockquote>${inlineFmt(trimmed.slice(2))}</blockquote>`);
      continue;
    }

    if (trimmed.startsWith("|") && trimmed.endsWith("|")) {
      const cells = trimmed
        .slice(1, -1)
        .split("|")
        .map((c) => c.trim());
      if (cells.every((c) => /^:?-+:?$/.test(c))) {
        continue;
      }
      if (!inTable) {
        if (inList) {
          out.push("</ul>");
          inList = false;
        }
        const nextLine = (lines[i + 1] || "").trim();
        const isHeader = nextLine.startsWith("|") && nextLine.includes("---");
        out.push("<table>");
        if (isHeader) {
          out.push(
            `<thead><tr>${cells.map((c) => `<th>${inlineFmt(c)}</th>`).join("")}</tr></thead><tbody>`
          );
        } else {
          out.push(
            `<tbody><tr>${cells.map((c) => `<td>${inlineFmt(c)}</td>`).join("")}</tr>`
          );
        }
        inTable = true;
      } else {
        out.push(`<tr>${cells.map((c) => `<td>${inlineFmt(c)}</td>`).join("")}</tr>`);
      }
      continue;
    }

    if (trimmed.startsWith("- ")) {
      if (inTable) {
        out.push("</tbody></table>");
        inTable = false;
      }
      if (!inList) {
        out.push("<ul>");
        inList = true;
      }
      out.push(`<li>${inlineFmt(trimmed.slice(2))}</li>`);
      continue;
    }

    closeBlocks();
    out.push(`<p>${inlineFmt(trimmed)}</p>`);
  }

  closeBlocks();
  return out.join("\n");
}

function switchNav(target) {
  state.activeNav = target;
  $$("[data-nav]").forEach((btn) => {
    const active = btn.dataset.nav === target;
    btn.setAttribute("aria-current", active ? "page" : "false");
  });
  $$("[data-panel]").forEach((panel) => {
    panel.hidden = panel.dataset.panel !== target;
  });
  if (target === "queue") {
    refreshMeetings();
  } else if (target === "people") {
    refreshStakeholders();
  } else if (target === "transcript" && !state.activeMeetingDetail && state.meetings.length > 0) {
    loadMeetingDetail(state.meetings[0].meeting_id);
  }
}

function switchCaptureMode(mode) {
  $$("[data-capture-mode]").forEach((btn) => {
    btn.setAttribute("aria-selected", btn.dataset.captureMode === mode ? "true" : "false");
  });
  $$("[data-capture-panel]").forEach((panel) => {
    panel.hidden = panel.dataset.capturePanel !== mode;
  });
}

function switchPane(pane) {
  state.activePane = pane;
  $("#workspace-split").dataset.activePane = pane;
  $$("[data-pane]").forEach((btn) => {
    btn.setAttribute("aria-selected", btn.dataset.pane === pane ? "true" : "false");
  });
}

function renderStatusHeader() {
  if (!state.status) return;
  const st = state.status;
  $("#header-custody").textContent = `Local Mac · ${st.meeting_count} meeting(s)`;
  const pill = $("#ollama-status-pill");
  const select = $("#capture-ollama-select");
  const currentVal = select.value;

  select.innerHTML = '<option value="">Deterministic offline (default)</option>';
  if (st.ollama && st.ollama.reachable) {
    const models = st.ollama.models || [];
    pill.textContent = models.length
      ? `Ollama local (${models[0]})`
      : "Ollama local ready";
    if (models.length === 0) {
      const opt = document.createElement("option");
      opt.value = "qwen3.5:9b";
      opt.textContent = "Ollama: qwen3.5:9b (local)";
      select.appendChild(opt);
    } else {
      models.forEach((m) => {
        const opt = document.createElement("option");
        opt.value = m;
        opt.textContent = `Ollama: ${m}`;
        select.appendChild(opt);
      });
    }
  } else {
    pill.textContent = "Local Offline Engine";
    const opt = document.createElement("option");
    opt.value = "qwen3.5:9b";
    opt.textContent = "Ollama: qwen3.5:9b (auto-fallback if offline)";
    select.appendChild(opt);
  }
  select.value = currentVal;

  const pipelineEl = $("#queue-pipeline-status");
  const ollamaInfo =
    st.ollama && st.ollama.reachable
      ? `Ollama reachable (${(st.ollama.models || []).length} model(s))`
      : "Ollama offline (deterministic engine active)";
  pipelineEl.innerHTML = `<span class="dot dot-mint"></span> Connected at ${escapeHtml(
    st.lan_ip
  )} &middot; ${escapeHtml(ollamaInfo)}`;
  $("#queue-workspace-path").textContent = `Workspace: ${st.workspace_dir}`;
}

function renderSpotlight() {
  if (state.meetings.length === 0) {
    $("#spotlight-title").textContent = "No meetings stored yet";
    $("#spotlight-meta").textContent = "Import a transcript.json file or paste notes below.";
    $("#open-featured-btn").disabled = true;
    return;
  }
  const featured =
    state.meetings.find((m) => m.source_kind === "sample") || state.meetings[0];
  $("#spotlight-title").textContent = featured.title;
  const langs = (featured.languages || []).join(", ") || "en";
  $("#spotlight-meta").textContent = `${featured.utterance_count} turns · ${
    featured.speaker_count
  } speakers · ${langs} · ${featured.brief_status === "ready" ? "all 4 token tiers ready" : "audio queued"}`;
  $("#open-featured-btn").disabled = false;
  $("#open-featured-btn").onclick = () => openMeetingInWorkspace(featured.meeting_id);
}

function renderQueue() {
  const listEl = $("#queue-list");
  $("#queue-count-label").textContent = `${state.meetings.length} meeting(s) stored in .threadwell-local/`;

  const selector = $("#meeting-selector");
  selector.innerHTML = "";
  state.meetings.forEach((m) => {
    const opt = document.createElement("option");
    opt.value = m.meeting_id;
    opt.textContent = m.title;
    selector.appendChild(opt);
  });
  if (state.activeMeetingId) {
    selector.value = state.activeMeetingId;
  }

  if (state.meetings.length === 0) {
    listEl.innerHTML =
      '<div class="surface-card muted">No meetings in the local queue yet. Use Capture to add one.</div>';
    return;
  }

  listEl.innerHTML = state.meetings
    .map((m) => {
      const langs = (m.languages || []).join(", ") || "—";
      const dateStr = (m.recorded_at || "").slice(0, 10) || "Today";
      const statusDot =
        m.brief_status === "ready"
          ? '<span class="dot dot-mint"></span> Ready'
          : '<span class="dot dot-amber"></span> Audio queued';
      const pocketBadge =
        m.pocket_tokens != null
          ? `<span class="tag-badge">Pocket ${m.pocket_tokens} tok</span>`
          : "";
      return `
        <article class="queue-item surface-card" data-meeting-id="${escapeHtml(m.meeting_id)}">
          <div class="queue-item-main">
            <div class="queue-item-title">${escapeHtml(m.title)}</div>
            <div class="queue-item-meta">
              ${escapeHtml(dateStr)} &middot; ${formatDuration(m.duration_seconds)} &middot;
              ${m.speaker_count} speaker(s) &middot; ${escapeHtml(langs)} &middot;
              ${statusDot} &middot; <code>${escapeHtml(m.engine || "")}</code> ${pocketBadge}
            </div>
          </div>
          <div class="queue-item-actions">
            <button type="button" class="btn btn-mint btn-sm" data-q-open="${escapeHtml(m.meeting_id)}">Open</button>
            <button type="button" class="btn btn-glass btn-sm" data-q-regen="${escapeHtml(m.meeting_id)}" ${
              m.brief_status === "audio_only" ? "disabled" : ""
            }>Regenerate</button>
            <button type="button" class="btn btn-danger btn-sm" data-q-delete="${escapeHtml(m.meeting_id)}">Delete</button>
          </div>
        </article>
      `;
    })
    .join("");

  listEl.querySelectorAll("[data-q-open]").forEach((btn) => {
    btn.addEventListener("click", () => openMeetingInWorkspace(btn.dataset.qOpen));
  });
  listEl.querySelectorAll("[data-q-regen]").forEach((btn) => {
    btn.addEventListener("click", () => regenerateMeeting(btn.dataset.qRegen));
  });
  listEl.querySelectorAll("[data-q-delete]").forEach((btn) => {
    btn.addEventListener("click", () => deleteMeeting(btn.dataset.qDelete));
  });
}

function renderTranscriptPane() {
  const detail = state.activeMeetingDetail;
  const listEl = $("#utterance-list");
  const chipsEl = $("#speaker-filter-chips");

  if (!detail || !detail.transcript) {
    chipsEl.innerHTML = "";
    const msg =
      detail && detail.brief_status === "audio_only"
        ? "Audio clip stored locally. Transcribe with mac/meetingkit or attach companion notes to generate transcript and briefs."
        : "No transcript loaded.";
    listEl.innerHTML = `<div class="muted">${escapeHtml(msg)}</div>`;
    return;
  }

  const t = detail.transcript;
  const tagsMap = (detail.analysis && detail.analysis.utterance_tags) || {};
  const speakers = t.speakers || [];

  const allActive = state.speakerFilter === "ALL";
  let chipsHtml = `<button type="button" class="speaker-chip" data-spk="ALL" aria-pressed="${
    allActive ? "true" : "false"
  }">All (${t.utterances.length})</button>`;

  speakers.forEach((spk) => {
    const active = state.speakerFilter === spk.speaker_id;
    const bg = colorForSpeaker(spk.speaker_id);
    chipsHtml += `
      <button type="button" class="speaker-chip" data-spk="${escapeHtml(
        spk.speaker_id
      )}" aria-pressed="${active ? "true" : "false"}">
        <span class="avatar-dot" style="background:${bg}">${escapeHtml(
      initialsFor(spk.display_name)
    )}</span>
        <span>${escapeHtml(spk.display_name)}</span>
      </button>
    `;
  });
  chipsEl.innerHTML = chipsHtml;
  chipsEl.querySelectorAll("[data-spk]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.speakerFilter = btn.dataset.spk;
      renderTranscriptPane();
    });
  });

  const q = state.searchQuery.trim().toLowerCase();
  const filtered = t.utterances.filter((u) => {
    if (state.speakerFilter !== "ALL" && u.speaker_id !== state.speakerFilter) {
      return false;
    }
    if (!q) return true;
    return (
      u.text.toLowerCase().includes(q) ||
      u.display_name.toLowerCase().includes(q) ||
      u.id.toLowerCase().includes(q)
    );
  });

  if (filtered.length === 0) {
    listEl.innerHTML = '<div class="muted">No utterances match the current speaker or search filter.</div>';
    return;
  }

  listEl.innerHTML = filtered
    .map((u) => {
      const bg = colorForSpeaker(u.speaker_id);
      const tags = (tagsMap[u.id] || [])
        .map((tag) => `<span class="tag-badge">${escapeHtml(tag)}</span>`)
        .join("");
      const lowConf =
        Number(u.confidence) < 0.8
          ? `<span class="tag-badge warn">Review (${Number(u.confidence).toFixed(2)})</span>`
          : "";
      return `
        <article class="utterance-card" id="utt-${escapeHtml(u.id)}">
          <div class="utterance-head">
            <div class="utterance-speaker">
              <span class="avatar-dot" style="background:${bg}">${escapeHtml(
        initialsFor(u.display_name)
      )}</span>
              <span>${escapeHtml(u.display_name)}</span>
            </div>
            <div class="utterance-meta">
              <span>${formatDuration(u.start)}</span>
              <code>${escapeHtml(u.id)}</code>
              <span>${escapeHtml(u.language)}</span>
              ${tags}
              ${lowConf}
            </div>
          </div>
          <div>${escapeHtml(u.text)}</div>
        </article>
      `;
    })
    .join("");
}

function jumpToUtterance(uttId) {
  if (!uttId) return;
  if (window.innerWidth < 1060) {
    switchPane("transcript");
  }
  state.speakerFilter = "ALL";
  state.searchQuery = "";
  $("#transcript-search").value = "";
  renderTranscriptPane();
  const card = document.getElementById(`utt-${uttId}`);
  if (card) {
    card.classList.add("is-highlighted");
    card.scrollIntoView({ behavior: "smooth", block: "center" });
    setTimeout(() => card.classList.remove("is-highlighted"), 2000);
  }
}

function renderBriefsPane() {
  const detail = state.activeMeetingDetail;
  if (!detail || !detail.briefs || !detail.briefs[state.activeTier]) {
    $("#metric-tokens").textContent = "—";
    $("#metric-vs-full").textContent = "—";
    $("#metric-vs-raw").textContent = "—";
    $("#metric-budget").textContent = "—";
    $("#budget-fill").style.width = "0%";
    $("#structured-highlights").innerHTML = "";
    $("#brief-rendered").innerHTML =
      '<div class="muted">No generated briefs for this item yet.</div>';
    $("#brief-raw").textContent = "";
    return;
  }

  $$("[data-tier]").forEach((btn) => {
    const selected = btn.dataset.tier === state.activeTier;
    btn.setAttribute("aria-selected", selected ? "true" : "false");
    btn.toggleAttribute("focusgroupstart", selected);
  });

  const brief = detail.briefs[state.activeTier];
  $("#metric-tokens").textContent = `${brief.token_count.toLocaleString()}`;
  const vsFull = Number(brief.reduction_vs_full_pct || 0);
  $("#metric-vs-full").textContent =
    state.activeTier === "full" ? "Baseline" : `${vsFull >= 0 ? "-" : "+"}${Math.abs(vsFull).toFixed(1)}%`;

  const vsRaw = Number(brief.reduction_vs_raw_pct || 0);
  $("#metric-vs-raw").textContent = `${vsRaw >= 0 ? "-" : "+"}${Math.abs(vsRaw).toFixed(1)}% (${
    brief.compression_ratio
  }x)`;
  $("#metric-budget").textContent = brief.budget ? `${brief.budget.toLocaleString()} max` : "Unbounded";

  const pct = brief.budget
    ? Math.min(100, Math.round((brief.token_count / brief.budget) * 100))
    : 100;
  $("#budget-fill").style.width = `${pct}%`;

  $("#brief-engine-label").textContent = `Engine: ${brief.engine} (${brief.estimator})`;

  const analysis = detail.analysis || {};
  const decisions = (analysis.decisions || []).slice(0, state.activeTier === "pocket" ? 2 : 5);
  const actions = (analysis.action_items || []).slice(0, state.activeTier === "pocket" ? 2 : 6);
  const questions = (analysis.open_questions || []).slice(0, state.activeTier === "pocket" ? 1 : 4);

  const highlightBlocks = [];
  if (decisions.length) {
    highlightBlocks.push(`
      <div class="highlight-group">
        <div class="eyebrow">Decisions (${analysis.decisions.length})</div>
        <ul>
          ${decisions
            .map(
              (d) =>
                `<li><button type="button" class="jump-anchor" data-jump="${escapeHtml(
                  d.utterance_id
                )}">${escapeHtml(d.utterance_id)} @ ${escapeHtml(d.timestamp)}</button> ${escapeHtml(
                  d.summary
                )}</li>`
            )
            .join("")}
        </ul>
      </div>
    `);
  }
  if (actions.length) {
    highlightBlocks.push(`
      <div class="highlight-group">
        <div class="eyebrow">Action Items (${analysis.action_items.length})</div>
        <ul>
          ${actions
            .map(
              (a) =>
                `<li><button type="button" class="jump-anchor" data-jump="${escapeHtml(
                  a.utterance_id
                )}">${escapeHtml(a.utterance_id)}</button> <strong>${escapeHtml(
                  a.owner
                )}</strong>: ${escapeHtml(a.task)} <em>(Due: ${escapeHtml(a.due)})</em></li>`
            )
            .join("")}
        </ul>
      </div>
    `);
  }
  if (questions.length) {
    highlightBlocks.push(`
      <div class="highlight-group">
        <div class="eyebrow">Open Questions (${analysis.open_questions.length})</div>
        <ul>
          ${questions
            .map(
              (q) =>
                `<li><button type="button" class="jump-anchor" data-jump="${escapeHtml(
                  q.utterance_id
                )}">${escapeHtml(q.utterance_id)}</button> ${escapeHtml(
                  q.raised_by
                )}: ${escapeHtml(q.question)}</li>`
            )
            .join("")}
        </ul>
      </div>
    `);
  }

  const hlEl = $("#structured-highlights");
  hlEl.innerHTML = highlightBlocks.join("");
  hlEl.querySelectorAll("[data-jump]").forEach((btn) => {
    btn.addEventListener("click", () => jumpToUtterance(btn.dataset.jump));
  });

  $("#brief-rendered").innerHTML = renderMarkdownSafe(brief.content);
  $("#brief-raw").textContent = brief.content;
  $("#brief-rendered").hidden = state.showRawMarkdown;
  $("#brief-raw").hidden = !state.showRawMarkdown;
  $("#toggle-raw-md-btn").textContent = state.showRawMarkdown
    ? "Show formatted view"
    : "Show raw Markdown";
}

function renderActiveMeetingHeader() {
  const detail = state.activeMeetingDetail;
  if (!detail) return;
  const meta = detail.meta || {};
  const t = detail.transcript;
  $("#active-meeting-title").textContent = (t && t.title) || meta.title || meta.meeting_id;
  if (t) {
    $("#active-meeting-meta").textContent = `${formatDuration(t.duration_seconds)} · ${
      t.speakers.length
    } speaker(s) · ${t.utterances.length} turns · ${(t.languages || []).join(", ")}`;
  } else {
    $("#active-meeting-meta").textContent = "Audio saved locally · awaiting Mac transcription";
  }
  const player = $("#active-audio-player");
  if (detail.audio_url) {
    player.src = detail.audio_url;
    player.hidden = false;
  } else {
    player.hidden = true;
    player.removeAttribute("src");
  }
  $("#meeting-selector").value = (t && t.meeting_id) || meta.meeting_id;
}

async function loadMeetingDetail(meetingId) {
  try {
    const detail = await apiJson(`/api/meetings/${encodeURIComponent(meetingId)}`);
    state.activeMeetingId = meetingId;
    state.activeMeetingDetail = detail;
    state.speakerFilter = "ALL";
    state.searchQuery = "";
    $("#transcript-search").value = "";
    renderActiveMeetingHeader();
    renderTranscriptPane();
    renderBriefsPane();
  } catch (err) {
    showToast(err.message);
  }
}

async function openMeetingInWorkspace(meetingId) {
  switchNav("transcript");
  await loadMeetingDetail(meetingId);
}

async function regenerateMeeting(meetingId) {
  try {
    const model = $("#capture-ollama-select").value || null;
    const detail = await apiJson(
      `/api/meetings/${encodeURIComponent(meetingId)}/regenerate`,
      {
        method: "POST",
        body: JSON.stringify({ ollama_model: model, update_context: true }),
      }
    );
    showToast("Regenerated all 4 brief tiers.");
    await refreshStatusAndMeetings();
    if (state.activeMeetingId === meetingId) {
      state.activeMeetingDetail = detail;
      renderActiveMeetingHeader();
      renderTranscriptPane();
      renderBriefsPane();
    }
  } catch (err) {
    showToast(err.message);
  }
}

async function deleteMeeting(meetingId) {
  try {
    await apiJson(`/api/meetings/${encodeURIComponent(meetingId)}`, { method: "DELETE" });
    showToast("Meeting deleted from local queue.");
    if (state.activeMeetingId === meetingId) {
      state.activeMeetingId = null;
      state.activeMeetingDetail = null;
    }
    await refreshStatusAndMeetings();
  } catch (err) {
    showToast(err.message);
  }
}

function renderStakeholders() {
  const listEl = $("#stakeholder-list");
  if (state.stakeholders.length === 0) {
    listEl.innerHTML =
      '<div class="quiet-panel muted">No living stakeholder context notes stored yet.</div>';
    $("#stakeholder-detail-card").innerHTML =
      '<div class="muted">Import or process a consented meeting to populate living stakeholder context notes.</div>';
    return;
  }

  if (
    !state.activeStakeholderSlug ||
    !state.stakeholders.some((s) => s.slug === state.activeStakeholderSlug)
  ) {
    state.activeStakeholderSlug = state.stakeholders[0].slug;
  }

  listEl.innerHTML = state.stakeholders
    .map((s) => {
      const current = s.slug === state.activeStakeholderSlug;
      const bg = colorForSpeaker(s.slug);
      const langs = (s.languages || []).join(", ") || "—";
      return `
        <button type="button" class="stakeholder-row-btn" data-stakeholder-slug="${escapeHtml(
          s.slug
        )}" aria-current="${current ? "true" : "false"}">
          <span class="stakeholder-row-left">
            <span class="avatar-lg" style="background:${bg}">${escapeHtml(
        initialsFor(s.display_name)
      )}</span>
            <span>
              <strong>${escapeHtml(s.display_name)}</strong>
              <div class="muted small-text">${escapeHtml(s.role || "Stakeholder")} &middot; ${escapeHtml(
        langs
      )}</div>
            </span>
          </span>
          <span class="tag-badge">${s.meeting_ids.length} mtg</span>
        </button>
      `;
    })
    .join("");

  listEl.querySelectorAll("[data-stakeholder-slug]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeStakeholderSlug = btn.dataset.stakeholderSlug;
      renderStakeholders();
    });
  });

  const active = state.stakeholders.find((s) => s.slug === state.activeStakeholderSlug);
  if (active) {
    renderStakeholderDetail(active);
  }
}

function renderStakeholderDetail(person) {
  const card = $("#stakeholder-detail-card");
  const bg = colorForSpeaker(person.slug);

  const sectionsHtml = SECTION_LABELS.map(([key, title]) => {
    const entries = (person.sections && person.sections[key]) || [];
    const entriesHtml = entries.length
      ? entries
          .map(
            (entry, idx) => `
            <div class="context-entry">
              <span>${escapeHtml(entry)}</span>
              <button type="button" class="btn btn-danger btn-sm" data-prune-sec="${escapeHtml(
                key
              )}" data-prune-idx="${idx}">Prune</button>
            </div>
          `
          )
          .join("")
      : '<div class="muted small-text">No entries recorded yet.</div>';
    return `
      <div class="context-section">
        <div class="eyebrow">${escapeHtml(title)}</div>
        ${entriesHtml}
      </div>
    `;
  }).join("");

  card.innerHTML = `
    <div class="page-head">
      <div class="stakeholder-row-left">
        <span class="avatar-lg" style="background:${bg}">${escapeHtml(
    initialsFor(person.display_name)
  )}</span>
        <div>
          <h2>${escapeHtml(person.display_name)}</h2>
          <div class="muted small-text">
            ${escapeHtml(person.role || "Stakeholder")} &middot;
            <code>${escapeHtml((person.speaker_ids || []).join(", "))}</code> &middot;
            Status: <code>${escapeHtml(person.attribution_status)}</code> &middot;
            Updated: ${escapeHtml(person.last_updated || "—")}
          </div>
        </div>
      </div>
      <button type="button" class="btn btn-danger btn-sm" id="delete-stakeholder-btn">
        Delete Note
      </button>
    </div>

    ${sectionsHtml}

    <div class="context-section">
      <div class="eyebrow">User-Confirmed Working Notes</div>
      <textarea id="stakeholder-user-notes" rows="4">${escapeHtml(
        person.user_notes || ""
      )}</textarea>
      <div class="form-actions" style="margin-top:0.65rem">
        <button type="button" class="btn btn-mint btn-sm" id="save-stakeholder-notes-btn">
          Save Working Notes
        </button>
      </div>
    </div>
  `;

  card.querySelectorAll("[data-prune-sec]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const sec = btn.dataset.pruneSec;
      const idx = Number(btn.dataset.pruneIdx);
      try {
        const updated = await apiJson(
          `/api/stakeholders/${encodeURIComponent(person.slug)}`,
          {
            method: "PUT",
            body: JSON.stringify({ prune_entries: [{ section: sec, index: idx }] }),
          }
        );
        showToast("Pruned entry from stakeholder context note.");
        await refreshStakeholders(updated.slug);
      } catch (err) {
        showToast(err.message);
      }
    });
  });

  $("#save-stakeholder-notes-btn").addEventListener("click", async () => {
    try {
      const notes = $("#stakeholder-user-notes").value;
      const updated = await apiJson(
        `/api/stakeholders/${encodeURIComponent(person.slug)}`,
        {
          method: "PUT",
          body: JSON.stringify({ user_notes: notes }),
        }
      );
      showToast("Saved user-confirmed working notes.");
      await refreshStakeholders(updated.slug);
    } catch (err) {
      showToast(err.message);
    }
  });

  $("#delete-stakeholder-btn").addEventListener("click", async () => {
    try {
      await apiJson(`/api/stakeholders/${encodeURIComponent(person.slug)}`, {
        method: "DELETE",
      });
      showToast("Deleted living stakeholder context note.");
      state.activeStakeholderSlug = null;
      await refreshStakeholders();
    } catch (err) {
      showToast(err.message);
    }
  });
}

async function refreshMeetings() {
  const data = await apiJson("/api/meetings");
  state.meetings = data.meetings || [];
  renderSpotlight();
  renderQueue();
}

async function refreshStakeholders(selectSlug = null) {
  const data = await apiJson("/api/stakeholders");
  state.stakeholders = data.stakeholders || [];
  if (selectSlug) {
    state.activeStakeholderSlug = selectSlug;
  }
  renderStakeholders();
}

async function refreshStatusAndMeetings() {
  state.status = await apiJson("/api/status");
  renderStatusHeader();
  await refreshMeetings();
  if (!state.activeMeetingId && state.meetings.length > 0) {
    await loadMeetingDetail(state.meetings[0].meeting_id);
  }
}

async function handleJsonFile(file) {
  const statusEl = $("#import-status");
  statusEl.classList.remove("is-error");
  statusEl.textContent = `Validating and generating briefs for ${file.name}...`;
  try {
    const raw = await file.text();
    const parsed = JSON.parse(raw);
    const detail = await apiJson("/api/meetings/import", {
      method: "POST",
      body: JSON.stringify({
        transcript: parsed,
        ollama_model: $("#capture-ollama-select").value || null,
        update_context: $("#capture-update-context").checked,
      }),
    });
    statusEl.textContent = `Imported "${detail.transcript.title}" — all 4 brief tiers generated.`;
    await refreshStatusAndMeetings();
    await openMeetingInWorkspace(detail.transcript.meeting_id);
  } catch (err) {
    statusEl.classList.add("is-error");
    statusEl.textContent = err.message;
  }
}

function arrayBufferToBase64(buffer) {
  const bytes = new Uint8Array(buffer);
  const chunk = 0x8000;
  let binary = "";
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  return btoa(binary);
}

function updateRecorderTimer() {
  const totalMs =
    state.recElapsedMs + (state.recPaused ? 0 : Date.now() - state.recStartedAt);
  $("#rec-timer").textContent = formatDuration(totalMs / 1000);
  const bars = $$("#rec-waveform span");
  bars.forEach((bar, i) => {
    const wave = 10 + Math.round(22 * Math.abs(Math.sin(totalMs / 240 + i * 0.55)));
    bar.style.height = `${wave}px`;
  });
}

function stopMediaTracks() {
  if (state.recStream) {
    state.recStream.getTracks().forEach((t) => t.stop());
    state.recStream = null;
  }
}

function resetRecorderVisuals() {
  if (state.recTimerHandle) {
    clearInterval(state.recTimerHandle);
    state.recTimerHandle = null;
  }
  $("#rec-dot").classList.remove("is-live");
  $("#rec-waveform").classList.remove("is-active");
  $("#rec-toggle-btn").textContent = "Start";
  $("#rec-finish-btn").disabled = true;
}

function initAudioRecorder() {
  const toggleBtn = $("#rec-toggle-btn");
  const finishBtn = $("#rec-finish-btn");

  toggleBtn.addEventListener("click", async () => {
    const statusEl = $("#audio-status");
    statusEl.classList.remove("is-error");

    if (!state.mediaRecorder) {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || !window.MediaRecorder) {
        statusEl.classList.add("is-error");
        statusEl.textContent =
          "Live browser mic capture requires HTTPS or localhost; use 'Upload Audio File (or iPhone Mic)' over LAN Wi-Fi.";
        return;
      }
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        state.recStream = stream;
        state.recChunks = [];
        const recorder = new MediaRecorder(stream);
        state.mediaRecorder = recorder;
        recorder.ondataavailable = (ev) => {
          if (ev.data && ev.data.size > 0) state.recChunks.push(ev.data);
        };
        recorder.onstop = async () => {
          const mime = recorder.mimeType || "audio/webm";
          const blob = new Blob(state.recChunks, { type: mime });
          const durationSec = Math.max(1, Math.round(state.recElapsedMs / 1000));
          const ext = mime.includes("mp4") ? "m4a" : "webm";
          const buf = await blob.arrayBuffer();
          state.stagedAudio = {
            filename: `recording.${ext}`,
            mime_type: mime,
            base64: arrayBufferToBase64(buf),
            duration_seconds: durationSec,
          };
          $("#audio-selected-label").textContent = `Staged recording.${ext} (${formatDuration(
            durationSec
          )})`;
          $("#save-audio-btn").disabled = false;
          $("#rec-state-label").textContent = "Clip staged locally — click Save Audio to Local Queue";
          state.mediaRecorder = null;
          stopMediaTracks();
          resetRecorderVisuals();
        };

        state.recElapsedMs = 0;
        state.recStartedAt = Date.now();
        state.recPaused = false;
        recorder.start(250);
        $("#rec-dot").classList.add("is-live");
        $("#rec-waveform").classList.add("is-active");
        $("#rec-state-label").textContent = "Recording locally";
        toggleBtn.textContent = "Pause";
        finishBtn.disabled = false;
        state.recTimerHandle = setInterval(updateRecorderTimer, 180);
      } catch (err) {
        statusEl.classList.add("is-error");
        statusEl.textContent = `Microphone unavailable: ${err.message}`;
      }
      return;
    }

    if (!state.recPaused) {
      state.mediaRecorder.pause();
      state.recElapsedMs += Date.now() - state.recStartedAt;
      state.recPaused = true;
      toggleBtn.textContent = "Resume";
      $("#rec-state-label").textContent = "Paused";
      $("#rec-dot").classList.remove("is-live");
      $("#rec-waveform").classList.remove("is-active");
    } else {
      state.mediaRecorder.resume();
      state.recStartedAt = Date.now();
      state.recPaused = false;
      toggleBtn.textContent = "Pause";
      $("#rec-state-label").textContent = "Recording locally";
      $("#rec-dot").classList.add("is-live");
      $("#rec-waveform").classList.add("is-active");
    }
  });

  finishBtn.addEventListener("click", () => {
    if (!state.mediaRecorder) return;
    if (!state.recPaused) {
      state.recElapsedMs += Date.now() - state.recStartedAt;
    }
    state.mediaRecorder.stop();
  });
}

function initThemeControls() {
  const meta = document.querySelector('meta[name="color-scheme"]');
  const applyChoice = (choice) => {
    meta.content = choice;
    try {
      if (choice === "light dark") {
        localStorage.removeItem("threadwell-color-scheme");
      } else {
        localStorage.setItem("threadwell-color-scheme", choice);
      }
    } catch (_) {}
    $$("[data-theme-choice]").forEach((btn) => {
      btn.setAttribute("aria-pressed", btn.dataset.themeChoice === choice ? "true" : "false");
    });
  };

  applyChoice(meta.content || "light dark");
  $$("[data-theme-choice]").forEach((btn) => {
    btn.addEventListener("click", () => applyChoice(btn.dataset.themeChoice));
  });
}

function initConsentDialog() {
  const dialog = $("#consent-dialog");
  $("#open-consent-btn").addEventListener("click", () => dialog.showModal());

  // Fallback for Safari/browsers without <dialog closedby="any">
  if (!("closedBy" in HTMLDialogElement.prototype)) {
    dialog.addEventListener("click", (event) => {
      if (event.target !== dialog) return;
      const rect = dialog.getBoundingClientRect();
      const inside =
        rect.top <= event.clientY &&
        event.clientY <= rect.top + rect.height &&
        rect.left <= event.clientX &&
        event.clientX <= rect.left + rect.width;
      if (!inside) dialog.close();
    });
  }
}

async function copyCurrentBrief() {
  const detail = state.activeMeetingDetail;
  const brief = detail && detail.briefs && detail.briefs[state.activeTier];
  if (!brief) return;

  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(brief.content);
    } else {
      const area = document.createElement("textarea");
      area.value = brief.content;
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.appendChild(area);
      area.select();
      document.execCommand("copy");
      area.remove();
    }
    showToast(`Copied ${state.activeTier} brief (${brief.token_count} tokens).`);
  } catch (_) {
    showToast("Copy blocked by browser; use Download .md instead.");
  }
}

function downloadCurrentBrief() {
  const detail = state.activeMeetingDetail;
  const brief = detail && detail.briefs && detail.briefs[state.activeTier];
  if (!brief) return;
  const blob = new Blob([brief.content], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${state.activeMeetingId || "threadwell"}-${state.activeTier}.md`;
  a.click();
  URL.revokeObjectURL(url);
}

function wireEvents() {
  $$("[data-nav]").forEach((btn) => {
    btn.addEventListener("click", () => switchNav(btn.dataset.nav));
  });
  $$("[data-capture-mode]").forEach((btn) => {
    btn.addEventListener("click", () => switchCaptureMode(btn.dataset.captureMode));
  });
  $$("[data-pane]").forEach((btn) => {
    btn.addEventListener("click", () => switchPane(btn.dataset.pane));
  });
  $$("[data-tier]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeTier = btn.dataset.tier;
      renderBriefsPane();
    });
  });

  $("#open-people-from-capture-btn").addEventListener("click", () => switchNav("people"));
  $("#refresh-queue-btn").addEventListener("click", async () => {
    await refreshStatusAndMeetings();
    showToast("Local pipeline verified.");
  });
  $("#meeting-selector").addEventListener("change", (e) => loadMeetingDetail(e.target.value));
  $("#transcript-search").addEventListener("input", (e) => {
    state.searchQuery = e.target.value;
    renderTranscriptPane();
  });
  $("#toggle-raw-md-btn").addEventListener("click", () => {
    state.showRawMarkdown = !state.showRawMarkdown;
    renderBriefsPane();
  });
  $("#copy-brief-btn").addEventListener("click", copyCurrentBrief);
  $("#download-brief-btn").addEventListener("click", downloadCurrentBrief);

  // JSON file import + drag/drop
  const dropzone = $("#json-dropzone");
  const jsonInput = $("#json-file-input");
  $("#choose-json-btn").addEventListener("click", () => jsonInput.click());
  dropzone.addEventListener("click", (e) => {
    if (e.target !== $("#choose-json-btn")) jsonInput.click();
  });
  dropzone.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      jsonInput.click();
    }
  });
  jsonInput.addEventListener("change", (e) => {
    if (e.target.files && e.target.files[0]) handleJsonFile(e.target.files[0]);
  });
  dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropzone.classList.add("is-dragover");
  });
  dropzone.addEventListener("dragleave", () => dropzone.classList.remove("is-dragover"));
  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("is-dragover");
    const file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
    if (file) handleJsonFile(file);
  });

  // Paste raw transcript form
  $("#paste-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const statusEl = $("#paste-status");
    statusEl.classList.remove("is-error");
    statusEl.textContent = "Generating 4 brief tiers locally...";
    try {
      const detail = await apiJson("/api/meetings/paste", {
        method: "POST",
        body: JSON.stringify({
          title: $("#paste-title").value,
          language: $("#paste-language").value,
          raw_text: $("#paste-text").value,
          ollama_model: $("#capture-ollama-select").value || null,
          update_context: $("#capture-update-context").checked,
          consent: {
            participants_notified: $("#paste-consent-notified").checked,
            recording_consent_recorded: $("#paste-consent-recorded").checked,
            speaker_matching_consent: $("#paste-consent-notified").checked,
            stakeholder_memory_consent: $("#paste-consent-memory").checked,
          },
        }),
      });
      statusEl.textContent = `Processed "${detail.transcript.title}".`;
      $("#paste-text").value = "";
      await refreshStatusAndMeetings();
      await openMeetingInWorkspace(detail.transcript.meeting_id);
    } catch (err) {
      statusEl.classList.add("is-error");
      statusEl.textContent = err.message;
    }
  });

  // Audio file upload & save
  const audioInput = $("#audio-file-input");
  $("#choose-audio-btn").addEventListener("click", () => audioInput.click());
  audioInput.addEventListener("change", async (e) => {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    const buf = await file.arrayBuffer();
    state.stagedAudio = {
      filename: file.name,
      mime_type: file.type || "audio/mp4",
      base64: arrayBufferToBase64(buf),
      duration_seconds: 0,
    };
    $("#audio-selected-label").textContent = `Staged ${file.name} (${Math.round(
      file.size / 1024
    )} KB)`;
    $("#save-audio-btn").disabled = false;
  });

  $("#save-audio-btn").addEventListener("click", async () => {
    if (!state.stagedAudio) return;
    const statusEl = $("#audio-status");
    statusEl.classList.remove("is-error");
    statusEl.textContent = "Saving audio clip locally...";
    try {
      const detail = await apiJson("/api/meetings/audio", {
        method: "POST",
        body: JSON.stringify({
          title: $("#audio-title").value || state.stagedAudio.filename,
          filename: state.stagedAudio.filename,
          mime_type: state.stagedAudio.mime_type,
          audio_base64: state.stagedAudio.base64,
          duration_seconds: state.stagedAudio.duration_seconds,
          notes_text: $("#audio-notes").value,
          ollama_model: $("#capture-ollama-select").value || null,
          update_context: $("#capture-update-context").checked,
          consent: {
            participants_notified: $("#audio-consent-notified").checked,
            recording_consent_recorded: $("#audio-consent-recorded").checked,
            speaker_matching_consent: $("#audio-consent-recorded").checked,
            stakeholder_memory_consent: $("#capture-update-context").checked,
          },
        }),
      });
      state.stagedAudio = null;
      $("#save-audio-btn").disabled = true;
      $("#audio-selected-label").textContent = "Saved locally";
      statusEl.textContent = `Saved "${detail.meta.title}" to local queue.`;
      await refreshStatusAndMeetings();
      await openMeetingInWorkspace(detail.meta.meeting_id);
    } catch (err) {
      statusEl.classList.add("is-error");
      statusEl.textContent = err.message;
    }
  });
}

async function boot() {
  initThemeControls();
  initConsentDialog();
  initAudioRecorder();
  wireEvents();
  try {
    await refreshStatusAndMeetings();
    await refreshStakeholders();
  } catch (err) {
    showToast(`Failed to connect to local server: ${err.message}`);
  }
}

boot();
