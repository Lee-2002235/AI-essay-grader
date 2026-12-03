/* Redline — 前端逻辑。无框架、无构建。 */

const $ = (sel, root = document) => root.querySelector(sel);

const SAMPLE = "Today is a good day. I go to the park with my friends. We play football and we are very happy. The sun is shine and birds is sing. I like this day very much.";

const RING_R = 52;
const CIRC = 2 * Math.PI * RING_R;

const state = { config: null, busy: false, armedClear: false, timerClear: null };

/* ------------------------------------------------------------------ *
 * 工具
 * ------------------------------------------------------------------ */
function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[ch]));
}

function clamp(n, lo, hi) {
  return Math.min(hi, Math.max(lo, n));
}

function fmtScore(value) {
  return typeof value === "number" && Number.isFinite(value)
    ? (Number.isInteger(value) ? String(value) : value.toFixed(1))
    : "—";
}

function fmtTime(raw) {
  if (!raw) return "";
  const text = String(raw).trim();
  const hasZone = /[zZ]$|[+-]\d{2}:?\d{2}$/.test(text);
  const iso = hasZone ? text : `${text.replace(" ", "T")}Z`; // SQLite 默认存 UTC
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return text.slice(0, 16);
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getMonth() + 1}月${d.getDate()}日 ${p(d.getHours())}:${p(d.getMinutes())}`;
}

function band(avg) {
  if (typeof avg !== "number") return { text: "分数不可用，模型这次没按格式返回。", tone: "muted" };
  if (avg >= 85) return { text: "很出色，已经接近成稿水平。", tone: "good" };
  if (avg >= 70) return { text: "底子不错，打磨几处会更稳。", tone: "accent" };
  if (avg >= 60) return { text: "及格线以上，问题集中在细节。", tone: "warn" };
  return { text: "基础还要再补一补，先抓语法。", tone: "bad" };
}

function bandColor(avg) {
  if (typeof avg !== "number") return "var(--muted)";
  if (avg >= 85) return "var(--good)";
  if (avg >= 70) return "var(--accent)";
  if (avg >= 60) return "var(--warn)";
  return "var(--bad)";
}

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const type = res.headers.get("content-type") || "";
  const body = type.includes("application/json") ? await res.json() : await res.text();
  if (!res.ok) {
    const detail = body && typeof body === "object" ? body.detail : body;
    throw new Error(detail || `请求失败（HTTP ${res.status}）`);
  }
  return body;
}

function toast(message, kind = "") {
  const wrap = $("#toast-wrap");
  const el = document.createElement("div");
  el.className = `toast ${kind ? `is-${kind}` : ""}`;
  el.textContent = message;
  wrap.appendChild(el);
  setTimeout(() => {
    el.classList.add("is-out");
    setTimeout(() => el.remove(), 260);
  }, 2400);
}

function setHint(text, isError = false) {
  const hint = $("#hint");
  hint.textContent = text || "";
  hint.classList.toggle("is-error", Boolean(isError));
}

/* ------------------------------------------------------------------ *
 * 数字动画
 * ------------------------------------------------------------------ */
function prefersReducedMotion() {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function countUp(el, target, duration = 780) {
  if (typeof target !== "number" || !Number.isFinite(target)) {
    el.textContent = "—";
    return;
  }
  const decimals = Number.isInteger(target) ? 0 : 1;
  if (prefersReducedMotion()) {
    el.textContent = target.toFixed(decimals);
    return;
  }
  const start = performance.now();
  const from = 0;
  const tick = (now) => {
    const t = clamp((now - start) / duration, 0, 1);
    const eased = 1 - Math.pow(1 - t, 3);
    const value = from + (target - from) * eased;
    el.textContent = value.toFixed(decimals);
    if (t < 1) requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}

function observeReveals(root = document) {
  const nodes = root.querySelectorAll(".reveal:not(.is-in)");
  if (!("IntersectionObserver" in window)) {
    nodes.forEach((n) => n.classList.add("is-in"));
    return;
  }
  const io = new IntersectionObserver((entries) => {
    entries.forEach((entry, i) => {
      if (!entry.isIntersecting) return;
      setTimeout(() => entry.target.classList.add("is-in"), i * 55);
      io.unobserve(entry.target);
    });
  }, { rootMargin: "0px 0px -8% 0px", threshold: 0.08 });
  nodes.forEach((n) => io.observe(n));
}

/* ------------------------------------------------------------------ *
 * 渲染：结果
 * ------------------------------------------------------------------ */
function renderResult(data) {
  const wrap = $("#result");
  const avg = typeof data.average === "number" ? data.average : null;
  const scores = data.score || {};
  const dims = state.config?.dimensions || [];
  const errors = Array.isArray(data.error_list) ? data.error_list : [];
  const info = band(avg);

  const dimCards = dims.map((dim) => {
    const raw = scores[dim.key];
    const value = typeof raw === "number" ? raw : null;
    return `
      <div class="dim">
        <div class="dim-top">
          <span class="dim-label">${esc(dim.label)}</span>
          <span class="dim-score ${value === null ? "is-na" : ""}" data-dim="${esc(dim.key)}">${fmtScore(value)}</span>
        </div>
        <div class="track"><i data-bar="${esc(dim.key)}" style="--to:${value ?? 0}%"></i></div>
      </div>`;
  }).join("");

  const errRows = errors.length
    ? errors.map((err) => `
      <li class="err">
        <div class="err-quote">${esc(err.original || "（未给出原文片段）")}</div>
        <div class="err-meta">
          <span class="chip ${err.type ? "" : "is-plain"}">${esc(err.type || "建议")}</span>
          <p class="err-fix">${esc(err.suggestion || "（没有给出改法）")}</p>
        </div>
      </li>`).join("")
    : `<li class="err-empty">✓ 没有发现明显错误</li>`;

  wrap.innerHTML = `
    <section class="card score-hero rise" style="--d:0s">
      <div class="score-ring" role="img" aria-label="综合评分 ${fmtScore(avg)}">
        <svg viewBox="0 0 120 120" aria-hidden="true">
          <circle class="ring-bg" cx="60" cy="60" r="${RING_R}"></circle>
          <circle class="ring-fg" cx="60" cy="60" r="${RING_R}" style="stroke:${bandColor(avg)}"></circle>
        </svg>
        <div class="ring-val">
          <span class="num" id="score-num">0</span>
          <span class="unit">综合</span>
        </div>
      </div>
      <div class="score-copy">
        <p class="cap">综合评分 · ${esc(fmtTime(data.created_at))}</p>
        <p class="verdict">${info.text}</p>
      </div>
    </section>

    <section class="card rise" style="--d:.06s">
      <div class="card-head">
        <h2><span class="step">02</span>四维评分</h2>
        <span class="muted">${esc(state.config?.model || "")}</span>
      </div>
      <div class="dims">${dimCards}</div>
    </section>

    <section class="card rise" style="--d:.12s">
      <div class="card-head">
        <h2><span class="step">03</span>错误清单</h2>
        <span class="muted">${errors.length} 处</span>
      </div>
      <ul class="err-list">${errRows}</ul>
    </section>

    <section class="card rise" style="--d:.18s">
      <div class="card-head"><h2><span class="step">04</span>总评</h2></div>
      <p class="summary-text">${esc(data.summary_comment || "（模型没有给出总评）")}</p>
    </section>`;

  wrap.hidden = false;
  $("#placeholder").hidden = true;

  // 环 + 数字
  const pct = clamp(avg ?? 0, 0, 100);
  const ring = wrap.querySelector(".ring-fg");
  ring.style.strokeDasharray = String(CIRC);
  ring.style.strokeDashoffset = String(CIRC);
  requestAnimationFrame(() => {
    ring.style.strokeDashoffset = String(CIRC * (1 - pct / 100));
    countUp($("#score-num"), avg);
  });

  // 四维进度条
  requestAnimationFrame(() => {
    wrap.querySelectorAll("[data-bar]").forEach((bar) => {
      bar.style.width = bar.style.getPropertyValue("--to").trim() || "0%";
    });
  });
}

/* ------------------------------------------------------------------ *
 * 渲染：历史 / 统计
 * ------------------------------------------------------------------ */
function renderHistory(items) {
  const list = $("#hist-list");
  const empty = $("#hist-empty");
  list.innerHTML = "";

  if (!items.length) {
    empty.hidden = false;
    return;
  }
  empty.hidden = true;

  items.forEach((item) => {
    const li = document.createElement("li");
    li.className = "hist-item";

    const open = document.createElement("button");
    open.type = "button";
    open.className = "hist-open";
    open.innerHTML = `
      <span class="hist-text">${esc((item.essay || "").replace(/\s+/g, " ").slice(0, 46) || "(空)")}</span>
      <span class="hist-time">${esc(fmtTime(item.created_at))}</span>`;
    open.addEventListener("click", () => {
      renderResult(item);
      $("#result").scrollIntoView({ behavior: "smooth", block: "start" });
    });

    const score = document.createElement("span");
    score.className = "hist-score";
    score.textContent = fmtScore(item.average);

    const del = document.createElement("button");
    del.type = "button";
    del.className = "hist-del";
    del.title = "删除这条";
    del.setAttribute("aria-label", "删除这条记录");
    del.textContent = "×";
    del.addEventListener("click", async (event) => {
      event.stopPropagation();
      try {
        await api(`/api/history/${item.id}`, { method: "DELETE" });
        li.remove();
        if (!list.children.length) empty.hidden = false;
        await refreshStats();
        toast("已删除", "good");
      } catch (err) {
        toast(err.message, "bad");
      }
    });

    li.append(open, score, del);
    list.appendChild(li);
  });
}

function renderStats(stats) {
  $("#stats-total").textContent = stats.total ? `${stats.total} 条` : "暂无";
  $("#kpi-avg").textContent = fmtScore(stats.avg);
  $("#kpi-max").textContent = fmtScore(stats.max);
  $("#kpi-min").textContent = fmtScore(stats.min);

  const bars = $("#dim-bars");
  const dims = stats.dimensions || state.config?.dimensions || [];
  bars.innerHTML = dims.map((dim) => {
    const value = stats.dim_avg?.[dim.key];
    const pct = typeof value === "number" ? clamp(value, 0, 100) : 0;
    return `
      <div class="bar-row">
        <span class="bar-label">${esc(dim.label)}</span>
        <span class="bar-track"><i data-w="${pct}"></i></span>
        <span class="bar-val">${fmtScore(value)}</span>
      </div>`;
  }).join("");

  requestAnimationFrame(() => {
    bars.querySelectorAll("[data-w]").forEach((bar) => {
      bar.style.width = `${bar.dataset.w}%`;
    });
  });
}

async function refreshHistory() {
  const data = await api("/api/history?limit=20");
  renderHistory(data.items || []);
}

async function refreshStats() {
  renderStats(await api("/api/stats"));
}

/* ------------------------------------------------------------------ *
 * 交互
 * ------------------------------------------------------------------ */
function setBusy(busy) {
  state.busy = busy;
  const btn = $("#grade-btn");
  btn.disabled = busy;
  btn.classList.toggle("is-busy", busy);
  btn.querySelector(".btn-label").textContent = busy ? "批改中" : "开始批改";
}

async function submit() {
  if (state.busy) return;
  const essay = $("#essay").value.trim();

  if (!essay) {
    setHint("先把作文粘进来再点。", true);
    $("#essay").focus();
    return;
  }
  if (state.config && !state.config.configured) {
    setHint("服务端还没有配置 DASHSCOPE_API_KEY，请检查 .env 或部署平台的环境变量。", true);
    return;
  }

  setHint("");
  setBusy(true);
  try {
    const data = await api("/api/grade", {
      method: "POST",
      body: JSON.stringify({ essay }),
    });
    renderResult(data);
    await Promise.all([refreshHistory(), refreshStats()]);
    toast("批改完成", "good");
  } catch (err) {
    setHint(err.message, true);
    toast(err.message, "bad");
  } finally {
    setBusy(false);
  }
}

function initTheme() {
  const saved = localStorage.getItem("redline-theme");
  const prefersDark = window.matchMedia("(prefers-color-scheme: dark)").matches;
  const theme = saved || (prefersDark ? "dark" : "light");
  document.documentElement.dataset.theme = theme;
  $("#theme-icon").setAttribute(
    "d",
    theme === "dark"
      ? "M12 3v1.5M12 19.5V21M4.2 4.2l1.1 1.1M18.7 18.7l1.1 1.1M3 12h1.5M19.5 12H21M4.2 19.8l1.1-1.1M18.7 5.3l1.1-1.1M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0z"
      : "M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"
  );
}

function bind() {
  const essay = $("#essay");

  essay.addEventListener("input", () => {
    $("#char-count").textContent = String(essay.value.length);
  });

  essay.addEventListener("keydown", (event) => {
    if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
      event.preventDefault();
      submit();
    }
  });

  $("#grade-btn").addEventListener("click", submit);

  $("#sample-btn").addEventListener("click", () => {
    essay.value = SAMPLE;
    essay.dispatchEvent(new Event("input"));
    essay.focus();
    setHint("示例作文里埋了几处典型错误，试试看。");
  });

  $("#clear-btn").addEventListener("click", () => {
    essay.value = "";
    essay.dispatchEvent(new Event("input"));
    setHint("");
    essay.focus();
  });

  $("#theme-btn").addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("redline-theme", next);
    initTheme();
  });

  $("#clear-all").addEventListener("click", async (event) => {
    const btn = event.currentTarget;
    if (!state.armedClear) {
      state.armedClear = true;
      btn.classList.add("is-armed");
      btn.textContent = "再点一次确认";
      clearTimeout(state.timerClear);
      state.timerClear = setTimeout(() => {
        state.armedClear = false;
        btn.classList.remove("is-armed");
        btn.textContent = "清空";
      }, 4000);
      return;
    }
    clearTimeout(state.timerClear);
    state.armedClear = false;
    btn.classList.remove("is-armed");
    btn.textContent = "清空";
    try {
      const data = await api("/api/history", { method: "DELETE" });
      await Promise.all([refreshHistory(), refreshStats()]);
      toast(`已清空 ${data.deleted} 条`, "good");
    } catch (err) {
      toast(err.message, "bad");
    }
  });

  window.addEventListener("scroll", () => {
    $(".nav").classList.toggle("is-stuck", window.scrollY > 8);
  }, { passive: true });
}

async function init() {
  initTheme();
  bind();
  observeReveals();

  try {
    const config = await api("/api/config");
    state.config = config;
    $("#model-name").textContent = config.model;
    const pill = $("#model-pill");
    pill.classList.toggle("is-off", !config.configured);
    pill.title = config.configured ? "当前模型" : "服务端未配置密钥";
    if (!config.configured) {
      setHint("服务端尚未配置 DASHSCOPE_API_KEY，批改会失败。", true);
    }
  } catch (err) {
    setHint(`无法连接服务端：${err.message}`, true);
  }

  try {
    await Promise.all([refreshHistory(), refreshStats()]);
  } catch (err) {
    toast(err.message, "bad");
  }
}

init();
