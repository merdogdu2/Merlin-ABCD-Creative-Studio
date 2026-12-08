/**
 * ABCD Creative Studio v3 — Google Cloud & Material 3 Frontend Controller
 * Crisp inline SVG icons, visual starter cards, animated score rings, and 3-stage closed loop.
 */

const state = {
  stage: 1,
  config: null,
  presets: [],
  activePresetId: null,
  projectId: null,
  storyboardUrls: [],
  documentFiles: [],
  characterRefUrls: [],
  preAudit: null,
  scenes: [],
  patchedSceneNum: null,
  stitchedUrl: null,
  stitchedDuration: 0,
  stitchedGcsUri: null,
  videoAssessment: null,
  iterations: [],
  preFilter: "all",
  videoFilter: "all",
};

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

const PILLAR_LABELS = {
  ATTENTION: "Attention",
  BRANDING: "Branding",
  CONNECTION: "Connection",
  DIRECTION: "Direction",
};

function toast(msg, isError = false) {
  const box = $("#toast-container");
  const el = document.createElement("div");
  el.className = `toast${isError ? " error" : ""}`;
  el.textContent = msg;
  box.appendChild(el);
  setTimeout(() => el.remove(), 4200);
}

async function api(path, options = {}) {
  const res = await fetch(path, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || `Request failed (${res.status})`);
  }
  return data;
}

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function scoreTone(score) {
  if (score >= 80) return "pass";
  if (score >= 60) return "partial";
  return "fail";
}

function verdictLabel(v) {
  if (v === "READY_FOR_PRODUCTION") return "Ready for production";
  if (v === "NEEDS_TARGETED_FIXES") return "Needs targeted fixes";
  return "High risk — rework before shoot";
}

function parseTimestampSeconds(ts) {
  if (!ts) return 0;
  const m = String(ts).match(/(\d{1,2}):(\d{2})/);
  if (!m) return 0;
  return parseInt(m[1], 10) * 60 + parseInt(m[2], 10);
}

function animateScoreRing(wrapSel, arcSel, numSel, score) {
  const tone = scoreTone(score);
  const wrap = $(wrapSel);
  const arc = $(arcSel);
  wrap.className = `score-ring-wrap ${tone}`;
  $(numSel).textContent = score;
  const circumference = 2 * Math.PI * 42;
  const offset = circumference * (1 - Math.max(0, Math.min(100, score)) / 100);
  requestAnimationFrame(() => {
    arc.style.strokeDashoffset = String(offset);
  });
}

/* ==================== NAVIGATION & CONFIG ==================== */
function goToStage(num) {
  state.stage = num;
  $$(".stage-panel").forEach((p) => p.classList.remove("active"));
  $(`#stage-${num}`).classList.add("active");
  $$(".step-pill").forEach((b) => {
    b.classList.toggle("active", Number(b.dataset.stage) === num);
  });
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function refreshGovernanceBar() {
  const cfg = state.config;
  if (!cfg) return;

  const isVertex = cfg.mode === "vertex";
  $("#btn-mode-demo").classList.toggle("active", !isVertex);
  $("#btn-mode-vertex").classList.toggle("active", isVertex);

  if (isVertex) {
    const proj = cfg.gcp_project_id || "No project set";
    $("#gov-mode-summary").textContent = `Live Vertex AI (${proj} · ${cfg.gcp_location}) — Gemini + Veo 3.1 running on aiplatform.googleapis.com.`;
    $("#gov-ip-chip").textContent = "Vertex AI · Commit Eligible · Zero Training";
  } else {
    $("#gov-mode-summary").textContent = "Demo Mode active — real FFmpeg storyboard animatics & reactive ABCD scoring (zero GCP spend).";
    $("#gov-ip-chip").textContent = "Vertex AI Ready · Zero Training";
  }

  const veoModel = $("#select-veo-model")?.value || cfg.veo_model || "veo-3.1-fast-generate-001";
  const res = $("#select-resolution")?.value || "720p";
  const usingCharRefs = isVertex && state.characterRefUrls.length > 0;
  const totalSec = state.scenes.length
    ? state.scenes.reduce((acc, s) => acc + (usingCharRefs ? 8 : Number(s.duration_seconds || 6)), 0)
    : Number($("#input-duration")?.value || 18);
  const info = cfg.veo_models?.[veoModel];
  const rate = info ? (res === "1080p" ? info.price_per_sec_1080p : info.price_per_sec_720p) : 0.10;
  const est = (totalSec * rate).toFixed(2);
  $("#gov-cost-text").textContent = `Est. Veo (${totalSec}s): $${est}`;
}

function renderPresetCards() {
  const bar = $("#preset-chips");
  const sel = $("#preset-select");
  bar.innerHTML = state.presets
    .map((p) => {
      const isVert = p.aspect_ratio === "9:16";
      return `
        <button type="button" class="starter-card${state.activePresetId === p.id ? " active" : ""}" data-preset="${escapeHtml(p.id)}">
          <div class="starter-thumb${isVert ? " vertical" : ""}">${escapeHtml(p.aspect_ratio)}</div>
          <div class="starter-info">
            <strong>${escapeHtml(p.campaign_name)}</strong>
            <span>${escapeHtml(p.objective)} &middot; ${isVert ? "YouTube Shorts" : "YouTube In-Stream"}</span>
          </div>
        </button>`;
    })
    .join("");

  bar.querySelectorAll(".starter-card").forEach((btn) => {
    btn.addEventListener("click", () => applyPreset(btn.dataset.preset));
  });

  if (sel.options.length <= 1) {
    state.presets.forEach((p) => {
      const opt = document.createElement("option");
      opt.value = p.id;
      opt.textContent = p.label;
      sel.appendChild(opt);
    });
  }
}

const SESSION_KEY = "abcd_studio_session_v1";

function persistSession() {
  try {
    sessionStorage.setItem(
      SESSION_KEY,
      JSON.stringify({
        projectId: state.projectId,
        storyboardUrls: state.storyboardUrls,
        documentFiles: state.documentFiles,
        characterRefUrls: state.characterRefUrls,
        stitchedUrl: state.stitchedUrl,
        stitchedDuration: state.stitchedDuration,
        stitchedGcsUri: state.stitchedGcsUri,
        preAudit: state.preAudit,
        scenes: state.scenes,
        videoAssessment: state.videoAssessment,
        iterations: state.iterations,
      })
    );
  } catch (_) {}
}

function restoreSession() {
  try {
    const raw = sessionStorage.getItem(SESSION_KEY);
    if (!raw) return;
    const saved = JSON.parse(raw);
    if (saved.projectId) state.projectId = saved.projectId;
    if (Array.isArray(saved.storyboardUrls)) {
      state.storyboardUrls = saved.storyboardUrls;
      renderStoryboardThumbs();
    }
    if (Array.isArray(saved.documentFiles)) {
      state.documentFiles = saved.documentFiles;
      renderDocPills();
    }
    if (Array.isArray(saved.characterRefUrls)) {
      state.characterRefUrls = saved.characterRefUrls;
      renderCharRefThumbs();
    }
    if (saved.preAudit) {
      state.preAudit = saved.preAudit;
      $("#nav-stage-1").classList.add("done");
      const b1 = $("#rail-badge-1");
      b1.textContent = `${saved.preAudit.overall_score}`;
      b1.classList.remove("hidden");
      renderPreAudit();
    }
    if (Array.isArray(saved.scenes) && saved.scenes.length) {
      state.scenes = saved.scenes;
      renderScenes();
    }
    if (saved.stitchedUrl || saved.stitchedGcsUri) {
      state.stitchedUrl = saved.stitchedUrl || (saved.stitchedGcsUri ? `/api/gcs-media?uri=${encodeURIComponent(saved.stitchedGcsUri)}` : null);
      state.stitchedGcsUri = saved.stitchedGcsUri || null;
      state.stitchedDuration = saved.stitchedDuration || 18;
      $("#nav-stage-2").classList.add("done");
      $("#stitched-theater").classList.remove("hidden");
      const playSrc = state.stitchedGcsUri ? `/api/gcs-media?uri=${encodeURIComponent(state.stitchedGcsUri)}` : state.stitchedUrl;
      $("#stitched-video-player").src = playSrc;
      $("#assess-video-player").src = playSrc;
    }
    if (saved.videoAssessment) {
      state.videoAssessment = saved.videoAssessment;
      state.iterations = saved.iterations || [];
      $("#nav-stage-3").classList.add("done");
      const b3 = $("#rail-badge-3");
      b3.textContent = `${saved.videoAssessment.overall_score}`;
      b3.classList.remove("hidden");
      renderVideoScorecard();
    }
  } catch (_) {}
}

async function loadGcsAnimatics() {
  try {
    const resp = await api("/api/gcs-animatics");
    const items = resp.animatics || [];
    const wrap = $("#gcs-animatics-wrap");
    const sel = $("#select-gcs-animatic");
    if (!wrap || !sel) return;
    if (!items.length) {
      wrap.classList.add("hidden");
      return;
    }
    wrap.classList.remove("hidden");
    sel.innerHTML =
      `<option value="">Select saved GCS animatic (${items.length} available)…</option>` +
      items
        .map(
          (it) =>
            `<option value="${escapeHtml(it.gcs_uri)}" data-pid="${escapeHtml(it.project_id)}" data-url="${escapeHtml(it.playback_url)}">${escapeHtml(it.project_id)} (${it.size_mb} MB)</option>`
        )
        .join("");

    // If no animatic is currently loaded in Stage 3, pre-populate the most recent GCS animatic automatically!
    if (!state.stitchedUrl && !state.stitchedGcsUri && items[0]) {
      state.projectId = state.projectId || items[0].project_id;
      state.stitchedGcsUri = items[0].gcs_uri;
      state.stitchedUrl = items[0].playback_url;
      $("#assess-video-player").src = items[0].playback_url;
      sel.value = items[0].gcs_uri;
    }
  } catch (_) {}
}

async function loadInitialState() {
  const [cfg, presetResp] = await Promise.all([api("/api/config"), api("/api/presets")]);
  state.config = cfg;
  state.presets = presetResp.presets || [];

  renderPresetCards();
  if (state.presets.length) {
    applyPreset(state.presets[0].id);
  }

  syncSettingsForm();
  restoreSession();
  await loadGcsAnimatics();
  refreshGovernanceBar();
}

function syncSettingsForm() {
  const cfg = state.config;
  if (!cfg) return;
  $("#cfg-mode").value = cfg.mode;
  $("#cfg-project").value = cfg.gcp_project_id || "";
  $("#cfg-location").value = cfg.gcp_location || "us-central1";
  $("#cfg-bucket").value = cfg.gcs_bucket || "";
  $("#cfg-gemini").value = cfg.gemini_model || "gemini-4-argon";
  $("#select-veo-model").value = cfg.veo_model || "veo-3.1-fast-generate-001";
}

async function saveConfigPatch(patch) {
  state.config = await api("/api/config", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  });
  syncSettingsForm();
  refreshGovernanceBar();
}

function applyPreset(presetId) {
  const p = state.presets.find((x) => x.id === presetId);
  if (!p) return;
  state.activePresetId = p.id;
  $("#preset-select").value = p.id;
  $("#input-campaign").value = p.campaign_name;
  $("#input-brand").value = p.brand_name;
  $("#input-objective").value = p.objective;
  $("#input-aspect").value = p.aspect_ratio;
  $("#input-duration").value = String(
    p.target_duration_seconds >= 26
      ? 30
      : p.target_duration_seconds <= 14
      ? 12
      : p.target_duration_seconds <= 18
      ? 18
      : 22
  );
  $("#input-script").value = p.script_text;
  $("#input-notes").value = p.storyboard_notes;
  renderPresetCards();
  refreshGovernanceBar();
}

/* ==================== UPLOADS ==================== */
async function handleStoryboardUpload(files) {
  for (const file of files) {
    const fd = new FormData();
    fd.append("file", file);
    if (state.projectId) fd.append("project_id", state.projectId);
    try {
      const resp = await api("/api/upload", { method: "POST", body: fd });
      state.projectId = resp.project_id;
      state.storyboardUrls.push(resp.url);
      renderStoryboardThumbs();
      toast(`Uploaded storyboard frame: ${file.name}`);
    } catch (err) {
      toast(err.message, true);
    }
  }
}

function renderStoryboardThumbs() {
  const strip = $("#storyboard-thumbs");
  strip.innerHTML = state.storyboardUrls
    .map(
      (url, idx) => `
      <div class="thumb-item">
        <img src="${escapeHtml(url)}" alt="Storyboard frame ${idx + 1}" />
        <button type="button" class="thumb-remove" data-idx="${idx}" title="Remove">&times;</button>
      </div>`
    )
    .join("");
  strip.querySelectorAll(".thumb-remove").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.storyboardUrls.splice(Number(btn.dataset.idx), 1);
      renderStoryboardThumbs();
      persistSession();
    });
  });
}

async function handleBriefDocUpload(file) {
  const lbl = $("#btn-import-brief-label span");
  const orig = lbl ? lbl.textContent : "Import PDF / Word";
  if (lbl) lbl.textContent = "Importing…";
  const fd = new FormData();
  fd.append("file", file);
  if (state.projectId) fd.append("project_id", state.projectId);
  try {
    const resp = await api("/api/extract-brief", { method: "POST", body: fd });
    state.projectId = resp.project_id;
    if (resp.campaign_name) $("#input-campaign").value = resp.campaign_name;
    if (resp.brand_name) $("#input-brand").value = resp.brand_name;
    if (resp.script_text) $("#input-script").value = resp.script_text;
    if (resp.storyboard_notes) $("#input-notes").value = resp.storyboard_notes;

    // Auto-select 30s if the extracted script looks like a 30s spot
    if (resp.script_text && /00:2[4-9]|00:30|30\s*sec|30s/i.test(resp.script_text)) {
      $("#input-duration").value = "30";
      refreshGovernanceBar();
    }

    state.documentFiles.push({ filename: file.name, url: resp.url, file_type: resp.file_type });
    renderDocPills();
    persistSession();
    toast(resp.message || `Imported ${file.name}`);
  } catch (err) {
    toast(err.message, true);
  } finally {
    if (lbl) lbl.textContent = orig;
  }
}

function renderDocPills() {
  const box = $("#brief-doc-pills");
  if (!box) return;
  if (!state.documentFiles.length) {
    box.classList.add("hidden");
    box.innerHTML = "";
    return;
  }
  box.classList.remove("hidden");
  box.innerHTML = state.documentFiles
    .map(
      (doc, idx) => `
      <span class="doc-pill">
        <span>${escapeHtml(doc.filename)}</span>
        <button type="button" class="doc-pill-remove" data-idx="${idx}" title="Remove">&times;</button>
      </span>`
    )
    .join("");
  box.querySelectorAll(".doc-pill-remove").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.documentFiles.splice(Number(btn.dataset.idx), 1);
      renderDocPills();
      persistSession();
    });
  });
}

async function handleCharRefUpload(files) {
  const remaining = Math.max(0, 3 - state.characterRefUrls.length);
  if (!remaining) {
    toast("Veo 3.1 supports up to 3 character/brand reference images. Remove one to add another.", true);
    return;
  }
  for (const file of files.slice(0, remaining)) {
    const fd = new FormData();
    fd.append("file", file);
    if (state.projectId) fd.append("project_id", state.projectId);
    try {
      const resp = await api("/api/upload", { method: "POST", body: fd });
      state.projectId = resp.project_id;
      state.characterRefUrls.push(resp.url);
      renderCharRefThumbs();
      refreshGovernanceBar();
      renderScenes();
      persistSession();
      toast(`Added character/brand reference (${state.characterRefUrls.length}/3): ${file.name}`);
    } catch (err) {
      toast(err.message, true);
    }
  }
}

function renderCharRefThumbs() {
  const strip = $("#char-ref-thumbs");
  if (strip) {
    strip.innerHTML = state.characterRefUrls
      .map(
        (url, idx) => `
        <div class="thumb-item">
          <img src="${escapeHtml(url)}" alt="Character reference ${idx + 1}" />
          <button type="button" class="thumb-remove" data-idx="${idx}" title="Remove">&times;</button>
        </div>`
      )
      .join("");
    strip.querySelectorAll(".thumb-remove").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.characterRefUrls.splice(Number(btn.dataset.idx), 1);
        renderCharRefThumbs();
        refreshGovernanceBar();
        renderScenes();
        persistSession();
      });
    });
  }

  const banner = $("#stage2-char-ref-banner");
  const mini = $("#stage2-char-ref-thumbs");
  const txt = $("#stage2-char-ref-text");
  if (banner && mini) {
    if (state.characterRefUrls.length) {
      banner.classList.remove("hidden");
      if (txt) {
        txt.textContent = `${state.characterRefUrls.length} character/brand reference image${state.characterRefUrls.length > 1 ? "s" : ""} locked — Veo 3.1 uses 8s clips for consistent subject continuity across all scenes.`;
      }
      mini.innerHTML = state.characterRefUrls
        .map((url, idx) => `<img src="${escapeHtml(url)}" alt="Character ref ${idx + 1}" />`)
        .join("");
    } else {
      banner.classList.add("hidden");
      mini.innerHTML = "";
    }
  }
}

/* ==================== STAGE 1: PRE-PRODUCTION AUDIT ==================== */
async function runConceptAudit() {
  const btn = $("#btn-run-audit");
  const labelSpan = btn.querySelector("span:last-child");
  btn.disabled = true;
  labelSpan.textContent = "Auditing with ABCD 2.0…";
  try {
    const payload = {
      project_id: state.projectId,
      campaign_name: $("#input-campaign").value.trim(),
      brand_name: $("#input-brand").value.trim(),
      objective: $("#input-objective").value,
      aspect_ratio: $("#input-aspect").value,
      target_duration_seconds: Number($("#input-duration").value),
      script_text: $("#input-script").value.trim(),
      storyboard_notes: $("#input-notes").value.trim(),
      storyboard_image_urls: state.storyboardUrls,
      document_urls: state.documentFiles.map((d) => d.url),
      character_reference_image_urls: state.characterRefUrls,
      veo_model: $("#select-veo-model").value,
    };

    const data = await api("/api/audit-concept", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    state.projectId = data.project_id;
    state.preAudit = data;
    state.scenes = data.scenes.map((s) => ({ ...s }));
    state.stitchedUrl = null;
    state.patchedSceneNum = null;

    $("#nav-stage-1").classList.add("done");
    const b1 = $("#rail-badge-1");
    b1.textContent = `${data.overall_score}`;
    b1.classList.remove("hidden");

    renderPreAudit();
    renderScenes();
    persistSession();
    refreshGovernanceBar();
    toast(`Pre-production audit complete: ${data.overall_score}/100`);
  } catch (err) {
    toast(err.message, true);
  } finally {
    btn.disabled = false;
    labelSpan.textContent = "Run pre-production ABCD audit";
  }
}

function renderPillarBars(containerSel, pillarScores) {
  const order = ["ATTENTION", "BRANDING", "CONNECTION", "DIRECTION"];
  $(containerSel).innerHTML = order
    .map((p) => {
      const val = pillarScores?.[p] ?? 0;
      return `
        <div class="pillar-tile" data-pillar="${p}">
          <div class="pillar-tile-top">
            <span class="pillar-tile-label"><span class="pillar-dot"></span>${PILLAR_LABELS[p]}</span>
            <span class="pillar-tile-val">${val}%</span>
          </div>
          <div class="bar-track"><div class="bar-fill" style="width:${val}%"></div></div>
        </div>`;
    })
    .join("");
}

function inferTargetScene(f) {
  if (f.target_scene_number) return Number(f.target_scene_number);
  if (f.first_5s_critical) return 1;
  if (f.pillar === "DIRECTION") return Math.max(1, state.scenes.length || 3);
  if (f.pillar === "CONNECTION") return Math.min(2, Math.max(1, state.scenes.length || 2));
  return 1;
}

async function fixSingleConceptGap(feature, btnEl) {
  const origText = btnEl.textContent;
  btnEl.disabled = true;
  btnEl.textContent = "Applying fix…";
  try {
    const resp = await api("/api/fix-concept-gap", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        campaign_name: $("#input-campaign").value.trim() || "Campaign",
        brand_name: $("#input-brand").value.trim() || "Brand",
        objective: $("#input-objective").value,
        aspect_ratio: $("#input-aspect").value,
        script_text: $("#input-script").value.trim(),
        storyboard_notes: $("#input-notes").value.trim(),
        feature,
      }),
    });
    $("#input-script").value = resp.updated_script;
    $("#input-notes").value = resp.updated_storyboard_notes;
    toast(resp.change_summary || `Fixed ${feature.name} — re-auditing…`);
    await runConceptAudit();
  } catch (err) {
    toast(err.message, true);
    btnEl.disabled = false;
    btnEl.textContent = origText;
  }
}

function renderFeatureRows(containerSel, features, filterMode, enablePatchAndSeek) {
  const filtered = features.filter((f) => {
    if (filterMode === "issues") return f.status !== "PASS";
    if (filterMode === "first5s") return f.first_5s_critical;
    return true;
  });

  if (!filtered.length) {
    $(containerSel).innerHTML = `<p class="muted" style="padding:10px 4px;">No criteria match this filter.</p>`;
    return;
  }

  $(containerSel).innerHTML = filtered
    .map((f, idx) => {
      const isGap = f.status !== "PASS";
      const targetScene = inferTargetScene(f);
      const tsChip = f.timestamp
        ? enablePatchAndSeek
          ? `<button type="button" class="ts-link" data-ts="${escapeHtml(f.timestamp)}">&#9654; ${escapeHtml(f.timestamp)}</button>`
          : `<span class="mono-chip">${escapeHtml(f.timestamp)}</span>`
        : "";

      let actionFooter = "";
      if (isGap && enablePatchAndSeek) {
        actionFooter = `
          <div class="feature-patch-bar">
            <span class="mono-meta">Targets Scene ${targetScene}</span>
            <button type="button" class="btn btn-tonal btn-sm btn-patch-scene"
              data-scene="${targetScene}"
              data-prompt="${escapeHtml(f.suggested_prompt_patch || f.recommendation || "")}"
              data-super="${escapeHtml(f.suggested_super_patch || "")}">
              Fix Scene ${targetScene} &amp; regenerate &rarr;
            </button>
          </div>`;
      } else if (isGap && !enablePatchAndSeek) {
        actionFooter = `
          <div class="feature-patch-bar">
            <span class="mono-meta">Updates script &amp; storyboard notes</span>
            <button type="button" class="btn btn-tonal-green btn-sm btn-fix-concept-gap" data-fidx="${idx}">
              Fix this gap
            </button>
          </div>`;
      }

      return `
        <div class="feature-row">
          <div class="feature-row-top">
            <div class="feature-title-group">
              <span class="status-pill ${f.status}">${f.status}</span>
              <span class="feature-name">${escapeHtml(f.name)}</span>
              <span class="pillar-mini">${f.pillar}</span>
              ${f.first_5s_critical ? `<span class="first5s-tag">First 5s</span>` : ""}
            </div>
            ${tsChip}
          </div>
          <p class="feature-evidence">${escapeHtml(f.evidence)}</p>
          ${isGap ? `<p class="feature-rec"><strong>Recommendation:</strong> ${escapeHtml(f.recommendation)}</p>` : ""}
          ${actionFooter}
        </div>`;
    })
    .join("");

  if (enablePatchAndSeek) {
    $(containerSel)
      .querySelectorAll(".ts-link")
      .forEach((btn) => {
        btn.addEventListener("click", () => {
          const player = $("#assess-video-player");
          if (player && player.src) {
            player.currentTime = parseTimestampSeconds(btn.dataset.ts);
            player.play().catch(() => {});
          }
        });
      });

    $(containerSel)
      .querySelectorAll(".btn-patch-scene")
      .forEach((btn) => {
        btn.addEventListener("click", () => {
          applyScenePatch(Number(btn.dataset.scene), btn.dataset.prompt, btn.dataset.super);
        });
      });
  } else {
    $(containerSel)
      .querySelectorAll(".btn-fix-concept-gap")
      .forEach((btn) => {
        btn.addEventListener("click", () => {
          const feat = filtered[Number(btn.dataset.fidx)];
          if (feat) fixSingleConceptGap(feat, btn);
        });
      });
  }
}

function renderPreAudit() {
  const data = state.preAudit;
  if (!data) return;

  $("#pre-audit-empty").classList.add("hidden");
  $("#pre-audit-populated").classList.remove("hidden");

  const tone = scoreTone(data.overall_score);
  animateScoreRing("#pre-score-dial", "#pre-ring-arc", "#pre-score-num", data.overall_score);

  const vTag = $("#pre-verdict-tag");
  vTag.className = `verdict-chip ${tone}`;
  vTag.textContent = verdictLabel(data.verdict);

  $("#pre-summary-text").textContent = data.executive_summary;
  $("#pre-model-meta").textContent = `Model: ${data.model_used} · Est. Veo Animatic: $${data.estimated_veo_cost_usd.toFixed(2)}`;

  renderPillarBars("#pre-pillar-bars", data.pillar_scores);

  $("#pre-priority-list").innerHTML = (data.top_priority_fixes || [])
    .map((x) => `<li>${escapeHtml(x)}</li>`)
    .join("");

  renderFeatureRows("#pre-feature-list", data.features, state.preFilter, false);
}

/* ==================== STAGE 2: VEO 3.1 SCENE STUDIO ==================== */
function renderTimelineStrip() {
  const strip = $("#scene-timeline-strip");
  if (!state.scenes.length) {
    strip.classList.add("hidden");
    return;
  }
  strip.classList.remove("hidden");
  strip.innerHTML = state.scenes
    .map(
      (s) => `
      <div class="timeline-beat${s.generated_video_url ? " ready" : ""}">
        <div>
          <strong>Scene ${s.scene_number}: ${escapeHtml(s.title)}</strong>
          <span>${escapeHtml(s.time_range)} &middot; ${s.duration_seconds}s</span>
        </div>
        <span class="status-pill ${s.generated_video_url ? "PASS" : "PARTIAL"}">${s.generated_video_url ? "READY" : "PENDING"}</span>
      </div>`
    )
    .join("");
}

function renderScenes() {
  const grid = $("#scenes-grid");
  const isVertical = $("#input-aspect").value === "9:16";
  const veoModel = $("#select-veo-model")?.value || "veo-3.1-fast-generate-001";
  const res = $("#select-resolution")?.value || "720p";
  const modelInfo = state.config?.veo_models?.[veoModel];
  const rate = modelInfo ? (res === "1080p" ? modelInfo.price_per_sec_1080p : modelInfo.price_per_sec_720p) : 0.10;
  const usingCharRefs = state.config?.mode === "vertex" && state.characterRefUrls.length > 0;

  renderTimelineStrip();

  if (!state.scenes.length) {
    grid.innerHTML = `<div class="m3-surface"><p class="muted">Run Stage 1 Pre-Production Audit first to break your script &amp; storyboard into Veo 3.1 scene cards.</p></div>`;
    $("#btn-stitch-animatic").disabled = true;
    return;
  }

  grid.innerHTML = state.scenes
    .map((scene, idx) => {
      const isPatched = state.patchedSceneNum === scene.scene_number;
      const isLoading = scene.generation_status === "queued" || scene.generation_status === "generating";
      const effDur = usingCharRefs ? 8 : Number(scene.duration_seconds || 6);
      const sceneCost = (effDur * rate).toFixed(2);

      let mediaHtml = `<span>Ready to generate (${effDur}s${usingCharRefs ? " Ref-Lock" : ""} &middot; ~$${sceneCost})</span>`;
      if (isLoading) {
        mediaHtml = `<span style="color:#8ab4f8;font-weight:500;">Rendering ${state.config?.mode === "vertex" ? "on Veo 3.1 (Vertex AI)" : "Demo FFmpeg animatic"}…</span>`;
      } else if (scene.generation_status === "error") {
        mediaHtml = `<span style="color:#f28b82;padding:0 16px;text-align:center;">${escapeHtml(scene.generation_error)}</span>`;
      } else if (scene.generated_video_url) {
        mediaHtml = `<video src="${escapeHtml(scene.generated_video_url)}" controls playsinline></video>`;
      }

      const focusBadges = (scene.abcd_focus || [])
        .map((t) => `<span class="mono-chip">${escapeHtml(t)}</span>`)
        .join("");

      return `
        <article class="scene-card${isPatched ? " patched" : ""}" data-scene-idx="${idx}">
          <div class="scene-card-head">
            <div>
              <span class="scene-timecode">SCENE ${String(scene.scene_number).padStart(2, "0")} &middot; ${escapeHtml(scene.time_range)}</span>
              <h3>${escapeHtml(scene.title)}</h3>
            </div>
            <div style="display:flex;gap:5px;flex-wrap:wrap;justify-content:flex-end;">${focusBadges}</div>
          </div>

          <div class="scene-video-box${isVertical ? " vertical" : ""}${isLoading ? " loading-shimmer" : ""}">${mediaHtml}</div>

          <div class="m3-field">
            <label>Veo 3.1 visual prompt</label>
            <textarea rows="3" class="sc-veo-prompt" data-idx="${idx}">${escapeHtml(scene.veo_prompt)}</textarea>
          </div>

          <div class="field-row">
            <div class="m3-field">
              <label>Audio / voiceover</label>
              <input type="text" class="sc-audio" data-idx="${idx}" value="${escapeHtml(scene.audio_direction)}" />
            </div>
            <div class="m3-field">
              <label>On-screen super</label>
              <input type="text" class="sc-super" data-idx="${idx}" value="${escapeHtml(scene.on_screen_super || "")}" placeholder="e.g., BOOK NOW" />
            </div>
          </div>

          <div class="scene-footer">
            <div style="display:flex;align-items:center;gap:8px;">
              <label style="font-size:12px;color:var(--ink-secondary);font-weight:500;">Length</label>
              <select class="sc-dur" data-idx="${idx}" style="width:auto;padding:6px 10px;font-size:12.5px;">
                <option value="4" ${scene.duration_seconds === 4 ? "selected" : ""}>4s</option>
                <option value="6" ${scene.duration_seconds === 6 ? "selected" : ""}>6s</option>
                <option value="8" ${scene.duration_seconds === 8 ? "selected" : ""}>8s</option>
              </select>
            </div>
            <button type="button" class="btn ${scene.generated_video_url ? "btn-tonal" : "btn-primary"} btn-sm btn-gen-scene" data-idx="${idx}" ${isLoading ? "disabled" : ""}>
              <span>${scene.generated_video_url ? "Regenerate" : "Generate"} (~$${sceneCost})</span>
            </button>
          </div>
        </article>`;
    })
    .join("");

  grid.querySelectorAll(".sc-veo-prompt").forEach((el) =>
    el.addEventListener("input", (e) => {
      state.scenes[Number(e.target.dataset.idx)].veo_prompt = e.target.value;
    })
  );
  grid.querySelectorAll(".sc-audio").forEach((el) =>
    el.addEventListener("input", (e) => {
      state.scenes[Number(e.target.dataset.idx)].audio_direction = e.target.value;
    })
  );
  grid.querySelectorAll(".sc-super").forEach((el) =>
    el.addEventListener("input", (e) => {
      state.scenes[Number(e.target.dataset.idx)].on_screen_super = e.target.value;
    })
  );
  grid.querySelectorAll(".sc-dur").forEach((el) =>
    el.addEventListener("change", (e) => {
      state.scenes[Number(e.target.dataset.idx)].duration_seconds = Number(e.target.value);
      refreshGovernanceBar();
      renderScenes();
    })
  );
  grid.querySelectorAll(".btn-gen-scene").forEach((btn) =>
    btn.addEventListener("click", () => generateSingleScene(Number(btn.dataset.idx)))
  );

  const readyCount = state.scenes.filter((s) => Boolean(s.generated_video_url)).length;
  const b2 = $("#rail-badge-2");
  if (readyCount) {
    b2.textContent = `${readyCount}/${state.scenes.length}`;
    b2.classList.remove("hidden");
  } else {
    b2.classList.add("hidden");
  }
  $("#btn-stitch-animatic").disabled = !(state.scenes.length > 0 && readyCount === state.scenes.length);
}

async function generateSingleScene(idx) {
  const scene = state.scenes[idx];
  if (!scene) return;
  scene.generation_status = "queued";
  scene.generation_error = null;
  renderScenes();

  try {
    const startResp = await api("/api/generate-scene", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        project_id: state.projectId,
        scene,
        aspect_ratio: $("#input-aspect").value,
        veo_model: $("#select-veo-model").value,
        resolution: $("#select-resolution").value,
        brand_name: $("#input-brand").value.trim(),
        campaign_name: $("#input-campaign").value.trim(),
        character_reference_image_urls: state.characterRefUrls,
      }),
    });

    const jobId = startResp.job_id;
    scene.generation_status = "generating";
    renderScenes();

    while (true) {
      await new Promise((r) => setTimeout(r, state.config?.mode === "vertex" ? 4000 : 600));
      const status = await api(`/api/jobs/${jobId}`);
      if (status.status === "ready") {
        scene.generation_status = "ready";
        scene.generated_video_url = status.video_url;
        scene.gcs_uri = status.gcs_uri;
        scene.veo_model_used = $("#select-veo-model").value;
        renderScenes();
        toast(`Scene ${scene.scene_number} ready`);
        return;
      }
      if (status.status === "error") {
        scene.generation_status = "error";
        scene.generation_error = status.error || "Generation failed";
        renderScenes();
        toast(`Scene ${scene.scene_number} failed: ${scene.generation_error}`, true);
        return;
      }
    }
  } catch (err) {
    scene.generation_status = "error";
    scene.generation_error = err.message;
    renderScenes();
    toast(err.message, true);
  }
}

async function generateAllScenes() {
  if (!state.scenes.length) {
    toast("Run Stage 1 Pre-Audit first to create scenes.", true);
    return;
  }
  const btn = $("#btn-generate-all");
  const lbl = btn.querySelector("span:last-child");
  btn.disabled = true;
  lbl.textContent = "Generating scenes…";
  try {
    await Promise.all(state.scenes.map((_, idx) => generateSingleScene(idx)));
  } finally {
    btn.disabled = false;
    lbl.textContent = "Generate all scenes";
  }
}

async function stitchAnimatic() {
  const btn = $("#btn-stitch-animatic");
  const lbl = btn.querySelector("span:last-child");
  btn.disabled = true;
  lbl.textContent = "Stitching MP4…";
  try {
    const resp = await api("/api/stitch-animatic", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        project_id: state.projectId,
        campaign_name: $("#input-campaign").value.trim(),
        aspect_ratio: $("#input-aspect").value,
        burn_supers: true,
        scenes: state.scenes,
      }),
    });

    state.stitchedUrl = resp.stitched_video_url;
    state.stitchedDuration = resp.total_duration_seconds;
    state.stitchedGcsUri = resp.gcs_uri;

    $("#nav-stage-2").classList.add("done");
    $("#stitched-theater").classList.remove("hidden");
    $("#stitched-video-player").src = resp.stitched_video_url;
    $("#assess-video-player").src = resp.stitched_video_url;
    $("#stitched-duration-label").textContent = `00:${String(Math.round(resp.total_duration_seconds)).padStart(2, "0")}`;
    $("#stitched-gcs-uri").textContent = resp.gcs_uri ? `GCS URI: ${resp.gcs_uri}` : `Preview URL: ${resp.stitched_video_url.split("?")[0]}`;
    $("#btn-download-animatic").href = resp.stitched_video_url;
    persistSession();

    toast(`Stitched ${resp.scene_count} scenes (${resp.total_duration_seconds}s animatic ready)`);
    $("#stitched-theater").scrollIntoView({ behavior: "smooth", block: "nearest" });
  } catch (err) {
    toast(err.message, true);
  } finally {
    btn.disabled = false;
    lbl.textContent = "Stitch animatic";
  }
}

/* ==================== STAGE 3: VIDEO ABCDs DETECTOR & LOOP ==================== */
async function runVideoAssessment(videoUrlOverride = null, gcsUriOverride = undefined) {
  const playerSrc = $("#assess-video-player")?.getAttribute("src") || "";
  const targetUrl = videoUrlOverride || state.stitchedUrl || playerSrc;
  if (!targetUrl && !state.stitchedGcsUri) {
    toast("Stitch an animatic in Stage 2, pick a saved GCS animatic, or upload an MP4 first.", true);
    return;
  }

  goToStage(3);
  if (targetUrl) $("#assess-video-player").src = targetUrl;

  const btn = $("#btn-reassess-video");
  btn.disabled = true;
  btn.textContent = "Scoring video…";

  // Show immediate inline progress feedback inside the scorecard panel
  const emptyCard = $("#video-score-empty");
  if (!state.videoAssessment) {
    emptyCard.innerHTML = `
      <span class="yt-badge">Multimodal Video Assessment Running</span>
      <h3>Analyzing video &amp; audio against YouTube ABCDs…</h3>
      <p class="muted">${state.config?.mode === "vertex" ? "Vertex AI Gemini is watching every frame and listening to audio cues (typically 15–30 seconds)." : "Running reactive Demo ABCDs Detector…"}</p>`;
  }

  try {
    const nextIter = state.iterations.length + 1;
    const effectiveGcs = gcsUriOverride !== undefined ? gcsUriOverride : state.stitchedGcsUri;
    const resp = await api("/api/assess-video", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        project_id: state.projectId || `proj_${Date.now()}`,
        campaign_name: $("#input-campaign").value.trim() || "Campaign Animatic",
        brand_name: $("#input-brand").value.trim() || "Brand",
        objective: $("#input-objective").value,
        aspect_ratio: $("#input-aspect").value,
        video_url: targetUrl,
        gcs_uri: effectiveGcs,
        scenes: state.scenes,
        iteration: nextIter,
      }),
    });

    state.videoAssessment = resp;
    state.iterations.push({ iteration: resp.iteration, score: resp.overall_score, verdict: resp.verdict });
    $("#nav-stage-3").classList.add("done");
    const b3 = $("#rail-badge-3");
    b3.textContent = `${resp.overall_score}`;
    b3.classList.remove("hidden");
    renderVideoScorecard();
    persistSession();
    toast(`Video ABCDs Detector complete: ${resp.overall_score}/100`);
  } catch (err) {
    if (!state.videoAssessment) {
      emptyCard.innerHTML = `
        <span class="verdict-chip fail">Assessment failed</span>
        <h3 style="margin-top:8px;">Could not score this video</h3>
        <p class="muted">${escapeHtml(err.message)}</p>
        <p class="muted">Click <strong>Re-run detector</strong> on the left to retry.</p>`;
    }
    toast(err.message, true);
  } finally {
    btn.disabled = false;
    btn.textContent = "Re-run detector";
  }
}

function renderVideoScorecard() {
  const data = state.videoAssessment;
  if (!data) return;

  $("#video-score-empty").classList.add("hidden");
  $("#video-score-populated").classList.remove("hidden");

  const tone = scoreTone(data.overall_score);
  animateScoreRing("#video-score-dial", "#video-ring-arc", "#video-score-num", data.overall_score);

  const vTag = $("#video-verdict-tag");
  vTag.className = `verdict-chip ${tone}`;
  vTag.textContent = verdictLabel(data.verdict);

  const deltaBadge = $("#video-delta-badge");
  if (data.previous_score !== null && data.previous_score !== undefined) {
    const diff = data.overall_score - data.previous_score;
    deltaBadge.textContent = `${diff >= 0 ? "+" : ""}${diff} pts vs Iter #${data.iteration - 1}`;
    deltaBadge.classList.remove("hidden");
  } else {
    deltaBadge.classList.add("hidden");
  }

  $("#video-summary-text").textContent = data.executive_summary;
  $("#video-readiness-note").textContent = data.production_readiness_note;
  $("#video-model-meta").textContent = `Iteration #${data.iteration} · Model: ${data.model_used}`;

  renderPillarBars("#video-pillar-bars", data.pillar_scores);
  renderFeatureRows("#video-feature-list", data.features, state.videoFilter, true);

  if (state.iterations.length) {
    $("#iteration-history").classList.remove("hidden");
    $("#iteration-pills").innerHTML = state.iterations
      .map((it) => `<span class="iter-pill">Iter #${it.iteration}: <strong>${it.score}/100</strong></span>`)
      .join("");
  }

  // Update 1-click remediation banner text with exact issue count
  const issueCount = (data.features || []).filter((f) => f.status !== "PASS").length;
  const rTitle = $("#remediate-title");
  if (rTitle) {
    rTitle.textContent = issueCount
      ? `Apply all ${issueCount} recommended ABCD fixes & regenerate video`
      : "Polish & regenerate video with ABCD recommendations";
  }
}

function setRemediateStep(activeStep, statusText) {
  const prog = $("#remediate-progress");
  prog.classList.remove("hidden");
  for (let i = 1; i <= 4; i++) {
    const el = $(`#rstep-${i}`);
    if (!el) continue;
    el.classList.remove("active", "done");
    if (i < activeStep) el.classList.add("done");
    else if (i === activeStep) el.classList.add("active");
  }
  $("#remediate-status-text").textContent = statusText;
}

async function applyAllFixesAndRegenerate(autoGenerate = true) {
  if (!state.videoAssessment) {
    toast("Run the Video ABCDs Detector first.", true);
    return;
  }
  const playerSrc = $("#assess-video-player")?.getAttribute("src") || "";
  const targetUrl = state.stitchedUrl || playerSrc;
  if (!targetUrl && !state.stitchedGcsUri) {
    toast("Upload or stitch a video first.", true);
    return;
  }

  const btnMain = $("#btn-apply-all-regenerate");
  const btnPlan = $("#btn-plan-only-stage2");
  btnMain.disabled = true;
  btnPlan.disabled = true;

  try {
    // Step 1: Ask Gemini to watch the video + all FAIL/PARTIAL findings + any custom director notes and plan 3 upgraded Veo 3.1 scenes
    const customNotes = ($("#input-custom-remediate-notes")?.value || "").trim();
    setRemediateStep(
      1,
      customNotes
        ? "Gemini is applying your last-second notes + ABCD fixes into 3 upgraded Veo 3.1 scenes…"
        : "Gemini is analyzing the video and building 3 ABCD-optimized Veo 3.1 scenes…"
    );
    const planResp = await api("/api/plan-remediated-scenes", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        project_id: state.projectId || state.videoAssessment.project_id,
        campaign_name: $("#input-campaign").value.trim() || "Campaign",
        brand_name: $("#input-brand").value.trim() || "Brand",
        objective: $("#input-objective").value,
        aspect_ratio: $("#input-aspect").value,
        video_url: targetUrl,
        gcs_uri: state.stitchedGcsUri,
        existing_scenes: state.scenes,
        features: state.videoAssessment.features,
        custom_instructions: customNotes,
        veo_model: $("#select-veo-model").value,
      }),
    });

    state.projectId = planResp.project_id;
    state.scenes = planResp.scenes.map((s) => ({ ...s }));
    $("#input-aspect").value = planResp.aspect_ratio;
    renderScenes();
    refreshGovernanceBar();
    persistSession();

    if (!autoGenerate) {
      $("#remediate-progress").classList.add("hidden");
      goToStage(2);
      toast(`Prepared ${state.scenes.length} fixed scenes (${planResp.aspect_ratio}). Review prompts and click Generate all scenes!`);
      return;
    }

    // Step 2: Generate all 3 upgraded scenes in parallel via Veo 3.1 (or Demo FFmpeg)
    const modeLabel = state.config?.mode === "vertex" ? "Veo 3.1 on Vertex AI (typically 60–90s)" : "Demo FFmpeg animatics";
    setRemediateStep(2, `Generating ${state.scenes.length} upgraded scenes in parallel via ${modeLabel}…`);
    await Promise.all(state.scenes.map((_, idx) => generateSingleScene(idx)));

    const failedScene = state.scenes.find((s) => !s.generated_video_url);
    if (failedScene) {
      throw new Error(failedScene.generation_error || `Scene ${failedScene.scene_number} failed to generate.`);
    }

    // Step 3: Stitch all 3 regenerated scenes + burn broadcast Supers & CTA overlays
    setRemediateStep(3, "Stitching regenerated clips with FFmpeg and burning safe-zone Supers & CTA overlays…");
    const stitchResp = await api("/api/stitch-animatic", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        project_id: state.projectId,
        campaign_name: $("#input-campaign").value.trim() || "Remediated Animatic",
        aspect_ratio: planResp.aspect_ratio,
        burn_supers: true,
        scenes: state.scenes,
      }),
    });

    state.stitchedUrl = stitchResp.stitched_video_url;
    state.stitchedDuration = stitchResp.total_duration_seconds;
    state.stitchedGcsUri = stitchResp.gcs_uri;

    $("#nav-stage-2").classList.add("done");
    $("#stitched-theater").classList.remove("hidden");
    $("#stitched-video-player").src = stitchResp.stitched_video_url;
    $("#assess-video-player").src = stitchResp.stitched_video_url;
    $("#btn-download-animatic").href = stitchResp.stitched_video_url;
    persistSession();

    // Step 4: Automatically re-score the newly regenerated video!
    setRemediateStep(4, "Running YouTube ABCDs Detector on your newly regenerated video…");
    await runVideoAssessment(stitchResp.stitched_video_url);
    for (let i = 1; i <= 4; i++) {
      $(`#rstep-${i}`)?.classList.remove("active");
      $(`#rstep-${i}`)?.classList.add("done");
    }
    $("#remediate-status-text").textContent = `Done! Regenerated video scored ${state.videoAssessment.overall_score}/100 (Iter #${state.videoAssessment.iteration}).`;
  } catch (err) {
    $("#remediate-status-text").textContent = `Error: ${err.message}`;
    toast(err.message, true);
  } finally {
    btnMain.disabled = false;
    btnPlan.disabled = false;
  }
}

function applyScenePatch(sceneNumber, promptPatch, superPatch) {
  const scene = state.scenes.find((s) => s.scene_number === sceneNumber);
  if (!scene) {
    toast("Generating editable scene cards from your uploaded video first…");
    applyAllFixesAndRegenerate(false);
    return;
  }
  if (promptPatch && !scene.veo_prompt.includes(promptPatch)) {
    scene.veo_prompt = `${scene.veo_prompt.trim()} ${promptPatch.trim()}`;
  }
  if (promptPatch && promptPatch.toLowerCase().includes("voiceover")) {
    scene.audio_direction = promptPatch.trim();
  }
  if (superPatch) {
    scene.on_screen_super = superPatch.trim();
  }
  state.patchedSceneNum = sceneNumber;
  renderScenes();
  goToStage(2);
  toast(`Patched Scene ${sceneNumber}. Click Regenerate, re-stitch, and re-score.`);
}

/* ==================== EVENT BINDINGS ==================== */
function bindEvents() {
  $$(".step-pill").forEach((btn) =>
    btn.addEventListener("click", () => goToStage(Number(btn.dataset.stage)))
  );

  $("#preset-select").addEventListener("change", (e) => {
    if (e.target.value) applyPreset(e.target.value);
  });

  $("#input-duration").addEventListener("change", refreshGovernanceBar);
  $("#select-veo-model").addEventListener("change", () => {
    refreshGovernanceBar();
    renderScenes();
  });
  $("#select-resolution").addEventListener("change", () => {
    refreshGovernanceBar();
    renderScenes();
  });

  $("#input-storyboard-files").addEventListener("change", (e) => {
    if (e.target.files?.length) handleStoryboardUpload(Array.from(e.target.files));
    e.target.value = "";
  });

  $("#input-brief-doc")?.addEventListener("change", (e) => {
    const file = e.target.files?.[0];
    if (file) handleBriefDocUpload(file);
    e.target.value = "";
  });

  $("#input-char-ref-files")?.addEventListener("change", (e) => {
    if (e.target.files?.length) handleCharRefUpload(Array.from(e.target.files));
    e.target.value = "";
  });

  $("#brief-form").addEventListener("submit", (e) => {
    e.preventDefault();
    runConceptAudit();
  });

  $("#btn-apply-fixes").addEventListener("click", () => {
    if (!state.preAudit?.improved_script) return;
    $("#input-script").value = state.preAudit.improved_script;
    if (state.preAudit.improved_storyboard_notes) {
      $("#input-notes").value = state.preAudit.improved_storyboard_notes;
    }
    toast("Applied ABCD-optimized script & storyboard notes — re-running audit…");
    runConceptAudit();
  });

  $("#btn-to-stage-2").addEventListener("click", () => {
    renderScenes();
    goToStage(2);
  });

  $("#btn-jump-upload-video").addEventListener("click", () => goToStage(3));
  $("#btn-generate-all").addEventListener("click", generateAllScenes);
  $("#btn-stitch-animatic").addEventListener("click", stitchAnimatic);
  $("#btn-run-video-assess").addEventListener("click", () => runVideoAssessment());
  $("#btn-reassess-video").addEventListener("click", () => runVideoAssessment());
  $("#btn-apply-all-regenerate").addEventListener("click", () => applyAllFixesAndRegenerate(true));
  $("#btn-plan-only-stage2").addEventListener("click", () => applyAllFixesAndRegenerate(false));
  $("#btn-back-stage-2").addEventListener("click", () => goToStage(2));

  $("#select-gcs-animatic")?.addEventListener("change", (e) => {
    const opt = e.target.selectedOptions?.[0];
    const gcsUri = e.target.value;
    if (!gcsUri || !opt) return;
    state.projectId = opt.dataset.pid || state.projectId;
    state.stitchedGcsUri = gcsUri;
    state.stitchedUrl = opt.dataset.url;
    $("#assess-video-player").src = opt.dataset.url;
    persistSession();
    toast(`Loaded ${state.projectId} from GCS — click Re-run detector to score.`);
  });

  $("#input-standalone-video").addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    if (state.projectId) fd.append("project_id", state.projectId);
    try {
      const resp = await api("/api/upload", { method: "POST", body: fd });
      state.projectId = resp.project_id;
      state.stitchedUrl = resp.url;
      state.stitchedGcsUri = null;
      toast(`Uploaded ${file.name} — running ABCDs Detector…`);
      await runVideoAssessment(resp.url, null);
    } catch (err) {
      toast(err.message, true);
    } finally {
      e.target.value = "";
    }
  });

  $("#pre-filter-tabs")
    .querySelectorAll(".fchip")
    .forEach((btn) =>
      btn.addEventListener("click", () => {
        state.preFilter = btn.dataset.filter;
        $("#pre-filter-tabs").querySelectorAll(".fchip").forEach((b) => b.classList.toggle("active", b === btn));
        if (state.preAudit) renderFeatureRows("#pre-feature-list", state.preAudit.features, state.preFilter, false);
      })
    );

  $("#video-filter-tabs")
    .querySelectorAll(".fchip")
    .forEach((btn) =>
      btn.addEventListener("click", () => {
        state.videoFilter = btn.dataset.filter;
        $("#video-filter-tabs").querySelectorAll(".fchip").forEach((b) => b.classList.toggle("active", b === btn));
        if (state.videoAssessment) renderFeatureRows("#video-feature-list", state.videoAssessment.features, state.videoFilter, true);
      })
    );

  const openSettings = () => {
    $("#settings-backdrop").classList.remove("hidden");
    $("#settings-drawer").classList.remove("hidden");
  };
  const closeSettings = () => {
    $("#settings-backdrop").classList.add("hidden");
    $("#settings-drawer").classList.add("hidden");
  };

  $("#btn-mode-demo").addEventListener("click", async () => {
    await saveConfigPatch({ mode: "demo" });
    toast("Switched to Demo Mode");
  });
  $("#btn-mode-vertex").addEventListener("click", async () => {
    if (!state.config?.gcp_project_id) {
      openSettings();
      toast("Enter your GCP Project ID to enable Live Vertex AI mode.");
      return;
    }
    await saveConfigPatch({ mode: "vertex" });
    toast("Switched to Live Vertex AI Mode");
  });

  $("#btn-open-settings").addEventListener("click", openSettings);
  $("#btn-close-settings").addEventListener("click", closeSettings);
  $("#settings-backdrop").addEventListener("click", closeSettings);

  $("#settings-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await saveConfigPatch({
        mode: $("#cfg-mode").value,
        gcp_project_id: $("#cfg-project").value.trim(),
        gcp_location: $("#cfg-location").value.trim() || "us-central1",
        gcs_bucket: $("#cfg-bucket").value.trim(),
        gemini_model: $("#cfg-gemini").value,
      });
      closeSettings();
      toast("GCP settings updated");
    } catch (err) {
      toast(err.message, true);
    }
  });

  $("#btn-export-report").addEventListener("click", () => {
    if (!state.videoAssessment) return;
    const blob = new Blob(
      [JSON.stringify({ pre_audit: state.preAudit, scenes: state.scenes, video_assessment: state.videoAssessment }, null, 2)],
      { type: "application/json" }
    );
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${(state.projectId || "abcd-report")}_scorecard.json`;
    a.click();
    URL.revokeObjectURL(a.href);
  });
  $("#btn-print-report").addEventListener("click", () => window.print());
}

bindEvents();
loadInitialState().catch((err) => toast(`Init error: ${err.message}`, true));
