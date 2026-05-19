const $ = (id) => document.getElementById(id);
const generateBtn = $("generateBtn");
const statusEl = $("status");
const errorEl = $("error");
const bidOutput = $("bidOutput");
const jsonOutput = $("jsonOutput");
const stages = [
  { id: "analyze", label: "Analyze", hint: "Pain, scope, deliverables" },
  { id: "research", label: "Research", hint: "Current technical solution" },
  { id: "match", label: "Match", hint: "Profile proof and fit" },
  { id: "draft", label: "Draft", hint: "Hook, solution, CTA" },
  { id: "quality", label: "Quality", hint: "Banned phrases and risks" }
];
let activeTimer = null;
let revealTimer = null;
let activeStage = 0;
let latestBidText = "";
let latestJsonText = "{}";
let currentRunId = null;
let lastEventTime = Date.now();
let heartbeatCheckTimer = null;

// Provider status — fetched on load and updated after switches
async function fetchProviderStatus() {
  try {
    const res = await fetch("/provider");
    if (!res.ok) return;
    const data = await res.json();
    updateProviderChip(data.active_provider);
  } catch (_) {}
}

function updateProviderChip(provider) {
  const chip = $("providerChip");
  if (!chip) return;
  if (provider === "gemini") {
    chip.textContent = "🔵 Gemini";
    chip.style.background = "#dbeafe";
    chip.style.color = "#1d4ed8";
  } else {
    chip.textContent = "🟢 GPT";
    chip.style.background = "#dcfce7";
    chip.style.color = "#15803d";
  }
}

async function toggleProvider() {
  try {
    const chip = $("providerChip");
    const current = chip && chip.textContent.includes("Gemini") ? "gemini" : "openai";
    const next = current === "openai" ? "gemini" : "openai";
    await fetch("/provider", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ provider: next }),
    });
    updateProviderChip(next);
    // Sync the mode dropdown when manually switching to Gemini
    const modeEl = $("modelMode");
    if (modeEl && next === "gemini") modeEl.value = "gemini-2.5-flash";
    if (modeEl && next === "openai" && modeEl.value === "gemini-2.5-flash") modeEl.value = "";
  } catch (_) {}
}

$("providerChip") && $("providerChip").addEventListener("click", toggleProvider);
fetchProviderStatus();

async function copyText(text) {
  if (!text || text.trim() === "" || text.trim() === "{}") {
    statusEl.textContent = "Nothing to copy yet.";
    return;
  }
  await navigator.clipboard.writeText(text);
  statusEl.textContent = "Copied.";
  setTimeout(() => statusEl.textContent = "Idle.", 1400);
}

$("copyBtn").addEventListener("click", () => copyText(latestBidText || bidOutput.textContent || ""));
$("copyJsonBtn").addEventListener("click", () => copyText(latestJsonText || jsonOutput.textContent || ""));
$("clearBtn").addEventListener("click", () => {
  $("clientName").value = "";
  $("description").value = "";
  $("extraContext").value = "";
  if ($("modelMode")) $("modelMode").value = "";
  errorEl.textContent = "";
  statusEl.textContent = "Idle.";
  renderIdle();
  if ($("jobAge")) $("jobAge").value = "";
  updateUrgencyBadge();
});

["outcomeSent", "outcomeResponded", "outcomeHired"].forEach(id => {
  const btn = $(id);
  if (btn) btn.addEventListener("click", () => markOutcome(btn.dataset.status));
});
$("jobAge") && $("jobAge").addEventListener("change", updateUrgencyBadge);

function setText(id, value) {
  $(id).textContent = value || "-";
}

function clearNode(node) {
  while (node.firstChild) node.removeChild(node.firstChild);
}

function makeEl(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}

function renderStageList(mode = "idle", activeIndex = -1) {
  const list = $("stageList");
  clearNode(list);
  stages.forEach((stage, index) => {
    const node = makeEl("div", "stage");
    if (mode === "done") node.classList.add("done");
    if (mode === "error" && (activeIndex < 0 || index <= activeIndex)) node.classList.add("error");
    if (mode === "loading") {
      if (index < activeIndex) node.classList.add("done");
      if (index === activeIndex) node.classList.add("active");
    }
    const top = makeEl("div", "stage-top");
    top.appendChild(makeEl("i", "dot"));
    top.appendChild(makeEl("strong", "", stage.label));
    node.appendChild(top);
    node.appendChild(makeEl("span", "", stage.hint));
    list.appendChild(node);
  });
}

function startWorkflowAnimation() {
  clearInterval(activeTimer);
  activeStage = 0;
  renderStageList("loading", activeStage);
  activeTimer = setInterval(() => {
    activeStage = Math.min(activeStage + 1, stages.length - 1);
    renderStageList("loading", activeStage);
  }, 5200);
}

function stopWorkflowAnimation(mode) {
  clearInterval(activeTimer);
  activeTimer = null;
  renderStageList(mode);
}

function normalizeProposalText(text) {
  const raw = (text || "").replace(/\s+(?=\d+[.)]\s+[^\n:]{2,80}:)/gi, "\n");
  const structured = (raw.match(/^\s*(\d+[.)]\s+[^\n:]{2,80}:|[a-z][\w\s&/-]{2,80}:)/gim) || []).length >= 2;
  let cleaned = raw
    .replace(/\r\n/g, "\n")
    .replace(/\r/g, "\n")
    .replace(/^\s*(#{1,6}\s*)?(\*\*)?(approach|solution|proposed approach|technical questions?|strategic questions?|call to action|cta|proof|proof and results)\s*:?\s*(\*\*)?\s*$/gim, "")
    .replace(/(\*\*|__|`)/g, "")
    .replace(/^Transform\b/i, "Move")
    .replace(/\bcrucial\b/gi, "important")
    .replace(/\bseamless(ly)?\b/gi, "controlled")
    .replace(/\btransforming prototypes into\b/gi, "moving prototypes toward")
    .replace(/\bscalable systems\b/gi, "production systems")
    .replace(/\bscalable applications\b/gi, "production applications")
    .replace(/[ \t]+/g, " ")
    .replace(/\s+([,.;:!?])/g, "$1");
  if (!structured) {
    cleaned = cleaned.replace(/^\s*([-*]\s+|\d+\.\s+)/gm, "").replace(/\n{2,}/g, "\n");
  }
  return cleaned
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean)
    .join(structured ? "\n" : " ")
    .trim();
}

function renderProposalText(node, text) {
  clearNode(node);
  const cleaned = normalizeProposalText(text);
  const paragraphs = cleaned.split(/\n+/).map((part) => part.trim()).filter(Boolean);
  if (!paragraphs.length) {
    node.textContent = "No bid returned.";
    return;
  }
  paragraphs.forEach((paragraph) => node.appendChild(makeEl("p", "", paragraph)));
}

function revealText(node, text) {
  clearInterval(revealTimer);
  const fullText = normalizeProposalText(text);
  const chunkSize = Math.max(6, Math.ceil(fullText.length / 90));
  let index = 0;
  node.textContent = "";
  revealTimer = setInterval(() => {
    index = Math.min(index + chunkSize, fullText.length);
    node.textContent = fullText.slice(0, index);
    if (index >= fullText.length) {
      clearInterval(revealTimer);
      revealTimer = null;
      renderProposalText(node, fullText);
    }
  }, 18);
}

function renderList(items, emptyText) {
  const ul = makeEl("ul", "list");
  const cleanItems = (items || []).filter(Boolean);
  if (!cleanItems.length) {
    ul.appendChild(makeEl("li", "muted", emptyText));
    return ul;
  }
  cleanItems.forEach((item) => ul.appendChild(makeEl("li", "", item)));
  return ul;
}

function renderKeyValue(parent, label, value) {
  const block = makeEl("div");
  block.appendChild(makeEl("span", "", label));
  block.appendChild(makeEl("strong", "", value || "-"));
  parent.appendChild(block);
}

function renderAnalysis(analysis) {
  const panel = $("analysisPanel");
  clearNode(panel);
  if (!analysis) {
    panel.appendChild(makeEl("p", "muted", "Analysis will appear here."));
    return;
  }
  renderKeyValue(panel, "Client pain", analysis.client_pain);
  renderKeyValue(panel, "Project summary", analysis.project_summary);
  renderKeyValue(panel, "Bid strategy", analysis.bid_strategy);
  panel.appendChild(makeEl("div"));
  panel.lastChild.appendChild(makeEl("span", "", "Deliverables"));
  panel.lastChild.appendChild(renderList(analysis.primary_deliverables, "No deliverables returned."));
  panel.appendChild(makeEl("div"));
  panel.lastChild.appendChild(makeEl("span", "", "Technical hurdles"));
  panel.lastChild.appendChild(renderList(analysis.likely_technical_hurdles, "No hurdles returned."));
}

function renderResearch(research) {
  const panel = $("researchPanel");
  clearNode(panel);
  if (!research) {
    panel.appendChild(makeEl("p", "muted", "Research notes will appear here."));
    return;
  }
  const kv = makeEl("div", "kv");
  renderKeyValue(kv, "Solution angle", research.solution_angle);
  panel.appendChild(kv);

  const queries = makeEl("div");
  queries.style.marginTop = "12px";
  queries.appendChild(makeEl("span", "", "Searched queries"));
  queries.appendChild(renderList(research.searched_queries, "No search queries returned."));
  panel.appendChild(queries);

  const notes = makeEl("div");
  notes.style.marginTop = "12px";
  notes.appendChild(makeEl("span", "", "Implementation notes"));
  notes.appendChild(renderList(research.implementation_notes, "No implementation notes returned."));
  panel.appendChild(notes);

  const links = [...new Set([...(research.source_urls || []), ...((research.findings || []).map((f) => f.source_url).filter(Boolean))])];
  const sourceWrap = makeEl("div");
  sourceWrap.style.marginTop = "12px";
  sourceWrap.appendChild(makeEl("span", "", "Sources"));
  if (!links.length) {
    sourceWrap.appendChild(makeEl("p", "muted", "No source links returned."));
  } else {
    links.forEach((url, index) => {
      const row = makeEl("div", "source-row");
      const link = makeEl("a", "", `Source ${index + 1}`);
      link.href = url;
      link.target = "_blank";
      link.rel = "noreferrer";
      row.appendChild(link);
      row.appendChild(makeEl("p", "muted", url));
      sourceWrap.appendChild(row);
    });
  }
  panel.appendChild(sourceWrap);
  setText("sourceCount", String(links.length));
}

function renderScreening(bid) {
  const panel = $("screeningPanel");
  clearNode(panel);
  if (!bid) {
    panel.appendChild(makeEl("p", "muted", "Screening answers will appear here."));
    return;
  }
  const answers = bid.screening_answers || [];
  if (!answers.length) {
    panel.appendChild(makeEl("p", "muted", "No explicit screening answers returned."));
  } else {
    answers.forEach((item) => {
      const row = makeEl("div", "qa-row");
      row.appendChild(makeEl("span", "", item.question || "Question"));
      row.appendChild(makeEl("strong", "", item.answer || "-"));
      panel.appendChild(row);
    });
  }
  const milestones = bid.milestones || [];
  if (milestones.length) {
    const title = makeEl("div");
    title.style.marginTop = "14px";
    title.appendChild(makeEl("span", "", "Milestones"));
    panel.appendChild(title);
    milestones.forEach((item) => {
      const row = makeEl("div", "milestone-row");
      row.appendChild(makeEl("span", "", item.estimated_time || "Phase"));
      row.appendChild(makeEl("strong", "", `${item.title || "Milestone"}: ${item.deliverable || ""}`));
      panel.appendChild(row);
    });
  }
  const terms = makeEl("div");
  terms.style.marginTop = "14px";
  terms.appendChild(makeEl("span", "", "Suggested terms"));
  terms.appendChild(makeEl("p", "muted", bid.suggested_terms || "No terms returned."));
  panel.appendChild(terms);
}

function renderQuality(data) {
  const panel = $("qualityPanel");
  clearNode(panel);
  const quality = data?.quality;
  const bid = data?.bid;
  if (!quality && !bid) {
    panel.appendChild(makeEl("p", "muted", "Quality report will appear here."));
    return;
  }
  const errors = quality?.errors || [];
  const warnings = quality?.warnings || [];
  const assumptions = bid?.assumptions || [];
  const redFlags = [...new Set([...(bid?.red_flags || []), ...(data?.analysis?.red_flags || [])])];
  const questions = bid?.technical_questions || [];

  const status = makeEl("div", "kv");
  renderKeyValue(status, "Quality passed", quality?.passed ? "Yes" : "Needs review");
  panel.appendChild(status);

  const blocks = [
    ["Errors", errors, "No hard errors."],
    ["Warnings", warnings, "No warnings."],
    ["Technical questions", questions, "No technical questions returned."],
    ["Assumptions", assumptions, "No assumptions returned."],
    ["Red flags", redFlags, "No red flags returned."]
  ];
  blocks.forEach(([label, items, emptyText]) => {
    const block = makeEl("div");
    block.style.marginTop = "12px";
    block.appendChild(makeEl("span", "", label));
    block.appendChild(renderList(items, emptyText));
    panel.appendChild(block);
  });
}

function setQualityPill(quality) {
  const pill = $("qualityPill");
  pill.className = "quality-pill";
  if (!quality) {
    pill.textContent = "Not checked";
    return;
  }
  if (quality.passed) {
    pill.textContent = "Quality passed";
    pill.classList.add("pass");
  } else if ((quality.errors || []).length) {
    pill.textContent = "Needs fixes";
    pill.classList.add("fail");
  } else {
    pill.textContent = "Review warnings";
    pill.classList.add("warn");
  }
}

function renderIdle() {
  stopWorkflowAnimation("idle");
  hideOutcomeBar();
  hideRecheckBar();
  $("runState").textContent = "Waiting";
  $("runState").className = "quality-pill";
  setText("runId", "-");
  setText("resolvedPlatform", "-");
  setText("sourceCount", "0");
  setQualityPill(null);
  latestBidText = "";
  latestJsonText = "{}";
  $("previewHook").hidden = false;
  $("previewHook").textContent = "The first two lines will appear here after generation.";
  renderProposalText(bidOutput, "Generated bid will appear here.");
  bidOutput.classList.add("placeholder");
  jsonOutput.textContent = "{}";
  renderAnalysis(null);
  renderResearch(null);
  renderScreening(null);
  renderQuality(null);
}

function renderResult(data) {
  stopWorkflowAnimation("done");
  $("runState").textContent = data.quality?.passed ? "Complete" : "Review";
  $("runState").className = data.quality?.passed ? "quality-pill pass" : "quality-pill warn";
  setText("runId", data.run_id || "-");
  if (data.run_id) showOutcomeBar(data.run_id);
  showRecheckBar();
  setText("resolvedPlatform", data.analysis?.platform || data.bid?.platform || "-");
  setQualityPill(data.quality);
  latestBidText = normalizeProposalText(data.bid?.copy_ready_text || "No bid returned.");
  latestJsonText = JSON.stringify(data, null, 2);
  const hook = normalizeProposalText(data.bid?.preview_hook || "");
  const hookIsOpening = hook && latestBidText.trim().startsWith(hook.trim());
  $("previewHook").hidden = Boolean(hookIsOpening);
  $("previewHook").textContent = hook || "No preview hook returned.";
  revealText(bidOutput, latestBidText);
  bidOutput.classList.remove("placeholder");
  jsonOutput.textContent = latestJsonText;
  renderAnalysis(data.analysis);
  renderResearch(data.research);
  renderScreening(data.bid);
  renderQuality(data);
}

function showOutcomeBar(runId) {
  currentRunId = runId;
  const bar = $("outcomeBar");
  if (bar) bar.hidden = false;
  // Reset button states
  ["outcomeSent", "outcomeResponded", "outcomeHired"].forEach(id => {
    const btn = $(id);
    if (btn) btn.classList.remove("active");
  });
  $("outcomeStatus").textContent = "";
}

function hideOutcomeBar() {
  currentRunId = null;
  const bar = $("outcomeBar");
  if (bar) bar.hidden = true;
}

async function markOutcome(status) {
  if (!currentRunId) return;
  try {
    const res = await fetch(`/bids/${currentRunId}/outcome`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status })
    });
    if (res.ok) {
      ["outcomeSent", "outcomeResponded", "outcomeHired"].forEach(id => {
        const btn = $(id);
        if (btn) btn.classList.remove("active");
      });
      const statusMap = { sent: "outcomeSent", responded: "outcomeResponded", hired: "outcomeHired" };
      const activeBtn = $(statusMap[status]);
      if (activeBtn) activeBtn.classList.add("active");
      $("outcomeStatus").textContent = status === "hired" ? "🎉 Marked as hired!" : `Marked as ${status}.`;
    }
  } catch (e) {
    $("outcomeStatus").textContent = "Could not save outcome.";
  }
}

function showRecheckBar() {
  const bar = $("recheckBar");
  if (bar) bar.hidden = false;
  // Pre-fill textarea with current bid text
  const ta = $("recheckText");
  if (ta && latestBidText) ta.value = latestBidText;
}

function hideRecheckBar() {
  const bar = $("recheckBar");
  if (bar) bar.hidden = true;
  const editor = $("recheckEditor");
  if (editor) editor.hidden = true;
}

$("recheckToggle") && $("recheckToggle").addEventListener("click", () => {
  const editor = $("recheckEditor");
  if (!editor) return;
  editor.hidden = !editor.hidden;
  $("recheckToggle").textContent = editor.hidden ? "Edit" : "Close";
  if (!editor.hidden) {
    const ta = $("recheckText");
    if (ta && latestBidText) ta.value = latestBidText;
  }
});

$("recheckBtn") && $("recheckBtn").addEventListener("click", async () => {
  const text = ($("recheckText") || {}).value || "";
  const description = ($("description") || {}).value || "";
  const platform = ($("platform") || {}).value || "upwork";
  if (!text.trim()) {
    $("recheckStatus").textContent = "Paste a proposal first.";
    return;
  }
  $("recheckStatus").textContent = "Checking...";
  $("recheckBtn").disabled = true;
  $("recheckResult").hidden = true;
  try {
    const res = await fetch("/re-critique", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, platform, description }),
    });
    if (!res.ok) throw new Error(await res.text());
    const report = await res.json();
    renderRecheckResult(report);
    $("recheckStatus").textContent = "";
  } catch (e) {
    $("recheckStatus").textContent = "Error: " + (e.message || String(e));
  } finally {
    $("recheckBtn").disabled = false;
  }
});

function renderRecheckResult(report) {
  const scoreEl = $("recheckScore");
  const errEl = $("recheckErrors");
  const warnEl = $("recheckWarnings");
  const guidanceEl = $("recheckGuidance");
  const resultEl = $("recheckResult");

  scoreEl.className = "recheck-score " + (report.passed ? "pass" : "fail");
  scoreEl.textContent = report.passed
    ? `✓ Quality passed — score ${Math.round((report.score || 0) * 100)}%`
    : `✗ Quality failed — score ${Math.round((report.score || 0) * 100)}%`;

  clearNode(errEl);
  (report.errors || []).forEach(e => {
    const d = makeEl("div", "err-item", "✗ " + e);
    errEl.appendChild(d);
  });

  clearNode(warnEl);
  (report.warnings || []).forEach(w => {
    const d = makeEl("div", "warn-item", "⚠ " + w);
    warnEl.appendChild(d);
  });

  guidanceEl.textContent = report.revision_guidance || "";
  resultEl.hidden = false;
}

function updateUrgencyBadge() {
  const age = $("jobAge") ? $("jobAge").value : "";
  const badge = $("urgencyBadge");
  if (!badge) return;
  if (!age) {
    badge.hidden = true;
    badge.className = "urgency-badge";
    return;
  }
  badge.hidden = false;
  badge.className = "urgency-badge " + age;
  const messages = {
    fresh: "🟢 Submit now — you're early",
    recent: "🟡 Getting competitive",
    old: "🔴 Many bids already — make it count",
  };
  badge.textContent = messages[age] || "";
}

generateBtn.addEventListener("click", async () => {
  errorEl.textContent = "";
  hideOutcomeBar();
  hideRecheckBar();
  const description = $("description").value.trim();
  if (description.length < 30) {
    errorEl.textContent = "Paste a fuller job post first.";
    statusEl.textContent = "Waiting for input.";
    return;
  }
  statusEl.textContent = "Generating. Research may take 20-60 seconds...";
  $("runState").textContent = "Running";
  $("runState").className = "quality-pill warn";
  $("previewHook").hidden = false;
  $("previewHook").textContent = "Analyzing the job post...";
  clearInterval(revealTimer);
  revealTimer = null;
  latestBidText = "";
  latestJsonText = "{}";
  renderProposalText(bidOutput, "Researching the technical problem and drafting the bid...");
  bidOutput.classList.add("placeholder");
  jsonOutput.textContent = "{}";
  setText("runId", "-");
  setText("resolvedPlatform", "-");
  setText("sourceCount", "0");
  renderAnalysis(null);
  renderResearch(null);
  renderScreening(null);
  renderQuality(null);
  startWorkflowAnimation();
  generateBtn.disabled = true;
  const modelMode = $("modelMode") ? $("modelMode").value : "";
  const payload = {
    platform: $("platform").value,
    tone: $("tone").value,
    client_name: $("clientName").value || null,
    extra_context: $("extraContext").value || null,
    description,
    include_milestones: $("includeMilestones").checked,
    model: modelMode || null,
  };
  try {
    const res = await fetch("/generate-bid/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: res.statusText }));
      throw new Error(JSON.stringify(err, null, 2));
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buf = "";
    const nodeToStageIdx = { analyze: 0, research: 1, match: 2, write: 3, quality: 4 };
    const donedStages = new Set();
    lastEventTime = Date.now();
    heartbeatCheckTimer = setInterval(() => {
      if (Date.now() - lastEventTime > 25000) {
        clearInterval(heartbeatCheckTimer);
        statusEl.textContent = "Connection lost. Please try again.";
        stopWorkflowAnimation("error");
        generateBtn.disabled = false;
      }
    }, 5000);
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      lastEventTime = Date.now();
      const lines = buf.split("\n");
      buf = lines.pop();
      for (const line of lines) {
        if (!line.startsWith("data: ")) continue;
        let evt;
        try { evt = JSON.parse(line.slice(6)); } catch { continue; }
        if (evt.event === "node_complete") {
          const sIdx = nodeToStageIdx[evt.node];
          if (sIdx !== undefined) {
            donedStages.add(sIdx);
            const stageEls = [...$("stageList").querySelectorAll(".stage")];
            const nextActive = Math.max(...donedStages) + 1;
            stageEls.forEach((el, i) => {
              el.className = "stage" + (donedStages.has(i) ? " done" : i === nextActive ? " active" : "");
            });
          }
          const p = evt.payload || {};
          if (p.analysis) renderAnalysis(p.analysis);
          if (p.research) renderResearch(p.research);
        } else if (evt.event === "done") {
          renderResult(evt.payload);
          statusEl.textContent = evt.payload?.quality?.passed ? "Done. Quality passed." : "Done. Review quality warnings.";
        } else if (evt.event === "error") {
          throw new Error(evt.message || "Stream error");
        }
      }
    }
  } catch (error) {
    stopWorkflowAnimation("error");
    $("runState").textContent = "Failed";
    $("runState").className = "quality-pill fail";
    errorEl.textContent = error.message || String(error);
    statusEl.textContent = "Failed.";
  } finally {
    clearInterval(heartbeatCheckTimer);
    generateBtn.disabled = false;
  }
});

document.addEventListener("keydown", (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
    event.preventDefault();
    generateBtn.click();
  }
});

renderIdle();
