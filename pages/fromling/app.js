/* 从绫开始 · 插件页面
 * ⚠ index.html 实际加载的是 app.1029c.js（带版本后缀的那份）。
 *   改完本文件必须同步：Copy-Item app.js app.1029c.js
 *   否则页面还是旧的 —— 2026-11-06 踩过这个坑。
 * 原则：每个板块的设置在它自己的页面里，不堆在最后。
 * 每张配置卡只摆核心几项，其余收进「高级」。
 */

const view = document.getElementById("view");
const titleEl = document.getElementById("title");
const personaTag = document.getElementById("persona-tag");
const compatLine = document.getElementById("compat-line");

/* ------------------------------------------------------------------ 桥接 */
let bridgePromise = null;


/* ------------------------------------------------------------------ 外观 */
/* 只剩夜航手账一套。另外两套（仪表台 / 尺素）已经删掉，
   旧版本存在 localStorage 里的 theme 值在 readLook 里会被拉回 night。 */
const THEMES = [{ id: "night", name: "夜航手账", color: "#9bc4b1" }];

const FONTS = [
  { id: "sans", name: "黑体", sample: "从" },
  { id: "serif", name: "宋体", sample: "从" },
  { id: "kai", name: "楷体", sample: "从" },
  { id: "round", name: "圆润", sample: "从" },
  { id: "mono", name: "等宽", sample: "从" },
];

const LOOK_KEY = "congling.look";

function readLook() {
  try {
    const raw = localStorage.getItem(LOOK_KEY);
    const data = raw ? JSON.parse(raw) : {};
    const font = data.font || "sans";
    return { theme: "night", font };
  } catch (err) {
    return { theme: "night", font: "sans" };
  }
}

function applyLook(look) {
  const root = document.documentElement;
  root.dataset.ui = "night";
  if (look.font && look.font !== "sans") root.dataset.font = look.font;
  else root.removeAttribute("data-font");
  /* 仪表台是窄图标栏，导航只留一个字的缩写 */
  const nav = document.getElementById("nav");
  if (nav) {
    nav.querySelectorAll(".nav-item").forEach((btn) => {
      const text = (btn.textContent || "").trim();
      btn.dataset.abbr = text.slice(0, 1);
      btn.title = text;
    });
  }
  try {
    localStorage.setItem(LOOK_KEY, JSON.stringify({ theme: "night", font: look.font || "sans" }));
  } catch (err) {
    /* 存不了就算了 */
  }
}

function paintPickers(look) {
  const fontMenu = document.getElementById("font-menu");
  if (fontMenu) {
    fontMenu.innerHTML = FONTS.map(
      (item) => `<button class="picker-item ${item.id === look.font ? "is-on" : ""}" data-font-id="${item.id}">
        <span style="font-size:13px;">${esc(item.sample)}</span>${esc(item.name)}
      </button>`
    ).join("");
  }
}

function initLook() {
  const look = readLook();
  applyLook(look);
  paintPickers(look);

  const pickers = [["font-picker", "font", "font-menu"]];

  pickers.forEach(([pickerId, field, menuId]) => {
    const picker = document.getElementById(pickerId);
    const btn = picker ? picker.querySelector(".picker-btn") : null;
    if (!picker || !btn) return;

    btn.onclick = (event) => {
      event.stopPropagation();
      document.querySelectorAll(".picker.is-open").forEach((node) => {
        if (node !== picker) node.classList.remove("is-open");
      });
      picker.classList.toggle("is-open");
    };

    picker.querySelectorAll(".picker-item").forEach((item) => {});
  });

  document.addEventListener("click", (event) => {
    const themeBtn = event.target.closest("[data-theme-id]");
    const fontBtn = event.target.closest("[data-font-id]");
    if (themeBtn || fontBtn) {
      const next = readLook();
      if (fontBtn) next.font = fontBtn.dataset.fontId;
      applyLook(next);
      paintPickers(next);
      document.querySelectorAll(".picker.is-open").forEach((node) => node.classList.remove("is-open"));
      return;
    }
    if (!event.target.closest(".picker")) {
      document.querySelectorAll(".picker.is-open").forEach((node) => node.classList.remove("is-open"));
    }
  });
}

function ensureBridge() {
  if (bridgePromise) return bridgePromise;
  bridgePromise = (async () => {
    const started = Date.now();
    while (!window.AstrBotPluginPage && Date.now() - started < 4000) {
      await new Promise((resolve) => setTimeout(resolve, 50));
    }
    const waited = Date.now() - started;
    if (waited > 200) {
      // 这里等多久，所有页面就慢多久 —— 留个记号，别让它默默吃掉几秒
      console.warn(`[congling] 页面桥接就绪用了 ${waited}ms`);
    }
    const api = window.AstrBotPluginPage;
    if (!api) throw new Error("页面桥接未加载，请刷新页面");
    try {
      if (typeof api.ready === "function") {
        const t = performance.now();
        // ready() 要等父窗口把 context 推过来，而 dashboard 自己还在初始化，
        // 没有超时的话这一句能白等好几秒 —— 实测是「加载 8 秒」的主因。
        // apiGet/apiPost 不依赖 context，等不到就走。
        await Promise.race([
          api.ready(),
          new Promise((resolve) => setTimeout(resolve, 600)),
        ]);
        const cost = performance.now() - t;
        if (cost > 200) console.warn(`[congling] bridge.ready() 用了 ${Math.round(cost)}ms`);
      }
    } catch (err) {
      /* ready 失败不阻塞请求 */
    }
    return api;
  })();
  return bridgePromise;
}

/** iframe 沙箱里 window.confirm 会静默返回 false，用户看到的就是「点了没反应」 */
/** 轻提示：iframe 里 alert 会被拦，用它代替 */
function askToast(message, kind) {
  if (document.documentElement.dataset.ui === "night" && typeof njToast === "function") {
    return njToast(message, kind);
  }
  let box = document.getElementById("ask-toast-box");
  if (!box) {
    box = document.createElement("div");
    box.id = "ask-toast-box";
    box.className = "nj-toast-box";
    document.body.appendChild(box);
  }
  const item = document.createElement("div");
  item.className = `nj-toast${kind === "ok" ? " is-ok" : kind === "err" ? " is-err" : ""}`;
  item.textContent = String(message == null ? "" : message);
  box.appendChild(item);
  setTimeout(() => item.classList.add("is-out"), 2600);
  setTimeout(() => item.remove(), 3100);
}

function askConfirm(message, opts) {
  const o = opts || {};
  const isNight = document.documentElement.dataset.ui === "night" && typeof njConfirm === "function";
  if (isNight) return njConfirm(message, o);
  return new Promise((resolve) => {
    const wrap = document.createElement("div");
    wrap.className = "nj-modal";
    wrap.innerHTML = `<div class="nj-modal-card">
      <p>${esc(message)}</p>
      <div class="nj-modal-ops">
        <button type="button" class="btn ghost" data-no>${esc(o.cancel || "算了")}</button>
        <button type="button" class="btn primary" data-yes>${esc(o.ok || "确定")}</button>
      </div>
    </div>`;
    const close = (value) => {
      wrap.remove();
      resolve(value);
    };
    wrap.querySelector("[data-no]").onclick = () => close(false);
    wrap.querySelector("[data-yes]").onclick = () => close(true);
    wrap.onclick = (ev) => {
      if (ev.target === wrap) close(false);
    };
    document.body.appendChild(wrap);
    const yes = wrap.querySelector("[data-yes]");
    if (yes) yes.focus();
  });
}

function unwrap(resp) {
  if (resp == null) return {};
  if (resp.status === "ok") return resp.data;
  if (resp.ok === true) return resp.data;
  if (resp.status === "error") throw new Error(resp.message || "请求失败");
  if (resp.ok === false) throw new Error(resp.error || "请求失败");
  return resp;
}

function apiPath(path) {
  // AstrBot 新版的 bridge 走 /api/v1/plugins/extensions/{插件名}/{endpoint}，
  // 而插件的 web api 一律注册在 /{插件名}/page/... 下面。
  // endpoint 少这一层 page 就会 404，前端 catch 成空对象，
  // 表现出来就是「设置能存但状态永远是关的」。
  let p = String(path == null ? "" : path).replace(/^\/+/, "");
  if (!p.startsWith("page/")) p = `page/${p}`;
  return p;
}

/* 只能走 bridge：AstrBot 的 asset_token 被写死成「仅 bridge-sdk.js 可用」
   （plugin_page_auth.is_scope_valid 里 return cls.is_protected_path(path)），
   拿它直连任何接口都是 401。试过、确认走不通，所以这里不再尝试。 */
async function rawGet(path, params) {
  const api = await ensureBridge();
  return unwrap(await api.apiGet(apiPath(path), params || {}));
}

async function rawPost(path, body) {
  const api = await ensureBridge();
  return unwrap(await api.apiPost(apiPath(path), body || {}));
}

/* ------------------------------------------------ 数据缓存（跨 iframe 存活） */
/* 面板跑在 iframe 里，页面一关内存缓存就跟着没了，所以放 localStorage：
   下次打开同一个板块先拿上次的数据立刻画出来，同时后台取新的；
   新的和旧的确实不一样，再重绘一次（用户正在输入时不抢焦点）。 */
const DATA_TTL_MS = 180000;      // 3 分钟内直接用缓存，过期就等新数据
const DATA_MAX_KEYS = 60;        // 防止把 localStorage 塞爆
const DATA_NO_CACHE = /^page\/(settings|providers)(\/|$)/;   // 配置类必须实时

function dataKeyOf(path, params) {
  let suffix = "";
  try {
    const keys = Object.keys(params || {}).sort();
    suffix = keys.length ? "?" + keys.map((k) => `${k}=${params[k]}`).join("&") : "";
  } catch (err) {
    suffix = "";
  }
  return `congling.data.${apiPath(path)}${suffix}`;
}

function cacheRead(key) {
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return null;
    const box = JSON.parse(raw);
    if (!box || typeof box.at !== "number") return null;
    if (Date.now() - box.at > DATA_TTL_MS) return null;
    return box.data;
  } catch (err) {
    return null;
  }
}

function cacheWrite(key, data) {
  try {
    const keys = Object.keys(localStorage).filter((k) => k.startsWith("congling.data."));
    if (keys.length > DATA_MAX_KEYS) {
      keys.slice(0, keys.length - DATA_MAX_KEYS).forEach((k) => localStorage.removeItem(k));
    }
    localStorage.setItem(key, JSON.stringify({ at: Date.now(), data }));
  } catch (err) {}
}

let repaintTimer = 0;
function scheduleRepaint() {
  if (repaintTimer) return;
  repaintTimer = setTimeout(() => {
    repaintTimer = 0;
    const el = document.activeElement;
    if (el && /INPUT|TEXTAREA|SELECT/.test(el.tagName)) return;
    try {
      render();
    } catch (err) {}
  }, 600);
}

async function get(path, params) {
  const p = apiPath(path);
  if (DATA_NO_CACHE.test(p)) return timedGet(path, params);
  const key = dataKeyOf(path, params);
  const hit = cacheRead(key);
  // 无论有没有命中缓存，都发一次真请求：命中时不 await，回来后对比再决定要不要重绘
  const request = (async () => {
    const data = await timedGet(path, params);
    const before = hit === null ? "" : JSON.stringify(hit);
    cacheWrite(key, data);
    if (before && before !== JSON.stringify(data)) scheduleRepaint();
    return data;
  })();
  if (hit !== null) {
    request.catch(() => {});   // 后台刷新失败不影响已经画出来的旧数据
    return hit;
  }
  return request;
}

/* 每个请求记一笔：超过 400ms 就在控制台点出来，谁慢一目了然 */
const REQ_TIMES = [];
async function timedGet(path, params) {
  const started = performance.now();
  try {
    return await rawGet(path, params);
  } finally {
    const cost = performance.now() - started;
    REQ_TIMES.push({ path: apiPath(path), ms: Math.round(cost) });
    if (REQ_TIMES.length > 80) REQ_TIMES.shift();
    if (cost > 400) {
      console.warn(`[congling] 慢请求 ${apiPath(path)} ${Math.round(cost)}ms`);
    }
  }
}

async function post(path, body) {
  const data = await rawPost(path, body || {});
  // 写操作之后，相关缓存整体作废，避免面板显示旧状态
  try {
    Object.keys(localStorage)
      .filter((k) => k.startsWith("congling.data."))
      .forEach((k) => localStorage.removeItem(k));
  } catch (err) {}
  return data;
}

/* ------------------------------------------------------------------ 工具 */
// 手改不等于冻结：真正决定「还会不会被自动加减」的是 manual_override，
// 而它默认是 false。以前这里无条件写「不再被自动加减」，跟实际行为相反。
function affFrozenHint(data) {
  const manual = Number(data && data.manual) === 1;
  const frozen = !!(data && data.manual_override);
  if (manual && frozen) return "已停用自动加减，分数只按你设的走";
  if (manual) return "已手动设置，仍会参与每日自动结算";
  return "还没手改过";
}

function esc(value) {
  return String(value == null ? "" : value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function fmtTime(ts) {
  if (!ts) return "—";
  const d = new Date(Number(ts) * 1000);
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getMonth() + 1}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function firstSentence(text, limit) {
  const clean = String(text || "").replace(/\s+/g, " ").trim();
  if (!clean) return "";
  const cut = clean.split(/[。；;]/)[0];
  const out = cut.length > 8 ? cut : clean;
  return out.length > (limit || 42) ? out.slice(0, limit || 42) + "…" : out;
}

/* ------------------------------------------------------------------ 长夜 */
const NIGHT_LEVEL_TONE = [
  "",
  "var(--ink-faint)",
  "#8fa39b",
  "#6b8f83",
  "#4a7264",
  "var(--accent)",
];

/* 睡眠页要的配置项（其余归梦境/记忆） */
const NIGHT_SLEEP_KEYS = [
  "noon_fatigue",
  "night_fatigue",
  "wake_time",
  "wake_jitter_minutes",
  "latest_sleep_time",
  "wake_mode",
  "wake_window_minutes",
  "wake_start_count",
  "wake_step_count",
  "farewell_before_sleep",
  "farewell_same",
  "farewell_random",
  "farewell_use_llm",
  "min_turns_before_sleep",
];
const NIGHT_ENERGY_KEYS = [
  "energy_max",
  "energy_per_message",
  "energy_per_minute",
  "energy_recover_per_minute",
  "wake_recover_per_minute",
  "fatigue_can_recover",
];
const NIGHT_MEMORY_KEYS = ["catchup_enabled"];
const NIGHT_DREAM_KEYS = [
  "dream_enabled",
  "dream_start_after_minutes",
  "dream_interval_minutes",
  "dream_max_per_sleep",
  "noon_dream_chance",
  "dream_remember_by_level",
  "dream_tags",
  "dream_extra_tags",
];

let nightTab = "state";

function energyTone(percent) {
  if (percent > 60) return "is-good";
  if (percent > 25) return "is-mid";
  return "is-low";
}

function energyWord(percent) {
  if (percent > 75) return "精神不错";
  if (percent > 55) return "有点乏了";
  if (percent > 30) return "开始犯困";
  return "快撑不住了";
}

function levelStars(level) {
  const n = Math.max(0, Math.min(5, Number(level) || 0));
  let html = "";
  for (let i = 1; i <= 5; i += 1) {
    html += `<i class="${i <= n ? "on" : "off"}">★</i>`;
  }
  return html;
}

function clockOf(ts) {
  if (!ts) return "";
  const d = new Date(Number(ts) * 1000);
  const pad = (n) => String(n).padStart(2, "0");
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** 从分组里挑出指定 key，包成一个伪分组 */
function sliceItems(group, keys) {
  if (!group) return [];
  return group.items.filter((item) => keys.includes(item.key));
}

/** 长夜的设置卡：全部平铺，不折进「高级」 */

/* ---- 长夜：不给手填，全用控件 ---- */
const NIGHT_NUM_RANGE = {
  wake_jitter_minutes: [0, 90, 1],
  wake_window_minutes: [1, 60, 1],
  wake_start_count: [1, 10, 1],
  wake_step_count: [1, 10, 1],
  energy_max: [10, 200, 10],
  energy_per_message: [0, 20, 0.5],
  energy_per_minute: [0, 10, 0.1],
  energy_recover_per_minute: [0, 10, 0.1],
  energy_after_wake: [0, 100, 5],
  min_turns_before_sleep: [0, 30, 1],
  dream_start_after_minutes: [10, 300, 10],
  dream_interval_minutes: [10, 180, 5],
  dream_max_per_sleep: [1, 12, 1],
};

const NIGHT_PERCENT_KEYS = ["noon_dream_chance"];

function splitTimeRange(raw) {
  const text = String(raw == null ? "" : raw).trim();
  const match = text.match(/^\s*(\d{1,2}:\d{2})\s*-\s*(\d{1,2}:\d{2})\s*$/);
  if (!match) return [text.match(/^\d{1,2}:\d{2}$/) ? text : "", ""];
  return [match[1], match[2]];
}

function timeRangeControl(item) {
  const [start, end] = splitTimeRange(item.value);
  return `<span class="time-range" data-path="${esc(item.path)}" data-type="timerange">
    <input type="time" class="tr-a" value="${esc(start)}" />
    <span class="tr-sep">到</span>
    <input type="time" class="tr-b" value="${esc(end)}" />
  </span>`;
}

function percentControl(item) {
  const raw = Number(item.value);
  const value = Number.isFinite(raw) ? Math.max(0, Math.min(1, raw)) : 0.5;
  return `<span class="pct-wrap">
    <input type="range" min="0" max="1" step="0.05" value="${value}"
      data-path="${esc(item.path)}" data-type="float" class="pct-input" />
    <span class="pct-num mono">${Math.round(value * 100)}%</span>
  </span>`;
}

function nightControl(item) {
  const key = item.key;
  if (item.type === "bool" || (Array.isArray(item.options) && item.options.length)) {
    return controlHtml(item);
  }
  if (key.endsWith("_fatigue")) return timeRangeControl(item);
  if (key === "wake_time" || key === "latest_sleep_time") {
    const value = String(item.value || "").match(/^\d{1,2}:\d{2}$/) ? item.value : "";
    return `<input type="time" data-path="${esc(item.path)}" data-type="string" value="${esc(value)}" />`;
  }
  if (NIGHT_PERCENT_KEYS.includes(key)) return percentControl(item);
  if (item.type === "int" || item.type === "float") {
    const range = NIGHT_NUM_RANGE[key];
    const min = range ? range[0] : 0;
    const max = range ? range[1] : 999;
    const step = range ? range[2] : item.type === "int" ? 1 : 0.1;
    return `<input type="number" min="${min}" max="${max}" step="${step}"
      data-path="${esc(item.path)}" data-type="${esc(item.type)}" value="${esc(item.value)}" />`;
  }
  return controlHtml(item);
}

function nightRowHtml(item) {
  const hint = item.hint ? `<span class="hint">${esc(firstSentence(item.hint))}</span>` : "";
  return `<div class="cfg-row">
    <div class="cfg-label">${esc(item.label)}${hint}</div>
    <div>${nightControl(item)}</div>
  </div>`;
}

function nightCard(title, desc, items) {
  if (!items || !items.length) return "";
  return `<section class="cfg-group">
    <div class="cfg-head">
      <h3>${esc(title)}</h3>
      <p>${esc(desc)}</p>
    </div>
    ${items.map((item) => nightRowHtml(item)).join("")}
  </section>`;
}

/* ---- 状态区 ---- */
function nightHero(s) {
  const enabled = !!(s && s.enabled);
  const mode = (s && s.mode) || "awake";
  const energy = Number((s && s.energy) || 0);
  const max = Number((s && s.energy_max) || 100) || 100;
  const percent = Math.max(0, Math.min(100, Math.round((energy / max) * 100)));
  const tone = energyTone(percent);

  if (!enabled) {
    return `
      <div class="night-hero is-off">
        <div class="hero-main">
          <div class="hero-line"><span class="hero-pip"></span><span class="hero-title">长夜如梦没开</span></div>
          <div class="hero-sub">去「设置」里把总开关打开，它才会累会睡</div>
        </div>
      </div>`;
  }

  const asleep = mode === "asleep";
  const recovering = !!s.wake_recovering;
  const title = asleep ? "睡着中" : recovering ? "醒着 · 恢复中" : s.fatigue ? "醒着 · 疲劳期" : "醒着";
  const sub = asleep
    ? `还剩 ${esc(s.remaining_text || "—")}，预计 ${esc((s.wake_day_label || "") + (s.wake_label || s.wake_window || ""))} 醒`
    : recovering
      ? `精力正在回到 ${esc(s.energy_max || 100)}（+${esc(s.wake_recover_rate || 0)}/分钟）`
      : `起床点 ${esc(s.wake_time || "08:00")}，浮动 ±${esc(s.wake_jitter || 0)} 分钟`;

  return `
    <div class="night-hero ${asleep ? "is-asleep" : ""}">
      <div class="hero-main">
        <div class="hero-line">
          <span class="hero-pip"></span>
          <span class="hero-title">${esc(title)}</span>
          ${s.fatigue && !asleep ? '<span class="hero-flag">疲劳</span>' : ""}
        </div>
        <div class="hero-sub">${sub}</div>
      </div>
      <div class="hero-energy">
        <div class="energy-top">
          <span class="energy-word">${esc(energyWord(percent))}</span>
          <span class="energy-num mono">${energy.toFixed(0)}<em>/${max}</em></span>
        </div>
        <div class="energy-bar ${tone}"><span style="width:${percent}%"></span></div>
      </div>
      <div class="hero-acts">
        <button class="ghost" id="night-wake">唤醒</button>
        <button class="ghost" id="night-sleep">去睡</button>
      </div>
    </div>`;
}

/* ---- 梦境 ---- */
function dreamRow(dream) {
  const level = Math.max(1, Math.min(5, Number(dream.level) || 1));
  const tone = NIGHT_LEVEL_TONE[level] || "var(--ink-faint)";
  const tags = (dream.tags || []).map((t) => `<span class="dream-tag">${esc(t)}</span>`).join("");
  const days = Number(dream.remaining_days || 0);
  const fade = dream.expired ? "已经忘了" : days <= 0 ? "明天就忘" : `还能记 ${days} 天`;
  return `
    <div class="dream-row" style="--lvl:${tone}">
      <div class="dream-body">
        <div class="dream-top">
          <span class="dream-stars">${levelStars(level)}</span>
          ${tags}
          <span class="dream-fade mono">${esc(fade)}</span>
        </div>
        <div class="dream-text">${esc(firstSentence(dream.text, 88))}</div>
        <div class="dream-time mono">${fmtTime(dream.created_at)}</div>
      </div>
      <button class="dream-del" data-id="${esc(dream.dream_id)}" title="删掉">×</button>
    </div>`;
}

function unreadRow(item) {
  return `
    <div class="unread-row">
      <span class="unread-clock mono">${clockOf(item.unread_since)}</span>
      <span class="unread-text">${esc(firstSentence(item.text, 56))}</span>
    </div>`;
}

/* ---- 各页内容 ---- */
function nightStatePage(data, unread, catchup) {
  const cu = catchup || {};
  const cuNote = cu.active
    ? `补读 ${cu.done || 0}/${cu.total || 0}`
    : "";
  return `
    ${nightHero(data)}
    <div class="night-block">
      <div class="block-head">
        <span class="block-title">还没读</span>
        <span class="block-note">${unread.length} 条${cuNote ? " · " + esc(cuNote) : ""}</span>
        ${unread.length ? '<button class="mini" id="night-crawl">立即补完</button>' : ""}
      </div>
      ${unread.length ? `<div class="unread-list">${unread.slice(0, 6).map(unreadRow).join("")}</div>` : '<div class="night-empty">没有还没读的记忆</div>'}
    </div>`;
}

function infoRow(label, value, hint) {
  return `<div class="info-row">
    <span class="info-label">${esc(label)}</span>
    <span class="info-value">${esc(value)}</span>
    ${hint ? `<span class="info-hint">${esc(hint)}</span>` : ""}
  </div>`;
}


function nightSleepPage(state) {
  const s = state || {};
  const enabled = !!s.enabled;
  const mode = s.mode || "awake";
  const asleep = mode === "asleep";
  const energy = Number(s.energy || 0);
  const max = Number(s.energy_max || 100) || 100;
  const percent = max ? Math.round((energy / max) * 100) : 0;

  const fatigueText = s.fatigue === "night" ? "夜间疲劳期" : s.fatigue === "noon" ? "午间疲劳期" : "不在疲劳期";

  return `
    <div class="settings-intro">这里是它现在的作息，改设置去「设置」那一页。</div>
    ${nightHero(s)}
    <div class="info-card">
      ${infoRow("当前时段", fatigueText)}
      ${infoRow("夜间疲劳", s.night_fatigue || "—", "这个时段里精力往下掉")}
      ${infoRow("午间疲劳", s.noon_fatigue || "—")}
      ${infoRow("最晚睡觉", s.latest_sleep_time || "—", "到点无论如何都睡")}
      ${infoRow("夜间起床点", `${s.wake_time || "08:00"} ± ${s.wake_jitter || 0} 分钟`, "只影响夜里那一觉")}
      ${infoRow("午睡时长", `${s.noon_nap_minutes || 60} ± ${s.noon_nap_jitter || 0} 分钟`, "午睡按这个算，不跟夜间起床点")}
      ${infoRow("唤醒档位", s.wake_mode === "both" ? "私聊和群聊都能叫" : s.wake_mode === "never" ? "叫不醒" : "只在私聊里能叫", s.wake_window ? `叫醒窗口 ${s.wake_window}` : "")}
      ${infoRow("睡前道别", s.farewell_on ? "会道别" : "不说，直接睡")}
      ${infoRow("做梦", s.dream_on ? "开着" : "关着")}
      ${infoRow("后台补读", s.catchup_on === false ? "关着" : "开着", "睡着的记忆醒来后在后台按进度放行")}
      ${infoRow("真的会睡", s.allow_sleep === false ? "不会，只是累" : "会", s.allow_sleep === false ? "「设置」里关掉了允许入睡" : "")}
    </div>
    ${!enabled ? '<div class="night-empty">长夜如梦没开，这些设置都不生效</div>' : ""}
    <div class="info-bar">
      <span class="info-bar-label">精力</span>
      <span class="info-bar-num mono">${energy.toFixed(0)}<em>/${max}</em></span>
      <div class="info-bar-track"><span class="${energyTone(percent)}" style="width:${percent}%"></span></div>
      <span class="info-bar-word">${esc(energyWord(percent))}</span>
    </div>
  `;
}


function nightMemoryPage(unread, state, catchup) {
  const s = state || {};
  const cu = catchup || {};
  const cuNote = cu.active ? `补读中 ${cu.done || 0}/${cu.total || 0}（剩 ${Math.ceil((cu.left_seconds || 0) / 60)} 分钟）` : "";
  return `
    <div class="settings-intro">睡着期间的记忆会先记为「还没读」，醒来后在后台按进度自动放行，不用先说话。</div>
    <div class="info-card">
      ${infoRow("后台补读", s.catchup_on === false ? "关着" : "开着")}
      ${infoRow("没看的条数", `${unread.length} 条`)}
      ${cu.active ? infoRow("补读进度", cuNote) : ""}
    </div>
    <div class="night-block">
      <div class="block-head">
        <span class="block-title">还没读</span>
        <span class="block-note">${unread.length} 条</span>
        ${unread.length ? '<button class="mini" id="night-crawl">立即补完</button>' : ""}
      </div>
      ${unread.length ? `<div class="unread-list">${unread.map(unreadRow).join("")}</div>` : '<div class="night-empty">没有还没读的记忆</div>'}
    </div>
  `;
}


const DREAM_TAG_CLASS = {
  噩梦: "t-nightmare",
  美梦: "t-dream",
  反映现实: "t-real",
  天马行空: "t-weird",
};

function fadeBand(days, total) {
  const ratio = total > 0 ? Number(days) / Number(total) : 0;
  if (ratio > 0.8) return 0;
  if (ratio > 0.6) return 1;
  if (ratio > 0.4) return 2;
  if (ratio > 0.18) return 3;
  return 4;
}

function dreamLead(text) {
  const clean = String(text || "").trim();
  const cut = clean.split("。")[0];
  if (!cut) return clean;
  return cut.length > 26 ? clean.slice(0, 26) + "…" : cut + "。";
}

function dreamRest(text) {
  const clean = String(text || "").trim();
  const lead = dreamLead(clean);
  return clean.startsWith(lead) ? clean.slice(lead.length).trim() : clean;
}

function nightTitle(key) {
  const parts = String(key || "").split("-");
  if (parts.length < 3) return key || "不知哪一夜";
  const d = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
  const week = ["周日", "周一", "周二", "周三", "周四", "周五", "周六"][d.getDay()];
  return `${Number(parts[1])}月${Number(parts[2])}日`;
}

function nightWeekday(key) {
  const parts = String(key || "").split("-");
  if (parts.length < 3) return "";
  const d = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
  return ["周日", "周一", "周二", "周三", "周四", "周五", "周六"][d.getDay()];
}

function clockOfTs(ts) {
  if (!ts) return "";
  const d = new Date(Number(ts) * 1000);
  const pad = (n) => String(n).padStart(2, "0");
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function dreamSegHtml(seg) {
  const band = fadeBand(seg.remaining_days, seg.total_days);
  const tags = (seg.tags || [])
    .map((name) => `<span class="seg-tag ${DREAM_TAG_CLASS[name] || ""}">${esc(name)}</span>`)
    .join("");
  const pinned = seg.pinned ? '<span class="seg-hold is-on">已拽住</span>' : "";
  const clock = clockOfTs(seg.created_at);
  const lead = dreamLead(seg.text);
  const rest = dreamRest(seg.text);
  return `
    <article class="seg lv${Math.max(1, Math.min(5, Number(seg.level) || 3))} fade-${band}">
      <div class="seg-top">
        <span class="seg-time mono">${esc(clock)}</span>
        ${tags}
        <span class="seg-left mono">还能记 ${esc(seg.remaining_days)} 天</span>
        <button class="seg-hold ${seg.pinned ? "is-on" : ""}" data-id="${esc(seg.dream_id)}" data-pin="${seg.pinned ? "1" : "0"}">${seg.pinned ? "松开" : "拽住"}</button>
      </div>
      <p class="seg-lead">${esc(lead)}</p>
      <p class="seg-text">${esc(rest)}</p>
      <div class="trace"></div>
    </article>`;
}

function nightBlockHtml(night) {
  const segs = night.segments || [];
  const first = segs[0] || {};
  const last = segs[segs.length - 1] || {};
  const range = segs.length > 1
    ? `${clockOfTs(first.created_at)}–${clockOfTs(last.created_at)}`
    : clockOfTs(first.created_at);
  const subtitle = `${nightWeekday(night.night_key)} · ${segs.length} 段 · ${range}`;
  return `
    <section class="dream-night" data-key="${esc(night.night_key)}">
      <div class="dream-night-head">
        <span class="dn-date">${esc(nightTitle(night.night_key))}</span>
        <span class="dn-rule"></span>
        <span class="dn-meta">${esc(subtitle)}</span>
      </div>
      <div class="dn-body">
        ${segs.map(dreamSegHtml).join("")}
      </div>
    </section>`;
}

function nightDreamPage(dreamData) {
  const nights = (dreamData && dreamData.nights) || [];
  const stats = (dreamData && dreamData.stats) || {};
  const alive = Number(stats.living || 0);
  return `
    <div class="settings-intro">睡着以后会做梦，梦会按等级一天天淡掉，拽住了就不会散。</div>
    <div class="night-block">
      <div class="block-head">
        <span class="block-title">做过的梦</span>
        <span class="block-note">${alive} 段还在 / 共 ${esc(stats.total || 0)} 段</span>
      </div>
      ${nights.length ? `<div class="dream-nights">${nights.map(nightBlockHtml).join("")}</div>` : '<div class="night-empty">还没做过梦</div>'}
    </div>
  `;
}


function nightSettingsPage(settings) {
  const night = pickGroup(settings, "night");
  const close = pickGroup(settings, "close");
  return `
    <div class="settings-intro">所有开关和参数都在这一页，改完点下面的保存。</div>
    ${nightCard("总开关", "关掉之后它就不知道累，也不会自己睡", sliceItems(night, ["enabled"]))}
    ${nightCard("疲劳时段", "这两个时段里它会犯困、精力往下掉", sliceItems(night, ["noon_fatigue", "night_fatigue", "latest_sleep_time"]))}
    ${nightCard("起床", "夜里睡醒了在固定点上下浮动，浮动上限 90 分钟", sliceItems(night, ["wake_time", "wake_jitter_minutes"]))}
    ${nightCard("午睡", "午睡按固定时长算，不跟夜里那个起床点走", sliceItems(night, ["noon_nap_minutes", "noon_nap_jitter_minutes"]))}
    ${nightCard("唤醒", "睡着之后有多难叫醒。y 到 y+n 之间概率平分 100%", sliceItems(night, ["wake_mode", "wake_window_minutes", "wake_start_count", "wake_step_count"]))}
    ${nightCard("入睡前的道别", "多个会话一起道别时，要不要说同一句", sliceItems(night, ["farewell_before_sleep", "farewell_same", "farewell_random", "farewell_use_llm"]))}
    ${nightCard("精力", "疲劳期里怎么掉、平时怎么回", sliceItems(night, [...NIGHT_ENERGY_KEYS, "min_turns_before_sleep"]))}
    ${nightCard("后台补读", "关掉之后，睡着的记忆醒来就直接可读，不再分 10 分钟慢慢想起", sliceItems(night, NIGHT_MEMORY_KEYS))}
    ${nightCard("梦境", "关掉就不做梦，开着 token 消耗会明显增加", sliceItems(night, NIGHT_DREAM_KEYS))}
    ${configCard(close, { title: "收线静默", desc: "聊到晚安、拜拜这种话就真的停下来" })}
    ${pageActions("保存本页设置")}
  `;
}

/* ---- 主渲染 ---- */
async function renderDiary() {
  if (isNightUI() && typeof njDiaryPage === "function") return njDiaryPage();
  const data = await get("diary/list", { limit: 60 }).catch(() => ({ items: [], enabled: false }));
  const rows = data.items || [];
  const cards = rows.length
    ? rows
        .map(
          (row) => `<details class="adv">
            <summary>${esc(row.day_label || row.day_key || "")} · ${esc(row.mood || "安静")}${
              (row.refs || []).length ? ` · 引了 ${(row.refs || []).length} 条记忆` : ""
            }${row.pinned ? " · 置顶" : ""}</summary>
            <div style="padding:14px 18px 16px">
              ${row.title ? `<h3 style="margin:0 0 6px">${esc(row.title)}</h3>` : ""}
              <p style="white-space:pre-wrap;line-height:1.85;margin:0">${esc(row.text || "")}</p>
              <div class="page-actions">
                <button class="ghost" data-diary-pin="${esc(row.id)}" data-pinned="${row.pinned ? 1 : 0}">${row.pinned ? "取消置顶" : "置顶"}</button>
                <button class="ghost" data-diary-del="${esc(row.id)}">删掉</button>
              </div>
            </div>
          </details>`
        )
        .join("")
    : `<div class="empty">她还没开始写${data.enabled ? "" : "（日记开关是关的）"}</div>`;

  view.innerHTML = `
    <div class="settings-intro">她自己的日记：晚上把这一天记下来，只写给自己看。素材只来自真实记忆、梦境和作息，写不出来就不写。</div>
    ${pageActions("现在就写一篇")}
    ${cards}
  `;
  const btn = document.getElementById("page-save");
  if (btn) {
    btn.onclick = async () => {
      btn.disabled = true;
      btn.textContent = "写着…";
      try {
        await post("diary/generate", {});
        renderDiary();
      } catch (err) {
        askToast(err.message || "这次没写成", "err");
        btn.disabled = false;
        btn.textContent = "现在就写一篇";
      }
    };
  }
  view.querySelectorAll("[data-diary-pin]").forEach((el) => {
    el.onclick = async () => {
      try {
        await post("diary/pin", { id: Number(el.dataset.diaryPin), pinned: el.dataset.pinned !== "1" });
        renderDiary();
      } catch (err) {
        askToast(err.message || "置顶失败", "err");
      }
    };
  });
  view.querySelectorAll("[data-diary-del]").forEach((el) => {
    el.onclick = async () => {
      if (!(await askConfirm("删掉这篇日记？删了就找不回来了"))) return;
      try {
        await post("diary/delete", { id: Number(el.dataset.diaryDel) });
        renderDiary();
      } catch (err) {
        askToast(err.message || "删除失败", "err");
      }
    };
  });
}

async function renderProactive() {
  if (isNightUI() && typeof njProactive === "function") return njProactive();
  const [stateData, sessionsData, logData] = await Promise.all([
    get("proactive/state").catch(() => ({})),
    get("proactive/sessions").catch(() => ({ items: [] })),
    get("proactive/log", { limit: 20 }).catch(() => ({ items: [] })),
  ]);
  const items = sessionsData.items || [];
  const logs = logData.items || [];
  view.innerHTML = `
    <div class="settings-intro">
      没人说话的时候她自己会想找你。睡着不发、免打扰时段不发、连着没被回会退避。
      今天已发 ${esc(stateData.sent_today || 0)}/${esc(stateData.daily_cap || 6)} 条。
    </div>
    ${items.length
      ? `<table class="table"><thead><tr><th>会话</th><th>空闲</th><th>未回复</th><th></th></tr></thead><tbody>
        ${items.map((item) => `<tr>
          <td>${esc(item.label || item.session_id)}${item.session_kind === "group" ? "（群）" : ""}</td>
          <td>${esc(item.idle_text || "")}</td>
          <td>${esc(item.unanswered || 0)}</td>
          <td><button class="ghost" data-px-send="${esc(item.session_id)}">发一条</button></td>
        </tr>`).join("")}
      </tbody></table>`
      : `<div class="empty">最近没人说话，她也没处可找</div>`}
    ${logs.length
      ? `<div class="settings-intro" style="margin-top:22px">最近主动</div>
        <table class="table"><tbody>
          ${logs.map((row) => `<tr>
            <td>${esc(row.at_text || "")}</td>
            <td>${esc(row.text || "")}</td>
            <td>${row.replied ? "回了" : "没回"}</td>
          </tr>`).join("")}
        </tbody></table>`
      : ""}
  `;
  view.querySelectorAll("[data-px-send]").forEach((btn) => {
    btn.onclick = async () => {
      btn.disabled = true;
      try {
        await post("proactive/now", { session_id: btn.dataset.pxSend });
        renderProactive();
      } catch (err) {
        askToast(err.message || "没发出去", "err");
        btn.disabled = false;
      }
    };
  });
}

/* ================================================================ 协作
   跨插件协作页。
   视觉上刻意沿用概览页的那套语汇：group-banner 横幅、grid-stats 衬线大数字、
   h2.sec 渐变竖条标题、panel + shadow-md 卡片、chip 胶囊、table.list 表格。
   自己只补三类样式（雷达图 / 归属分段 / 连通行），且圆角阴影都取同一个变量，
   这样两套皮肤（day / night）不用额外适配。 */
const COLLAB_DRIVE_CN = {
  attachment: "依恋", curiosity: "好奇", reflection: "反刍", duty: "责任",
  social: "社交", fatigue: "疲惫", intimacy: "亲密", stress: "压力", joy: "喜悦",
};
// 固定轴序：雷达图不能跟着对象键序飘，否则每次刷新形状都变
const COLLAB_DRIVE_ORDER = [
  "attachment", "curiosity", "reflection", "duty", "social",
  "fatigue", "intimacy", "stress", "joy",
];
const COLLAB_STATE = {
  ok: { cls: "ok", mark: "✓", text: "一致" },
  warn: { cls: "warn", mark: "!", text: "需要处理" },
  drift: { cls: "bad", mark: "×", text: "不一致" },
  unknown: { cls: "dim", mark: "?", text: "读不到" },
};
// 情绪 gate 的规则说明（与 core/peer.py 的 GATE_RULES 对应，只用于展示）
const COLLAB_GATE_HINTS = [
  { when: "生气", what: "不发说说 · 不换头像 · 查询降权", modes: ["angry"] },
  { when: "回避", what: "主动类动作全部禁止", modes: ["shut"] },
  { when: "害怕", what: "推掉需要外查的事", modes: ["afraid"] },
  { when: "疲惫 ≥ 70", what: "查天气 / 翻网页 / 翻译降权 70%", tired: true },
  { when: "喜悦 + 依恋高", what: "发说说加成 · 表情更密", boost: true },
];

function collabStyle() {
  return `<style>
  /* 只补概览页没有的三样东西，其余全部复用全局类 */
  .cb-hero-acts{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
  .cb-hero-acts .group-banner-btn{font-size:13.5px;padding:5px 13px}

  /* SVG：宽度交给容器，高度按 viewBox 等比。
     写死 height 会在宽容器里按 meet 缩放并水平居中，留出大片空白；
     而给 svg 自己加 max-width 又会在宽容器里居中留白——两种都会显空。
     正确做法是让**容器**限宽并居中，svg 填满容器。 */
  /* 只作用于自己画的两个大图（雷达、数据流）。
     之前写成 .cb-page svg 通吃，结果把 njSpark 那种 66×24 的小曲线也拉到
     整卡宽——线跟着放大，看着像拿马克笔描的。 */
  .cb-radar-svg,.cb-fm-svg{display:block;width:100%;height:auto}
  .cb-radar-svg{max-width:none;margin:0}
  .cb-radar-grid{fill:none;stroke:var(--accent-line);stroke-width:1}
  .cb-radar-axis{stroke:var(--accent-soft);stroke-width:1}
  /* 标签从 ink-faint 提到 ink-soft：浅色下 faint(#71807a) 在 11px 小字上偏淡 */
  .cb-radar-label{font-family:var(--v6-mono);font-size:11px;fill:var(--ink-soft)}
  .cb-radar-label.hot{fill:var(--warn);font-weight:600}

  /* 左列给定上限 340px：雷达本身是 320×300 的近方形，
     拉成全宽(560+)会变成又高又扁的一整块，右列则被撑出大片空白。 */
  .cb-mood-right > .cb-mood-kv{ padding-top:12px; border-top:1px solid var(--line-soft) }
  /* 最强 / 最平静两格：把右侧下半截填满，而不是留一大片空白 */

  .cb-items{display:grid;grid-template-columns:repeat(auto-fit,minmax(330px,1fr));gap:14px}
  .cb-item{position:relative;background:var(--panel);border-radius:var(--radius-lg);
    padding:19px 20px 17px 23px;box-shadow:var(--shadow-md);
    display:flex;flex-direction:column;gap:11px;overflow:hidden;
    transition:transform .22s var(--ease),box-shadow .22s var(--ease)}
  .cb-item:hover{transform:translateY(-1px);box-shadow:var(--shadow-lg)}
  .cb-item::before{content:"";position:absolute;left:0;top:15px;bottom:15px;width:3px;
    border-radius:3px;background:linear-gradient(180deg,var(--accent-2),var(--accent))}
  .cb-item.is-warn::before{background:linear-gradient(180deg,var(--warn),var(--warn));opacity:.85}
  .cb-item-head{display:flex;align-items:baseline;gap:9px;flex-wrap:wrap}
  .cb-item-head h3{margin:0;font-size:15.5px;font-weight:700;color:var(--ink)}
  .cb-item-head p{margin:0;font-size:13.5px;color:var(--ink-soft)}
  .cb-state{margin-left:auto;font-size:12.5px;white-space:nowrap}
  .cb-state.ok{color:var(--accent)}
  .cb-state.warn,.cb-state.bad{color:var(--warn)}
  .cb-state.dim{color:var(--ink-faint)}

  /* 归属分段：沿用 badge 的方角与描边语汇，但要做成可点的 */
  .cb-seg{display:inline-flex;border:1px solid var(--line);border-radius:999px;
    overflow:hidden;width:fit-content;background:var(--bg-soft)}
  .cb-seg button{font:inherit;font-size:13px;padding:5px 15px;color:var(--ink-soft);
    border:0;border-right:1px solid var(--line);background:transparent;
    cursor:pointer;white-space:nowrap;transition:color .16s,background .16s}
  .cb-seg button:last-child{border-right:0}
  .cb-seg button:hover:not(:disabled):not(.on){color:var(--accent);background:var(--accent-soft)}
  /* 文字色必须用 --panel：深色皮肤下 panel 是深色（配浅 accent），
     浅色皮肤下 panel 是白色（配深 accent），两套都是高对比。
     这里原本写的是 var(--bg)——而 --bg 在浅色皮肤里**没有被覆盖**，
     仍是 #070d0a，于是深绿底上写近黑字，几乎看不见。 */
  .cb-seg button.on{background:var(--accent);color:var(--panel);font-weight:600;cursor:default}
  .cb-seg button:disabled{opacity:.45;cursor:not-allowed;text-decoration:line-through}

  .cb-facts{font-size:12.5px;color:var(--ink-soft);line-height:1.85;
    padding-top:10px;border-top:1px solid var(--line-soft)}
  .cb-facts code{font-family:var(--v6-mono);font-size:11.5px;color:var(--ink)}
  .cb-issue{margin-top:2px;padding:8px 12px;border-radius:8px;background:var(--warn-soft);
    color:var(--warn);font-size:12.5px;line-height:1.6}

  /* ================================================================
     卡片三层（这是这一轮的核心改动）
       一级：有阴影、圆角 18px —— 顶部横幅 / 情绪卡 / 数据流图，"要看的东西"
       二级：只有边框、无阴影 —— 数据条 / 功能归属账页，"要扫的密度信息"
       三级：无边框无阴影 —— 一键方案 / 改动记录，"操作和留痕"
     之前所有东西都是同一种浮起卡片，视觉上分不出主次，所以显得平。
     ================================================================ */
  .cb-lv1{background:var(--panel);border-radius:var(--cb-r1);box-shadow:var(--cb-lv1)}
  .cb-lv2{background:var(--panel);border:1px solid var(--line);border-radius:var(--cb-r2)}

  /* ---- 顶部横幅（一级） ---- */
  .cb-banner{display:flex;align-items:center;gap:10px;flex-wrap:wrap;
    padding:14px 18px;margin-bottom:14px}
  .cb-banner b{font-size:15px;color:var(--ink)}
  .cb-banner .cb-banner-acts{margin-left:auto;display:flex;gap:7px;flex-wrap:wrap}
  .cb-banner-btn{font:inherit;font-size:12.5px;padding:5px 13px;border-radius:999px;
    border:1px solid var(--line);background:transparent;color:var(--ink-soft);cursor:pointer;
    transition:border-color .16s,color .16s}
  .cb-banner-btn:hover{border-color:var(--accent);color:var(--accent)}

  /* ---- 数据条（二级）：一格一格 + 右侧柱状图，共用一个容器 ---- */
  .cb-data{display:flex;overflow:hidden}
  .cb-data .cb-d{flex:1;padding:14px 16px;border-right:1px solid var(--line-soft);
    display:flex;flex-direction:column;gap:1px;min-width:0}
  .cb-data .cb-d:last-child{border-right:0}
  .cb-data .cb-d b{font-family:Georgia,serif;font-size:23px;font-weight:700;line-height:1.1;
    color:var(--ink);font-variant-numeric:tabular-nums}
  .cb-data .cb-d span{font-size:12px;color:var(--ink-soft);white-space:nowrap;
    overflow:hidden;text-overflow:ellipsis}
  .cb-data .cb-plot{flex:0 0 200px;padding:12px 16px;border-left:1px solid var(--line-soft);
    display:flex;flex-direction:column;gap:6px}
  .cb-plot-head{display:flex;align-items:baseline;gap:6px;font-size:11.5px;color:var(--ink-faint)}
  .cb-plot-head b{font-size:12px;color:var(--ink-soft);font-weight:600}
  .cb-plot-head span{margin-left:auto;font-family:var(--v6-mono)}
  .cb-bars i{flex:1;border-radius:3px 3px 1px 1px;background:var(--line);min-height:2px;
    transition:height .3s var(--ease)}
  .cb-bars i.on{background:linear-gradient(180deg,var(--cb-fish),var(--cb-fish-line))}

  /* ---- 情绪卡（一级）：一个容器 + 中间一道分隔线 ---- */
  .cb-mood{display:grid;grid-template-columns:minmax(0,320px) minmax(0,1fr);
    overflow:hidden}
  .cb-mood-left{padding:8px;display:flex;align-items:center;justify-content:center;
    border-right:1px solid var(--line-soft);background:var(--bg-soft)}
  .cb-mood-right{padding:18px 20px;display:flex;flex-direction:column;gap:11px;
    justify-content:space-between}
  .cb-mood-kv{display:flex;flex-direction:column;gap:2px;padding-top:10px;
    border-top:1px solid var(--line-soft)}
  .cb-mood-right > .cb-mood-kv:first-of-type{border-top:0;padding-top:0}
  .cb-mood-kv .k{font-size:11.5px;color:var(--ink-faint);letter-spacing:.04em}
  .cb-mood-kv .v{font-size:13px;color:var(--ink);line-height:1.55}
  .cb-mood-mini{display:grid;grid-template-columns:1fr 1fr;gap:10px;padding-top:10px;
    border-top:1px solid var(--line-soft)}
  .cb-mood-mini > div{display:flex;flex-direction:column;gap:2px}
  .cb-mood-mini .k{font-size:11.5px;color:var(--ink-faint)}
  .cb-mood-mini b{font-size:15px;color:var(--ink);font-weight:600}

  /* ---- 功能归属（二级）：账页式，行分隔 + 左侧色条 ---- */
  .cb-bl-row:hover{background:var(--accent-soft)}

  /* ---- 一键方案（三级）：无阴影，只描边 ---- */
  .cb-presets{display:flex;gap:8px;flex-wrap:wrap}
  .cb-preset{flex:1;min-width:150px;text-align:left;font:inherit;color:inherit;cursor:pointer;
    background:transparent;border:1px solid var(--line);border-radius:10px;padding:10px 13px;
    transition:border-color .16s,background .16s}
  .cb-preset:hover{border-color:var(--accent)}
  .cb-preset.is-current{border-color:var(--accent);background:var(--accent-soft)}
  .cb-preset b{display:block;font-size:13px;margin-bottom:2px;color:var(--ink)}
  .cb-preset.is-current b{color:var(--accent)}
  .cb-preset span{font-size:11.5px;color:var(--ink-faint);line-height:1.45}

  /* 数据流：做成卡片，和上面的表格区块区分开 */
  .cb-flows{display:grid;grid-template-columns:repeat(auto-fit,minmax(232px,1fr));gap:12px}
  .cb-flow-card{position:relative;background:var(--panel);border-radius:var(--radius-lg);
    box-shadow:var(--shadow-md);padding:15px 18px 15px 21px;
    display:flex;flex-direction:column;gap:7px;overflow:hidden}
  .cb-flow-card::before{content:"";position:absolute;left:0;top:13px;bottom:13px;width:3px;
    border-radius:3px;background:linear-gradient(180deg,var(--accent-2),var(--accent))}
  .cb-flow-card.is-off::before{background:var(--line)}
  .cb-flow-top{display:flex;align-items:baseline;gap:9px}
  .cb-flow-name{font-size:14px;color:var(--ink);font-weight:600}
  .cb-flow-name i{font-style:normal;color:var(--ink-faint);margin:0 6px;font-size:12px}
  .cb-flow-badge{margin-left:auto;font-size:11.5px;padding:1px 8px;border-radius:999px;white-space:nowrap}
  .cb-flow-badge.ok{color:var(--accent);background:var(--accent-soft)}
  .cb-flow-badge.off{color:var(--ink-faint);border:1px solid var(--line)}
  .cb-flow-note{font-size:12px;color:var(--ink-soft);line-height:1.6}

  .cb-mini{font:inherit;font-size:12.5px;padding:3px 11px;border-radius:999px;cursor:pointer;
    border:1px solid var(--line);background:transparent;color:var(--ink-soft);
    transition:color .16s,border-color .16s;white-space:nowrap}
  .cb-mini:hover{color:var(--accent);border-color:var(--accent)}
  .cb-mini:disabled{opacity:.45;cursor:default}

  .cb-tip{font-size:13px;color:var(--ink-soft);line-height:1.75;margin-top:10px}

  /* 改动记录：按天分组的时间轴（借记忆时间轴那套） */
  .cb-tl-group{margin-bottom:20px}
  .cb-tl-date{display:flex;align-items:baseline;gap:10px;padding-bottom:8px;
    border-bottom:1px solid var(--line);margin-bottom:10px}
  .cb-tl-date b{font-size:14px;font-weight:650;color:var(--ink)}
  .cb-tl-date span{font-size:11.5px;color:var(--ink-faint)}
  .cb-ev{position:relative;background:var(--panel);border:1px solid var(--line);
    border-radius:10px;padding:10px 14px 11px;margin-bottom:8px;
    display:flex;flex-direction:column;gap:5px;transition:border-color .16s}
  .cb-ev:hover{border-color:var(--accent-line)}
  .cb-ev:last-child{margin-bottom:0}
  .cb-ev-head{display:flex;align-items:center;gap:8px}
  .cb-ev-dot{width:6px;height:6px;border-radius:50%;background:var(--accent);flex:0 0 6px}
  .cb-ev-time{font-family:var(--v6-mono);font-size:11.5px;color:var(--ink-faint)}
  .cb-ev-head .cb-mini{margin-left:auto}
  .cb-ev p{margin:0;font-size:12.5px;color:var(--ink-soft);line-height:1.6}

  /* ================================================================
     双色系统：鱼的心 = 冷色，从绫开始 = 暖色。
     整页靠这两个色区分"这块归谁"，比清一色墨绿好认得多。
     浅色皮肤下用深一点的，深色皮肤下用亮一点的——同一套变量名，两处定义。
     ================================================================ */
  .cb-page{
    --cb-fish:#3f7fa0; --cb-fish-soft:rgba(63,127,160,.12); --cb-fish-line:rgba(63,127,160,.42);
    --cb-cl:#96702c;   --cb-cl-soft:rgba(150,112,44,.12);   --cb-cl-line:rgba(150,112,44,.42);
    /* 一级卡片（横幅/情绪/数据流）的阴影与圆角。三层的尺寸都在这里统一管 */
    --cb-lv1:0 1px 2px rgba(35,43,38,.04), 0 12px 28px -20px rgba(35,43,38,.22);
    --cb-r1:18px; --cb-r2:12px;
  }
  html[data-skin="night"] .cb-page{
    --cb-fish:#7fb3d0; --cb-fish-soft:rgba(127,179,208,.15); --cb-fish-line:rgba(127,179,208,.45);
    --cb-cl:#d2a968;   --cb-cl-soft:rgba(210,169,104,.15);   --cb-cl-line:rgba(210,169,104,.45);
    --cb-lv1:0 2px 6px rgba(0,0,0,.32), 0 20px 40px -28px rgba(0,0,0,.85);
  }

  /* 归属卡片左侧竖条按归属方上色 */
  .cb-item.is-fish::before{background:linear-gradient(180deg,var(--cb-fish),var(--cb-fish))}
  .cb-item.is-cl::before{background:linear-gradient(180deg,var(--cb-cl),var(--cb-cl))}
  .cb-item.is-fish .cb-item-head h3{color:var(--cb-fish)}
  .cb-item.is-cl .cb-item-head h3{color:var(--cb-cl)}

  /* 归属分段选中态也跟归属方走 */
  .cb-seg button.on.fish{background:var(--cb-fish);color:var(--panel);box-shadow:none}
  .cb-seg button.on.cl{background:var(--cb-cl);color:var(--panel);box-shadow:none}

  /* 雷达图数据用鱼色（这是它的数据）。
     fill 千万别省：SVG polygon 的默认填充是黑色，上一轮 CSS 去重把这条
     砍成只剩 stroke，中间就糊成一片黑。 */
  .cb-radar-data{fill:var(--cb-fish-soft);stroke:var(--cb-fish);stroke-width:2;stroke-linejoin:round}
  .cb-radar-dot{fill:var(--cb-fish)}
  .cb-mood-title{color:var(--cb-fish)}

  /* ---------------- 数据流图 ---------------- */
  /* 外观（底色/圆角/阴影）由 .cb-lv1 提供，这里只管内边距和宽度 */
  .cb-fm-wrap{padding:16px 12px 12px;overflow:hidden;max-width:720px;margin:0 auto}
  .cb-fm-node rect{fill:var(--panel);stroke-width:1.6;rx:11}
  .cb-fm-node.fish rect{stroke:var(--cb-fish);fill:var(--cb-fish-soft)}
  .cb-fm-node.cl rect{stroke:var(--cb-cl);fill:var(--cb-cl-soft)}
  .cb-fm-node text{font-size:13px;fill:var(--ink);font-weight:600;
    font-family:"Microsoft YaHei UI","PingFang SC",system-ui,sans-serif}
  .cb-fm-node.mute rect{stroke:var(--line);fill:var(--bg-soft)}
  .cb-fm-node.mute text{fill:var(--ink-faint);font-weight:400}
  .cb-fm-wire{fill:none;stroke-width:1.9}
  .cb-fm-wire.fish{stroke:var(--cb-fish)}
  .cb-fm-wire.cl{stroke:var(--cb-cl)}
  .cb-fm-wire.off{stroke:var(--ink-faint);stroke-dasharray:5 6;opacity:.55}
  .cb-fm-label{font-size:11px;fill:var(--ink-soft);
    font-family:"Cascadia Mono",Consolas,monospace}
  #cb-ar-fish{fill:var(--cb-fish)}
  #cb-ar-cl{fill:var(--cb-cl)}
  #cb-ar-off{fill:var(--ink-faint)}
  .cb-fm-empty{padding:22px 8px;text-align:center;color:var(--ink-soft);font-size:13px}

  /* ---------------- 7 天柱状图 ---------------- */
  .cb-bars-card{background:var(--panel);border-radius:var(--radius-lg);box-shadow:var(--shadow-md);
    padding:16px 18px;display:flex;flex-direction:column;gap:10px}
  .cb-bars-head{display:flex;align-items:baseline;gap:8px}
  .cb-bars-head b{font-size:13.5px;color:var(--ink);font-weight:600}
  .cb-bars-head span{font-size:11.5px;color:var(--ink-faint);margin-left:auto}
  /* 七根柱 + 七组日期，柱身太细会退化成一条线。
     无数据的天也给个可见的底色块，别让人以为图坏了。 */
  .cb-bars{display:flex;align-items:flex-end;gap:5px;height:56px}
  .cb-bars i{flex:1;border-radius:3px 3px 2px 2px;background:var(--line-soft);
    min-height:7px;transition:height .3s var(--ease)}
  .cb-bars i.on{background:linear-gradient(180deg,var(--cb-fish),var(--cb-fish-line))}
  .cb-bars-x{display:flex;gap:5px}
  .cb-bars-x span{flex:1;text-align:center;font-size:9.5px;color:var(--ink-faint);
    font-family:var(--v6-mono)}
  /* 非运行中的插件卡改成"换底色+弱化竖条"，不用整体 opacity：
     opacity 会在浅色皮肤下把文字一起压淡，本来就看不清的还会更看不清。 */
  .cb-item.is-mute{background:var(--bg-soft);box-shadow:none;border:1px solid var(--line)}
  .cb-item.is-mute::before{background:var(--ink-faint);opacity:.45}
  .cb-item.is-mute h3{color:var(--ink-soft)}
  /* 有问题的卡片竖条仍然给警示色：归属色是"背景信息"，问题是要先看见的 */
  .cb-item.is-fish.is-warn::before,
  .cb-item.is-cl.is-warn::before{background:var(--warn)}
  .cb-count{font-size:12.5px;color:var(--ink-faint);font-weight:400;margin-left:4px}

  /* ================================================================
     四视图共用组件
     ================================================================ */
  .cb-switch-row{display:flex;align-items:center;gap:14px;flex-wrap:wrap;margin-bottom:20px}
  .cb-switch-hint{font-size:12.5px;color:var(--ink-faint)}
  .cb-switch{display:flex;gap:6px;flex-wrap:wrap;padding:5px;background:var(--panel);
    border:1px solid var(--line);border-radius:999px;width:fit-content}
  .cb-switch button{font:inherit;font-size:13px;padding:6px 16px;border-radius:999px;
    border:0;background:transparent;color:var(--ink-soft);cursor:pointer;transition:.16s}
  .cb-switch button:hover{color:var(--accent)}
  .cb-switch button.on{background:var(--accent);color:var(--panel);font-weight:600}

  .cb-bar{display:flex;align-items:center;gap:10px;flex-wrap:wrap;background:var(--panel);
    border:1px solid var(--line);border-radius:var(--radius);padding:13px 16px}
  .cb-bar b{font-size:15px;color:var(--ink)}
  .cb-dot{width:8px;height:8px;border-radius:50%;background:var(--ink-faint);flex:0 0 8px}
  .cb-dot.ok{background:var(--accent);box-shadow:0 0 0 3px var(--accent-soft)}
  .cb-mono-inline{font-family:var(--v6-mono);font-size:11.5px;color:var(--ink-faint)}
  .cb-bar-act{margin-left:auto;display:flex;gap:7px;align-items:center}

  .cb-sum{display:flex;background:var(--panel);border:1px solid var(--line);
    border-radius:var(--radius);overflow:hidden;margin-top:12px}
  .cb-sum > div{flex:1;padding:13px 16px;border-right:1px solid var(--line-soft);
    display:flex;flex-direction:column;gap:2px;min-width:0}
  .cb-sum > div:last-child{border-right:0}
  .cb-sum .n{font-family:Georgia,serif;font-size:24px;font-weight:700;line-height:1.1;
    color:var(--ink);font-style:normal;font-variant-numeric:tabular-nums}
  .cb-sum .n.ok{color:var(--accent)}
  .cb-sum .n.warn{color:var(--warn)}
  .cb-sum .n em{font-size:13px;font-style:normal;color:var(--ink-faint);font-weight:400}
  .cb-sum span{font-size:12.5px;color:var(--ink-soft)}

  /* 账表 */
  table.cb-ledger{width:100%;border-collapse:collapse;background:var(--panel);
    border:1px solid var(--line);border-radius:var(--radius);overflow:hidden}
  table.cb-ledger th{text-align:left;font-size:12px;font-weight:600;letter-spacing:.08em;
    color:var(--ink-faint);background:var(--bg-soft);padding:10px 14px;
    border-bottom:1px solid var(--line)}
  table.cb-ledger td{padding:12px 14px;border-bottom:1px solid var(--line-soft);
    vertical-align:top;font-size:13.5px;color:var(--ink-soft)}
  table.cb-ledger tr:last-child td{border-bottom:0}
  table.cb-ledger tbody tr:hover td{background:var(--accent-soft)}
  .cb-lg-name{font-size:14px;font-weight:600;color:var(--ink)}
  .cb-lg-desc{font-size:12px;color:var(--ink-faint);margin-top:2px}
  .cb-lg-ev{font-size:12px;line-height:1.8;color:var(--ink-soft)}
  .cb-lg-issue{margin-top:5px;padding:6px 9px;border-radius:6px;font-size:12px;
    background:var(--warn-soft);color:var(--warn);line-height:1.55}

  /* 一行式情绪条 */
  .cb-line{display:flex;align-items:baseline;gap:14px;flex-wrap:wrap;
    background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);
    padding:14px 16px;font-size:13px;color:var(--ink-soft)}
  .cb-line b{font-family:Georgia,serif;font-size:21px;font-weight:700;color:var(--cb-fish)}

  /* 通道小格子 */
  .cb-ch{display:grid;grid-template-columns:repeat(auto-fit,minmax(148px,1fr));
    background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);
    overflow:hidden}
  .cb-ch > div{padding:12px 16px;border-right:1px solid var(--line-soft);
    display:flex;flex-direction:column;gap:2px}
  .cb-ch > div:last-child{border-right:0}
  .cb-ch .t{font-size:13px;color:var(--ink)}
  .cb-ch .s{font-size:12px}
  .cb-ch .s.on{color:var(--accent)}
  .cb-ch .s.off{color:var(--ink-faint)}

  /* 双栏交接 */
  .cb-split{display:grid;grid-template-columns:1fr 1fr;gap:14px}
  .cb-col{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);
    padding:4px 0 10px;overflow:hidden}
  .cb-col.fish{border-left:3px solid var(--cb-fish)}
  .cb-col.cl{border-left:3px solid var(--cb-cl)}
  .cb-col-head{display:flex;align-items:center;gap:8px;padding:12px 16px 10px;
    font-size:13.5px;font-weight:700;color:var(--ink);border-bottom:1px solid var(--line-soft)}
  .cb-col.fish .cb-col-head{color:var(--cb-fish)}
  .cb-col.cl .cb-col-head{color:var(--cb-cl)}
  .cb-col-head em{margin-left:auto;font-style:normal;font-size:12px;font-weight:400;
    color:var(--ink-faint)}
  .cb-dot-mark{width:7px;height:7px;border-radius:50%;background:currentColor;flex:0 0 7px}
  .cb-duty{padding:12px 16px;border-bottom:1px solid var(--line-soft)}
  .cb-duty:last-child{border-bottom:0}
  .cb-duty-head{display:flex;align-items:baseline;gap:8px}
  .cb-duty-head b{font-size:14px;color:var(--ink)}
  .cb-duty-desc{font-size:12px;color:var(--ink-faint);margin:2px 0 8px}
  .cb-duty.is-warn{background:var(--warn-soft)}

  /* 协作诊断 */
  .cb-diag-row{background:var(--panel);border:1px solid var(--line);
    border-left:3px solid var(--line);border-radius:var(--radius);
    padding:13px 16px;margin-bottom:9px}
  .cb-diag-row.is-high{border-left-color:var(--warn)}
  .cb-diag-top{display:flex;align-items:baseline;gap:9px;flex-wrap:wrap}
  .cb-diag-top b{font-size:14px;color:var(--ink)}
  .cb-diag-text{font-size:13px;color:var(--ink-soft);margin-top:5px;line-height:1.7}
  .cb-diag-key{font-family:var(--v6-mono);font-size:11.5px;color:var(--ink-faint);margin-top:6px}
  .cb-diag-ok{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);
    padding:16px;font-size:13px;color:var(--ink-soft)}

  /* 融合版：账页行（比表格松，比卡片紧） */
  .cb-bl{display:flex;flex-direction:column;gap:0;background:var(--panel);
    border:1px solid var(--line);border-radius:var(--radius);overflow:hidden}
  .cb-bl-row{display:grid;grid-template-columns:minmax(0,300px) minmax(0,1fr);
    gap:16px;padding:14px 16px;border-bottom:1px solid var(--line-soft);
    border-left:3px solid transparent}
  .cb-bl-row:last-child{border-bottom:0}
  .cb-bl-row.fish{border-left-color:var(--cb-fish)}
  .cb-bl-row.cl{border-left-color:var(--cb-cl)}
  .cb-bl-row.is-warn{background:var(--warn-soft)}
  .cb-bl-title{font-size:14px;font-weight:600;color:var(--ink);margin-bottom:8px}
  .cb-bl-title span{font-weight:400;font-size:12px;color:var(--ink-faint);margin-left:8px}
  .cb-bl-side{display:flex;flex-direction:column;gap:5px;justify-content:center}
  .cb-bl-facts{font-size:12px;color:var(--ink-soft);line-height:1.7}

  .cb-seg.compact button{font-size:11.5px;padding:3px 11px}

  @media(max-width:760px){
    .cb-bl-row{grid-template-columns:1fr;gap:9px}
    .cb-split{grid-template-columns:1fr}
    .cb-sum{flex-wrap:wrap}
    .cb-sum > div{flex:1 0 50%;border-bottom:1px solid var(--line-soft)}
    .cb-switch{width:100%;justify-content:center}
  }

  /* ----------------------------------------------------------------
     浅色皮肤专享补强。
     从绫的浅色主题里 --line 是 rgba(35,43,38,.085)、--shadow-md 也很淡，
     而卡片底色是纯白、页面底色是 #f8f6f0 —— 两者差得太少，
     白卡片压在米白背景上等于没有边界，元信息文字也发虚。
     这里只补边界和次级文字的对比，不动色相，也不影响深色皮肤。
     全部限定在 .cb-page 内，避免污染其他页面。
     ---------------------------------------------------------------- */
  html[data-skin="day"] .cb-page .cb-item,
  html[data-skin="day"] .cb-page .cb-flow-card,
  html[data-skin="day"] .cb-page .cb-preset,
  html[data-skin="day"] .cb-page .cb-mood-left,
  html[data-skin="day"] .cb-page .cb-mood-right,
  html[data-skin="day"] .cb-page .stat{
    border: 1px solid rgba(35, 43, 38, .13);
  }
  html[data-skin="day"] .cb-page .cb-preset.is-current{
    border-color: var(--accent);
    box-shadow: var(--shadow-md), inset 0 0 0 1px var(--accent);
  }
  html[data-skin="day"] .cb-page .cb-item.is-mute{
    background: #f1ede2;
    border-color: rgba(35, 43, 38, .10);
  }
  html[data-skin="day"] .cb-page .cb-seg{
    border-color: rgba(35, 43, 38, .18);
    background: #f4f0e6;
  }
  html[data-skin="day"] .cb-page .cb-flow-badge.off,
  html[data-skin="day"] .cb-page .badge,
  html[data-skin="day"] .cb-page .cb-mini{
    border-color: rgba(35, 43, 38, .20);
  }
  html[data-skin="day"] .cb-page .chip{
    border: 1px solid rgba(35, 43, 38, .12);
  }
  /* 浅色下「让位」胶囊用暖金，跟正文的墨绿拉开 */
  html[data-skin="day"] .cb-page .chip.off{
    color: #8a6620;
    border-color: rgba(154, 117, 48, .38);
    background: rgba(154, 117, 48, .09);
  }
  html[data-skin="day"] .cb-page .cb-facts{
    color: #4a554e;
  }
  html[data-skin="day"] .cb-page .cb-tip,
  html[data-skin="day"] .cb-page .cb-flow-note{
    color: #4a554e;
  }
  html[data-skin="day"] .cb-page .group-banner{
    border-color: rgba(35, 43, 38, .13);
  }
  /* theme-v6.css 里有一条 :root[data-ui=night] .stat .num{color:var(--v6-cream)}，
     而 --v6-cream 是 #f6f0e4 米白、两套皮肤都没覆盖它。深色底上没问题，
     浅色皮肤下卡片是纯白，米白数字等于隐形——本机四个大数字看不清就是这个。
     皮肤文件已经修了，这里再兜一层，免得换皮/重装时又退回去。 */
  html[data-skin="day"] .cb-page .stat .num{
    color: var(--ink);
    text-shadow: none;
  }

  /* ---------------- 生活插件子页（开发中）的页头 ---------------- */
  .cb-dev-hero{display:flex;flex-direction:column;gap:9px;padding:20px 22px;margin-bottom:18px;
    background:var(--panel);border:1px solid var(--line);border-left:3px solid var(--cb-cl);
    border-radius:var(--cb-r1);box-shadow:var(--cb-lv1)}
  .cb-dev-hero h1{margin:0;font-size:19px;font-weight:700;letter-spacing:.02em;color:var(--ink)}
  .cb-dev-hero p{margin:0;font-size:13px;line-height:1.75;color:var(--ink-soft)}
  .cb-dev-tag{display:inline-flex;align-items:center;gap:6px;align-self:flex-start;
    padding:3px 11px;border-radius:999px;font-size:11.5px;font-weight:600;letter-spacing:.06em;
    color:var(--cb-cl);background:var(--cb-cl-soft);border:1px solid var(--cb-cl-line)}
  .cb-dev-tag i{width:6px;height:6px;border-radius:50%;background:currentColor;font-style:normal}

  @media(max-width:820px){
    .cb-mood{grid-template-columns:1fr}
    .cb-items{grid-template-columns:1fr}
    .cb-state{margin-left:0}
  }
  </style>`;
}

/* ================================================================
   四视图的公共件
   （这一段曾被一次错误的 CSS 去重脚本整段删掉——当时用 "/* 九维雷达"
    当区间终点，而那个注释在 collabRadar 前面，区间把这里的 JS 也包进去了。
    重建时改成用 </style>`; } 之后定位，别再犯。）
   ================================================================ */
const COLLAB_MODES = [
  { key: "blend", label: "融合版", hint: "账页骨架 + 双色 + 手账视觉" },
  { key: "ledger", label: "分工账页", hint: "表格逐行核对，密度最高" },
  { key: "split", label: "双栏交接", hint: "左右分栏看谁管得多" },
  { key: "diag", label: "协作诊断", hint: "问题优先，排查哪段没接上" },
];
const COLLAB_MODE_STORE = "congling.collab.mode";

/* 当前视图记在内存里，localStorage 只当"尽量记住"用。
   面板跑在 iframe 里，存储可能被策略拦掉（setItem 抛 SecurityError）；
   原来只用 localStorage，异常被 catch 吞了，读回来永远是默认值，
   表现就是"点了切换没反应"。 */
let collabModeMemo = "";

function collabMode() {
  if (collabModeMemo) return collabModeMemo;
  try {
    const key = localStorage.getItem(COLLAB_MODE_STORE);
    if (key && COLLAB_MODES.some((m) => m.key === key)) {
      collabModeMemo = key;
      return key;
    }
  } catch (err) {}
  return "blend";
}

function collabSwitch(key) {
  if (!key) return;
  collabModeMemo = key;
  try {
    localStorage.setItem(COLLAB_MODE_STORE, key);
  } catch (err) {}
  renderCollab();
}

function collabSwitcher(mode) {
  return `<div class="cb-switch-row"><div class="cb-switch">
    ${COLLAB_MODES.map(
      (m) => `<button type="button" data-cb-mode="${m.key}"
        onclick="collabSwitch('${m.key}')"
        class="${m.key === mode ? "on" : ""}" title="${esc(m.hint)}">${esc(m.label)}</button>`
    ).join("")}
  </div><span class="cb-switch-hint">四种排法，选一个顺手的；选择会记住</span></div>`;
}

/* 归属方向 → 色调 class（鱼=冷、从绫=暖） */
function collabTone(v) {
  return v === "fish" ? " fish" : v === "congling" ? " cl" : "";
}

function collabStateBadge(state) {
  const st = COLLAB_STATE[state] || COLLAB_STATE.unknown;
  return `<span class="cb-state ${st.cls}">${st.mark} ${st.text}</span>`;
}

/* 归属分段按钮（各视图共用，事件由 bindCollabEvents 统一绑） */
function collabSeg(row, compact) {
  const disabled = new Set(row.disabled || []);
  return `<div class="cb-seg${compact ? " compact" : ""}">${(row.segments || [])
    .map((seg) => {
      const on = seg.value === row.authority;
      const no = disabled.has(seg.value);
      const off = no || row.editable === false;
      return `<button type="button"
        data-cb-key="${esc(row.key)}" data-cb-value="${esc(seg.value)}"
        data-cb-label="${esc(seg.label)}"
        class="${on ? "on" + collabTone(seg.value) : ""}"
        ${off && !on ? "disabled" : ""}
        ${no ? 'title="鱼的心不提供这项能力"' : on ? 'title="当前就归它"' : ""}
      >${esc(seg.label)}</button>`;
    })
    .join("")}</div>`;
}

/* 九维雷达：纯内联 SVG。
   注意 fill/stroke 作为 presentation attribute **不认 var()**，
   必须落到上面的 CSS 类里，否则整张图没颜色（而且不报错）。 */
function collabRadar(drives) {
  const src = drives || {};
  const keys = COLLAB_DRIVE_ORDER.filter((k) => k in src);
  if (keys.length < 3) {
    return `<div class="empty" style="box-shadow:none;background:none">读不到九维</div>`;
  }
  const cx = 160, cy = 148, R = 100, n = keys.length;
  const pt = (i, r) => {
    const a = -Math.PI / 2 + (i * 2 * Math.PI) / n;
    return [cx + r * Math.cos(a), cy + r * Math.sin(a)];
  };
  const poly = (f) => keys.map((_, i) => pt(i, R * f).join(",")).join(" ");

  const grid = [0.34, 0.67, 1]
    .map((f) => `<polygon class="cb-radar-grid" points="${poly(f)}"/>`)
    .join("");
  const axes = keys
    .map((_, i) => {
      const [x, y] = pt(i, R);
      return `<line class="cb-radar-axis" x1="${cx}" y1="${cy}" x2="${x}" y2="${y}"/>`;
    })
    .join("");
  const dataPts = keys
    .map((k, i) => pt(i, (R * Math.max(0, Math.min(100, Number(src[k]) || 0))) / 100).join(","))
    .join(" ");
  const dots = keys
    .map((k, i) => {
      const [x, y] = pt(i, (R * Math.max(0, Math.min(100, Number(src[k]) || 0))) / 100);
      return `<circle class="cb-radar-dot" cx="${x}" cy="${y}" r="2.6"/>`;
    })
    .join("");
  const labels = keys
    .map((k, i) => {
      const [x, y] = pt(i, R + 22);
      const anchor = Math.abs(x - cx) < 6 ? "middle" : x > cx ? "start" : "end";
      const v = Math.round(Number(src[k]) || 0);
      const hot = (k === "fatigue" || k === "stress") && v >= 65;
      return `<text class="cb-radar-label${hot ? " hot" : ""}" x="${x}" y="${y}"
        text-anchor="${anchor}" dominant-baseline="middle">${esc(COLLAB_DRIVE_CN[k] || k)} ${v}</text>`;
    })
    .join("");

  // 不能写死 height：viewBox 比例和容器宽不一致时，SVG 会按 meet 缩放并水平居中，
  // 左右留出大片空白（本机在 700px 宽下每边近 200px）。交给 CSS 的 height:auto 算。
  return `<svg class="cb-radar-svg" viewBox="0 0 320 300" role="img" aria-label="九维情绪">
    ${grid}${axes}
    <polygon class="cb-radar-data" points="${dataPts}"/>
    ${dots}${labels}
  </svg>`;
}

function collabSegments(row) {
  const disabled = new Set(row.disabled || []);
  return `<div class="cb-seg">${(row.segments || [])
    .map((seg) => {
      const on = seg.value === row.authority;
      const no = disabled.has(seg.value);
      const off = no || row.editable === false;
      const tone = seg.value === "fish" ? "fish" : seg.value === "congling" ? "cl" : "";
      return `<button type="button"
        data-cb-key="${esc(row.key)}" data-cb-value="${esc(seg.value)}"
        data-cb-label="${esc(seg.label)}"
        class="${on ? "on " + tone : ""}"
        ${off && !on ? "disabled" : ""}
        ${no ? 'title="鱼的心不提供这项能力"' : on ? 'title="当前就归它"' : ""}
      >${esc(seg.label)}</button>`;
    })
    .join("")}</div>`;
}

/* 数据流图：左「鱼的心 · 情绪」，右「从绫」的若干落点。
   正向流用鱼色（情绪是源头），反向流（记忆→情绪）用从绫色。
   断的那条画虚线并变灰，一眼能看出是哪一段没接上。 */
function collabFlowMap(flows) {
  const list = flows || [];
  if (!list.length) {
    return `<div class="cb-fm-empty">还没有可展示的通道</div>`;
  }
  const fwd = list.filter((f) => f.from === "情绪");
  const back = list.filter((f) => f.from !== "情绪");

  const W = 560;
  const H = back.length ? 380 : 330;
  const nodeH = 44;
  const leftX = 34, leftW = 132;
  const rightX = 392, rightW = 138;
  const leftCY = 176;
  const topY = 32;
  const gapY = fwd.length > 1 ? (250 - topY) / (fwd.length - 1) : 0;

  const node = (x, y, w, label, cls) => `
    <g class="cb-fm-node ${cls}">
      <rect x="${x}" y="${y - nodeH / 2}" width="${w}" height="${nodeH}" rx="11"/>
      <text x="${x + w / 2}" y="${y}" text-anchor="middle" dominant-baseline="middle">${esc(label)}</text>
    </g>`;

  let svg = `
    <defs>
      <marker id="cb-ar-fish" viewBox="0 0 10 10" refX="9" refY="5"
        markerWidth="7" markerHeight="7" orient="auto-start-reverse">
        <path d="M0,0 L10,5 L0,10 z"/>
      </marker>
      <marker id="cb-ar-cl" viewBox="0 0 10 10" refX="9" refY="5"
        markerWidth="7" markerHeight="7" orient="auto-start-reverse">
        <path d="M0,0 L10,5 L0,10 z"/>
      </marker>
      <marker id="cb-ar-off" viewBox="0 0 10 10" refX="9" refY="5"
        markerWidth="7" markerHeight="7" orient="auto-start-reverse">
        <path d="M0,0 L10,5 L0,10 z"/>
      </marker>
    </defs>`;

  // 左节点：情绪
  svg += node(leftX, leftCY, leftW, "情绪", "fish");

  // 右节点 + 正向连线
  fwd.forEach((f, i) => {
    const y = topY + i * gapY;
    const cls = f.ok ? "fish" : "off";
    const marker = f.ok ? "url(#cb-ar-fish)" : "url(#cb-ar-off)";
    const x1 = leftX + leftW + 6, y1 = leftCY;
    const x2 = rightX - 6, y2 = y;
    const cx1 = x1 + 90, cx2 = x2 - 90;
    svg += `<path class="cb-fm-wire ${cls}" d="M${x1},${y1} C${cx1},${y1} ${cx2},${y2} ${x2},${y2}"
      marker-end="${marker}"/>`;
    svg += node(rightX, y, rightW, f.to, f.ok ? "cl" : "mute");
    // 通道说明挂在曲线中点附近
    const midX = (x1 + x2) / 2, midY = (y1 + y2) / 2 - 7;
    svg += `<text class="cb-fm-label" x="${midX}" y="${midY}" text-anchor="middle">${esc(
      f.note || ""
    )}</text>`;
  });

  // 反向流：记忆 → 情绪
  back.forEach((f, i) => {
    const y = 320 + i * 52;
    const cls = f.ok ? "cl" : "off";
    const marker = f.ok ? "url(#cb-ar-cl)" : "url(#cb-ar-off)";
    const x1 = rightX - 6, y1 = y;
    const x2 = leftX + leftW + 6, y2 = leftCY + 26;
    const cx1 = x1 - 100, cx2 = x2 + 100;
    svg += `<path class="cb-fm-wire ${cls}" d="M${x1},${y1} C${cx1},${y1} ${cx2},${y2} ${x2},${y2}"
      marker-end="${marker}"/>`;
    svg += node(rightX, y, rightW, f.from, f.ok ? "cl" : "mute");
    svg += `<text class="cb-fm-label" x="${(x1 + x2) / 2}" y="${(y1 + y2) / 2 + 16}"
      text-anchor="middle">${esc(f.note || "")}</text>`;
  });

  return `<svg class="cb-fm-svg" viewBox="0 0 ${W} ${H}" role="img"
    aria-label="情绪与记忆的数据流">${svg}</svg>`;
}

/* 只要 SVG；卡片外壳由调用方给（融合版用 .cb-lv1 .cb-fm-wrap） */
function collabFlowMapInner(flows) {
  return collabFlowMap(flows);
}

/* 最近 7 天开口次数：数据条右侧那一小块，不用单独成卡 */
function collabDailyBars(daily) {
  const list = daily || [];
  if (!list.length) return "";
  const max = Math.max(1, ...list.map((d) => Number(d.count) || 0));
  const total = list.reduce((sum, d) => sum + (Number(d.count) || 0), 0);
  return `<div class="cb-plot">
    <div class="cb-plot-head"><b>7 天开口</b><span>${total} 次</span></div>
    <div class="cb-bars">${list
      .map((d) => {
        const c = Number(d.count) || 0;
        const h = c ? Math.max(8, (c / max) * 100) : 3;
        return `<i class="${c ? "on" : ""}" style="height:${h}%" title="${esc(d.day)} · ${c} 次"></i>`;
      })
      .join("")}</div>
    <div class="cb-bars-x">${list
      .map((d) => `<span>${esc(String(d.day || "").slice(-2))}</span>`)
      .join("")}</div>
  </div>`;
}

/* ---------------- 视图 1：分工账页 ---------------- */
function collabViewLedger(data) {
  const peer = data.peer || {};
  const items = data.items || [];
  const flows = data.flows || [];
  const issues = data.issues || [];
  const stats = data.stats || {};
  const presets = data.presets || [];
  const snapshots = data.snapshots || [];
  const peerOk = !!peer.present;
  const okCount = items.filter((i) => i.state === "ok").length;
  const flowOk = flows.filter((f) => f.ok).length;

  const authorityMap = {};
  items.forEach((it) => { authorityMap[it.key] = it.authority; });
  const emo = data.emotion || {};
  const emoPairs = Object.entries(emo.drives || {})
    .filter(([, v]) => typeof v === "number" && !Number.isNaN(v))
    .sort((a, b) => b[1] - a[1]);
  const emoTop = emoPairs[0];
  const emoLow = emoPairs.length > 1 ? emoPairs[emoPairs.length - 1] : null;
  const driveCn = (k) => COLLAB_DRIVE_CN[k] || k;

  const rows = items
    .map((row) => `<tr>
      <td>
        <div class="cb-lg-name">${esc(row.title)}</div>
        <div class="cb-lg-desc">${esc(row.desc)}</div>
      </td>
      <td>${collabSeg(row, true)}</td>
      <td>${collabStateBadge(row.state)}</td>
      <td class="cb-lg-ev">
        ${(row.facts || []).map((f) => `<div>${esc(f)}</div>`).join("")}
        ${(row.issues || []).map((i) => `<div class="cb-lg-issue">${esc(i.text)}</div>`).join("")}
      </td>
    </tr>`)
    .join("");

  return `
    <div class="cb-bar">
      <span class="cb-dot ${peerOk ? "ok" : ""}"></span>
      <b>${peerOk ? esc(peer.name) : "未接入对端"}</b>
      ${peerOk ? `<span class="cb-mono-inline">v${esc(peer.version || "?")}</span>` : ""}
      ${peerOk && (peer.drivers || []).length ? `<span class="chip on">情绪接口可达</span>` : ""}
      <span class="cb-bar-act">
        <button class="cb-mini" id="cb-probe">重新探测</button>
      </span>
    </div>

    <div class="cb-sum">
      <div><i class="n ok">${okCount}</i><span>分工一致</span></div>
      <div><i class="n ${items.length - okCount ? "warn" : ""}">${items.length - okCount}</i><span>待核对</span></div>
      <div><i class="n">${flowOk}<em>/${flows.length}</em></i><span>通道就绪</span></div>
      <div><i class="n">${esc(stats.memory_atoms ?? "—")}</i><span>长期记忆 · 条</span></div>
    </div>

    <h2 class="sec">功能账表</h2>
    <table class="cb-ledger">
      <thead><tr>
        <th style="width:30%">功能</th><th style="width:26%">归属</th>
        <th style="width:14%">核对</th><th>依据</th>
      </tr></thead>
      <tbody>${rows}</tbody>
    </table>
    <div class="cb-tip">归属是「意图」，核对是「实际配置对不对得上」。分两列看，才不会把"选了鱼"当成"鱼正在负责"。</div>

    <h2 class="sec">当前情绪</h2>
    <div class="cb-line">
      <b>${esc(emo.mode_cn || "—")}</b>
      <span>责怪 ${esc(Math.round(Number(emo.blame) || 0))}</span>
      ${emoTop ? `<span>${esc(driveCn(emoTop[0]))} ${esc(Math.round(emoTop[1]))} 最高</span>` : ""}
      ${emoLow ? `<span>${esc(driveCn(emoLow[0]))} ${esc(Math.round(emoLow[1]))} 最低</span>` : ""}
    </div>

    <h2 class="sec">交接通道</h2>
    <div class="cb-ch">
      ${flows
        .map(
          (f) => `<div><span class="t">${esc(f.from)} → ${esc(f.to)}</span>
            <span class="s ${f.ok ? "on" : "off"}">${esc(f.note || (f.ok ? "通" : "断"))}</span></div>`
        )
        .join("")}
    </div>

    ${presets.length ? `<h2 class="sec">一键方案</h2><div class="cb-presets">
      ${presets
        .map((pr) => {
          const same = Object.keys(pr.items || {}).every((k) => authorityMap[k] === pr.items[k]);
          return `<button class="cb-preset${same ? " is-current" : ""}" data-cb-preset="${esc(pr.key)}">
            <b>${esc(pr.label)}${same ? " · 当前" : ""}</b><span>${esc(pr.desc)}</span></button>`;
        })
        .join("")}
    </div>` : ""}

    ${collabSnapTable(snapshots)}`;
}

/* ---------------- 视图 2：双栏交接 ---------------- */
function collabViewSplit(data) {
  const peer = data.peer || {};
  const items = data.items || [];
  const presets = data.presets || [];
  const snapshots = data.snapshots || [];
  const peerOk = !!peer.present;

  const fishItems = items.filter((i) => i.authority === "fish");
  const clItems = items.filter((i) => i.authority === "congling");
  const offItems = items.filter((i) => i.authority !== "fish" && i.authority !== "congling");

  const duty = (row) => `<div class="cb-duty${row.state === "ok" ? "" : " is-warn"}">
    <div class="cb-duty-head">
      <b>${esc(row.title)}</b>
      ${row.state === "ok" ? "" : `<span class="cb-state warn">! 需处理</span>`}
    </div>
    <div class="cb-duty-desc">${esc(row.desc)}</div>
    ${collabSeg(row, true)}
    ${(row.issues || []).map((i) => `<div class="cb-lg-issue">${esc(i.text)}</div>`).join("")}
  </div>`;

  const col = (title, list, side) => `<div class="cb-col ${side}">
    <div class="cb-col-head"><span class="cb-dot-mark"></span>${esc(title)}
      <em>${list.length} 项</em></div>
    ${list.length ? list.map(duty).join("") : `<div class="empty">这一侧暂时没有职责</div>`}
  </div>`;

  return `
    <div class="cb-bar">
      <span class="cb-dot ${peerOk ? "ok" : ""}"></span>
      <b>${peerOk ? esc(peer.name) : "未接入对端"}</b>
      ${peerOk ? `<span class="cb-mono-inline">v${esc(peer.version || "?")}</span>` : ""}
      <span class="cb-bar-act"><button class="cb-mini" id="cb-probe">重新探测</button></span>
    </div>

    <div class="cb-split">
      ${col("鱼的心负责", fishItems, "fish")}
      ${col("从绫开始负责", clItems, "cl")}
    </div>
    ${offItems.length ? `<h2 class="sec">已关闭</h2><div class="cb-split">${col("关闭", offItems, "")}</div>` : ""}

    ${presets.length ? `<h2 class="sec">一键方案</h2><div class="cb-presets">
      ${presets.map((pr) => `<button class="cb-preset" data-cb-preset="${esc(pr.key)}">
        <b>${esc(pr.label)}</b><span>${esc(pr.desc)}</span></button>`).join("")}
    </div>` : ""}

    ${collabSnapTable(snapshots)}`;
}

/* ---------------- 视图 3：协作诊断 ---------------- */
function collabViewDiag(data) {
  const peer = data.peer || {};
  const items = data.items || [];
  const flows = data.flows || [];
  const issues = data.issues || [];
  const peerOk = !!peer.present;
  const badItems = items.filter((i) => i.state !== "ok");
  const badFlows = flows.filter((f) => !f.ok);

  const issueList = issues.length
    ? issues
        .map(
          (i) => `<div class="cb-diag-row${i.level === "high" ? " is-high" : ""}">
            <div class="cb-diag-top">
              <b>${esc(i.title || "")}</b>
              <span class="badge ${i.level === "high" ? "warn" : "off"}">${
                i.level === "high" ? "要紧" : i.level === "mid" ? "建议处理" : "可选"
              }</span>
            </div>
            <div class="cb-diag-text">${esc(i.text)}</div>
            ${i.key ? `<div class="cb-diag-key">${esc(i.key)}</div>` : ""}
          </div>`
        )
        .join("")
    : `<div class="cb-diag-ok">没有发现冲突 —— 六项配置与意图一致，通道也没有断的。</div>`;

  return `
    <div class="cb-bar">
      <span class="cb-dot ${peerOk ? "ok" : ""}"></span>
      <b>${peerOk ? esc(peer.name) : "未接入对端"}</b>
      ${peerOk ? `<span class="cb-mono-inline">v${esc(peer.version || "?")}</span>` : ""}
      ${peerOk && (peer.drivers || []).length ? `<span class="chip on">接口可达</span>` : ""}
      <span class="cb-bar-act"><button class="cb-mini" id="cb-probe">重新探测</button></span>
    </div>

    <div class="cb-sum">
      <div><i class="n ${issues.length ? "warn" : "ok"}">${issues.length}</i><span>待处理</span></div>
      <div><i class="n ${badFlows.length ? "warn" : "ok"}">${badFlows.length}</i><span>未就绪通道</span></div>
      <div><i class="n ${badItems.length ? "warn" : "ok"}">${badItems.length}</i><span>需核对的职责</span></div>
    </div>

    <h2 class="sec">问题清单</h2>
    ${issueList}

    <h2 class="sec">通道状态</h2>
    <table class="cb-ledger">
      <thead><tr><th>通道</th><th style="width:120px">状态</th><th>说明</th></tr></thead>
      <tbody>${flows
        .map(
          (f) => `<tr>
            <td><div class="cb-lg-name">${esc(f.from)} → ${esc(f.to)}</div></td>
            <td><span class="cb-state ${f.ok ? "ok" : "dim"}">${f.ok ? "✓ 通" : "× 断"}</span></td>
            <td class="cb-lg-ev">${esc(f.note || "")}</td>
          </tr>`
        )
        .join("")}</tbody>
    </table>

    <h2 class="sec">职责速查</h2>
    <table class="cb-ledger">
      <tbody>${items
        .map(
          (row) => `<tr>
            <td style="width:30%"><div class="cb-lg-name">${esc(row.title)}</div></td>
            <td style="width:34%">${collabSeg(row, true)}</td>
            <td>${collabStateBadge(row.state)}</td>
          </tr>`
        )
        .join("")}</tbody>
    </table>
    <div class="cb-tip">通道的「通」是配置与接口层面的就绪判断，不代表消息刚刚真的流过。要确认实际动作，看聊天记录。</div>`;
}

/* ---------------- 视图 4：融合版（三层卡片） ----------------
   一级（有阴影）：横幅 / 情绪 / 数据流 —— 要看的东西
   二级（只有边框）：数据条 / 功能归属账页 —— 要扫的密度信息
   三级（无边框）：一键方案 / 改动记录 —— 操作和留痕
   --------------------------------------------------------------- */
function collabViewBlend(data) {
  const peer = data.peer || {};
  const emo = data.emotion || {};
  const items = data.items || [];
  const flows = data.flows || [];
  const issues = data.issues || [];
  const stats = data.stats || {};
  const fishStats = stats.fish || {};
  const presets = data.presets || [];
  const snapshots = data.snapshots || [];
  const peerOk = !!peer.present;
  const canEmotion = peerOk && !!emo.mode;
  const okCount = items.filter((i) => i.state === "ok").length;
  const authorityMap = {};
  items.forEach((it) => { authorityMap[it.key] = it.authority; });

  /* 概览条改成概览页那套 nj-stat 卡片：彩色圆点 + 大数字 + 迷你曲线 + 趋势说明。
     和概览页一样，四个卡共用同一条曲线当视觉锚点（那条线是近 7 天开口序列）。 */
  const openSeries = (stats.proactive_daily || []).map((d) => Number(d.count) || 0);
  const openTotal = openSeries.reduce((a, b) => a + b, 0);
  const sparkOf = (series) =>
    typeof njSpark === "function" && series && series.length ? njSpark(series) : "";

  const statCell = (tone, label, num, unit, trend) => {
    const has = num !== undefined && num !== null && num !== "";
    return `<div class="nj-stat${tone ? " " + tone : ""}">
      <div class="nj-stat-label"><i></i>${esc(label)}</div>
      <div class="nj-stat-row"><b>${has ? esc(num) : "—"}</b><small>${esc(unit || "")}</small></div>
      ${sparkOf(openSeries)}
      <div class="nj-stat-trend">${esc(trend || "")}</div>
    </div>`;
  };

  const rows = items
    .map(
      (row) => `<div class="cb-bl-row${collabTone(row.authority)}${row.state === "ok" ? "" : " is-warn"}">
        <div>
          <div class="cb-bl-title">${esc(row.title)}<span>${esc(row.desc)}</span></div>
          ${collabSeg(row, true)}
        </div>
        <div class="cb-bl-side">
          ${collabStateBadge(row.state)}
          <div class="cb-bl-facts">${(row.facts || []).map((f) => esc(f)).join(" · ")}</div>
          ${(row.issues || []).map((i) => `<div class="cb-lg-issue">${esc(i.text)}</div>`).join("")}
        </div>
      </div>`
    )
    .join("");

  const lastPro = stats.proactive_last;
  const pairs = Object.entries(emo.drives || {})
    .filter(([, v]) => typeof v === "number")
    .sort((a, b) => b[1] - a[1]);
  const top = pairs[0], low = pairs[pairs.length - 1];
  const cn = (k) => COLLAB_DRIVE_CN[k] || k;

  return `
    <div class="cb-lv1 cb-banner">
      <span class="cb-dot ${peerOk ? "ok" : ""}"></span>
      <b>${peerOk ? esc(peer.name) : "未接入对端"}</b>
      ${peerOk ? `<span class="cb-mono-inline">v${esc(peer.version || "?")}</span>` : ""}
      ${peerOk && (peer.drivers || []).length ? `<span class="chip on">情绪接口可达</span>` : ""}
      ${peerOk && peer.config ? `<span class="chip">配置可读</span>` : ""}
      ${!peerOk ? `<span class="chip">从绫独立运行</span>` : ""}
      <span class="cb-banner-acts">
        <button class="cb-banner-btn" id="cb-probe">重新探测</button>
        <button class="cb-banner-btn" id="cb-go-proactive">主动记录</button>
        <button class="cb-banner-btn" id="cb-go-tools">工具</button>
      </span>
    </div>

    <h2 class="sec">概览</h2>
    <div class="nj-strip">
      ${statCell("", "长期记忆", stats.memory_atoms, "条", "她说过的、被记住的")}
      ${statCell("gold", "归档消息", stats.archive_msgs, "条", "所有会话的原始记录")}
      ${statCell("rose", "24 小时开口", stats.proactive_24h, "次", `7 天共 ${openTotal} 次`)}
      ${statCell("violet", "可用工具", stats.tools, "项", "已注册的能力")}
    </div>

    <h2 class="sec">此刻的情绪</h2>
    <div class="cb-lv1 cb-mood">
      <div class="cb-mood-left">${collabRadar(emo.drives)}</div>
      <div class="cb-mood-right">
        <div>
          <div class="cb-mood-title">${canEmotion ? esc(emo.mode_cn || emo.mode) : "—"}</div>
          <div class="chips" style="margin-top:8px">
            ${canEmotion ? `<span class="chip">责怪 ${esc(Math.round(Number(emo.blame) || 0))}</span>` : ""}
            ${top ? `<span class="chip">${esc(cn(top[0]))} ${Math.round(top[1])} 最高</span>` : ""}
            ${emo.tired ? `<span class="chip off">疲惫偏高</span>` : ""}
            ${emo.should_be_quiet ? `<span class="chip off">不想说话</span>` : ""}
          </div>
        </div>
        ${
          top && low
            ? `<div class="cb-mood-mini">
                 <div><span class="k">最明显</span><b>${esc(cn(top[0]))} ${Math.round(top[1])}</b></div>
                 <div><span class="k">最平静</span><b>${esc(cn(low[0]))} ${Math.round(low[1])}</b></div>
               </div>`
            : ""
        }
        <div class="cb-mood-kv"><span class="k">最近一次主动</span>
          <span class="v">${
            lastPro && lastPro.ago
              ? `<span class="cb-mono-inline">${esc(lastPro.ago)}</span> · ${esc(lastPro.text || "")}`
              : "还没有记录"
          }</span></div>
        ${
          fishStats.thoughts && fishStats.thoughts.length
            ? `<div class="cb-mood-kv"><span class="k">她心里惦记着</span>
                 <span class="v">${fishStats.thoughts.map((t) => esc(t)).join(" · ")}</span></div>`
            : ""
        }
      </div>
    </div>

    <h2 class="sec">功能归属 <span class="cb-count">${okCount}/${items.length} 一致</span></h2>
    <div class="cb-lv2 cb-bl">${rows}</div>

    <h2 class="sec">交接通道</h2>
    <div class="cb-lv1 cb-fm-wrap">${collabFlowMapInner(flows)}</div>

    ${issues.length ? `<h2 class="sec">需要处理 <span class="cb-count">${issues.length}</span></h2>
      ${issues.map((i) => `<div class="cb-item is-warn">
        <div class="cb-item-head"><h3>${esc(i.title || "")}</h3>
          <span class="badge ${i.level === "high" ? "warn" : "off"}">${
            i.level === "high" ? "要紧" : i.level === "mid" ? "建议处理" : "可选"
          }</span></div>
        <div class="cb-facts" style="border-top:0;padding-top:0">${esc(i.text)}</div>
      </div>`).join("")}` : ""}

    ${presets.length ? `<h2 class="sec">一键方案</h2><div class="cb-presets">
      ${presets
        .map((pr) => {
          const same = Object.keys(pr.items || {}).every((k) => authorityMap[k] === pr.items[k]);
          return `<button class="cb-preset${same ? " is-current" : ""}" data-cb-preset="${esc(pr.key)}">
            <b>${esc(pr.label)}${same ? " · 当前" : ""}</b><span>${esc(pr.desc)}</span></button>`;
        })
        .join("")}
    </div>` : ""}

    ${collabSnapTable(snapshots)}`;
}

/* 改动记录表（三个视图共用） */
/* 改动记录：借记忆时间轴那套——按天分组、一天一组、每条一张小事件卡。
   原来是一张平表格，"21:13 21:13 21:14" 三行连着，看不出哪天发生了什么。 */
const COLLAB_REASON_CN = {
  proactive: "主动开口", proactivity: "主动开口", sleep: "作息睡眠",
  state_line: "状态自述", memory: "长期记忆", expression: "表达分流",
  tools: "工具能力", preset: "一键方案",
};
const COLLAB_VALUE_CN = { fish: "鱼的心", congling: "从绫", off: "关闭", on: "开启" };

function collabReasonText(reason) {
  const raw = String(reason || "");
  const m = raw.match(/^([\w.-]+)=(.+)$/);
  if (!m) return raw;
  const [, key, value] = m;
  const k = COLLAB_REASON_CN[key] || key;
  const v = COLLAB_VALUE_CN[value] || value;
  return `${k} → ${v}`;
}

function collabDayLabel(ts) {
  if (!ts) return "更早";
  const d = new Date(ts * 1000);
  const now = new Date();
  const sameDay = d.toDateString() === now.toDateString();
  const yest = new Date(now.getTime() - 86400000);
  if (sameDay) return "今天";
  if (d.toDateString() === yest.toDateString()) return "昨天";
  return `${d.getMonth() + 1} 月 ${d.getDate()} 日`;
}

function collabClock(ts) {
  if (!ts) return "";
  const d = new Date(ts * 1000);
  const p = (x) => String(x).padStart(2, "0");
  return `${p(d.getHours())}:${p(d.getMinutes())}`;
}

function collabSnapTable(snapshots) {
  const list = snapshots || [];
  if (!list.length) {
    return `<h2 class="sec">改动记录</h2>
      <div class="empty">还没有改动记录。第一次切换归属时会自动存一份。</div>`;
  }

  /* 按天分组，同一天归到一个 .cb-tl-group 里 */
  const groups = [];
  const index = {};
  list.forEach((snap) => {
    const ts = Number(snap.at || 0);
    const d = ts ? new Date(ts * 1000) : new Date(0);
    const key = `${d.getFullYear()}-${d.getMonth() + 1}-${d.getDate()}`;
    if (!index[key]) {
      index[key] = { key, ts, rows: [] };
      groups.push(index[key]);
    }
    index[key].rows.push(snap);
  });
  groups.sort((a, b) => b.ts - a.ts);

  return `<h2 class="sec">改动记录 <span class="cb-count">${list.length}</span></h2>
    ${groups
      .map(
        (g) => `<div class="cb-tl-group">
          <div class="cb-tl-date">
            <b>${esc(collabDayLabel(g.ts))}</b>
            <span>${g.rows.length} 次改动</span>
          </div>
          ${g.rows
            .map(
              (snap) => `<article class="cb-ev">
                <div class="cb-ev-head">
                  <span class="cb-ev-dot"></span>
                  <span class="cb-ev-time">${esc(collabClock(snap.at) || snap.time_text || "")}</span>
                  <button class="cb-mini" data-cb-restore="${esc(snap.id)}">回滚</button>
                </div>
                <p>${esc(collabReasonText(snap.reason))}</p>
              </article>`
            )
            .join("")}
        </div>`
      )
      .join("")}
    <div class="cb-tip">回滚会把两边配置整份还原到那一刻，只留最近 20 份。</div>`;
}

/* ---------------- 生活 · 手札协作 ----------------
   1.4.7 起从绫可以选「生活」里逐条授权的手札来写日记。这三道闸分散在两个
   插件里（从绫 collab.life_diary / 生活 use_congling / 两边人格同名），
   少一道就什么都传不过去，所以在这一页并排摊开，省得来回翻配置页对名字。 */
function collabLifeBlock(life) {
  life = life || {};
  /* 页面先于后端更新时（刷了浏览器但没重载插件）别让人对着死按钮点 */
  if (life.backend_stale) {
    return `<h2 class="sec">生活 · 手札协作 <span class="cb-count">待重载</span></h2>
      <div class="cb-lv2 cb-bl"><div class="cb-bl-row is-warn"><div>
        <div class="cb-bl-title">后端还没更新<span>页面先到了，插件还在跑旧接口</span></div>
        <div class="cb-facts" style="border-top:0;padding-top:0">重载一次「从绫开始」，或者重启 AstrBot，这里才会出现开关和体检结果。</div>
      </div></div></div>`;
  }
  const installed = !!life.installed;
  const on = !!life.life_diary;
  const useC = life.use_congling;
  const match = !!life.match;
  const grants = life.grants;
  const known = useC !== null && useC !== undefined;
  const grantKnown = grants !== null && grants !== undefined;
  const path = on && !!useC && match && life.diary_enabled && life.cooperate;

  const kv = (label, ok, text) => `<div class="cb-mood-kv">
      <span class="k">${esc(label)}</span>
      <span class="v"><span class="cb-dot${ok ? " ok" : ""}" style="display:inline-block;vertical-align:middle;margin-right:7px"></span>${text}</span>
    </div>`;

  const steps = [
    kv("从绫允许选生活手札", on, on ? "已开启" : "已关闭"),
    kv("生活允许日记协作", known && !!useC, known ? (useC ? "已开启" : "已关闭") : "读不到（生活没起来？）"),
    kv(
      "宿主人格核实",
      match,
      match
        ? esc(life.persona || "")
        : `生活填的是「${esc(life.solo_persona || "空")}」，从绫是「${esc(life.persona || "?")}」`
    ),
    kv("已授权手札", grantKnown && (grants || 0) > 0, grantKnown ? `${grants || 0} 条可读` : "授权总数未知"),
  ].join("");

  return `<h2 class="sec">生活 · 手札协作 <span class="cb-count">${
    path ? "条件匹配，引用需复核" : "条件未齐"
  }</span></h2>
    <div class="cb-lv2 cb-bl">
      <div class="cb-bl-row${path ? "" : " is-warn"}">
        <div>
          <div class="cb-bl-title">生活插件<span>${
            installed ? "v" + esc(life.version || "?") : "没装，或者还没起来"
          }</span></div>
          ${steps}
        </div>
        <div class="cb-bl-side">
          <button class="cb-banner-btn" data-cb-life-toggle>${
            on ? "关掉" : "开启"
          }</button>
          <div class="cb-bl-facts">只动从绫自己这一侧</div>
        </div>
      </div>
    </div>
    <div class="cb-tip">授权是逐条的：在生活面板「手札」里给你自己写的条目点一下「授权从绫日记」，引用时才会逐条复核。撤回之后从绫日记里那条会显示「等待来源复核」，不会自动补写一篇。</div>`;
}

/* ---------------- 协作 · 生活插件（独立子页，开发中） ----------------
   手札协作这一整块原来挤在「分工总览」融合版的顶上，跟鱼的心那套排版混在一起。
   现在协作板块下单独开一栏，全部挪到这里——这块还在开发中，接口与判据都会再动，
   所以页头挂着标记，也提醒读的人：这几道闸跟鱼那边的读法不一样。 */
function collabLifeDevNote() {
  return `<section class="cb-dev-hero">
    <span class="cb-dev-tag"><i></i>正在开发中</span>
    <h1>生活插件</h1>
    <p>从绫和「我的生活」之间的手札协作：日记可以读你在生活里逐条授权的手札，
      读进来的那一条只落在日记里，不进记忆，也不跨会话；撤权之后当天的日记会转成
      「等待来源复核」，不会自动补写一篇新的。</p>
    <p>这一栏还在开发中——接口和行为后面还会改。先把三道闸摊开给你看：
      从绫这一侧开关、生活那一侧开关、两边宿主人格同名，少一道就什么都传不过去。</p>
  </section>`;
}

async function renderCollabLife() {
  if (typeof njShell === "function") {
    try {
      njShell();
      njTitle("14");
    } catch (err) {}
  }
  const data = await get("collab/state").catch(() => null);
  const life = data
    ? data.life === undefined
      ? { backend_stale: true }
      : data.life
    : null;
  view.innerHTML = `${collabStyle()}
    <div class="cb-page">
      ${collabLifeDevNote()}
      ${data ? collabLifeBlock(life) : `<div class="empty">协作状态没取到，稍后重试</div>`}
    </div>
  `;
  if (data) bindCollabLifeToggle(data);
}

/* 生活这一侧只有一个开关归从绫动（自己的 collab.life_diary）；
   生活那边的 use_congling 归它自己的面板管，这里不伸手。 */
function bindCollabLifeToggle(data) {
  const lifeBtn = view.querySelector("[data-cb-life-toggle]");
  if (!lifeBtn) return;
  lifeBtn.onclick = async () => {
    const cur = !!((data.life || {}).life_diary);
    if (!cur) {
      const yes = await askConfirm(
        "让从绫的日记可以读生活里你逐条授权的手札？只读授权过的那几条，撤回就断，混合过的日记也不会进记忆。",
        { ok: "开吧", cancel: "算了" }
      );
      if (!yes) return;
    }
    lifeBtn.disabled = true;
    try {
      await post("collab/life/toggle", { enabled: !cur });
      askToast(cur ? "已关掉生活协作" : "生活协作已开启", "ok");
      await renderCollabLife();
    } catch (err) {
      askToast(err.message || "没改成", "err");
      lifeBtn.disabled = false;
    }
  };
}

/* ---------------- 统一外壳 + 事件 ---------------- */
async function renderCollab() {
  if (typeof njShell === "function") {
    try {
      njShell();
      njTitle("14");
    } catch (err) {}
  }
  const data = await get("collab/state").catch(() => null);
  if (!data) {
    view.innerHTML = `${collabStyle()}<div class="cb-page">
      ${collabSwitcher(collabMode())}
      <div class="empty">协作状态没取到，稍后重试</div>
    </div>`;
    return;
  }

  /* 现在只用融合版。其余三个视图（账页 / 双栏 / 诊断）的代码留着没删，
     想再对比时把下面这行换成原来的 builders 分发、并把切换条加回来即可。 */
  const mode = "blend";
  let body = "";
  try {
    body = collabViewBlend(data);
  } catch (err) {
    body = `<div class="empty">渲染失败：${esc(err.message)}</div>`;
  }

  view.innerHTML = `${collabStyle()}
    <div class="cb-page">
      ${body}
    </div>
  `;

  bindCollabEvents(data, mode);
}

function bindCollabEvents(data, mode) {
  /* 视图切换走内联 onclick="collabSwitch(...)"，
     不在这里再绑一遍，否则会和内联 onclick 互相覆盖。 */

  const probeBtn = document.getElementById("cb-probe");
  if (probeBtn) {
    probeBtn.onclick = async () => {
      probeBtn.disabled = true;
      const old = probeBtn.textContent;
      probeBtn.textContent = "探测中…";
      try {
        await post("collab/probe");
        await renderCollab();
      } catch (err) {
        askToast(err.message || "探测失败", "err");
        probeBtn.disabled = false;
        probeBtn.textContent = old;
      }
    };
  }
  const goPro = document.getElementById("cb-go-proactive");
  if (goPro) goPro.onclick = () => setView("behavior", "proactive");
  const goTools = document.getElementById("cb-go-tools");
  if (goTools) goTools.onclick = () => setView("tools");

  /* 生活 · 手札协作：开关绑到公共函数，总览与「生活插件」子页共用一份逻辑 */
  bindCollabLifeToggle(data);

  const items = data.items || [];
  const presets = data.presets || [];

  /* 切换归属 */
  view.querySelectorAll("[data-cb-value]").forEach((btn) => {
    btn.onclick = async () => {
      const key = btn.dataset.cbKey;
      const value = btn.dataset.cbValue;
      const label = btn.dataset.cbLabel || value;
      const row = items.find((it) => it.key === key) || {};
      if (row.authority === value) return;
      const yes = await askConfirm(
        `把「${row.title || key}」交给「${label}」？两边的配置会一起改，改之前自动存一份快照。`,
        { ok: "就这样", cancel: "算了" }
      );
      if (!yes) return;
      btn.disabled = true;
      try {
        const res = await post("collab/authority", { key, value });
        const failed = (res.written || []).filter((w) => !w.ok);
        if (failed.length) {
          askToast(`有 ${failed.length} 处没写进去：${failed.map((f) => f.path).join("、")}`, "err");
        } else {
          askToast("改好了", "ok");
        }
        await renderCollab();
      } catch (err) {
        askToast(err.message || "没改成", "err");
        btn.disabled = false;
      }
    };
  });

  /* 一键方案 */
  view.querySelectorAll("[data-cb-preset]").forEach((btn) => {
    btn.onclick = async () => {
      const key = btn.dataset.cbPreset;
      const pr = presets.find((p) => p.key === key) || {};
      const yes = await askConfirm(
        `应用「${pr.label || key}」？会一次改掉好几项配置，改之前存一份快照。`,
        { ok: "应用", cancel: "算了" }
      );
      if (!yes) return;
      btn.disabled = true;
      try {
        const res = await post("collab/preset", { name: key });
        const bad = (res.results || []).filter((r) => !r.ok);
        if (bad.length) askToast(`${bad.length} 项没改成：${bad.map((b) => b.key).join("、")}`, "err");
        else askToast("方案已应用", "ok");
        await renderCollab();
      } catch (err) {
        askToast(err.message || "没应用上", "err");
        btn.disabled = false;
      }
    };
  });

  /* 回滚 */
  view.querySelectorAll("[data-cb-restore]").forEach((btn) => {
    btn.onclick = async () => {
      const id = btn.dataset.cbRestore;
      const yes = await askConfirm(
        "把两边配置整份还原到这份快照？当前状态会被覆盖（覆盖前不再另存）。",
        { ok: "还原", cancel: "算了" }
      );
      if (!yes) return;
      btn.disabled = true;
      try {
        await post("collab/restore", { id });
        askToast("已还原", "ok");
        await renderCollab();
      } catch (err) {
        askToast(err.message || "还原失败", "err");
        btn.disabled = false;
      }
    };
  });
}

/* ---------------- 群管 ----------------
   禁言 / 撤回 / 进群欢迎三个功能，原先是独立插件，现在从绫原生自带。
   这里主要管「进群欢迎」，因为它支持每个群单独配置——那是搬到从绫之后才有的能力。
   禁言和撤回在聊天里用，页面只做说明和一个自检清单。 */
function collabAdminTone() {
  return "cb-admin";
}

async function renderAdmin() {
  if (typeof njShell === "function") {
    try {
      njShell();
      njTitle("14");
    } catch (err) {}
  }
  const data = await get("admin/overview").catch(() => null);
  if (!data) {
    view.innerHTML = `${collabStyle()}<div class="cb-page"><div class="empty">群管状态没取到，稍后重试</div></div>`;
    return;
  }

  const feats = data.features || [];
  const welcome = data.welcome || {};
  const groups = data.groups || [];

  view.innerHTML = `${collabStyle()}
  <style>
    .cb-adm-feats{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px}
    .cb-adm-feat{background:var(--panel);border:1px solid var(--line);border-radius:var(--cb-r2);
      padding:14px 16px;display:flex;flex-direction:column;gap:6px}
    .cb-adm-feat h3{margin:0;font-size:14px;color:var(--ink);display:flex;align-items:center;gap:7px}
    .cb-adm-feat p{margin:0;font-size:12px;color:var(--ink-soft);line-height:1.6}
    .cb-adm-feat code{font-family:var(--v6-mono);font-size:11px;color:var(--accent);
      background:var(--accent-soft);padding:1px 6px;border-radius:4px}
    .cb-adm-native{font-size:10.5px;color:var(--accent);border:1px solid var(--accent-line);
      border-radius:999px;padding:0 7px;margin-left:auto}

    .cb-adm-global{background:var(--panel);border:1px solid var(--line);border-radius:var(--cb-r2);
      padding:16px 18px;display:flex;flex-direction:column;gap:11px}
    .cb-adm-global textarea{width:100%;min-height:88px;resize:vertical;font:inherit;font-size:13px;
      line-height:1.7;padding:10px 12px;border-radius:8px;border:1px solid var(--line);
      background:var(--bg-soft);color:var(--ink)}
    .cb-adm-global textarea:focus{outline:none;border-color:var(--accent)}
    .cb-adm-row{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
    .cb-adm-row label{display:flex;align-items:center;gap:6px;font-size:12.5px;color:var(--ink-soft);cursor:pointer}
    .cb-adm-hint{font-size:11.5px;color:var(--ink-faint);line-height:1.6}
    .cb-adm-hint code{font-family:var(--v6-mono);color:var(--accent)}

    table.cb-adm-table{width:100%;border-collapse:collapse;background:var(--panel);
      border:1px solid var(--line);border-radius:var(--cb-r2);overflow:hidden}
    table.cb-adm-table th{text-align:left;font-size:11.5px;font-weight:600;color:var(--ink-faint);
      letter-spacing:.06em;background:var(--bg-soft);padding:9px 13px;border-bottom:1px solid var(--line)}
    table.cb-adm-table td{padding:11px 13px;border-bottom:1px solid var(--line-soft);
      font-size:13px;color:var(--ink-soft);vertical-align:top}
    table.cb-adm-table tr:last-child td{border-bottom:0}
    table.cb-adm-table tr:hover td{background:var(--accent-soft)}
    .cb-adm-gid{font-family:var(--v6-mono);font-size:12.5px;color:var(--ink)}
    .cb-adm-tag{font-size:10.5px;padding:1px 7px;border-radius:999px;white-space:nowrap}
    .cb-adm-tag.own{color:var(--accent);border:1px solid var(--accent-line);background:var(--accent-soft)}
    .cb-adm-tag.inherit{color:var(--ink-faint);border:1px solid var(--line)}
    .cb-adm-edit{display:flex;flex-direction:column;gap:8px;padding:4px 0 2px}
    .cb-adm-edit textarea{width:100%;min-height:76px;resize:vertical;font:inherit;font-size:12.5px;
      line-height:1.6;padding:9px 11px;border-radius:7px;border:1px solid var(--line);
      background:var(--bg-soft);color:var(--ink)}
    .cb-adm-preview{font-size:12px;color:var(--ink-soft);background:var(--bg-soft);
      border-left:2px solid var(--accent);border-radius:0 6px 6px 0;padding:8px 11px;
      white-space:pre-wrap;line-height:1.6}
  </style>
  <div class="cb-page">
    <div class="cb-lv1 cb-banner">
      <span class="cb-dot ok"></span><b>群管</b>
      <span class="cb-mono-inline">原生自带</span>
      <span class="chip on">${feats.length} 项</span>
      <span class="cb-banner-acts">
        <button class="cb-banner-btn" id="cb-adm-refresh">刷新</button>
        <button class="cb-banner-btn" id="cb-adm-go-collab">分工总览</button>
      </span>
    </div>

    <h2 class="sec">功能</h2>
    <div class="cb-adm-feats">
      ${feats
        .map(
          (f) => `<div class="cb-adm-feat">
            <h3>${esc(f.title)}${f.native ? '<span class="cb-adm-native">原生</span>' : ""}</h3>
            <p>${esc(f.desc)}</p>
            <p>${(f.commands || []).map((c) => `<code>${esc(c)}</code>`).join(" ")}
               ${f.tool ? `<code>${esc(f.tool)}</code>` : ""}</p>
          </div>`
        )
        .join("")}
    </div>
    <div class="cb-tip">
      上面这些都在从绫里，不用另外装插件，也不会重复响应。
    </div>



    <h2 class="sec">进群欢迎 <span class="cb-count">默认 + ${welcome.groups_overridden || 0} 个群自定义</span></h2>
    <div class="cb-adm-global">
      <div class="cb-adm-row">
        <label><input type="checkbox" id="cb-wel-enabled" ${welcome.enabled ? "checked" : ""}> 开启进群欢迎</label>
        <label><input type="checkbox" id="cb-wel-image" ${welcome.image ? "checked" : ""}> 同时发欢迎卡片</label>
      </div>
      <div>
        <div class="cb-adm-hint" style="margin-bottom:6px">默认欢迎语（没单独配过的群都用这段）</div>
        <textarea id="cb-wel-text" placeholder="留空就用内置那段">${esc(welcome.default_text || "")}</textarea>
      </div>
      <div class="cb-adm-hint">
        <code>{nickname}</code> 会替换成新成员的群昵称。下面每个群可以单独覆盖。
      </div>
      <div class="cb-adm-row">
        <button class="cb-mini" id="cb-wel-save">保存默认</button>
        <span class="cb-adm-hint" id="cb-wel-msg"></span>
      </div>
    </div>

    <h2 class="sec">按群配置 <span class="cb-count">${groups.length} 个群</span></h2>
    ${
      groups.length
        ? `<table class="cb-adm-table">
            <thead><tr><th style="width:150px">群号</th><th style="width:80px">消息</th>
              <th style="width:110px">状态</th><th>欢迎语</th><th style="width:78px"></th></tr></thead>
            <tbody>${groups
              .map(
                (g) => `<tr data-gid="${esc(g.group_id)}">
                  <td class="cb-adm-gid">${esc(g.group_id)}</td>
                  <td>${esc(g.messages)}</td>
                  <td>${
                    g.overridden
                      ? '<span class="cb-adm-tag own">单独配置</span>'
                      : '<span class="cb-adm-tag inherit">跟随默认</span>'
                  }</td>
                  <td class="cb-adm-rowtext" style="font-size:12px;color:var(--ink-faint);
                    max-width:340px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">
                    ${esc((g.text || "").split("\n")[0].slice(0, 40))}</td>
                  <td style="text-align:right">
                    <button class="cb-mini" data-adm-edit="${esc(g.group_id)}">改</button>
                  </td>
                </tr>`
              )
              .join("")}</tbody>
          </table>`
        : `<div class="cb-lv2" style="padding:16px;font-size:13px;color:var(--ink-soft)">
             还没有群聊记录，等有人在群里说话就会出现。
           </div>`
    }
  </div>
  `;

  /* ---------------- 事件 ---------------- */
  const refresh = document.getElementById("cb-adm-refresh");
  if (refresh) refresh.onclick = () => renderAdmin();
  const goCollab = document.getElementById("cb-adm-go-collab");
  if (goCollab) goCollab.onclick = () => setSub("board");

  const msg = document.getElementById("cb-wel-msg");
  const saveBtn = document.getElementById("cb-wel-save");
  if (saveBtn) {
    saveBtn.onclick = async () => {
      const text = (document.getElementById("cb-wel-text") || {}).value || "";
      const enabled = !!(document.getElementById("cb-wel-enabled") || {}).checked;
      const image = !!(document.getElementById("cb-wel-image") || {}).checked;
      saveBtn.disabled = true;
      if (msg) msg.textContent = "保存中…";
      try {
        // 全局默认存在配置里，这里连带写进插件配置
        await post("settings/save", {
          changes: {
            "admin.welcome_text": text,
            "admin.welcome_enabled": enabled,
            "admin.welcome_image": image,
          },
        });
        if (msg) msg.textContent = "已保存";
        askToast("默认欢迎语已保存", "ok");
      } catch (err) {
        if (msg) msg.textContent = "";
        askToast(err.message || "没存上", "err");
      } finally {
        saveBtn.disabled = false;
      }
    };
  }

  view.querySelectorAll("[data-adm-edit]").forEach((btn) => {
    btn.onclick = () => openAdminEdit(btn.dataset.admEdit, groups, btn);
  });
}

/* 把一个群展开成可编辑行 */
function openAdminEdit(gid, groups, triggerBtn) {
  const row = view.querySelector(`tr[data-gid="${gid}"]`);
  if (!row) return;
  if (row.nextElementSibling && row.nextElementSibling.classList.contains("cb-adm-editrow")) {
    row.nextElementSibling.remove();
    return;
  }
  const g = (groups || []).find((x) => x.group_id === gid) || {};
  const tr = document.createElement("tr");
  tr.className = "cb-adm-editrow";
  tr.innerHTML = `<td colspan="5">
    <div class="cb-adm-edit">
      <textarea data-adm-text placeholder="留空 = 跟随默认欢迎语">${esc(g.overridden ? g.text || "" : "")}</textarea>
      <div class="cb-adm-row">
        <label><input type="checkbox" data-adm-img ${g.image ? "checked" : ""}> 发欢迎卡片</label>
        <label><input type="checkbox" data-adm-en ${g.enabled ? "checked" : ""}> 这个群欢迎</label>
        <button class="cb-mini" data-adm-save>保存</button>
        <button class="cb-mini" data-adm-reset>恢复默认</button>
        <button class="cb-mini" data-adm-preview>预览</button>
      </div>
      <div class="cb-adm-preview" data-adm-out style="display:none"></div>
    </div>
  </td>`;
  row.after(tr);

  const ta = tr.querySelector("[data-adm-text]");
  const out = tr.querySelector("[data-adm-out]");
  const img = tr.querySelector("[data-adm-img]");
  const en = tr.querySelector("[data-adm-en]");

  tr.querySelector("[data-adm-preview]").onclick = async () => {
    try {
      const res = await post("admin/welcome/preview", { group_id: gid, text: ta.value });
      out.style.display = "";
      out.textContent = `［${res.source}］\n${res.rendered}`;
    } catch (err) {
      askToast(err.message || "预览失败", "err");
    }
  };

  tr.querySelector("[data-adm-save]").onclick = async () => {
    const text = ta.value.trim();
    try {
      if (!text) {
        await post("admin/welcome/reset", { group_id: gid });
        askToast("这个群已改回跟随默认", "ok");
      } else {
        await post("admin/welcome/save", {
          group_id: gid, text, image: img.checked, enabled: en.checked,
        });
        askToast("这个群的欢迎语已保存", "ok");
      }
      renderAdmin();
    } catch (err) {
      askToast(err.message || "没存上", "err");
    }
  };

  tr.querySelector("[data-adm-reset]").onclick = async () => {
    const yes = await askConfirm("把这个群的欢迎语改回跟随默认？", { ok: "改回", cancel: "算了" });
    if (!yes) return;
    try {
      await post("admin/welcome/reset", { group_id: gid });
      askToast("已改回跟随默认", "ok");
      renderAdmin();
    } catch (err) {
      askToast(err.message || "没清掉", "err");
    }
  };
}

/* ---------------- 协作 · 外部插件 ----------------
   回答的是"本插件到底和哪些外部插件打过交道、怎么共处的"。
   三态区分是关键：运行中 / 装了但禁用 / 没装——这三种情况下一步动作完全不同，
   都笼统显示成"未生效"的话，用户根本不知道该去装、去启用、还是去查日志。 */
const COLLAB_LEVEL = {
  protocol: { cls: "on", text: "双向协议" },
  yield: { cls: "", text: "让位" },
  capability: { cls: "", text: "能力借用" },
  external: { cls: "", text: "托管" },
};
const COLLAB_PEER_STATUS = {
  running: { cls: "on", text: "运行中" },
  loaded: { cls: "", text: "已加载" },
  disabled: { cls: "", text: "已禁用" },
  absent: { cls: "", text: "未安装" },
};

function collabPeerCard(row) {
  const lvl = row.external
    ? { cls: "", text: row.level_cn || "托管" }
    : (COLLAB_LEVEL[row.level] || COLLAB_LEVEL.yield);
  const st = COLLAB_PEER_STATUS[row.status] || COLLAB_PEER_STATUS.absent;
  const live = row.status === "running";
  return `<div class="cb-item${live ? "" : " is-mute"}">
    <div class="cb-item-head">
      <h3>${esc(row.name)}</h3>
      <span class="badge ${lvl.cls}">${esc(lvl.text)}</span>
      <span class="cb-state ${live ? "ok" : "dim"}">${esc(st.text)}</span>
    </div>
    <div class="cb-facts" style="border-top:0;padding-top:0">${esc(row.desc)}</div>
    ${
      live && (row.yielding || []).length
        ? `<div class="chips">
             ${row.yielding.map((y) => `<span class="chip off">让位 · ${esc(y)}</span>`).join("")}
           </div>`
        : ""
    }
    ${
      row.external && row.note
        ? `<div class="cb-facts" style="border-top:0;padding-top:0;color:var(--ink-faint)">${esc(
            row.note
          )}</div>`
        : ""
    }
    ${
      (row.gives || []).length || (row.takes || []).length
        ? `<div class="cb-facts">
             ${
               (row.gives || []).length
                 ? `<div>它提供：${row.gives.map((g) => esc(g)).join("、")}</div>`
                 : ""
             }
             ${
               (row.takes || []).length
                 ? `<div>本插件让出：${row.takes.map((t) => esc(t)).join("、")}</div>`
                 : ""
             }
           </div>`
        : ""
    }
  </div>`;
}

async function renderCollabPeers() {
  if (typeof njShell === "function") {
    try {
      njShell();
      njTitle("14");
    } catch (err) {}
  }
  const data = await get("collab/state").catch(() => null);
  if (!data) {
    view.innerHTML = `${collabStyle()}<div class="empty">读取失败，稍后重试</div>`;
    return;
  }
  const absorbed = data.absorbed || [];
  // 托管的那几个（点歌 / 两个用量统计）状态在群管接口里，这里多问一次，
  // 然后**并进同一份列表**按扫描到的状态归位——它们不该单开一段。
  const ov = await get("admin/overview").catch(() => null);
  const exts = (ov && ov.extensions) || [];
  const peers = (data.peers || []).concat(
    exts.map((e) => ({
      key: e.key,
      name: e.title,
      level: "external",
      level_cn: e.kind || "托管",
      desc: e.desc,
      gives: [],
      takes: [],
      tags: [],
      yielding: [],
      status: e.status,
      status_cn: e.status_cn,
      note: e.note || "",
      external: true,
    }))
  );
  const running = peers.filter((p) => p.status === "running");
  const idle = peers.filter((p) => p.status === "disabled" || p.status === "loaded");
  const absent = peers.filter((p) => p.status === "absent");

  const stat = (num, label) =>
    `<div class="stat"><div class="num">${esc(num)}</div><div class="lbl">${esc(label)}</div></div>`;

  view.innerHTML = `${collabStyle()}
    <div class="cb-page">
    <div class="group-banner">
      <div class="group-banner-main">
        <span class="group-banner-label">外部插件</span>
        <span class="group-banner-num">${peers.length}</span>
        <span class="group-banner-desc">本插件认识并能共处的插件，一共这么些</span>
      </div>
      <div class="cb-hero-acts">
        <button class="group-banner-btn" id="cb-go-board">回到分工总览</button>
      </div>
    </div>

    <div class="grid-stats">
      ${stat(running.length, "正在生效")}
      ${stat(absorbed.length, "已并入从绫")}
      ${stat(idle.length, "装了但没跑")}
      ${stat(absent.length, "未安装")}
    </div>

    <h2 class="sec">正在生效 <span class="cb-count">${running.length}</span></h2>
    ${
      running.length
        ? `<div class="cb-items">${running.map(collabPeerCard).join("")}</div>`
        : `<div class="empty">当前没有任何外部插件在配合。所有功能由从绫独担。</div>`
    }

    ${
      absorbed.length
        ? `<h2 class="sec">已并入从绫 <span class="cb-count">${absorbed.length}</span></h2>
           <div class="cb-tip" style="margin-top:-4px;margin-bottom:12px">
             这几个原来都是独立插件，功能已经搬进从绫本体。原插件应当保持停用——
             如果哪一项显示「还开着」，说明两边会同时响应同一条命令，得去插件页关掉。
           </div>
           <div class="cb-items">
             ${absorbed
               .map(
                 (a) => `<div class="cb-item${a.state === "conflict" ? " is-warn" : " is-mute"}">
                   <div class="cb-item-head">
                     <h3>${esc(a.title)}</h3>
                     <span class="badge ${a.state === "conflict" ? "warn" : "on"}">${esc(a.where)}</span>
                     <span class="cb-state ${a.state === "conflict" ? "warn" : "ok"}">${
                       a.state === "conflict" ? "!" : "✓"
                     } ${esc(a.state_cn)}</span>
                   </div>
                   <div class="cb-facts" style="border-top:0;padding-top:0">${esc(a.desc)}</div>
                   ${
                     (a.commands || []).length
                       ? `<div class="chips">${a.commands
                           .map((c) => `<span class="chip mono">${esc(c)}</span>`)
                           .join("")}</div>`
                       : ""
                   }
                 </div>`
               )
               .join("")}
           </div>`
        : ""
    }

    ${
      idle.length
        ? `<h2 class="sec">装了但没跑 <span class="cb-count">${idle.length}</span></h2>
           <div class="cb-tip" style="margin-top:-4px;margin-bottom:12px">
             这些插件在本机装好了，但当前是禁用状态。重新启用后，从绫会自动探测到并按上面的方式共处，不需要另外配置。
           </div>
           <div class="cb-items">${idle.map(collabPeerCard).join("")}</div>`
        : ""
    }

    ${
      absent.length
        ? `<h2 class="sec">未安装 <span class="cb-count">${absent.length}</span></h2>
           <div class="cb-items">${absent.map(collabPeerCard).join("")}</div>`
        : ""
    }

    </div>
  `;

  const back = document.getElementById("cb-go-board");
  if (back) back.onclick = () => setSub("board");
}

async function renderStarMap() {
  const port = 6186;
  const state = await get("page/star-map/state").catch(() => null);
  const dbPath = (state && state.db_path) || "";

  if (!document.getElementById("starmap-page-style")) {
    const style = document.createElement("style");
    style.id = "starmap-page-style";
    style.textContent = `
.starmap-hero{position:relative;overflow:hidden;border-radius:16px;padding:26px 26px 22px;
  background:linear-gradient(135deg,rgba(24,40,34,.92),rgba(14,20,18,.96));
  border:1px solid rgba(155,196,177,.28);margin-bottom:18px}
.starmap-hero::after{content:"";position:absolute;right:-60px;top:-70px;width:240px;height:240px;border-radius:50%;
  background:radial-gradient(circle,rgba(155,196,177,.20),transparent 68%);pointer-events:none}
.starmap-kicker{display:inline-block;padding:4px 11px;border-radius:99px;font-size:11.5px;letter-spacing:.12em;
  color:#0f1613;background:linear-gradient(100deg,#c8f0dc,#9ecdb6);font-weight:700;margin-bottom:12px}
.starmap-title{font-size:27px;font-weight:800;letter-spacing:.08em;line-height:1.2;margin:0 0 6px;
  background:linear-gradient(100deg,#e6fff4,#9ecdb6 55%,#e6fff4);
  -webkit-background-clip:text;background-clip:text;color:transparent}
.starmap-hero p{margin:0;color:#9db3a6;font-size:13px}
.starmap-groups{margin-top:14px;display:flex;gap:10px;flex-wrap:wrap;align-items:center}
.starmap-groups span{font:700 21px/1 ui-monospace,Consolas,monospace;letter-spacing:.10em;color:#dff0e6;
  padding:8px 14px;border-radius:10px;background:rgba(155,196,177,.13);
  border:1px solid rgba(155,196,177,.3);text-shadow:0 0 14px rgba(180,230,205,.45)}
.starmap-groups em{font-style:normal;color:#7d958a;font-size:12px;letter-spacing:.06em}
.starmap-shot{border-radius:12px;overflow:hidden;border:1px solid rgba(0,0,0,.10);margin-bottom:16px}
.starmap-shot img{width:100%;display:block}
`;
    document.head.appendChild(style);
  }

  view.innerHTML = `
    <section class="starmap-hero">
      <span class="starmap-kicker">需要单独安装</span>
      <h1 class="starmap-title">从绫开始 · 记忆星图</h1>
      <p>它不是本插件自带的页面，是一个独立的 AstrBot 插件。装好后打开下面的地址即可查看。</p>
      <div class="starmap-groups">
        <em>加入官方群获取</em>
        <span>577084969</span>
        <span>951213204</span>
      </div>
    </section>

    <section class="cfg-group">
      <div class="cfg-head"><h3>它长什么样</h3><p>每一段记忆都是一颗星</p></div>
      <div class="pad">
        <div class="starmap-shot">
          <img src="./starmap-preview.png" alt="记忆星图预览" />
        </div>
        <p class="hint" style="margin:0 0 14px">
          同会话、同实体、文字相近的记忆会连成星座，越重要的星越大越亮。
          可以搜一段记忆、按分类或时间筛选，点开一颗星能看到它的来源会话、
          重要度、衰减曲线和关联记忆。只读直连本插件的记忆库，不写不改。
        </p>
        <div class="row">
          <button class="primary" id="starmap-open">打开星图</button>
          <span class="saved" id="starmap-open-msg"></span>
        </div>
        <p class="hint" style="margin:14px 0 0">
          默认地址 http://127.0.0.1:${port}/ ，端口在「记忆星图」插件的配置里可以改。
        </p>
      </div>
    </section>

    <section class="cfg-group">
      <div class="cfg-head"><h3>接不上记忆库怎么办</h3><p>手动绑定</p></div>
      <div class="pad">
        <p class="hint" style="margin:0 0 10px">
          星图会自动找本插件的数据库。如果它说找不到，把下面这个路径复制过去，
          在星图页面右下角「注入记忆库」里粘贴、扫描、注入即可。
        </p>
        <div class="row">
          <button class="ghost" id="starmap-db-copy">复制记忆库路径</button>
          <span class="saved" id="starmap-db-msg"></span>
        </div>
        <input id="starmap-db-box" class="mono" readonly hidden
          style="width:100%;box-sizing:border-box;margin-top:10px;padding:8px 10px;font-size:12px" />
      </div>
    </section>`;

  const openBtn = document.getElementById("starmap-open");
  if (openBtn) {
    openBtn.onclick = () => {
      const msg = document.getElementById("starmap-open-msg");
      const url = `http://127.0.0.1:${port}/`;
      let opened = null;
      try {
        opened = window.open(url, "_blank");
      } catch (err) {
        opened = null;
      }
      if (!opened && msg) msg.textContent = `被浏览器拦了，手动开 ${url}`;
    };
  }

  const copyBtn = document.getElementById("starmap-db-copy");
  const dbBox = document.getElementById("starmap-db-box");
  if (copyBtn && dbBox) {
    copyBtn.onclick = async () => {
      const msg = document.getElementById("starmap-db-msg");
      if (!dbPath) {
        if (msg) msg.textContent = "没拿到路径（星图模块没启用？）";
        return;
      }
      dbBox.hidden = false;
      dbBox.value = dbPath;
      dbBox.focus();
      dbBox.select();
      let copied = false;
      try {
        await navigator.clipboard.writeText(dbPath);
        copied = true;
      } catch (err) {
        copied = false;
      }
      if (msg) msg.textContent = copied ? "已复制" : "路径已选中，Ctrl+C 复制";
    };
  }
}

async function renderNight() {
  if (isNightUI() && typeof njNight === "function") return njNight();
  const TABS = [
    ["state", "状态"],
    ["sleep", "睡眠"],
    ["memory", "记忆"],
    ["dream", "梦境"],
    ["config", "设置"],
  ];
  if (!TABS.some(([key]) => key === nightTab)) nightTab = "state";

  const tabsHtml = `<div class="sub-tabs">${TABS.map(
    ([key, label]) =>
      `<button class="sub-tab ${nightTab === key ? "is-on" : ""}" data-tab="${key}">${label}</button>`
  ).join("")}</div>`;

  let body = "";
  let needSettings = nightTab === "config";
  let needDreams = nightTab === "dream";
  let needUnread = nightTab === "state" || nightTab === "memory";
  let needState = nightTab === "state" || nightTab === "sleep" || nightTab === "memory";

  const [stateData, settings, dreamData, unreadData] = await Promise.all([
    needState ? get("night/state").catch(() => ({})) : Promise.resolve({}),
    needSettings ? loadSettings() : Promise.resolve(null),
    needDreams ? get("/night/dreams", { limit: 40 }).catch((err) => ({ __error: String((err && err.message) || err) })) : Promise.resolve(null),
    needUnread ? get("/night/unread", { limit: 40 }).catch(() => ({ items: [] })) : Promise.resolve(null),
  ]);

  const dreams = (dreamData && dreamData.items) || [];
  const stats = (dreamData && dreamData.stats) || {};
  const unread = (unreadData && unreadData.items) || [];
  const catchup = (unreadData && unreadData.catchup) || {};

  if (nightTab === "sleep") body = nightSleepPage(stateData);
  else if (nightTab === "memory") body = nightMemoryPage(unread, stateData, catchup);
  else if (nightTab === "dream") body = nightDreamPage(dreamData);
  else if (nightTab === "config") body = nightSettingsPage(settings);
  else body = nightStatePage(stateData, unread, catchup);

  view.innerHTML = `<div class="night-page">${tabsHtml}${body}</div>`;

  /* 子标签切换 */
  view.querySelectorAll(".sub-tab").forEach((btn) => {
    btn.onclick = () => {
      nightTab = btn.dataset.tab;
      render();
    };
  });

  /* 保存 */
  bindConfigCards(view);
  bindPageSave();

  /* 快捷操作 */
  const wakeBtn = document.getElementById("night-wake");
  if (wakeBtn) {
    wakeBtn.onclick = async () => {
      wakeBtn.disabled = true;
      try {
        await post("/night/wake");
        await renderNight();
      } catch (err) {
        askToast(err.message || "唤醒失败", "err");
        wakeBtn.disabled = false;
      }
    };
  }

  const sleepBtn = document.getElementById("night-sleep");
  if (sleepBtn) {
    sleepBtn.onclick = async () => {
      sleepBtn.disabled = true;
      try {
        // 不传 kind：让后端按当前时段判断是午睡还是夜里睡，
        // 写死 night 的话下午点一下会一路睡到第二天早上
        await post("/night/sleep", {});
        await renderNight();
      } catch (err) {
        askToast(err.message || "入睡失败", "err");
        sleepBtn.disabled = false;
      }
    };
  }

  const crawlBtn = document.getElementById("night-crawl");
  if (crawlBtn) {
    crawlBtn.onclick = async () => {
      crawlBtn.disabled = true;
      try {
        await post("/night/crawl", {});
        settingsCache = null;
        await renderNight();
      } catch (err) {
        askToast(err.message || "操作失败", "err");
        crawlBtn.disabled = false;
      }
    };
  }

  view.querySelectorAll(".seg-hold").forEach((btn) => {
    btn.onclick = async () => {
      const pinned = btn.dataset.pin === "1";
      btn.disabled = true;
      try {
        await post("/night/dream/pin", { dream_id: btn.dataset.id, pinned: !pinned });
        await renderNight();
      } catch (err) {
        askToast(err.message || "操作失败", "err");
        btn.disabled = false;
      }
    };
  });

  view.querySelectorAll(".dream-del").forEach((btn) => {
    btn.onclick = async () => {
      btn.disabled = true;
      try {
        await post("/night/dream/delete", { dream_id: btn.dataset.id });
        await renderNight();
      } catch (err) {
        askToast(err.message || "删除失败", "err");
        btn.disabled = false;
      }
    };
  });
}

/* ------------------------------------------------------------------ 生活记忆
   2026-12-14：生活插件的手札（「生活记忆」）全量同步进本插件，检索也在这边做。
   没检测到生活插件时，整页只显示「功能开发中」。 */
let lifeMemQuery = "";
const LIFE_LEVELS = { day: "一天", event: "一件事", note: "随记" };

function lifeTime(ms) {
  const n = Number(ms || 0);
  if (!n) return "";
  const d = new Date(n);
  const pad = (x) => String(x).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/* 记忆条：跟本插件记忆列表的 memCard() 同一款（mem-card）：头一行 tag + 来源 + 时间 + 重要度条 */
/* 每条生活记忆的左边色条随机取一个色（按 ref 散列，刷新不变、不闪） */
const LIFE_NOTE_COLORS = ["#9bc4b1", "#d2a968", "#ab9cc8", "#d08b93", "#e3c48e", "#8fb5cf", "#c9a0c0", "#9fc79a", "#d9a07a", "#93b8b8"];
function lifeNoteColor(row) {
  const key = String(row.ref || row.id || "");
  let h = 0;
  for (let i = 0; i < key.length; i += 1) h = (h * 31 + key.charCodeAt(i)) % 9973;
  return LIFE_NOTE_COLORS[h % LIFE_NOTE_COLORS.length];
}

function lifeMemCard(row) {
  const color = lifeNoteColor(row);
  const where = row.topic_name ? `主题·${esc(row.topic_name)}` : "生活插件";
  const imp = row.importance == null ? "" : memImpBar(Number(row.importance) / 5);
  return `<article class="mem-card" style="border-left:2px solid ${color}">
    <div class="mem-card-head">
      <span class="mem-kind" style="color:${color};border-color:${color}44">生活</span>
      <span class="mem-kind">${esc(LIFE_LEVELS[row.level] || "随记")}</span>
      <span class="mem-where">${where}${row.tool ? " · 工具 " + esc(String(row.tool).replaceAll(",", " / ")) : ""}</span>
      <span class="mem-time mono">${esc(lifeTime(row.written_at))}</span>
      ${imp}
    </div>
    <p class="mem-text">${esc(row.text || "")}</p>
    ${row.unfinished ? `<p class="hint">还惦记着 · ${esc(row.unfinished)}</p>` : ""}
  </article>`;
}

async function renderLifeMemory() {
  if (isNightUI() && typeof njLifeMemory === "function") return njLifeMemory();
  return renderLifeMemoryCards();
}

async function renderLifeMemoryCards() {
  const st = await get("life-memory/state").catch(() => null);
  if (!st || !st.installed) { view.innerHTML = '<div class="empty">功能开发中</div>'; return; }
  const data = await get("life-memory/list", { q: lifeMemQuery, limit: 60 }).catch(() => ({}));
  const items = data.items || [];
  const note = st.use_congling === false ? "生活插件没开 use_congling，同步不到东西"
    : st.error ? "上次同步出错：" + st.error
      : `已同步 ${st.active || 0} 条 · 已撤权 ${st.withdrawn || 0} 条` + (st.last_sync ? " · 上次同步 " + lifeTime(st.last_sync * 1000) : "");
  view.innerHTML = `
    <div class="mem-stats">
      <div class="mem-stat"><div class="num">${esc(st.active || 0)}</div><div class="lbl">已同步</div></div>
      <div class="mem-stat"><div class="num">${esc(st.withdrawn || 0)}</div><div class="lbl">已撤权</div></div>
      <div class="mem-stat"><div class="num">${st.inject ? "开" : "关"}</div><div class="lbl">参与对话召回</div></div>
      <div class="mem-stat"><div class="num">${esc(st.version || "—")}</div><div class="lbl">生活插件版本</div></div>
    </div>
    <div class="mem-toolbar">
      <input class="grow" type="search" id="life-key" placeholder="找一条记下的…" value="${esc(lifeMemQuery)}" />
      <button class="ghost" id="life-go">筛选</button>
      <button class="ghost" id="life-sync">立即同步</button>
      <button class="ghost" id="life-inject">${st.inject ? "参与对话召回 · 开" : "参与对话召回 · 关"}</button>
    </div>
    <p class="hint">${esc(note)}。${esc(lifeOverview(st))}</p>
    <div class="mem-list mem-scroll">
      ${items.length ? items.map(lifeMemCard).join("") : '<div class="empty">还没有同步到生活记忆</div>'}
    </div>`;
  const go = () => { lifeMemQuery = (document.getElementById("life-key") || {}).value || ""; renderLifeMemory(); };
  const goBtn = document.getElementById("life-go"); if (goBtn) goBtn.onclick = go;
  const key = document.getElementById("life-key");
  if (key) key.onkeydown = (ev) => { if (ev.key === "Enter") { ev.preventDefault(); go(); } };
  const syncBtn = document.getElementById("life-sync");
  if (syncBtn) syncBtn.onclick = async () => {
    syncBtn.disabled = true;
    try { const out=await post("life-memory/sync", {}); if(out?.result?.error)throw Error(out.result.error);renderLifeMemory(); }
    catch (err) { syncBtn.disabled = false; alert(err.message || "同步没成"); }
  };
  const inj = document.getElementById("life-inject");
  if (inj) inj.onclick = async () => {
    inj.disabled = true;
    try { await post("life-memory/inject", { enabled: !st.inject }); renderLifeMemory(); }
    catch (err) { inj.disabled = false; alert(err.message || "没改成"); }
  };
}

/* ------------------------------------------------------------------ 路由 */
const VIEWS = {
  overview: { title: "概览", render: renderOverview },
  changelog: { title: "更新", render: () => renderChangelog() },
  persona: { title: "人格", render: renderPersona },
  hub: { title: "会话统合", render: renderHub },
  behavior: { title: "行为", render: renderBehavior },
  memory: { title: "记忆", render: renderMemory },
  people: { title: "人物", render: renderPeople },
  
  night: { title: "长夜", render: renderNight },
  diary: { title: "日记", render: renderDiary },
  tools: { title: "工具", render: renderTools },
  qq: { title: "QQ", render: renderQQ },
  
  settings: { title: "设置", render: renderSettingsAll },
  collab: { title: "协作", render: renderCollab },
  admin: { title: "群管", render: renderAdmin },
  system: { title: "系统", render: renderSystem },
};

let currentView = "overview";
let currentSub = "";
let state = { persona: null, compat: null, health: null };
let settingsCache = null;

/* 二级栏目：一个一级视图下面挂几个子页。
   没在这里登记的视图不显示子页栏，保持原来的长页。 */
const SUBTABS = {
  changelog: [
    { key: "fixes", title: "问题与修复", render: () => renderChangelog("fixes") },
    { key: "news", title: "新功能", render: () => renderChangelog("news") },
    { key: "next", title: "下次更新", render: () => renderChangelog("next") },
  ],
  memory: [
    { key: "permanent", title: "永久记忆", render: renderPermanentMemory },
    /* 原来是一级项「记忆星图」，并进记忆板块当一栏 */
    { key: "starmap", title: "星图", render: renderStarMap },
    { key: "summary", title: "记忆总览", render: renderM3Overview },
    /* 0.7.0：「按用户分」取消，认识的人合并进好感度页 */
    { key: "sessions", title: "按会话分", render: renderM3Sessions },
    { key: "library", title: "记忆设置", render: () => renderMemory() },
    /* 0.7.1：时间轴单独一栏，不再挤在「记忆设置」底下跟设置抢高度 */
    { key: "timeline", title: "记忆时间轴", render: () => renderMemoryTimeline() },
    { key: "levels", title: "等级与遗忘", render: renderMemoryLevels },
    { key: "affinity", title: "好感度", render: renderAffinityPage },
    { key: "merge", title: "主体合并", render: renderSubjectMerge },
    /* 2026-12-14：生活插件的手札同步进来，检索归这边 */
    { key: "life", title: "生活记忆", render: renderLifeMemory },
  ],
  behavior: [
    { key: "express", title: "表达", render: () => renderBehavior() },
    { key: "proactive", title: "主动找人", render: renderProactive },
  ],
  qq: [
    { key: "space", title: "空间", render: () => renderQQ() },
    { key: "avatar", title: "头像", render: renderAvatarPage },
  ],
  settings: [
    { key: "overview", title: "总览", render: renderSettingsAll },
    { key: "snapshots", title: "快照", render: renderSettingsRead },
  ],
  collab: [
    { key: "board", title: "分工总览", render: () => renderCollab() },
    /* 生活插件：手札协作单独一栏，正在开发中 */
    { key: "life", title: "生活插件", badge: "正在开发中", tone: "dev", render: renderCollabLife },
    { key: "peers", title: "外部插件", render: renderCollabPeers },
    { key: "admin", title: "群管", render: renderAdmin },
  ],
};

const subtabsEl = document.getElementById("subtabs");

function subsOf(name) {
  return SUBTABS[name] || [];
}

function paintSubtabs() {
  if (!subtabsEl) return;
  const subs = subsOf(currentView);
  if (!subs.length) {
    subtabsEl.hidden = true;
    subtabsEl.innerHTML = "";
    return;
  }
  subtabsEl.hidden = false;
  subtabsEl.innerHTML = subs
    .map(
      (sub) =>
        `<button class="subtab${sub.key === currentSub ? " is-active" : ""}" data-sub="${esc(sub.key)}">${esc(
          sub.title
        )}${
          sub.badge
            ? `<i class="subtab-badge ${esc(sub.tone || "")}" style="margin-left:6px;padding:1px 6px;border-radius:999px;font-style:normal;font-size:10.5px;line-height:1.6;border:1px solid currentColor;opacity:.66;white-space:nowrap">${esc(sub.badge)}</i>`
            : ""
        }</button>`
    )
    .join("");
  subtabsEl.querySelectorAll("[data-sub]").forEach((btn) => {
    btn.onclick = () => setSub(btn.dataset.sub);
  });
}

function setSub(key) {
  const subs = subsOf(currentView);
  const hit = subs.find((sub) => sub.key === key);
  if (!hit) return;
  currentSub = hit.key;
  // 切换人物页的子页时回到列表，否则从详情切到关系网会显示错东西
  if (currentView === "people") relationKey = "";
  applyHash(`#${currentView}/${currentSub}`);
  paintSubtabs();
  render();
}

function setView(name, sub) {
  if (!VIEWS[name]) return;
  settingsCache = null;
  // 从别的视图进来时，人物页要回到名册，不能停在上次看的那个人身上
  if (name !== "people") relationKey = "";
  currentView = name;
  const subs = subsOf(name);
  if (subs.length) {
    const hit = sub ? subs.find((item) => item.key === sub) : null;
    currentSub = (hit || subs[0]).key;
  } else {
    currentSub = "";
  }
  titleEl.textContent = VIEWS[name].title;
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.classList.toggle("is-active", btn.dataset.view === name);
  });
  const target = currentSub ? `#${name}/${currentSub}` : `#${name}`;
  applyHash(target);
  paintSubtabs();
  render();
  view.scrollIntoView({ block: "start" });
}

/* 页面可能在非浏览器环境被加载（渲染冒烟测试），这两处都要兜住 */
function readHash() {
  try {
    return String(window.location.hash || "");
  } catch (err) {
    return "";
  }
}

function applyHash(target) {
  try {
    if (!target) return;
    if (window.location.hash === target) return;
    history.replaceState(null, "", target);
  } catch (err) {
    /* 没有 history 就只改内部状态 */
  }
}

function parseHash() {
  const raw = readHash().replace(/^#/, "");
  if (!raw) return { view: "overview", sub: "" };
  const [name, sub] = raw.split("/");
  return { view: VIEWS[name] ? name : "overview", sub: sub || "" };
}

/* 渲染串行化。
 *
 * 以前 render() 直接 await 渲染函数，而渲染函数自己在结尾写 view.innerHTML。
 * 连点两个板块时会有两个请求并发，谁后返回谁覆盖——表现就是「点日记，弹出来的是记忆」。
 *
 * 现在同一时刻只跑一个渲染任务，后到的只记下「目标变了」，等当前这个跑完再看要不要重画。
 * 过时的目标直接丢弃，不会覆盖。
 */
/* 渲染抢占式执行。
 *
 * 以前 render() 直接 await 渲染函数，而渲染函数自己在结尾写 view.innerHTML。
 * 连点两个板块时会有两个请求并发，谁后返回谁覆盖——表现就是「点日记，弹出来的是记忆」。
 *
 * 更麻烦的是日记页：它写完骨架之后还要 await 挂载书页组件，
 * 子组件的写入比队列还晚，照样能盖掉新页面。
 *
 * 所以两层：① 每次切换立刻认领视图（ownerView），不等上一个跑完；
 * ② innerHTML 守卫只放行「当前视图」的写入，迟到的旧写入直接丢掉。
 */
(async function guardViewHtml() {
  const desc = Object.getOwnPropertyDescriptor(Element.prototype, "innerHTML");
  if (!desc || !desc.set) return;
  Object.defineProperty(view, "innerHTML", {
    configurable: true,
    get() {
      return desc.get.call(this);
    },
    set(html) {
      const owner = this.dataset ? this.dataset.ownerView : "";
      if (owner && owner !== currentView) return;   // 迟到的旧视图写入，丢掉
      desc.set.call(this, html);
    },
  });
})();

const viewCache = new Map();

/* 读取中：桥是 RPC，一个请求只有「等」和「回来」两个状态，中间没有可度量的进度。
   所以不编百分比，只显示已经等了多久 —— 这条信息是真的，而且比进度条有用。 */
let elapsedTimer = 0;
let elapsedStart = 0;

function elapsedPaint() {
  const host = typeof view !== "undefined" ? view : document;
  const text = host.querySelector(".sk-text");
  if (!text) return;
  const sec = Math.max(0, (Date.now() - elapsedStart) / 1000);
  text.textContent = `正在读取 · 已等 ${sec.toFixed(1)}s`;
}

function startProgress() {
  elapsedStart = Date.now();
  elapsedPaint();
  if (elapsedTimer) clearInterval(elapsedTimer);
  elapsedTimer = setInterval(elapsedPaint, 100);
}

function stopProgress() {
  if (elapsedTimer) {
    clearInterval(elapsedTimer);
    elapsedTimer = 0;
  }
}

function loadingHtml() {
  return `<div class="sk-wrap">
    <span class="sk-spin"></span>
    <span class="sk-text">正在读取 · 已等 0.0s</span>
  </div>`;
}

async function render(opts) {
  /* silent = 站内刷新（切页签、切筛选、保存后重画）：
     不清屏、不塞 loading、也不先拿旧内容覆盖 —— 就让现有画面留着，
     等数据到手后渲染函数自己一次性替换。否则每次点按钮都要闪一下：
     清屏 → 转圈 → 重画，数据走 bridge 那几十上百毫秒就是闪的那一下。 */
  const silent = !!(opts && opts.silent);
  const jobView = currentView;
  const jobSub = currentSub;
  const bootAt = performance.now();
  const subs = subsOf(jobView);
  const active = subs.length ? subs.find((sub) => sub.key === jobSub) || subs[0] : null;
  if (active) currentSub = active.key;

  /* 立刻认领：不等上一个渲染任务结束，旧任务的后续写入会被守卫丢弃 */
  try {
    view.dataset.ownerView = jobView;
  } catch (err) {}

  /* 页面缓存：切回已经看过的板块时先放上次的内容，再在后台刷新。
     真正的秒开靠 get() 里的数据缓存（跨 iframe 存活）；这层只是数据没命中时的兜底，
     所以寿命放宽到 2 分钟——30 秒太短，看两眼就过期了。 */
  const cacheKey = `${jobView}/${currentSub}`;
  const hit = viewCache.get(cacheKey);
  const fresh = hit && Date.now() - hit.at < 120000;
  if (silent) {
    // 什么都不做：保住当前 DOM
    stopProgress();
  } else if (fresh) {
    view.innerHTML = hit.html;
    stopProgress();
  } else {
    view.innerHTML = loadingHtml();
    startProgress();
  }

  try {
    if (active) await active.render();
    else await VIEWS[jobView].render();
    /* 渲染完成后把这版内容记下来，下次切回来先显示它 */
    if (jobView === currentView && view.dataset.ownerView === jobView) {
      try {
        viewCache.set(cacheKey, { html: view.innerHTML, at: Date.now() });
      } catch (err) {}
    }
  } catch (err) {
    /* 视图已经切走的话，这里也别把错误糊到新页面上 */
    if (view.dataset.ownerView === currentView) {
      view.innerHTML = `<div class="empty">出错了：${esc(err.message)}</div>`;
    }
  } finally {
    stopProgress();
    // 本次页面渲染耗时：直接写在页脚，不用开控制台也知道多慢
    const cost = ((performance.now() - bootAt) / 1000).toFixed(1);
    try {
      let badge = document.getElementById("load-cost");
      if (!badge) {
        // 挂 body 底部会被夜间界面盖住，改成顶部正中 + 底色，一定看得见
        badge = document.createElement("span");
        badge.id = "load-cost";
        badge.style.cssText = [
          "position:fixed", "top:4px", "left:50%", "transform:translateX(-50%)",
          "z-index:2147483647",
          "padding:3px 10px", "border-radius:0 0 8px 8px",
          "font:11px/1.5 ui-monospace,Consolas,monospace",
          "color:#0e1512", "background:#c8f0dc",
          "box-shadow:0 2px 8px rgba(0,0,0,.35)",
          "pointer-events:none", "white-space:nowrap",
        ].join(";");
        document.documentElement.appendChild(badge);
      }
      if (badge) {
        const slow = REQ_TIMES.reduce(
          (acc, item) => (item.ms > (acc ? acc.ms : 0) ? item : acc),
          null
        );
        const tail = slow
          ? ` · 最慢 ${String(slow.path).replace(/^page\//, "")} ${slow.ms}ms`
          : "";
        badge.textContent = `加载 ${cost}s${tail}`;
        badge.title = "如果最慢是几十毫秒，说明慢在渲染而不是接口";
      }
      console.info(`[congling] ${jobView} 渲染 ${cost}s`, REQ_TIMES.slice(-8));
    } catch (err) {}
    /* 自检：如果这个任务跑完时用户已经切到别的视图，说明它的写入最多只能算「迟到」，
       而 innerHTML 守卫分不清是谁在写（dataset 是共享的），所以这里直接重画一次当前视图。
       代价是一次闪烁，换的是「点哪个看到哪个」。 */
    if (jobView !== currentView) {
      setTimeout(() => {
        if (currentView !== jobView) render();
      }, 0);
    }
  }
}

/* ------------------------------------------------------------------ 配置卡 */
/* 每个板块只摆核心项，其余收进「高级」。 */
const CORE_KEYS = {
  basic: ["enabled", "enable_private", "enable_group", "platforms"],
  persona: ["active_hours", "version_history_limit"],
  humanize: ["reply_threshold", "max_bubbles_private", "max_bubbles_group", "think_delay_base", "quote_probability"],
  guard: ["strip_emoji", "strip_trailing_period", "max_chars_per_bubble"],
  perception: ["expand_forward", "image_describe", "voice_transcribe"],
  memory: ["enabled", "inject_top_k", "forgetting.mode", "levels.enabled", "affinity.enabled", "user_profile.enabled"],
  capability: ["enabled", "groups", "rate_limit_per_min"],
  qq_extra: ["qzone_mode", "qzone_auto_post", "qzone_daily_max", "avatar_auto_change", "poke_enabled"],
  compat: ["mode", "yield_humanize", "yield_memory", "yield_rhythm"],
  debug: ["decision_log", "verbose"],
};

/* ---- 模型下拉：AstrBot 自带的 select_provider 只会列对话模型，向量模型得自己取 ---- */
let PROVIDERS = { chat: [], embedding: [] };

function providerKind(path) {
  const p = String(path || "");
  if (!/provider_id$/.test(p)) return "";
  return /embedding/i.test(p) ? "embedding" : "chat";
}

async function loadProviders(force) {
  if (!force && (PROVIDERS.chat.length || PROVIDERS.embedding.length || PROVIDERS.__loaded)) {
    return PROVIDERS;
  }
  try {
    const data = await get("page/providers");
    PROVIDERS = {
      chat: data.chat || [],
      embedding: data.embedding || [],
      __loaded: true,
    };
  } catch (err) {
    PROVIDERS = { chat: [], embedding: [], __loaded: true };
  }
  return PROVIDERS;
}

function providerSelectHtml(item) {
  const kind = providerKind(item.path);
  const list = PROVIDERS[kind] || [];
  const value = String(item.value == null ? "" : item.value);
  const head = `<option value=""${value ? "" : " selected"}>${
    kind === "embedding" ? "（不走向量检索）" : "（用默认模型）"
  }</option>`;
  const body = list
    .map(
      (p) =>
        `<option value="${esc(p.id)}" ${p.id === value ? "selected" : ""}>${esc(p.name || p.id)}</option>`
    )
    .join("");
  // 配置里存着、但当前环境已经删掉的那个 ID，也要让它显示出来，别静默清空
  const extra =
    value && !list.some((p) => p.id === value)
      ? `<option value="${esc(value)}" selected>${esc(value)}（当前已配置）</option>`
      : "";
  return `<select data-path="${esc(item.path)}" data-type="string">${head}${body}${extra}</select>`;
}

async function loadSettings(force) {
  if (settingsCache && !force) return settingsCache;
  await loadProviders(force);
  settingsCache = await get("page/settings");
  return settingsCache;
}

function pickGroup(data, name) {
  return (data.groups || []).find((group) => group.name === name) || null;
}

function controlHtml(item) {
  const path = esc(item.path);
  const value = item.value;
  if (providerKind(item.path)) {
    return providerSelectHtml(item);
  }
  if (item.type === "bool") {
    const on = value === true || value === "true" || value === 1;
    return `<label class="switch">
      <input type="checkbox" data-path="${path}" data-type="bool" ${on ? "checked" : ""} />
      <span>${on ? "开" : "关"}</span>
    </label>`;
  }
  if (Array.isArray(item.options) && item.options.length) {
    return `<select data-path="${path}" data-type="enum">${item.options
      .map(
        (opt) =>
          `<option value="${esc(opt)}" ${String(opt) === String(value) ? "selected" : ""}>${esc(opt)}</option>`
      )
      .join("")}</select>`;
  }
  if (item.type === "int" || item.type === "float") {
    return `<input type="number" step="${item.type === "int" ? "1" : "0.01"}"
      data-path="${path}" data-type="${esc(item.type)}" value="${esc(value)}" />`;
  }
  if (item.type === "text") {
    return `<textarea data-path="${path}" data-type="text">${esc(value)}</textarea>`;
  }
  if (item.type === "list") {
    const text = Array.isArray(value) ? value.join("\n") : String(value == null ? "" : value);
    return `<textarea data-path="${path}" data-type="list" placeholder="一行一条">${esc(text)}</textarea>`;
  }
  return `<input type="text" data-path="${path}" data-type="string" value="${esc(value)}" />`;
}

function rowHtml(item, compact) {
  // 核心项：提示收进取问号气泡，省地方；高级项：直接把 hint 摊开写清楚
  if (compact && item.hint) {
    return `<div class="cfg-row">
      <div class="cfg-label">${esc(item.label)}<span class="tip" tabindex="0" role="button" aria-label="说明" data-tip="${esc(
      item.hint
    )}">?</span></div>
      <div>${controlHtml(item)}</div>
    </div>`;
  }
  const hint = item.hint ? `<span class="hint">${esc(item.hint)}</span>` : "";
  return `<div class="cfg-row">
    <div class="cfg-label">${esc(item.label)}${hint}</div>
    <div>${controlHtml(item)}</div>
  </div>`;
}

function configCard(group, options) {
  if (!group) return "";
  const opts = options || {};
  const coreKeys = CORE_KEYS[group.name] || [];
  const core = group.items.filter((item) => coreKeys.includes(item.key));
  const rest = group.items.filter((item) => !coreKeys.includes(item.key));
  const uid = `grp-${group.name}`;

  /* expandAll：全部铺开、全部卡片化。
     QQ 页那种"一眼看全所有参数"的场景用它。
     两件事必须一起做，否则页面会很乱：
       1. core 和 rest 要**合并进同一个网格**——一半两列行、一半卡片，看着像两个页面拼的；
       2. exclude 掉已经做成功能卡片的 key，不然同一个开关在上下两处各出现一次。
  */
  const expandAll = !!opts.expandAll;
  const exclude = new Set(opts.exclude || []);

  if (expandAll) {
    const all = group.items.filter((item) => !exclude.has(item.key));
    /* 注意：两套皮肤里的 .cfg-row 都是 display:grid 两列
       （style.css: 250px 1fr；night.css: minmax(0,1fr) minmax(190px,320px)）。
       只写 flex-direction:column 是没用的——所以这里必须把 grid 也一起压掉，
       否则卡片里左列会被挤到 0 宽，文字就一个字一行竖着排。
       用 !important 是因为要同时覆盖 day / night 两套皮肤的同名规则。 */
    const gridStyle = `<style>
      .cfg-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(228px,1fr));
        gap:10px;margin-top:12px;align-items:stretch}
      /* 卡片内部：标签在上、控件贴底。
         描述文字行数不一样时，如果不把控件压到底，同一排的输入框会高低参差。 */
      .cfg-grid .cfg-row{display:flex!important;flex-direction:column!important;
        justify-content:flex-start!important;gap:8px!important;align-items:stretch!important;
        background:var(--bg-soft);border:1px solid var(--line);border-radius:10px;
        padding:12px 14px 13px;margin:0;min-height:0;border-bottom:0!important}
      .cfg-grid .cfg-row > div{display:block!important;width:100%!important;
        min-width:0!important;justify-content:flex-start!important}
      .cfg-grid .cfg-row > div:last-child{margin-top:auto!important}
      .cfg-grid .cfg-row .cfg-label{font-size:12px;color:var(--ink-soft);line-height:1.5;
        word-break:normal;overflow-wrap:anywhere}
      .cfg-grid .cfg-row .hint{display:block;margin-top:3px;font-size:10.5px;
        color:var(--ink-faint);line-height:1.5}
      .cfg-grid .cfg-row input,.cfg-grid .cfg-row select,.cfg-grid .cfg-row textarea{
        width:100%!important;box-sizing:border-box;max-width:none!important}
      /* textarea 按行数收一点，别一个就算整排高度 */
      .cfg-grid .cfg-row textarea{min-height:58px!important}
      .cfg-grid .cfg-row .switch{justify-content:flex-start}
    </style>`;
    return `<section class="cfg-group" id="${uid}">
      ${gridStyle}
      <div class="cfg-head">
        <h3>${esc(opts.title || group.title)}</h3>
        <p>${esc(firstSentence(opts.desc || group.desc, 60))}</p>
      </div>
      ${all.length ? `<div class="cfg-grid">${all.map((item) => rowHtml(item, false)).join("")}</div>` : ""}
    </section>`;
  }

  const restHtml = rest.length
    ? `<details class="adv">
        <summary>高级设置（${rest.length} 项）</summary>
        ${rest.map((item) => rowHtml(item, false)).join("")}
      </details>`
    : "";

  return `<section class="cfg-group" id="${uid}">
    <div class="cfg-head">
      <h3>${esc(opts.title || group.title)}</h3>
      <p>${esc(firstSentence(opts.desc || group.desc, 60))}</p>
    </div>
    ${core.map((item) => rowHtml(item, true)).join("")}
    ${restHtml}
  </section>`;
}

function collectChanges(root) {
  const changes = {};
  root.querySelectorAll("[data-path]").forEach((el) => {
    const path = el.dataset.path;
    const type = el.dataset.type;
    if (type === "bool") changes[path] = el.checked;
    else if (type === "int" || type === "float") changes[path] = Number(el.value);
    else if (type === "timerange") {
      const a = el.querySelector(".tr-a");
      const b = el.querySelector(".tr-b");
      const start = a ? a.value : "";
      const end = b ? b.value : "";
      changes[path] = start && end ? `${start}-${end}` : start || end || "";
    } else changes[path] = el.value;
  });
  return changes;
}

function bindConfigCards(root) {
  root.querySelectorAll(".switch input").forEach((box) => {
    box.onchange = () => {
      const label = box.parentElement.querySelector("span");
      if (label) label.textContent = box.checked ? "开" : "关";
    };
  });
  // 概率滑块：拖的时候数字跟着走
  root.querySelectorAll(".pct-input").forEach((slider) => {
    const num = slider.parentElement.querySelector(".pct-num");
    slider.oninput = () => {
      if (num) num.textContent = Math.round(Number(slider.value) * 100) + "%";
    };
  });
}

/** 每页一个保存按钮：提交本页所有配置项。 */
function bindPageSave() {
  const btn = document.getElementById("page-save");
  if (!btn) return;
  btn.onclick = async () => {
    const msg = document.getElementById("page-msg");
    if (msg) msg.textContent = "保存中…";
    try {
      const result = await post("page/settings/save", { changes: collectChanges(view) });
      settingsCache = null;
      const note = `已保存 ${result.applied} 项${result.saved ? "" : "（未写入文件）"}`;
      if (currentView === "night") await renderNight();
      else if (currentView === "diary") {
        if (isNightUI() && typeof njDiaryPage === "function") await njDiaryPage();
        else await renderDiary();
      }
      const again = document.getElementById("page-msg");
      if (again) again.textContent = note;
    } catch (err) {
      if (msg) msg.textContent = err.message;
    }
  };
}

function pageActions(label) {
  return `<div class="page-actions">
    <button class="primary" id="page-save">${esc(label || "保存本页设置")}</button>
    <span class="saved" id="page-msg"></span>
  </div>`;
}

/* ------------------------------------------------------------------ 概览 */
/* ------------------------------------------------------------------ 更新日志
   0.7.3 → 1.0.0 的大更新。三块：出了什么问题、怎么修的、新功能在哪找。 */
function changelogHtml(key) {
  const sec = (title, inner) => `<h4 style="margin:16px 0 8px;font-size:14px;color:var(--accent,#c8a86a)">${title}</h4>${inner}`;
  const item = (head, body) => `<li><b>${head}</b><span>${body}</span></li>`;
  const ul = (inner) => `<ol class="cl-list">${inner}</ol>`;

  const merged = ul([
    item("发现并修复「唤醒后无响应」的问题",
      "唤醒时仅更新状态标志，未记录起始时间与待补会话，状态机无法完成转移。修复后统一出口写入状态、起始时间、待补会话三项，并增加 5 分钟超时兜底。"),
    item("发现并修复「睡眠与唤醒状态未区分」的问题",
      "判定逻辑将 waking 视同 asleep，唤醒瞬间的消息仍被拦截。修复后 is_asleep() 仅匹配 asleep，waking 由独立方法判定。"),
    item("发现并修复「补看消息从未执行」的问题",
      "缺少常量导入，函数入口即抛异常并被兜底吞掉。修复后补全导入，该流程首次可正常执行。"),
    item("发现并修复「作息依赖消息驱动」的问题",
      "无独立心跳，无消息时状态机停止推进。修复后启动流程注册节拍任务，周期 60 秒，tick 按 last_tick 补算。"),
    item("发现并修复「主动调度周期错误」的问题",
      "调度挂载于小时级任务，实际周期为设计值的 60 倍。修复后迁至心跳循环，恢复分钟级。"),
    item("发现并修复「精力补算偏移」的问题",
      "以终点时刻的阶段系数乘整段时长，深睡区间被低估。修复后按阶段边界切分、逐段以中点系数累加，同一场景 594 修正为 724.8。"),
    item("发现并修复「并发会话记忆串扰」的问题",
      "注入查询读取全局「最后一条消息」，多会话并发时取到其他会话内容。修复后将消息挂载至 event，各模块从 event 读取。"),
    item("发现并修复「跨会话召回缺少受众边界」的问题",
      "检索条件仅限定 persona，未限定 subject，候选池覆盖全库。修复后拆分为普通用户四档与管理员三档，默认收在最保守一档。"),
    item("发现并修复「人格键名不一致」的问题",
      "部分查询读取 persona.id 而非 persona_id。修复后统一为 persona_id。"),
    item("发现并修复「主体识别错误」的问题",
      "整批草稿沿用最后发言人，模型输出称谓被当作主键，同一人被拆成多条并导致好感度重复结算。修复后按证据反查真实发送者、优先使用 subject_key 入库，并提供历史数据合并工具。"),
    item("发现并修复「等级 0 被降级」的问题",
      "int(x or 3) 将 0 转为 3，不可遗忘标记失效。修复后仅 None 取默认值，0 原样保留。"),
    item("发现并修复「否定语义未参与去重」的问题",
      "相似度基于字符重合，肯定与否定被判 94% 相同并合并。修复后否定、数字、时间差异均判为不相似。"),
    item("发现并修复「抽取水位超前」的问题",
      "输入按 6000 字符截断，水位却推进至整批末尾，尾部不再抽取。修复后仅推进至实际送入模型的行，解析成功需完整结构。"),
    item("发现并修复「语音转写始终失败」的问题",
      "调用不存在的 hub.mode()，异常被吞，STT 服务同时未启用。修复后改为 hub.route() 并启用 provider。"),
    item("发现并修复「画像读取异常」的问题",
      "profiles.get() 调用未定义的 _loads()，存在画像数据即抛异常。修复后补全该方法。"),
    item("发现并修复「道别提示被屏蔽」的问题",
      "prompt_hint() 在 asleep 分支提前返回，待睡状态同样命中。修复后条件改为「asleep 且无待睡意图」。"),
    item("发现并修复「归档数据损坏」的问题",
      "空 msg_id 以 IS '' 去重导致首条之后全部丢弃，blocks_json 硬截断产生非法结构。修复后空 id 生成合成键，超长内容从尾部整块丢弃。"),
    item("发现并修复「输出清洗误删正文」的问题",
      "emoji 正则包含箭头区 U+2190–U+21FF。修复后该区间移出正则，正文箭头不再被移除。"),
    item("确认「流式输出跳过分句」为设计行为",
      "流式边生成边发，分句会破坏体验，故代码中明确跳过。未作修改，与分句功能互斥。"),
    item("发现并修复「交互元素不可见」的问题",
      "加减按钮默认 opacity: 0，依赖 hover 触发，移动端无悬停行为。修复后改为常显，尺寸 18→32（触屏 40）。"),
  ]);

  const FEATURES = [
    {
      name: "主体合并",
      path: "记忆 → 主体合并",
      intro: "把同一个人被拆出来的多个称呼合并成一条。",
      how: "点「扫描重复主体」，系统按已确认的别名匹配出候选，每行显示「旧称呼 → 目标 → 匹配依据 → 关联记忆数」。勾选后点「合并选中」，需要再点一次确认。",
      note: "合并会同时迁移记忆、合并好感度、把旧称呼写进别名。操作不可逆，但有撤销通道。",
    },
    {
      name: "合并撤销",
      path: "合并成功后原地出现",
      intro: "每次合并生成一个批次号，可整批退回。",
      how: "合并完成后原按钮位置会出现「撤销这次合并」，旁边带批次号。点击即回滚该批次涉及的全部记忆与主体。",
      note: "若合并之后目标主体上已产生新记忆，撤销会被拒绝并给出原因 —— 避免把新数据一起带回旧主体。",
    },
    {
      name: "跨会话检索分档",
      path: "记忆 → 记忆设置",
      intro: "控制「除了当前会话，还能去哪些会话里找记忆」。",
      how: "在「记忆设置」页第一块就是记忆设置卡片，不用再展开，共四项：允许跨会话检索（总开关）、普通用户档、管理员档、白名单。三档含义：off 只查当前会话；same_user / self 只查这个人自己说过的话；all 查全库。",
      note: "默认收在最保守一档：管理员也看不到别人的私聊。选 all 时面板会提示模型可能复述他人私密内容。",
    },
    {
      name: "诊断轨迹",
      path: "GET /diagnostics",
      intro: "统一记录各阶段的执行结果，用于回答「为什么这个功能没生效」。",
      how: "环形缓冲保留最近 60 条，每条记录阶段名与若干关键字段（会话、模式、命中与否）。只记结构不记正文，异常只记类型。",
      note: "排查顺序建议：先看轨迹确认走的是哪个分支，再对照问题列表定位。",
    },
    {
      name: "好感度手动编辑",
      path: "记忆 → 好感度",
      intro: "排行榜每一行都带加减按钮，可直接调整分数。",
      how: "按钮常显，尺寸较上一版放大一倍（触屏再放大）。点击后立即生效，行内数字同步更新。",
      note: "手动修改不等于冻结：默认仍参与每日结算，只有开启 manual_override 才会停用自动加减。行内文案会写明当前处于哪种状态。",
    },
    {
      name: "日维护幂等",
      path: "自动生效",
      intro: "同一天内重复触发的维护只执行一次。",
      how: "以「人格 + 业务日」作为标记，维护成功后才写入。插件重启、定时器抖动、多实例并存都不会导致重复衰减。",
      note: "无需配置。中途异常不会写入标记，下次仍会重试。",
    },
    {
      name: "全局提示层",
      path: "全站生效",
      intro: "所有说明气泡改为固定定位，不再被容器裁切。",
      how: "鼠标悬停或键盘聚焦时显示，位置自动避让视口边缘；上方空间不足时翻到下方。",
      note: "此前采用 CSS 伪元素实现，在带 overflow: hidden 的折叠面板内会被裁掉，靠近屏幕边缘时也会溢出。",
    },
  ];

  /* 版本块：版本号大字，副标题小字，日期靠右 */
  const ver = (num, tag, date, lead, inner, latest) => `
    <section class="cl-ver${latest ? " latest" : " older"}">
      <div class="cl-ver-head">
        <span class="cl-ver-num">${num}</span>
        <span class="cl-ver-tag">${tag}</span>
        <span class="cl-ver-date">${date}</span>
      </div>
      ${lead ? `<p class="cl-ver-lead">${lead}</p>` : ""}
      ${inner}
    </section>`;

  /* ---------------- 1.1.0 · 2026-11-02 ---------------- */
  const v110 = ul([
    item("发现并修复「插件重载后有一半任务不再运行」的问题",
      "所有后台任务都是裸 create_task，没有持有引用。重载或退出时既不会取消也不会等待，旧任务和新任务并存或直接消失。修复后统一走 spawn_background 托管，加 _stopping 闸门，退出时按 cancel → gather → flush → close 固定顺序回收。"),
    item("发现并修复「精力值一直停着不动」的问题",
      "作息心跳挂在每小时一次的清理循环里，一天只跑 24 次，白天没人说话时精力冻住，也不会自然醒。修复后拆出独立心跳（默认 60 秒），内部按 last_tick 补算，漏拍和重启都能补齐。"),
    item("发现并修复「状态只在内存里，重启就回退」的问题",
      "night.state 只在有事件时才落盘。修复后每拍保存，疲劳轮次和起点一并持久化；醒来那一刻的睡眠阶段也从内存变量改成写 kv，重启后语气不会丢。"),
    item("发现并修复「在别的群问起同一个人，她说记不得」的问题",
      "召回只有「当前会话」和「公共」两层，没有「关于这个人」这一层。修复后引入三套稳定标识（user / session / actor），召回改成会话层、个人层、公共层三层。"),
    item("发现并修复「问她『你还记得我吗』答不上来」的问题",
      "这类问句里没有可用于关键词匹配的实词。修复后加元问题特判，按 about_ref 直接取高等级记忆；三层全空时再按 importance × decay 兜底，标记为弱相关。"),
    item("发现并修复「记忆搜索工具永远返回没找到」的问题",
      "工具走的是空主体检索，在候选层里等于「只查公共记忆」，而全库只有一条。修复后工具接 takes_event，用当前会话加发言人构造标识；拿不到事件时退成全库，私聊一律不碰。"),
    item("发现并修复「跨会话开了 all 档也不生效」的问题",
      "只做了三层候选，all 没有对应实现。修复后补全库层，并用 LIKE 粗筛——否则几千条里按重要度取前八百会把目标挤出去。"),
    item("发现并修复「补完候选还是排不出来」的问题",
      "候选池同质导致词频权重被拉平，含「你 / 还 / 吗」的条目反而排前。修复后按实词命中加权，排除虚词和「记得 / 知道」这类元词。"),
    item("发现并修复「每 15 秒两条数据库报错，记忆抽取停摆」的问题",
      "代码查的列在真实库里不存在，而重建迁移包在版本号判断里——真实库的版本号比代码里的高，迁移永远不执行。修复后迁移改成看实际表结构：列不在就补，不再比版本号。"),
    item("发现并修复「迁移期间心跳和抽取全部 database is locked」的问题",
      "迁移整段包了排他事务，连上库那一瞬间就抢写锁，而迁移要扫三万多行归档。修复后回到不包大事务的做法：结构变更先提交，回填每五百条分批提交，失败只记警告不阻塞启动。"),
    item("发现并修复「another row available 之后连接状态错乱」的问题",
      "读取查询从来没加过锁，只有写入加了。sqlite3 的连接不是线程安全的，一边取结果一边执行就会抛这个错，紧接着所有写操作都变成 locked。修复后读写共用同一把锁。"),
    item("发现并修复「回填六千多条记忆全部判成 legacy」的问题",
      "归档表的平台字段里混着三种值（正式平台名、默认名、空串），而判据要求平台集合唯一，永远不成立。修复后空串当没记录、默认名当默认值，实测解析成功从 0 变成 4906。"),
    item("发现并修复「四个 ON CONFLICT 全部抛异常」的问题",
      "四张表缺代码假设存在的唯一索引——早期用表级约束建表，但表已存在时建表语句整段跳过。修复后单独补建唯一索引，并有兜底：真有重复时只记警告。"),
    item("发现并修复「记忆主体记到了别人头上」的问题",
      "整批证据都用最后一个发言人。修复后逐条证据反查说话人，主体必须唯一命中，识别不了就丢弃而不是兜底。"),
    item("发现并修复「她说自己写过日记，其实没写」的问题",
      "自述记忆是「先写记忆、动作另行执行」，动作失败记忆还在。修复后改成先入账本、动作成功再生成记忆，日记、梦、说说、主动找人四条链统一入口。"),
    item("发现并修复「日记和梦的正文在群里被念出来」的问题",
      "修复后单条记忆存正文与公开摘要两份，由受众决定投影，群聊即使是管理员也只能拿摘要。另外堵了三个旁路：醒后梦提示、人格钩子、说说素材。"),
    item("发现并修复「同一段梦每轮都提，像卡带」的问题",
      "修复后加一次性提示预算，梦段和醒来语气分栏、各自过期时间，并移除语气里的催梦旁路。"),
    item("发现并修复「低等级的梦也往外说」的问题",
      "修复后按等级准入：一到三级不提，四级约六成、五级约九成概率提。任何等级都可检索，只是不进上下文。"),
    item("发现并修复「关机就一个梦都没有」的问题",
      "梦只在进程活着且睡着时生成，重启后只补算状态机，没有补做梦中段的逻辑。修复后新增排产表，入睡时算出整晚 REM 段逐段预生成；启动时补发 24 小时内到期的，超期标记过期。"),
    item("发现并修复「补发的梦显示还能留四天」的问题",
      "衰减按补发时刻算，等于一晚上同时拥有五段新鲜梦。修复后按实际经历时刻计算。"),
    item("发现并修复「手机上点不到日记入口和删除按钮」的问题",
      "这些按钮默认透明，只有悬停才显示。触屏没有悬停，等于入口不存在。修复后默认可见，触屏再提一档。"),
    item("发现并修复「触屏看不到提示气泡」的问题",
      "只绑了鼠标移入移出。修复后按设备分流：触屏改点击切换，点自己或点别处收起，桌面仍走悬停。"),
    item("发现并修复「做梦文案写死一小时」的问题",
      "面板改成 15 分钟这里还显示一小时。修复后文案读配置项。"),
    item("发现并修复「十个导航项在小屏上挤成一坨」的问题",
      "修复后底部导航只显示短标签，并补上刘海屏安全区，底部按钮不再被 Home 指示条压住。"),
    item("发现并修复「每启动一次就写两三份 39MB 备份」的问题",
      "备份没有任何去重，而每日维护在启动时被多个钩子各调一次。目录里七份就是 271MB。修复后加业务日标记，一天一份。"),
    item("发现并修复「图片缓存只进不出」的问题",
      "三千多条缓存从没清理过，把键值表撑大。修复后每日维护清理七天前的。"),
    item("发现并修复「连续报数据库错误但看不出是哪一列」的问题",
      "后台失败日志只记异常类型名。但不能简单加消息——里面混着模型调用、用户消息解析、密钥读取。修复后分流：数据库和文件系统异常给类型加消息，其余仍只给类型名。"),
  ]);

  const news = `<ul class="cl-paths">${FEATURES.map(
    (f) => `<li>
      <b>${f.name}</b><code>${f.path}</code>
      <span style="display:block;margin-top:6px">${f.intro}</span>
      <span style="display:block;margin-top:5px">${f.how}</span>
      <span style="display:block;margin-top:5px;font-size:calc(12.5px * var(--cl-fs, 1));opacity:.58">${f.note}</span>
    </li>`
  ).join("")}</ul>`;

  /* ---------------- 1.1.0 · 新增 ---------------- */
  const v110news = ul([
    item("三套稳定标识",
      "用户、会话、说话人各有一套固定键。名字永远不参与标识，缺失身份时明确标为待补，而不是猜一个。"),
    item("三层召回与弱相关兜底",
      "会话层、个人层、公共层分开检索，另有全库层供跨群查找。"),
    item("自称识别与别名",
      "从「我叫 X / 叫我 X / 我是 X」里抽出称呼写进主体库，抽取时能用别名反查。规则刻意收紧：按停顿词截断、拒绝「我是群主」这类、单字不认。"),
    item("事件账本",
      "新增四状态的自身行为账本（已计划、已成功、已失败、已过期），同一终态重试幂等，不同终态互转直接拒绝。与记忆写在同一事务，失败一起回滚。"),
    item("梦境排产与补发",
      "入睡时算出整晚 REM 段，默认预生成前三段，进程在线时后续段实时生成。启动时补发 24 小时内到期的梦，不逐条播报。"),
    item("梦境检索工具",
      "任何等级都能查，但只在对方明确问起时调用。工具描述里写死了「梦想 / 白日梦 / 别做梦了 / 中国梦」不触发，不靠关键词拦截。"),
    item("素材标签与类型互斥",
      "主体是我、主体未确认、他人三档明确；历史正文永不改写。同一段经历不会在日记、说说、梦里反复出现。"),
    item("删除所有记忆",
      "四重确认：条数清单、输入固定短语、勾选并确认已备份、按钮倒计时十秒。服务端强制导出备份、单事务删除、删完回收空间、写修复日志。身份只来自框架认证，不信任请求体。"),
    item("人格简化",
      "只保留「跟随 AstrBot」一种来源。面板上三张模式卡收成一张，保存时只提交模式，不再有插件内置人设和「只用默认」两条岔路。"),
    item("桌面 / 手机视图切换",
      "默认桌面视图：整页按比例缩放，保持信息密度；响应式规则全部挂在手机视图前缀下，桌面下一条都不生效。侧栏底部有切换按钮，选择记在浏览器里。"),
    item("一次性提示预算",
      "事件 ID、次数、过期时间三件套，过期不重置额度。梦段和醒来语气各管各的。"),
    item("任务托管与诊断字段",
      "后台任务统一持有引用、退出时按序回收；召回命中数、待发放梦、未解析主体、最近心跳都能在面板看到。"),
    item("双皮肤与日记书页",
      "纸色皮肤与原皮肤一键切换，零侵入不改原有脚本；日记改成双面书页，可翻页、可拖纸角、有目录抽屉。"),
  ]);

  /* ---------------- 1.1.1 · 2026-11-03 ---------------- */
  const v111 = ul([
    item("移动端换成一整套独立界面",
      "原来手机上看桌面面板只能整页缩放，字小、按钮难点。这一版新增 mobile.html / mobile.css / mobile.js：底部五个页签、卡片流、底部弹层，设置页按 schema 动态渲染，14 组两百多项都能在手机上改。"),
    item("摘掉原来的移动端适配",
      "responsive.css（响应式规则全部挂在 html[data-layout=\"mobile\"] 下）与「桌面 / 手机视图」切换按钮一并删除，1280 整页缩放也去掉，桌面面板回到纯桌面布局。"),
    item("修掉「从手机版回桌面版会被弹回去」的隐患",
      "AstrBot 给插件页发的响应带 Referrer-Policy: no-referrer，document.referrer 拿不到值，靠 referrer 判断会失效。改成显式开关：手机版点「桌面面板」走 ?desk=1，桌面版看到它就不再往回踢。"),
    item("修掉「日记和梦的素材把昵称当第三人称」的问题",
      "素材行只带了 sender_name，模型照着写成「某某一早发了好几条」。改成用 sender_id 判主语：自己写过的话记作「我」，别人的一律写「对方」，群聊也不再拼昵称。"),
  ]);
  const v111news = ul([
    item("手机端五个页签",
      "概览（人格名 / 精力 / 记忆数 / 最近决策）、记忆（检索、改等级、删）、长夜（精力环、让她睡、叫醒、补梦、去爬）、日记（写一篇、衬线体阅读页、置顶）、更多（人格、设置、工具、好感度、主动找人、QQ 空间、诊断）。"),
    item("手机端专门处理的事",
      "可点区域 ≥ 44px、100dvh 加安全区、底部弹层、自绘下拉刷新、输入框字号 ≥ 16px；避开 color-mix 和可选链，X5 与微信内置浏览器也能开。"),
  ]);

  /* ---------------- 1.2.0 · 2026-11-07 · 修复 ---------------- */
  const v120 = ul([
    item("好感度页卡住九秒",
      "排行榜的过滤条件要对四百多个主体逐个反查「这个 id 是不是群号」，而 msg_archive 有五万三千行却没有对应索引，等于四百多次全表扫。补上 (session_kind, session_id) 索引后，同一条查询 9000ms → 1ms。"),
    item("记忆总览打开要等",
      "统计、未读数、会话列表、注入档位是四条独立查询串行执行。合并成一条聚合查询，并给 (status, created_at) 建索引，单次 22ms → 0ms。"),
    item("好友动态一直读不到内容",
      "该接口返回的不是 JSON：键没有引号、字符串用单引号、HTML 里的尖括号写成 \\x3C，标准解析必然失败，异常又被上层兜住，表现成「最近没什么动静」。改为字符串感知的逐字符扫描，能正确切出每条动态。"),
    item("动态正文混着昵称、浏览数、点赞人",
      "原来整段 HTML 去标签，把渲染层的所有文字都卷了进来。改为只取正文容器 f-info，图片只从 img-box 里找，并按 appid、typeid、图床域名过滤广点通广告。"),
    item("头像库存不进图片",
      "接口只有信任、取消信任、删除、改标签四个动作，压根没有入库分支，add_bytes 从上线起没被调用过一次。补上上传动作，顺带把两套皮肤都加上「存一张」按钮。"),
    item("空间点赞接口返回 500",
      "常见实现里的 emotion_cgi_like 已经不可用。真正可用的是 internal_dolike_app，参数还要求 unikey 与 curkey —— 它们不在任何 JSON 字段里，藏在动态 HTML 的 data 属性上。"),
    item("文章里说点赞能用，但拿不到老说说的 unikey",
      "unikey 只在好友动态流里给。指定某人的历史说说走的是另一条接口，不返回这个字段，所以「给某条老说说点赞」目前做不到，已把点赞开关默认关闭。"),
    item("面板接口出问题只能靠猜",
      "新增计时中间件，每个接口的耗时写进 diag:timing。这次的九秒就是靠它直接定位到具体接口，而不是逐个怀疑缓存、桥接、资源体积。"),
  ]);

  /* ---------------- 1.2.0 · 2026-11-07 · 新增 ---------------- */
  const v120news = ul([
    item("QQ 空间发说说可以带图",
      "先传到空间图床拿回 richval 与 pic_bo，再随正文一起提交，单条最多九张。参数全部来自实测：上传走 base64 加 urlencoded（不是 multipart）、richval 固定十段且首尾为空、多张之间 richval 用制表符而 pic_bo 用逗号。"),
    item("好友动态重新可读",
      "正文、时间、配图、来源会话都能取到，纯图说说也会保留。顺手把访客上限压到每天一次 —— 刷了谁的动态，对方在最近访客里是看得见的。"),
    item("空间评论",
      "支持在说说下留言。返回被 frameElement.callback 包裹，解析器已经能剥这种外壳。"),
    item("刷到的动态会写进记忆",
      "按「看到了但没参与」的权重入库：重要度 0.42、等级 2、不计作自身经历。短于八个字又没有配图的直接跳过，避免稀释真正重要的记忆。"),
    item("空间互动三个开关",
      "主动浏览、随机评论、随机点赞各自独立，全部默认关闭，并且各有每日上限。评论比点赞克制，点赞比浏览克制 —— 越公开的行为，配额越紧。"),
    item("记忆星图",
      "把每一段记忆画成一颗星：同会话、同实体、文字相近的会连成星座，越重要的星越大越亮。可搜索、可按分类和时间筛选，点开一颗星能看到来源会话、重要度、衰减曲线和关联记忆。只读直连数据库，不写不改。"),
    item("记忆星图已上架，但要进群拿",
      "它是一个独立插件，不随本体分发。面板侧边栏新增「记忆星图」一页：预览图、功能说明、一键打开、以及复制记忆库路径。安装包与后续版本都在官方群里。"),
  ]);

  /* ---------------- 1.3.1 · 2026-11-15 · 修复 ---------------- */
  const v131 = ul([
    item("人格状态和作息提示打架",
      "人格状态按小时切四档，18:00 之后一律说「现在是晚上，你精神最好」，但它不读精力。于是 23:40、精力掉到 18% 的时候，模型会同时收到「精神最好」和「已经困了」两个相反的信号，语气就飘了。现在那段只描述此刻在做什么，困不困交给作息提示一处说。"),
    item("疲劳提示在报电量",
      "原来三档都带百分比（「精力还剩 38%」），模型只会照着复述，读起来像系统日志。现在只在精力掉到 30 以下说一句「心里在准备休息」，其余时候不吭声。而且按 allow_sleep 分岔：能睡的机器说「想早点收场」，关掉真睡的机器说「还是醒着愿意陪」——嘴上说要睡、实际永远不走，比不提醒更怪。"),
    item("时间提示打散了 prompt 前缀",
      "模型需要知道现在几点，但这句话每轮都在变。原来它跟在人格状态里，等于每轮都在打散前缀，缓存命中率白掉。现在单独抽成一句，追加在整条注入链的最末尾，前面的记忆、人格、场景一个字都不用重算。"),
  ]);

  /* ---------------- 1.3.1 · 新功能 ---------------- */
  /* ---------------- 1.4.5 · 2026-12-01 · 新增 ---------------- */
  const v145hero = `
    <div class="cl-hero">
      <span class="cl-hero-badge">重磅更新</span>
      <img class="cl-hero-img" src="./assets/compat-fish.png"
        alt="从绫 × 鱼的心 · 兼容完成" loading="lazy" />
    </div>
    ${ul([
      item("主动说话，不再空着手",
        "鱼的那边到点想开口的时候，会先翻一遍从绫记下的东西。接的是你们真聊过的事，不是干巴巴一句「在吗」。"),
      item("两套同时开，不打架",
        "心境、主动找人、长夜这三层各管各的，谁先说、什么时候说都有分寸。不会一起抢麦，也不会半夜轮流叫你。"),
      item("开箱即用，不硬绑",
        "适配层只做能力探测，不强行依赖任何插件。装了哪个记忆插件都能接上，没装就退回自己那套，不报错。"),
    ])}
    <p class="cl-hero-quote">她记下的东西，终于不只是摆在那儿了</p>
    <button class="cl-jump" type="button" data-goto="collab">
      更多兼容，移步协作页面 →
    </button>
  `;

  /* ---------------- 1.5.0 · 预告 ---------------- */
  const v150preview = `
    <div class="cl-hero">
      <span class="cl-hero-badge soon">下一版本</span>
      <img class="cl-hero-img" src="./assets/life-plugin.jpg"
        alt="从绫开始 · 我的生活 插件预告" loading="lazy" />
    </div>
    ${ul([
      item("刷抖音、看视频，评论回复一条龙",
        "她自己会去看，看完了会评论。不是转发个链接给你，是她真的看过。"),
      item("本地唱歌、点歌、语音条",
        "用本机生成，不烧额度。唱完直接发语音条。"),
      item("学画画，本地无审查",
        "画完存进自己的图库，不用每次现画。"),
      item("逛各大社媒",
        "自己去看，看到什么会记下来。"),
      item("日程库：已完成与计划",
        "她开始有「今天做了什么、明天要做什么」。"),
      item("学习流行，建立学习库",
        "追得上当下的东西，不是只记得训练集里那些。"),
      item("更多自主行为",
        "不用等被叫，自己会找事做。"),
      item("自己逛项目、自己加功能",
        "看到合适的会自己接进来试。"),
    ])}
    <p class="cl-hero-quote">独立显卡最优 · 无显卡走模型 · 手机递减，均有替代</p>
  `;

  const v142news = ul([
    item("和「鱼的心」的兼容做成了可切换的",
      "两个插件跑在同一台机器上，同一件事两边都做的话，表现就是刚问完一句过一会儿又来一句。现在每一项只问一句「这块归谁」——主动开口、作息、状态自述、长期记忆——选了谁，另一边的对应开关自动关掉，不需要去两边配置里对着改。"),
    item("记忆桥是单向的，只做鱼的接口",
      "鱼只认 fish_heart_recall 和 fish_heart_remember 两个方法，从绫把自己的记忆库包成这两个实现。只单向是硬规定：双向调用会让同一件事写两遍，记忆条数立刻翻倍。召回失败返回空、写回失败返回 false，都不抛异常——鱼那边只等 2.5 秒，抛了也是白等。"),
    item("改对方配置走白名单，带类型声明",
      "切归属要动鱼的配置，这是最危险的一步。所以只有 11 个键能写，每个都声明了期望类型。类型要写死是因为最阴的失败不是报错，而是把 false 写成字符串「false」——任何 bool(「false」) 都是 true，写完再也不会生效，表面上却一切正常。"),
    item("人物档案多了「近期」页签",
      "档案页原来两个页签，现在三个。新的这个回答「她现在的判断是什么、什么时候形成的、基于什么」：画像更新时间 / 依据条数 / 当前阶段 / 好感度四格，下面是她心里的样子、每天凌晨重写的每日反思、以及最近发生的 20 件事（按时间倒序）。"),
    item("画像挑记忆开始看新近程度",
      "以前只按重要度排，结果是三个月前的高等级记忆永远压着昨天刚发生的事。现在加了时间因子：一周内的记忆最多抬 1.5 倍，一个月前回落。只给画像用，聊天时注入记忆的排序一点没动——那边要的是稳定，不能让同一条记忆过几小时就换位置。"),
    item("工具页从「试跑」改成「能不能用」",
      "去掉每行一个的试跑按钮，改成按分组铺卡片，每张标「可用 / 已关闭」。可用是真算的：单个能力关掉、或者整个能力模块关掉，卡片都会变灰。"),
    item("QQ 页铺成功能卡片",
      "原来是一堆信息罗列，现在按「要不要 cookie」分三区，每张卡底下挂开关，点了立刻写配置。扩展设置挪到功能卡后面，全部铺开不折叠，已经从卡片接管过的七个键从表单里剔掉，不再同一页出现两次。"),
    item("手机端补齐了三个页面",
      "人物关系、群管、好感度编辑。手机页面原来停在 1.1.1，之后桌面加的协作、群管、关系都没跟上，这次一起补了。"),
  ]);

  /* ---------------- 1.4.5 · 修复 ---------------- */
  const v142fix = ul([
    item("每日反思一直查不到",
      "功能是好的，每天凌晨都在生成，但面板上永远空白。原因是写入用 subject_ref（reflect:ling:user:qq:3190568934），读取拼的是 reflect:ling:user:3190568934——少一层 qq:。修的时候还踩了两步：先命中了 11-06 的旧版，改成取最新又命中了 10-29 的，最后把 user:qq: 提到候选第一位才对上。"),
    item("头像通道一直显示不可用",
      "页头永远写「现在拿不到 bot 客户端」，实际一直是通的。接口只合了图库状态，漏了头像模块自己的状态，而 available 这个字段只在后者里。"),
    item("协作页的迷你曲线粗得像马克笔描的",
      "一条 CSS 规则写成了 .cb-page svg{width:100%}，通配所有 SVG，把 66×24 的小曲线撑到整卡宽。线跟着放大。收窄到只作用于雷达图和数据流图两个。"),
    item("QQ 页高级设置文字竖着排",
      "一个字一行。两套皮肤里的配置行本来就是 grid 两列布局，只写 flex-direction:column 毫无作用，卡片缩窄后左列被压成 0 宽。必须把 display:grid 和列定义一起覆盖。"),
    item("删废弃代码时切错边界",
      "两次都发生在整块删除上：一次吃掉了系统页整个渲染函数，一次吃掉一段又接错到别的函数上。两次都是手工重建的。这版之后动手前先备份整份文件。"),
  ]);

  const v131news = ul([
    item("永久记忆给了一套明确判据",
      "以前 taboo 标签一票定 0 级，加上老数据迁移把 protect=1 的全刷成 0 级，157 条「永久记忆」里有 77 条是普通对话（某人说自己忘记高考报名了）。现在要求「有明确对象的禁令」——「不要动 aaa 文件夹」算，「别提了」「别管我」不算，后者在中文里出现频率太高，一命中就进永久档等于没门槛。"),
    item("核心关系人这条也算永久",
      "好感度满 600 的人（不足三位取排行榜前三），他们的约定、关系、偏好类记忆，只要重要度到 0.9，就进永久档。亲近的人的关键记忆值得永存。为什么身份信息不算：名字生日记错可以纠正，没到「一破就出事」的程度，那类仍然走 4 级。"),
    item("永久记忆单独一页",
      "0 级那一档混在几万条记忆里根本翻不到。现在给单独一个页面：条数、占比、命中次数都在，每条可以「降成普通」或「忘掉」。电脑在记忆→永久记忆，手机在更多→永久记忆。"),
  ]);

  /* ---------------- 1.3.0 · 2026-11-14 · 修复 ---------------- */
  const v130 = ul([
    item("永久记忆等级 0 被读成 3",
      "int(x or 3) 遇上 mem_level=0（永久不可忘）会返回 3。全插件 8 处都这么写，实库 157 条永久记忆在展示、权重、统计里全掉回普通档，禁区保护形同虚设。现在统一走 level_of()，只把 None、空串、解析失败当默认值。"),
    item("「重写日记」是假按钮",
      "compose() 发现当天已有日记就直接返回旧文；就算绕过它，_insert 用的是 INSERT OR IGNORE，新内容也会被静默丢弃。两道门都得开：加 force 跳过短路，新增 _replace() 用 UPDATE 覆盖，同时保留置顶。"),
    item("主动找人后认不出自己说的话",
      "bot 主动问「你吃饭了么」，用户回「没有」，它反问「什么没有」。根因是三轮叠加：框架的 send_message 不写对话历史、归档里确实有那条、但注入时只按名字渲染成「绫: …」，模型认不出是自己说的。现在按 sender_id 判角色，bot 的行渲染成「我刚才说：…」，注入块开头也点明了。"),
    item("人格名残留「绫」",
      "配置里 persona.name 还写着旧名，系统提示跟随 AstrBot 人格（洛水），归档却读配置——两条路分叉，于是模型把「绫」当成别人。已统一：配置改名、归档改用 display_name()、并过滤掉拿不到时返回的占位串。前端日记签名和人格兜底里的「绫」也清掉了。"),
    item("手机端空间页字段层级读错",
      "读 data.ok、data.usable、data.feed，三个字段后端都不返回。结果未登录也显示「可用」，动态永远空白。现在读 auth.ok 与 write_allowed，动态另调 qzone/feed。"),
    item("收线词表被配置整表覆盖",
      "config.list(...) or list(STRONG)：配置只要非空，代码默认词全作废，源码里的「睡觉去」就是这么无声失效的。改成默认词加配置词合并，新增 close.removed_words 用来删默认词。"),
    item("「睡觉吧」不在任何词表",
      "补进强档：睡觉吧、去睡觉、睡吧、我去睡了、该睡了。叙述句（他说睡觉吧）和问句（睡觉吧？）仍被句式过滤挡住。"),
    item("「安静一会儿」是句空话",
      "close_minutes() 以前除了测试没有任何调用点，命中后只改了一句提示。现在真的落成 quiet_until：写进 kv、重启有效、面板能看到。"),
    item("主动找人不受安静期约束",
      "说了晚安还反过来主动戳人，比不回更怪。现在会跳过安静期。"),
    item("日记里写精力数值",
      "素材里直接喂了「精力 100」，模型照抄成「精力是满的，100」，读起来像仪表盘读数。改成感觉描述（精神是满的 / 有点乏 / 快撑不住了），并在 prompt 里禁掉数值型状态。"),
    item("人格状态和作息提示打架",
      "人格状态按小时切四档，18:00 之后一律说「你精神最好」，但它不读精力。23:40、精力掉到 18% 的时候，模型会同时收到「精神最好」和「已经困了」两个相反信号。现在人格那段只描述此刻在做什么，困不困交给作息提示一处说。"),
    item("疲劳提示在报电量",
      "原来「精力还剩 38%」「精力还剩 55%」这类句子模型只会照着复述，读起来像系统日志。现在只在精力掉到 30 以下说一句「心里在准备休息」，其余时候不吭声。"),
    item("版本号显示过期",
      "手机端兜底写死 1.1.1（4 处）、关于页写死「测试版」、左上角写死「1.1.1 · 测试版」。现在统一从 health.version 读。"),
  ]);

  const v130news = ul([
    item("QQ 空间能力全打通",
      "三个工具四个接口：read（动态 / 某人空间 / 单条全文 / 评论 / 访客）、post（发 / 删）、interact（点赞 / 评论 / 回评）。配套四条边界：删说说限 6 小时内、访客每天一次、评论 id 不外泄给模型、点赞评论只能对动态流里的条目。"),
    item("说说自动配图",
      "正文抽情绪词 → 表情包库检索 → 上传图床 → 带图发布。没有情绪词就不配图——配图是情绪的标点，不是装饰。任何一步失败都退回纯文本，不会因为配不上图把说说卡死。"),
    item("空间行为模式",
      "off 只在明确要求时动手；intent 可以有念头，带「最近发过什么」防重复和 6 小时冷却。两档都在 prompt 层注入，不动 system prompt。"),
    item("时间来源可切",
      "clock.source：beijing 固定 UTC+8（等价 Asia/Shanghai，但不用装 tzdata）、local 跟本机时区。作息窗口、起床点、最晚睡觉、日记按天归档、面板钟点全部走同一套钟。"),
    item("收线改为「安静」",
      "以前收线要么真睡、要么什么都不做，现在多了一层中间态：强档安静到下次起床点，拜拜 30 分钟，午安 75 分钟。mode 保持 awake——不做梦、不按睡眠阶段回精力、醒来也不说道别。"),
    item("安静的解除规则",
      "只有管理员的消息计数；群聊要 @ 或引用；默认 5 分钟内 2 条解除，到数就醒，不掷骰。"),
    item("设置总览",
      "15 个板块 241 项配置一页摊开。电脑端按「常改 → 少改」排序、冷门项收进折叠，改完一起保存；手机端在设置页顶部一个按钮直达。"),
    item("设置快照",
      "纯只读，一个可点控件都没有。用来核对现状、截图发人、排查「改了怎么没生效」。"),
    item("日记签名可配",
      "diary.signature，1-3 个字。留空则跟随当前人格名。"),
    item("永久记忆单独一页",
      "mem_level=0 那一档不衰减、不会被淡忘、检索永远排最前。混在几万条里翻找不着，所以给它单独一个页面：条数、占比、命中次数都在，每条可以降成普通或直接忘掉。"),
    item("时间提示挂到最后",
      "模型需要知道现在几点，但这句话每轮都在变。现在单独抽出来，追加在整条注入链的最末尾——前面的记忆、人格、场景一个字都不用重算，prompt 前缀缓存照样命中。"),
    item("手机端补齐",
      "空间页重写（登录态、账号、来源、写权限、动态一次看全）、新增发说说、新增更新日志页、新增永久记忆页。"),
  ]);

  /* ---------------- 1.2.1 · 2026-11-11 · 修复 ---------------- */
  const v121 = ul([
    item("私聊安静了，群聊还在回",
      "state.on_message 开头有一句「未启用就直接放行」，写在状态判断之前，而入睡本身并不看长夜开关。于是「长夜如梦没开、只开了收线静默」的机器上，私聊里说完晚安它真躺下了，群聊那边却因为提前返回继续有说有笑。现在只有确实没在睡才提前返回，睡着就一律拦：不分私聊群聊、不分哪个会话。"),
  ]);
  const v121news = ul([
    item("收线静默要认人了",
      "以前任何人一句晚安都能让它躺下，群里随便一个路人就能把整只 bot 按睡过去。新增 trigger_mode：whitelist 只认白名单（管理员始终算在内，默认）、admin 只认管理员、all 谁都能触发（旧行为）。名单填 QQ 号，私聊按对方、群聊按说话人判；填群号则整群放行。名单空着不是「谁都能停」，而是退回「只有管理员能停」；判定出错一律按拒绝处理。不在范围内的人说晚安，照常回一句道别，但不跟着停。"),
    item("静默是全局的，没有分会话这一档",
      "试过做「只停当前会话」，但那样等于私聊躺下了群里还能聊。既然睡了就是睡了，就只有一个开关：所有会话一起停，醒来一起醒。"),
  ]);

  /* ---------------- 下次更新计划 ---------------- */
  const vNext = ul([
    item("说说配图的图源",
      "现在能带图发，但图还得外面准备好。计划接三路：表情包库按文案检索、生图模型按语义现画、以及一个收集图库。两条通路都开时随机抽，单通路时上限三张，抽到三张以上则两路各出至少一张。"),
    item("收集图库",
      "给记忆配图，有图的记忆进统一图库，说说内容也能从图库里索引。这一版只留了表结构和接口位，没有入口，属于下个版本的主要工作量。"),
    item("说说内容去同质化",
      "现在的去重只防「同一句话发两遍」，防不住「每天都是同一种腔调」。计划三件事：素材按类型分层抽样、写作前抽一张风格卡（观察 / 碎碎念 / 物件视角 / 自嘲 / 反问）、把最近三条的开头喂回去当反向提示。"),
    item("记忆人称整理（P7）",
      "历史记忆里有三类需要分开处理：主体是她自己却写成第三人称的（例如「洛水曾表示……」）、主体是泛称的（用户、聊天机器人等）、以及别人提到她的（这类不能动）。计划做成先预览再执行、默认只处理前两类、被提及的那类必须人工勾选，每五十条一批并写修复日志，随时可回滚。"),
    item("真实环境验收",
      "现有三百多项断言全部跑在离线替身上。真实模型的措辞、真实 QQ 的发布链路、厂商侧的缓存命中率，都还没有验证过。"),
    item("移动端继续打磨",
      "底部导航的长按菜单、手势返回、横屏布局，以及小屏下的表格横向滚动。"),
    item("配置项收敛",
      "夜间分区已经涨到五十多项，其中有一部分是历史遗留的开关，计划合并掉一批。"),
  ]);

  /* ---------------- 1.4.8 · 2026-12-15 · 新增 ---------------- */
  const v148news = ul([
    item("会话统合：一脑多窗",
      "同一个主会话里选中的群聊和私聊共享一条上下文时间线，换个窗口也记得刚才说过的话。默认回复回到来源窗口，不会乱发。可建多组互不相通的主会话，一组一个队列。入口：会话 → 会话统合（手机端在 更多 → 会话统合）。"),
    item("消息防抖",
      "连着来的几条消息先攒一个窗口再一起交给模型。默认关，在 行为 → 表达 → 什么情况下回 → 消息防抖 里开；攒满条数会提前放行，开了以后「延时回复」不再重复等。"),
    item("主子会话的用量与清理",
      "/token、/会话用量 在统合窗口里多显示子会话与主会话两组用量；/reset 子 只清本窗原生上下文，/reset 主 清本组共享上下文（仅管理员）。"),
    item("自由跨群发言",
      "统合私聊里可以请她去本组的群里说一句。默认只有管理员明确要求才会代发；打开开关后由她自己判断。一次只发一个群、1~400 字。"),
  ]);
  /* ---------------- 1.4.8 · 2026-12-15 · 修复 ---------------- */
  const v148fix = ul([
    item("收线词被别人的话触发",
      "引用的原文、合并转发的记录、图片描述、语音转写里出现「晚安」，也会被当成对方在道别。现在只认本人当场打出来的字，并且限制道别句的长度。"),
    item("白天说晚安也会睡",
      "新增开关 night.close_sleep_only_in_window（默认开）：不在夜间或午间疲劳期的时候，一句「晚安」只安静一小会儿，不会一睡到明早。"),
    item("记忆保护",
      "memory.protect_all 一开，全库停止衰减，归档的也会被捞回。面板记忆页和夜航页都有开关。"),
    item("行为页与好感度页",
      "「行为 → 表达」改成左边板块、右边控件的一体面板；好感度页改成单列布局，六档设置折起来。"),
  ]);

  /* ---------------- 1.5.1 · 2026-12-28 · 修订 ---------------- */
  const v151 = ul([
    item("全量记忆备份换到本插件数据目录",
      "以前备份写到 plugin_data/congling/backups（插件数据目录外面），不好迁移也不好审计。现在改回本插件自己的 data_dir()/backups，和头像、图库、导出放同一处。"),
  ]);

  /* ---------------- 1.5.0 · 2026-12-25 · 新增 ---------------- */
  const v150news = ul([
    item("她说过的话，也能成为记忆",
      "每轮真正发出去的那句回复，现在会以她自己（sender_id=bot）的身份补记进消息归档，下一轮抽取自然把它带进原料。以前归档里只有别人说的话——她永远只能记住别人，记不住自己说过什么。"),
    item("说过 ≠ 做过",
      "「我说过要去」「我答应了」只记「我说过 / 我答应」，不因为说了就写成已经发生。人类的话用来记这个人的事实，她自己的话只能证明她说过什么。"),
    item("互动可以单独成一条",
      "「我答应下次陪他看流星」这类从双方几句话里总结出来的互动，现在也能成条，主体落在对方身上，证据可以同时列出双方。"),
    item("手机端长夜页两个总开关",
      "「长夜模式」「允许真的入睡」直接摆在长夜页顶上，不用再翻进设置；点一下即写配置并刷新本页。"),
    item("手机端「设置」入口高亮",
      "概览页的「设置」用金色单独标注，右上角加「全部配置」角标，和其他三个入口分开。"),
    item("桌面端多了「手机版」按钮",
      "桌面面板顶部加了「手机版」，带着当前皮肤跳过去；宽屏电脑上看手机版会居中并限宽 720。"),
  ]);
  /* ---------------- 1.5.0 · 2026-12-25 · 修复 ---------------- */
  const v150fix = ul([
    item("统计把自己也算进去了",
      "主动找人取「最近一条消息」、夜里爬楼的消息计数、会话活跃度统计——这几处都没排除她自己的发言。于是她刚说完话，下一轮可能被当成「对方刚说了话」或「这个会话很活跃」。现在统一只算对方的消息（sender_id 不是 bot）。"),
    item("引用里的问号连坐整条证据",
      "群里「[引用 某人：……？……]」加自己一句回答，整行带着问号，判问句时把这条证据一起判成问句丢掉。现在先剥掉「[引用 …]」前缀，只看自己写的那句。"),
    item("记忆里的自己成了第三人称",
      "模型常写成「望山让洛水…」。现在不管这条记在谁头上，正文里指她自己的一律换成「我」；记到她头上时，她自己的发言就是一手证据。"),
    item("她自己说过的话被整条否掉",
      "以前 evidence 里只要出现 bot 行，整条草稿就不收。现在按「人类行证人类事实、bot 行证她自己的话」分开判定。"),
  ]);

  // 按块返回：侧边栏「更新日志」下面挂三个二级页
  if (key === "fixes") {
    return `
      ${ver(
        "1.5.0 → 1.5.1",
        "全量记忆备份挪回本插件数据目录",
        "2026-12-28",
        "审核指出：备份原来写在 plugin_data/congling/backups（插件数据目录之外），现在固定回 data_dir()/backups。",
        v151,
        true
      )}
      ${ver(
        "1.4.8 → 1.5.0",
        "她说过的话，也算她的经历",
        "2026-12-25",
        "这一版把「她说过什么」补进长期记忆，顺手修了三处只会把她自己当成别人的统计。",
        v150fix,
        true
      )}
      ${ver(
        "1.4.6 → 1.4.8 · 重磅",
        "会话统合 · 一脑多窗",
        "2026-12-15",
        "一个洛水，几个窗口。群聊和私聊加入同一个主会话就共享上下文；还能建多组互不相通的主会话。这一版也补上了消息防抖、分开的用量与清理指令，手机端跟上。",
        v148fix,
        false
      )}
      ${ver(
        "1.4.1 → 1.4.5 · 重磅",
        "从绫 × 鱼的心，兼容完成",
        "2026-11-30",
        "",
        v145hero,
        true
      )}
      ${ver(
        "1.4.1 → 1.4.5",
        "六个「数据在、界面看不见」",
        "2026-12-01",
        "修的比加的多。最典型的是每日反思：功能一直好的，每天凌晨都在生成，但面板上永远空白——写入用一个键名，读取用另一个，少了一层前缀。同类的还有头像通道一直显示不可用。另外两次删代码切错边界，吃掉了整个函数。",
        v142fix,
        true
      )}
      ${ver(
        "1.3.0 → 1.3.1 · 新增",
        "永久记忆怎么判",
        "2026-11-15",
        "这一版给「永久记忆」立了规矩：不再是打个 taboo 标签就进，要看有没有明确对象。另外加了一条——好感度满 600 的人的关键记忆也算永久。",
        v131news,
        false
      )}
      ${ver(
        "1.3.0 → 1.3.1",
        "不再报电量",
        "2026-11-15",
        "三件事：人格状态不再和作息提示打架、疲劳提示改成只在快撑不住时说一句、时间提示挪到注入末尾不再打散前缀缓存。",
        v131,
        true
      )}
      ${ver(
        "1.2.0 → 1.3.0",
        "空间、安静与手机端",
        "2026-11-14",
        "已公布版本是 1.2.0，这一版把原本准备作为 1.2.1 的内容一并收了进来。修的比加的更值得看：157 条永久记忆的等级一直是错的，「重写日记」按钮点了没反应，主动说完话它认不出是自己说的。",
        v130,
        true
      )}
      ${ver(
        "1.2.0 → 1.3.0 · 新增",
        "这一版加了什么",
        "2026-11-14",
        "空间能力全打通、说说自动配图、时间来源可切、收线改成「安静」、设置总览与快照。",
        v130news,
        false
      )}
      ${ver(
        "1.2.0 → 1.2.1",
        "睡觉这件事",
        "2026-11-11",
        "这一版只动一件事：谁能让它停下，以及停下之后是不是真的全停了。",
        v121,
        true
      )}
      ${ver(
        "1.1.1 → 1.2.0",
        "空间与星图",
        "2026-11-07",
        "这一版把 QQ 空间从「只能发纯文字」补到「能带图、能读别人的、能互动」，同时挖出两个一直在静默失效的地方：好友动态从来没读通过，头像库从来没存进过图。",
        v120,
        false
      )}
      ${ver(
        "1.1.0 → 1.1.1",
        "移动端",
        "2026-11-03",
        "这一版只做了一件大事：给手机做一套真正的界面，顺手把原来的移动端适配摘干净。",
        v111,
        false
      )}
      ${ver(
        "1.0.1 → 1.1.0",
        "稳定性",
        "2026-11-02",
        "这一版的重点不在加功能，而在把「能用」变成「稳」。下面这些问题都是实际跑出来、有复现路径的。",
        v110,
        false
      )}
      ${ver(
        "0.7.3 → 1.0.0",
        "结构性重写",
        "2026-10-29",
        "这一版新增功能不多，主要工作是把 0.7.3 里那些「看着正常、实际不工作」的地方挖出来修掉。",
        `
        <div class="cl-appeal">
          <h2>致歉声明</h2>
          <p>0.7.3 版本在发布时并不成熟。</p>
          <p>该版本功能数量较多，且各模块之间耦合程度较高。记忆、夜间作息、人格注入、主动调度、
             消息归档与输出处理共享同一套运行状态、同一批全局变量、同一个时间基准，
             彼此之间缺乏明确的边界与责任划分。</p>
          <p>这种结构在单模块、单会话的理想条件下尚可维持；一旦进入并发场景 ——
             多会话同时活跃、插件重载、状态机跨时段推进、事务中途失败 ——
             即产生大量并发问题：状态机停滞在中间态、记忆归属错乱、
             消息被错误拦截、进度与数据不同步、部分功能静默失效。</p>
          <p>上述问题直接影响了实际使用体验。我们也注意到，不少持续关注本插件的用户
             在使用过程中反复遇到这些问题，并花费时间整理现象、提交反馈。
             这些反馈是本次重构的起点。</p>
          <p>对此，我们向全体用户致以诚挚歉意。</p>
          <p class="sig">插件维护者 · 2026 年 10 月</p>
        </div>
        ${merged}`,
        false
      )}`;
  }
  if (key === "news") {
    return `
      ${ver(
        "1.5.0 → 1.5.1",
        "全量记忆备份挪回本插件数据目录",
        "2026-12-28",
        "审核指出：备份原来写在 plugin_data/congling/backups（插件数据目录之外），现在固定回 data_dir()/backups。",
        v151,
        true
      )}
      ${ver(
        "1.4.8 → 1.5.0",
        "她说的话，也算数",
        "2026-12-25",
        "以前她只记得别人说过什么；这一版开始，她自己说过的话也会进记忆。手机端的长夜开关挪到了长夜页顶，桌面多了「手机版」按钮。",
        v150news,
        true
      )}
      ${ver(
        "1.4.6 → 1.4.8 · 重磅",
        "会话统合 · 一脑多窗",
        "2026-12-15",
        "一个洛水，几个窗口。群聊和私聊加入同一个主会话就共享上下文；还能建多组互不相通的主会话。这一版也补上了消息防抖、分开的用量与清理指令，手机端跟上。",
        v148news,
        false
      )}
      ${ver(
        "1.4.1 → 1.4.5 · 重磅",
        "从绫 × 鱼的心，兼容完成",
        "2026-11-30",
        "",
        v145hero,
        true
      )}
      ${ver(
        "1.2.0 → 1.3.0",
        "空间、安静与手机端",
        "2026-11-14",
        "已公布版本是 1.2.0，这一版把原本准备作为 1.2.1 的内容一并收了进来。空间从「能发能看」补到「能互动、能配图、能自己决定发不发」；睡觉这件事从「要么真睡要么不做」多了一层「安静」；手机端补上空间发布和更新日志。",
        v130news,
        true
      )}
      ${ver(
        "1.2.0 → 1.3.0 · 修复",
        "十七个一直在静默失效的地方",
        "2026-11-14",
        "这一版修的比加的更值得看：157 条永久记忆的等级一直是错的，「重写日记」按钮点了没反应，主动说完话它认不出是自己说的。",
        v130,
        false
      )}
      ${ver(
        "1.2.0 → 1.2.1",
        "收线静默认人了",
        "2026-11-11",
        "谁能让它停下这件事，现在要过名单了；顺带把「私聊安静了、群聊还在回」修掉。",
        v121news,
        true
      )}
      ${ver(
        "1.1.1 → 1.2.0",
        "空间配图与记忆星图",
        "2026-11-07",
        "空间能带图发了，好友动态能读了，刷到的东西会记下来。另外有一个独立插件「记忆星图」上架 —— 它不随本体分发，进官方群获取。",
        v120news,
        false
      )}
      ${ver(
        "1.1.0 → 1.1.1",
        "新增",
        "2026-11-03",
        "这一版新增的就是手机端那套独立界面。",
        v111news,
        false
      )}
      ${ver(
        "1.0.1 → 1.1.0",
        "新增",
        "2026-11-02",
        "这一版新增的东西集中在「她记得住谁、说得清自己做过什么」这两件事上。",
        v110news,
        false
      )}
      ${ver(
        "0.7.3 → 1.0.0",
        "新功能",
        "2026-10-29",
        "1.0.0 的功能入口在这里，每条都标了路径。",
        news,
        false
      )}`;
  }
  if (key === "next") {
    return `
      ${ver(
        "独立插件 · 已发布",
        "《自有日常 · 生活》0.5.0",
        "2026-12-25",
        "预告里的那个它已经单独成插件发布了：《自有日常 · 生活》0.5.0，和从绫各自更新、各自安装。",
        v150preview,
        false
      )}
      <div class="cl-eyebrow">ROADMAP · 更远一点</div>
      <p class="cl-lead">下面这些是这一版没做完、或者要等前面稳跑一段才敢动的。写在这里是为了让进度看得见。</p>
      ${vNext}`;
  }
  return `<details class="adv" id="changelog" style="margin:20px 0 8px">
      <summary style="font-size:15px">更新日志 · 0.7.3 → 1.1.1</summary>
      <div class="pad" style="font-size:13px">
        <p class="hint" style="margin:0 0 6px">这一版没有加多少新功能，主要是把 0.7.3 里那些「看着正常、实际不工作」的地方挖出来修掉。</p>
        ${sec("一、问题与修复", merged)}
        ${sec("二、新功能", news)}
      </div>
    </details>`;
}

async function renderChangelog() {
  const key = currentSub || "fixes";
  let scale = 1;
  try {
    const saved = Number(localStorage.getItem("cg-changelog-fs"));
    if (saved >= 0.8 && saved <= 1.6) scale = saved;
  } catch (_) {}
  view.style.setProperty("--cl-fs", String(scale));
  view.innerHTML = `
    <div class="cl-zoom">
      <button type="button" data-cl-fs="-1" title="调小">A−</button>
      <output>${Math.round(scale * 100)}%</output>
      <button type="button" data-cl-fs="1" title="调大">A+</button>
    </div>` + changelogHtml(key);

  // 更新页里指向别的板块的按钮（更多兼容 → 协作）
  view.querySelectorAll("[data-goto]").forEach((btn) => {
    btn.onclick = () => setView(btn.dataset.goto);
  });

  view.querySelectorAll("[data-cl-fs]").forEach((btn) => {
    btn.onclick = () => {
      const step = Number(btn.dataset.clFs) > 0 ? 0.08 : -0.08;
      const next = Math.max(0.8, Math.min(1.6, Math.round((scale + step) * 100) / 100));
      scale = next;
      view.style.setProperty("--cl-fs", String(next));
      const out = view.querySelector(".cl-zoom output");
      if (out) out.textContent = `${Math.round(next * 100)}%`;
      try {
        localStorage.setItem("cg-changelog-fs", String(next));
      } catch (_) {}
    };
  });
}

/* 左上角版本号：从后端读，别写死在 HTML 里。
   写死过一次 1.1.1，一路过到 1.3.0 才发现——这种数字只要还在源码里，就一定会有忘记改的那天。 */
let brandVersionSynced = false;
async function syncBrandVersion() {
  if (brandVersionSynced) return;
  brandVersionSynced = true;
  try {
    const data = await get("page/health");
    const version = data && data.version ? String(data.version) : "";
    if (!version) return;
    const el = document.querySelector(".brand-ver");
    if (el) {
      el.textContent = version;
      el.title = `当前版本 ${version}`;
    }
  } catch (_) {
    /* 读不到就保持 HTML 里的兜底值，不影响页面 */
  }
}

async function renderOverview() {
  if (isNightUI() && typeof njOverview === "function") return njOverview();
  const data = await get("page/overview");
  state.health = data.health;
  state.compat = data.health.compat;
  const modules = data.health.modules || {};
  const stats = data.stats || {};
  personaTag.textContent = `${data.health.persona.name} · ${data.health.persona.id}`;

  view.innerHTML = `
    <div class="group-banner">
      <div class="group-banner-main">
        <span class="group-banner-label">官方交流群</span>
        <span class="group-banner-num">577084969 / 951213204</span>
        <span class="group-banner-desc">用着有问题、想提需求、想看更新，都来群里说</span>
      </div>
      <button class="group-banner-btn" id="group-copy" type="button">复制群号</button>
    </div>

    <div class="grid-stats">
      <div class="stat"><div class="num">${esc(data.memory_active)}</div><div class="lbl">活跃记忆</div></div>
      <div class="stat"><div class="num">${esc(stats.msg_archive || 0)}</div><div class="lbl">归档消息</div></div>
      <div class="stat"><div class="num">${esc(stats.decision_log || 0)}</div><div class="lbl">决策记录</div></div>
      <div class="stat"><div class="num">${Math.floor((data.health.uptime || 0) / 60)}</div><div class="lbl">运行分钟</div></div>
    </div>

    <h2 class="sec">各板块</h2>
    <div class="entry-grid">
      ${(() => {
        /* 协作卡片的徽标直接反映"鱼的心有没有在跑"：
           装了显示「已接入」，没装显示「未装」——不用点进去就知道本机什么状态。 */
        const peerOn = !!(
          data.health.compat &&
          (data.health.compat.present || {})["astrbot_plugin_fish_heart"]
        );
        return [
          ["persona", "人格", "人设来源、说话方式", ""],
          ["behavior", "行为", "回不回、怎么分句、看懂什么", ""],
          ["memory", "记忆", "记什么、忘什么、注入多少", ""],
          ["diary", "日记", "她每天自己写的一段", ""],
          ["tools", "工具", "能查什么、限流与开关", ""],
          ["qq", "QQ", "签名、名片、空间", ""],
          ["collab", "协作", "和鱼的心怎么分工、谁管什么", peerOn ? "已接入" : "未装"],
          ["system", "系统", "生效范围、与其他插件共存", ""],
        ]
          .map(([key, name, desc, tag]) => {
            let cls = modules[key] === false ? "warn" : "";
            let text = key === "qq" && modules.qqext === false ? "未就绪" : "进入";
            if (tag) {
              text = tag;
              cls = tag === "已接入" ? "on" : "";
            }
            return `<button class="entry" data-go="${key}">
              <h3>${esc(name)}</h3><p>${esc(desc)}</p>
              <span class="badge ${cls}">${esc(text)}</span>
            </button>`;
          })
          .join("");
      })()}
    </div>

    <h2 class="sec">模块状态</h2>
    <div class="chips">
      ${Object.keys(modules)
        .map(
          (key) =>
            `<span class="chip ${modules[key] ? "on" : "off"}">${esc(key)}${
              modules[key] ? "" : " · 降级"
            }</span>`
        )
        .join("")}
    </div>

    <h2 class="sec">最近决策</h2>
    ${renderDecisions((data.recent || []).slice(0, 6))}
  `;

  view.querySelectorAll("[data-go]").forEach((btn) => {
    btn.onclick = () => setView(btn.dataset.go);
  });
  updateCompatLine();
}

function renderDecisions(rows) {
  if (!rows.length) return '<div class="empty">还没有决策记录</div>';
  return `<table class="list">
    <thead><tr><th>时间</th><th>结果</th><th>依据</th></tr></thead>
    <tbody>
      ${rows
        .map(
          (row) => `<tr>
            <td class="dim mono">${esc(row.time)}</td>
            <td><span class="badge ${row.decided === "sent" ? "on" : ""}">${esc(row.decided)}</span></td>
            <td class="txt">${esc(row.reason || "")}</td>
          </tr>`
        )
        .join("")}
    </tbody></table>`;
}

/* ------------------------------------------------------------------ 人格 */
async function renderPersona() {
  if (isNightUI() && typeof njPersona === "function") return njPersona();
  const data = await get("page/persona");
  const settings = await loadSettings();
  state.persona = data;

  const mode = data.mode || "builtin";
  const astr = data.astrbot_personas || { items: [], default: "default" };
  const personas = astr.items || [];
  const selected = data.astrbot_persona_id || "";
  const style = data.style || {};

  const options = [`<option value="">（AstrBot 默认人格）</option>`]
    .concat(
      personas.map(
        (item) =>
          `<option value="${esc(item.id)}" ${item.id === selected ? "selected" : ""}>${esc(item.name)}${
            item.id === astr.default ? "（默认）" : ""
          }</option>`
      )
    )
    .join("");

  view.innerHTML = `
    <div class="mode-picker" id="mode-picker">
      ${modeCard("builtin", "插件自带「绫」", "写在本插件里，可直接编辑", mode)}
      ${modeCard("astrbot", "AstrBot 人格", "用框架里已有的人格", mode)}
      ${modeCard("none", "只用默认", "完全交给 AstrBot 默认人设", mode)}
    </div>

    <div id="persona-body"></div>

    <div class="page-actions">
      <button class="primary" id="p-save">保存人格设置</button>
      <span class="saved" id="p-saved"></span>
    </div>
  `;

  const body = document.getElementById("persona-body");
  let currentMode = mode;
  let currentAstrId = selected;

  function drawBody() {
    if (currentMode === "builtin") {
      body.innerHTML = `
        <div class="cfg-group">
          <div class="cfg-head"><h3>内置人设</h3><p>这段文字会作为「她是谁」注入</p></div>
          <div class="pad">
            <div class="row" style="margin-bottom:14px">
              <div class="field grow" style="margin:0"><label>名字</label>
                <input type="text" id="p-name" value="${esc(data.name)}" /></div>
              <div class="field" style="margin:0;width:120px"><label>单句字数</label>
                <input type="number" id="p-max" value="${esc(style.max_chars || 25)}" /></div>
            </div>
            <div class="field"><label>身份 / 性格</label>
              <textarea id="p-identity" style="min-height:210px">${esc(data.identity)}</textarea>
              <div class="hint">用自然语言写她是谁、怎么说话、在意什么，越像人写的越好</div>
            </div>
            <div class="row" style="margin-bottom:14px">
              <div class="field grow" style="margin:0"><label>口头习惯（顿号分隔）</label>
                <input type="text" id="p-habits" value="${esc(
                  Array.isArray(style.habits) ? style.habits.join("、") : style.habits || ""
                )}" /></div>
              <div class="field grow" style="margin:0"><label>语气</label>
                <input type="text" id="p-tone" value="${esc(style.tone || "")}" /></div>
            </div>
            <div class="field" style="margin:0"><label>禁区（一行一条）</label>
              <textarea id="p-taboos" style="min-height:80px">${esc(
                Array.isArray(data.taboos) ? data.taboos.join("\n") : ""
              )}</textarea></div>
          </div>
        </div>`;
    } else if (currentMode === "astrbot") {
      const found =
        personas.find((item) => item.id === currentAstrId) ||
        personas.find((item) => item.id === astr.default);
      body.innerHTML = `
        <div class="cfg-group">
          <div class="cfg-head"><h3>选一个 AstrBot 人格</h3><p>下面显示的就是它实际会收到的人设文本</p></div>
          <div class="pad">
            <div class="field" style="margin-bottom:14px">
              <label>人格</label>
              <select id="p-astr">${options}</select>
              <div class="hint">要新建或修改人格，去 AstrBot 的「人格」页面，这里只做选择</div>
            </div>
            <div class="field" style="margin:0">
              <label>人设内容（只读）</label>
              <pre class="block prompt-box" id="astr-prompt">${esc(
                (found && found.prompt) || "这个人格没有写 system prompt，将使用 AstrBot 的默认设定"
              )}</pre>
            </div>
          </div>
        </div>`;
      const select = document.getElementById("p-astr");
      select.onchange = () => {
        currentAstrId = select.value;
        const pick = personas.find((item) => item.id === currentAstrId);
        document.getElementById("astr-prompt").textContent =
          (pick && pick.prompt) || "这个人格没有写 system prompt，将使用 AstrBot 的默认设定";
      };
    } else {
      body.innerHTML = `
        <div class="cfg-group">
          <div class="cfg-head"><h3>不用插件人设</h3><p>本插件不注入任何人设文本</p></div>
          <div class="pad">
            <p class="hint" style="margin:0 0 10px">
              它会完全按 AstrBot 的默认人格说话。插件仍然补充「关系远近、当前状态、群聊还是私聊」这三条信息，
              因为那些属于上下文，不属于人设。
            </p>
          </div>
        </div>`;
    }
  }

  drawBody();

  /* 人格相关配置（属于这个板块，就放这里） */
  const personaGroup = pickGroup(settings, "persona");
  if (personaGroup) {
    const extra = document.createElement("div");
    extra.innerHTML = configCard(
      {
        ...personaGroup,
        items: personaGroup.items.filter((item) =>
          ["active_hours", "version_history_limit"].includes(item.key)
        ),
      },
      { title: "人格附加设置", desc: "活跃时段决定它什么时候话多；历史版本用于回滚" }
    );
    body.appendChild(extra.firstElementChild);
    bindConfigCards(body);
  }

  view.querySelectorAll(".mode-card").forEach((card) => {
    card.onclick = () => {
      currentMode = card.dataset.mode;
      view.querySelectorAll(".mode-card").forEach((item) => {
        const on = item.dataset.mode === currentMode;
        item.classList.toggle("is-on", on);
        item.querySelector(".mark").textContent = on ? "当前" : "选择";
      });
      drawBody();
    };
  });

  document.getElementById("p-save").onclick = async () => {
    const msg = document.getElementById("p-saved");
    msg.textContent = "保存中…";
    const payload = {
      mode: currentMode,
      astrbot_persona_id: document.getElementById("p-astr")
        ? document.getElementById("p-astr").value
        : currentAstrId || "",
    };
    if (currentMode === "builtin") {
      Object.assign(payload, {
        name: document.getElementById("p-name").value.trim(),
        identity: document.getElementById("p-identity").value,
        taboos: document
          .getElementById("p-taboos")
          .value.split("\n")
          .map((s) => s.trim())
          .filter(Boolean),
        style: {
          max_chars: Number(document.getElementById("p-max").value) || 25,
          habits: document
            .getElementById("p-habits")
            .value.split(/[、,，\s]+/)
            .map((s) => s.trim())
            .filter(Boolean),
          tone: document.getElementById("p-tone").value.trim(),
        },
      });
    }
    try {
      await post("page/persona/save", payload);
      const extraCard = body.querySelector(".cfg-group:last-child");
      if (extraCard && extraCard.querySelector("[data-path]")) {
        await post("page/settings/save", { changes: collectChanges(extraCard) });
      }
      msg.textContent = "已保存";
      settingsCache = null;
      setTimeout(() => renderPersona(), 500);
    } catch (err) {
      msg.textContent = err.message;
    }
  };
}

function modeCard(id, title, desc, current) {
  return `<button class="mode-card ${id === current ? "is-on" : ""}" data-mode="${id}">
    <span class="mark">${id === current ? "当前" : "选择"}</span>
    <h3>${esc(title)}</h3>
    <p>${esc(desc)}</p>
  </button>`;
}

/* ------------------------------------------------------------------ 行为
   三级目录：板块（什么情况下回 / 输出风格 / 看得懂什么）→ 小节 → 条目。
   之前是一整页卡片从上滑到底（humanize 一个人就 29 项），要调某项得滚半天；
   现在一级点板块、二级点小节、三级直接就是带控件的条目，改完走页面底部那个保存。 */
let bhState = { section: "", sub: "" };

const BH_TREE = [
  {
    key: "humanize",
    title: "什么情况下回",
    desc: "阈值越高越少接话；分句条数决定它一次发几条",
    subs: [
      { title: "接话与分句", keys: ["reply_threshold", "reply_window_seconds", "max_bubbles_private", "max_bubbles_group"] },
      { title: "节奏与延迟", keys: ["think_delay_base", "bubble_delay_factor"] },
      { title: "延时回复", prefix: "reply_delay." },
      { title: "消息防抖", prefix: "debounce." },
      { title: "引用", prefix: "quote_" },
      { title: "口头习惯", keys: ["typo_probability", "sticker_enabled", "voice_enabled", "voice_id", "enable_persona_inject"] },
    ],
  },
  {
    key: "guard",
    title: "输出风格",
    desc: "发送前的硬性清理：emoji、句末句号、换行、单条字数",
    subs: [
      { title: "文字清理", keys: ["strip_emoji", "strip_trailing_period", "flatten_newline"] },
      { title: "长度与重复", keys: ["max_chars_per_bubble", "forbid_phrases", "self_repeat_guard"] },
    ],
  },
  {
    key: "perception",
    title: "看得懂什么",
    desc: "合并转发、图片、语音、卡片要不要解析",
    subs: [
      { title: "转发解析", keys: ["expand_forward", "forward_max_nodes", "forward_max_depth", "forward_summary_threshold"] },
      { title: "引用与卡片", keys: ["quote_depth", "card_parse"] },
      { title: "图片与语音", keys: ["image_describe", "voice_transcribe"] },
      { title: "上下文", keys: ["recent_context_count", "recent_context_chars"] },
    ],
  },
];

/* 小节怎么分：prefix 按 key 前缀吃（reply_delay.*），keys 是点名的 key，
   都没命中的自动归到「其它」——以后加新配置项也不会掉出去。 */
function bhBuckets(section, group) {
  const items = (group && group.items) || [];
  const used = new Set();
  const buckets = [];
  (section.subs || []).forEach((sub) => {
    const list = items.filter((item) => {
      const key = String(item.key || "");
      if (used.has(key)) return false;
      return sub.prefix ? key.indexOf(sub.prefix) === 0 : (sub.keys || []).indexOf(key) >= 0;
    });
    if (!list.length) return;
    list.forEach((item) => used.add(String(item.key || "")));
    buckets.push({ title: sub.title, items: list });
  });
  const rest = items.filter((item) => !used.has(String(item.key || "")));
  if (rest.length) buckets.push({ title: "其它", items: rest });
  return buckets;
}

function bhSections(settings) {
  return BH_TREE.map((item) => {
    const group = pickGroup(settings, item.key);
    if (!group || !(group.items || []).length) return null;
    return { ...item, group, buckets: bhBuckets(item, group) };
  }).filter(Boolean);
}

/* 整个「行为 / 表达」页就是这一块面板：顶上一条面包屑，左边一棵
   板块 → 小节的树（一级 + 二级），右边是这一小节的条目（三级，带控件）。
   不再分成三列三块，也不跳页——点哪儿都在这一个框里换内容。 */
function bhTreeHtml(settings) {
  const sections = bhSections(settings);
  if (!sections.length) return `<div class="empty">没有读到配置</div>`;
  const section = sections.find((s) => s.key === bhState.section) || sections[0];
  const bucket =
    section.buckets.find((b) => b.title === bhState.sub) ||
    section.buckets[0] || { title: "", items: [] };
  bhState = { section: section.key, sub: bucket.title };

  const rows = (bucket.items || [])
    .map((item) => {
      const label = String(item.label || item.key || "");
      const cut = label.indexOf(" · ");
      /* 嵌套对象摊出来的 label 带「消息防抖（多条合并） · 」前缀，小节已经点了名，这里去掉 */
      return rowHtml({ ...item, label: cut > 0 ? label.slice(cut + 3) : label }, false);
    })
    .join("");

  return `<div class="bh-tree" id="bh-tree">
    <style>
      .bh-tree{border:1px solid var(--line);border-radius:14px;background:var(--bg-soft);overflow:hidden}
      .bh-top{display:flex;justify-content:space-between;align-items:center;gap:12px;
        padding:11px 16px;border-bottom:1px solid var(--line);
        font-size:12.5px;color:var(--ink-faint)}
      .bh-top .bh-crumb{display:flex;align-items:center;gap:6px;min-width:0;white-space:nowrap;
        overflow:hidden;text-overflow:ellipsis}
      .bh-top .bh-crumb i{font-style:normal;opacity:.5}
      .bh-top .bh-crumb b{font-weight:600;color:var(--ink-soft)}
      .bh-top .bh-count{flex:0 0 auto;font-variant-numeric:tabular-nums}
      .bh-body{display:grid;grid-template-columns:224px minmax(0,1fr);align-items:stretch}
      .bh-nav{display:flex;flex-direction:column;border-right:1px solid var(--line);
        padding:6px 0;max-height:min(70vh,700px);overflow:auto}
      .bh-sec,.bh-sub{display:flex;justify-content:space-between;align-items:center;gap:8px;
        width:100%;text-align:left;border:0;background:transparent;font:inherit;cursor:pointer}
      .bh-sec{padding:9px 14px;font-size:13px;color:var(--ink-soft);font-weight:600}
      .bh-sec:hover{color:var(--ink)}
      .bh-sec.is-open{color:var(--ink)}
      .bh-sec .n{font-size:11px;font-weight:400;color:var(--ink-faint)}
      .bh-sub{padding:7px 14px 7px 28px;font-size:12.5px;color:var(--ink-soft)}
      .bh-sub:hover{background:var(--accent-soft);color:var(--ink)}
      .bh-sub.is-active{background:var(--accent-soft);color:var(--ink);box-shadow:inset 3px 0 0 var(--accent)}
      .bh-sec .n,.bh-sub .n{font-variant-numeric:tabular-nums;flex:0 0 auto}
      .bh-sub .n{font-size:11px;color:var(--ink-faint)}
      .bh-items{max-height:min(70vh,700px);overflow:auto;padding:2px 16px}
      .bh-nav::-webkit-scrollbar,.bh-items::-webkit-scrollbar{width:6px}
      .bh-nav::-webkit-scrollbar-thumb,.bh-items::-webkit-scrollbar-thumb{
        background:rgba(236,226,205,.16);border-radius:3px}
      @media (max-width:900px){
        .bh-body{grid-template-columns:1fr}
        .bh-nav{border-right:0;border-bottom:1px solid var(--line);max-height:38vh}
      }
    </style>
    <div class="bh-top">
      <span class="bh-crumb">
        <b>行为</b><i>›</i><b>${esc(section.title)}</b>
        ${bucket.title ? `<i>›</i><b>${esc(bucket.title)}</b>` : ""}
      </span>
      <span class="bh-count">${(bucket.items || []).length} 项</span>
    </div>
    <div class="bh-body">
      <div class="bh-nav">
        ${sections
          .map(
            (s) => `<button class="bh-sec ${s.key === section.key ? "is-open" : ""}" data-bh-sec="${esc(s.key)}">
                <span>${esc(s.title)}</span><span class="n">${(s.group.items || []).length}</span>
              </button>
              ${(s.buckets || [])
                .map(
                  (b) => `<button class="bh-sub ${s.key === section.key && b.title === bucket.title ? "is-active" : ""}"
                    data-bh-sec="${esc(s.key)}" data-bh-sub="${esc(b.title)}">
                    <span>${esc(b.title)}</span><span class="n">${b.items.length}</span>
                  </button>`
                )
                .join("")}`
          )
          .join("")}
      </div>
      <div class="bh-items">${rows || `<div class="empty" style="padding:14px">这里没有配置项</div>`}</div>
    </div>
  </div>`;
}

function bhBind(settings) {
  const root = document.getElementById("bh-tree");
  if (!root) return;
  const repaint = (next) => {
    bhState = next;
    const el = document.getElementById("bh-tree");
    if (!el) return;
    el.outerHTML = bhTreeHtml(settings);
    bhBind(settings);
    if (typeof bindConfigCards === "function") bindConfigCards(view);
  };
  root.querySelectorAll("[data-bh-sec]").forEach((btn) => {
    btn.onclick = () => {
      const sub = btn.dataset.bhSub;
      repaint({ section: btn.dataset.bhSec, sub: sub || "" });
    };
  });
}

async function renderHub() {
  const root=document.createElement('section');root.className='cl-hub';view.replaceChildren(root);
  root.innerHTML=`<style>
#view>.cl-hub{--pine:var(--nj-accent,currentColor);--mist:var(--nj-accent-soft,transparent);--edge:var(--nj-line-2,#8885);box-sizing:border-box;width:100%;max-width:100%;min-width:0;align-self:stretch;flex:0 0 auto;margin:0;padding:clamp(12px,2vw,24px);line-height:1.6;font-family:inherit;font-size:var(--nj-fs-body,1rem);color:var(--nj-ink,inherit);background:var(--nj-surface,transparent);border:1px solid var(--edge);border-radius:16px;container:clhub / inline-size}
.cl-hub *{box-sizing:border-box;min-width:0}.cl-hub .ch-bar{display:flex;align-items:center;gap:12px;flex-wrap:wrap;justify-content:space-between}.cl-hub h2{margin:0;font:600 var(--nj-fs-card,21px)/1.5 var(--nj-serif,serif)}.cl-hub button,.cl-hub input:not([type=checkbox]){background:transparent;color:inherit;font:inherit;border:1px solid var(--edge);padding:9px 13px;border-radius:8px}.cl-hub button,.cl-hub label{cursor:pointer}.cl-hub button:disabled{opacity:.52;cursor:default}.cl-hub button:not(:disabled):hover{background:var(--mist);color:var(--pine)}.cl-hub :focus-visible{outline:3px solid var(--pine);outline-offset:2px}.cl-hub .ch-desk{display:grid;grid-template-columns: minmax(185px,24%) 1fr;gap:26px;margin-top:20px;border-top:1px solid var(--edge);padding-top:22px}.cl-hub .ch-rail{border-right:1px solid var(--edge);padding-right:16px}.cl-hub .ch-rail button{display:block;width:100%;border:0;text-align:left;margin-bottom:6px;overflow-wrap:anywhere;padding:14px}.cl-hub .ch-rail [aria-pressed=true]{color:var(--pine);background:var(--mist);box-shadow:inset 4px 0 var(--pine)}.cl-hub small{display:block;font-size:var(--nj-fs-meta,13px);opacity:.82;overflow-wrap:anywhere}.cl-hub label{display:flex;align-items:center;gap:9px}.cl-hub input[type=checkbox]{accent-color:var(--pine);width:18px;height:18px;flex:none;margin:0}.cl-hub #hName{font-weight:600;font-size:18px;flex:1;min-width:135px}.cl-hub .ch-hint{border-left:3px solid var(--nj-gold,currentColor);padding-left:12px;margin:17px 0;font-size:14px}.cl-hub #hSearch{width:100%;margin:12px 0}.cl-hub .ch-windows{max-height:38vh;overflow:auto;overscroll-behavior:contain;margin:10px 0 18px;border-block:1px solid var(--edge)}.cl-hub .ch-windows label{padding:10px 6px;overflow-wrap:anywhere}.cl-hub .ch-windows label+label{border-top:1px solid var(--edge)}.cl-hub .ch-windows label:has(:checked){background:var(--mist)}.cl-hub .ch-windows span{flex:1}.cl-hub .ch-windows b{font-weight:500;font-size:var(--nj-fs-meta,13px)}.cl-hub .ch-windows label:has(:disabled){opacity:.7;cursor:default}.cl-hub #hSave{background:var(--nj-ink,#24372e);border-color:transparent;color:var(--nj-app,white);padding-inline:24px}.cl-hub #hStatus{flex:1;overflow-wrap:anywhere;font-size:14px}.cl-hub #hDrop{border:none;text-decoration:underline;font-size:var(--nj-fs-meta,13px)}.cl-hub .ch-end{margin-top:22px}.cl-hub .ch-routing{margin:6px 0 0 27px}
@container clhub (max-width:650px){.cl-hub .ch-desk{display:block}.cl-hub .ch-rail{display:flex;overflow:auto;border:0;padding:0 0 12px}.cl-hub .ch-rail button{flex:0 0 155px}.cl-hub .ch-windows{max-height:48vh}.cl-hub .ch-bar{gap:8px}}
.cl-hub .ch-rail{max-height:65vh;overflow:auto}.cl-hub .ch-bar label{white-space:nowrap}.cl-hub .ch-windows input[type=checkbox],.cl-hub .ch-bar input[type=checkbox]{flex:0 0 18px}.cl-hub .ch-windows b{flex:none}.cl-hub #hSave:hover{filter:brightness(1.14)}.cl-hub .ch-actions{display:flex;gap:8px;flex-wrap:wrap}
.cl-hub dialog.ch-help{width:min(560px,calc(100vw - 32px));max-height:82vh;overflow:auto;padding:0;border:1px solid var(--edge);border-radius:16px;background:var(--nj-surface,#fff);color:var(--nj-ink,#222);font:inherit;line-height:1.6}
.cl-hub dialog.ch-help::backdrop{background:rgba(10,18,15,.45)}
.cl-hub .ch-help-hd{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:14px 20px;border-bottom:1px solid var(--edge)}
.cl-hub .ch-help-hd h3{margin:0;font:600 var(--nj-fs-module,17px)/1.4 var(--nj-serif,serif)}
.cl-hub .ch-help ol{margin:0;padding:16px 22px 22px 42px;display:grid;gap:11px}
.cl-hub .ch-help li>strong{display:block;font-weight:600;font-size:var(--nj-fs-sub,14px)}
.cl-hub .ch-help li>span{display:block;font-size:var(--nj-fs-meta,13px);opacity:.84}
@media(prefers-reduced-motion:reduce){#view>.cl-hub{animation:none}}.cl-hub .ch-editor{width:100%}@media(prefers-reduced-motion:reduce){#view>.cl-hub{animation:none}}
</style><div class="ch-bar"><h2>主会话</h2><div class="ch-actions"><button id="hHelp" type="button">使用说明</button><button id="hNew" disabled>＋ 新建主会话</button></div></div>
<div class="ch-desk"><div class="ch-rail" aria-label="主会话列表"></div><div class="ch-editor">
<div class="ch-bar"><input id="hName" maxlength="32" placeholder="主会话名称" aria-label="主会话名称"><label><input id="hubOn" type="checkbox">启用统合</label></div>
<div class="ch-hint">同一主会话内共享消息和回复，包括私聊正文。请只选择已获同意的窗口。新加入的窗口不补录旧消息。</div>
<div class="ch-bar"><strong id="hCount">子会话</strong><label><input type="checkbox" id="hOnly">只看已选</label></div>
<input id="hSearch" type="search" placeholder="查找窗口名称、好友 ID 或群号" aria-label="查找窗口"><label><input type="checkbox" id="hubAll">全选可用搜索结果</label><div class="ch-windows"></div>
<label><input id="hubFree" type="checkbox">自由跨群发言</label><small class="ch-routing">开启后，本组任一 QQ 私聊都可能触发向本组的群发言。关闭时仅管理员可明确要求代发。</small>
<div class="ch-bar ch-end"><span role="status" id="hStatus">正在读取会话…</span><button id="hDrop" hidden>移除主会话</button><button id="hSave" disabled>保存设置</button></div></div></div>
<dialog class="ch-help" id="hHelpDlg" aria-labelledby="hHelpTitle">
<div class="ch-help-hd"><h3 id="hHelpTitle">使用说明</h3><button id="hHelpClose">关闭</button></div>
<ol>
<li><strong>新建主会话</strong><span>点右上角「＋ 新建主会话」，填好名称，在右侧勾选要加入的群聊或私聊，勾上「启用统合」，再点「创建主会话」。</span></li>
<li><strong>切换和改名</strong><span>左侧点一下就能切换主会话。改名后点「保存设置」。</span></li>
<li><strong>加入或移出窗口</strong><span>勾选窗口就是加入，取消勾选就是移出，改完都要点「保存设置」。新加入的窗口从加入之后开始记录，不补以前的旧消息。</span></li>
<li><strong>启用和暂停</strong><span>勾上「启用统合」并保存就开始共享经历；取消勾选只是暂停，成员不会丢，重新勾上再保存即可恢复。</span></li>
<li><strong>自由跨群发言</strong><span>勾上后，本组的私聊里洛水可以自己判断要不要去本组的群里说一句；不勾时只有管理员明确要求才会代发。这个开关每组单独生效。</span></li>
<li><strong>多个主会话</strong><span>每个主会话各自独立，互相看不到聊天经历、用量和清理结果。同一个窗口只能属于一个主会话，被别的组占用的窗口会显示归属，要先从原组移出才能选。</span></li>
<li><strong>查看用量</strong><span>在任意已统合的子会话里发送「/token」或「/会话用量」，会同时显示当前子会话和所属主会话的上下文与 Token 用量。</span></li>
<li><strong>清理上下文</strong><span>「/reset 子」只清当前窗口的原生上下文，主会话共享经历还在；「/reset 主」清掉所属主会话的共享上下文，仅管理员可用。两者都不会删除长期记忆和累计用量。</span></li>
</ol></dialog>`;
  const q=s=>root.querySelector(s),rail=q('.ch-rail'),list=q('.ch-windows'),name=q('#hName'),on=q('#hubOn'),free=q('#hubFree'),search=q('#hSearch'),only=q('#hOnly'),all=q('#hubAll'),save=q('#hSave'),status=q('#hStatus'),add=q('#hNew'),drop=q('#hDrop'),helpDlg=q('#hHelpDlg');
  let data,current,selected,owners,filtered,dirty=false;
  function sync(){
    const n=filtered.filter(id=>selected.has(id)).length;
    all.checked=!!n&&n===filtered.length;all.indeterminate=!!n&&n<filtered.length;all.disabled=!filtered.length;
    q('#hCount').textContent=`子会话　${selected.size} / 128`;
    const warning=!name.value.trim()?'请输入主会话名称':selected.size>128?'最多选择 128 个窗口':on.checked&&!selected.size?'启用前请至少选择一个窗口':'';
    save.disabled=!!warning||!dirty;drop.disabled=dirty;
    status.textContent=warning||(dirty?'修改尚未保存':current.enabled?`已启用，${current.busy?'处理中':'空闲'}，等待 ${current.waiting}`:'已暂停，保留窗口归属');
  }
  function draw(){
    filtered=[];list.replaceChildren();const term=search.value.toLowerCase().trim();
    for(const [id,title] of data.options){
      if((only.checked&&!selected.has(id))||!(id+' '+title).toLowerCase().includes(term))continue;
      const row=document.createElement('label'),box=document.createElement('input'),body=document.createElement('span'),meta=document.createElement('small'),kind=document.createElement('b');
      const owner=owners.get(id),group=id.includes(':GroupMessage:');
      box.type='checkbox';box.checked=selected.has(id);box.disabled=!!owner;
      if(!owner)filtered.push(id);
      body.textContent=title||id.split(':').pop();meta.textContent=owner?'已归属：'+owner:id;body.append(meta);kind.textContent=group?'群聊':'私聊';
      box.onchange=()=>{dirty=true;box.checked?selected.add(id):selected.delete(id);only.checked?draw():sync()};row.append(box,body,kind);list.append(row);
    }
    if(!list.children.length)list.textContent=only.checked?'没有符合条件的已选窗口':'没有匹配窗口，请修改搜索词或先在 AstrBot 建立会话。';sync();
  }
  function choose(h){
    if(dirty&&!confirm('放弃当前未保存的修改？'))return;
    current=h;dirty=!h.id;selected=new Set(h.members);owners=new Map();rail.replaceChildren();
    for(const x of data.hubs){
      if(x!==h)for(const id of x.members)owners.set(id,x.name);
      const b=document.createElement('button'),sub=document.createElement('small');b.textContent=x.name;sub.textContent=`${x.enabled?'已启用':'暂停'}　${x.members.length} 个窗口`;b.append(sub);b.setAttribute('aria-pressed',String(x===h));b.onclick=()=>choose(x);rail.append(b);
    }
    name.value=h.name;on.checked=h.enabled;free.checked=h.free_group;search.value='';only.checked=false;
    drop.hidden=!h.id||h.id==='default'||h.enabled||h.members.length>0;save.textContent=h.id?'保存设置':'创建主会话';draw();if(!h.id)name.focus();
  }
  async function load(id,title){
    const result=await timedGet('page/hub/state',{});if(!result.hubs?.length)throw Error('请重载从绫后刷新页面');data=result;dirty=false;add.disabled=false;choose(data.hubs.find(x=>id?x.id===id:x.name===title)||data.hubs[0]);
  }
  async function submit(action){
    if(action==='remove'&&!confirm('从列表移除此空主会话？历史数据不会被清除。'))return;
    root.inert=true;status.textContent='正在保存…';let committed=false;
    try{const title=name.value.trim();await post('page/hub/save',{action,id:current.id,revision:current.revision,name:title,enabled:on.checked,free_group:free.checked,members:[...selected]});committed=true;await load(action==='remove'?'default':current.id,title);status.textContent=action==='remove'?'已移除':'已保存';}
    catch(e){status.textContent=committed?'已保存，刷新页面查看最新结果':e.message||'保存失败，请刷新重试';if(committed)save.disabled=true}
    finally{root.inert=false}
  }
  q('#hHelp').onclick=()=>helpDlg.showModal();q('#hHelpClose').onclick=()=>helpDlg.close();helpDlg.onclick=e=>{if(e.target===helpDlg)helpDlg.close()};
  add.onclick=()=>choose({id:'',name:'',members:[],enabled:false,free_group:false,revision:0});
  save.onclick=()=>submit(current.id?'save':'create');drop.onclick=()=>submit('remove');
  search.oninput=only.onchange=draw;name.oninput=on.onchange=free.onchange=()=>{dirty=true;sync()};
  all.onchange=()=>{dirty=true;for(const id of filtered)all.checked?selected.add(id):selected.delete(id);draw()};
  root.inert=true;try{await load();root.inert=false}catch(e){status.textContent='读取失败：'+e.message}
}


async function renderBehavior() {
  if (isNightUI() && typeof njBehavior === "function") return njBehavior();
  const settings = await loadSettings();
  view.innerHTML = `
    <div class="settings-intro">这里决定「它怎么说话」和「它看得懂什么」。左边点板块 → 小节，右边直接改，改完点下面保存。</div>
    ${bhTreeHtml(settings)}
    ${pageActions()}
  `;
  bhBind(settings);
  bindConfigCards(view);
  bindPageSave();
}

/* ------------------------------------------------------------------ 模型 */
/* ------------------------------------------------------------------ 记忆 */
const MEM_KIND_CN = {
  fact: "事实",
  pref: "偏好",
  event: "事件",
  promise: "承诺",
  relation: "关系",
  emotion: "情绪",
};

function memKindCN(kind) {
  return MEM_KIND_CN[kind] || kind || "其它";
}

function memImpBar(value) {
  const pct = Math.round(Math.max(0, Math.min(1, Number(value) || 0)) * 100);
  return `<span class="mem-imp" title="重要度 ${(pct / 100).toFixed(2)}"><i style="width:${pct}%"></i></span>`;
}

function memCard(row, opts) {
  const o = opts || {};
  const where = row.session_label ? esc(row.session_label) : "未标来源";
  return `<article class="mem-card">
    <div class="mem-card-head">
      ${levelTag(row.mem_level)}
      <span class="mem-kind k-${esc(row.kind || "fact")}">${esc(memKindCN(row.kind))}</span>
      <span class="mem-where">${where}</span>
      <span class="mem-time mono">${esc(row.created_text || "")}</span>
      ${memImpBar(row.importance)}
      ${row.private_only ? '<span class="mem-kind" style="color:var(--warn)">仅此处</span>' : ""}
      ${o.noForget ? "" : `<button class="plain mem-forget" data-forget="${row.id}">忘记</button>`}
    </div>
    <p class="mem-text">${esc(row.text)}</p>
  </article>`;
}

/* 记忆设置：0.7.1 之后是「管理页」——开关、归档、清空。
   时间轴和两侧的构成 / 将忘搬去「记忆时间轴」那一栏了。 */
async function renderMemory(keyword, sessionId, kind) {
  if (isNightUI() && typeof njMemory === "function") return njMemory(keyword, sessionId, kind);
  return renderMemoryCards(keyword, sessionId, kind);
}

/* 记忆时间轴：三栏（来源会话 / 时间轴 / 构成与将忘）单独占一整页 */
async function renderMemoryTimeline(keyword, sessionId, kind) {
  if (isNightUI() && typeof njMemoryTimeline === "function") return njMemoryTimeline(keyword, sessionId, kind);
  return renderMemoryCards(keyword, sessionId, kind);
}

function starmapCardHtml(state) {
  const st = state || {};
  const last = st.last || {};
  const lastText = last.at
    ? `${fmtTime(last.at)}　${esc(last.count || 0)} 条${last.ok === false ? "（上次失败）" : ""}`
    : "还没同步过";
  const ready = !!st.configured;
  const why = !ready
    ? "还没配目录，去上面「记忆设置」里把 star_map_dir 填上"
    : st.node
      ? "同步会把当前记忆导出并重新编译星图数据"
      : "没找到 node，装了 Node.js 才能编译";
  return `<section class="cfg-group">
    <div class="cfg-head"><h3>记忆星图</h3><p>${ready ? "目录已配置" : "未配置"}</p></div>
    <div class="pad">
      <p class="hint" style="margin:0 0 10px">上次同步：${lastText}。${esc(why)}</p>
      <div class="row">
        <button class="primary" id="starmap-sync" ${ready ? "" : "disabled"}>同步星图</button>
        <button class="ghost" id="db-path-copy">复制记忆库路径</button>
        <span class="saved" id="starmap-msg"></span>
      </div>
      <input id="db-path-box" class="mono" readonly hidden
        style="width:100%;box-sizing:border-box;margin-top:10px;padding:8px 10px;font-size:12px" />
    </div>
  </section>`;
}

function bindStarmapSync(starmap) {
  const btn = document.getElementById("starmap-sync");
  if (btn) {
    btn.onclick = async () => {
      const msg = document.getElementById("starmap-msg");
      btn.disabled = true;
      btn.textContent = "同步中…";
      if (msg) msg.textContent = "";
      try {
        const r = await post("page/star-map/sync", {});
        if (msg) msg.textContent = `好了，${r && r.count ? r.count : 0} 条`;
      } catch (err) {
        if (msg) msg.textContent = err.message || "同步失败";
      } finally {
        btn.disabled = false;
        btn.textContent = "同步星图";
      }
    };
  }

  /* 复制记忆库路径：路径直接来自 star-map/state，不依赖额外路由。
     iframe 里 navigator.clipboard 常常被拦，所以退而求其次：
     把路径摊开在只读框里并选中，用户 Ctrl+C 即可。 */
  const copyBtn = document.getElementById("db-path-copy");
  const box = document.getElementById("db-path-box");
  if (copyBtn && box) {
    copyBtn.onclick = async () => {
      const msg = document.getElementById("starmap-msg");
      let path = (starmap && starmap.db_path) || "";
      // 兜底 1：state 里没带（旧代码 / 模块没起来）就问专用接口
      if (!path) {
        try {
          const r = await get("page/memory/db-path");
          path = (r && r.path) || "";
        } catch (err) {
          path = "";
        }
      }
      if (!path) {
        // 兜底 2：连接口都没有，就给出目录让用户自己找
        if (msg) {
          msg.textContent = "拿不到路径，去 data\\plugin_data\\astrbot_plugin_congling 里找 congling.db";
        }
        return;
      }
      box.hidden = false;
      box.value = path;
      box.focus();
      box.select();
      let copied = false;
      try {
        await navigator.clipboard.writeText(path);
        copied = true;
      } catch (err) {
        copied = false;
      }
      if (msg) msg.textContent = copied ? "已复制" : "路径已选中，Ctrl+C 复制";
    };
  }
}

async function renderMemoryCards(keyword, sessionId, kind) {
  const settings = await loadSettings();
  const starmap = await get("page/star-map/state").catch(() => null);
  // 一次拉 500 条会让「记忆库」铺 500 张卡，滑动必卡。
  // 先取 150，底部给「再看一些」按需追加。
  const shown = Number(window.__memShown || 150);
  const params = { limit: shown, status: "active" };
  if (keyword) params.keyword = keyword;
  if (sessionId) params.session = sessionId;
  if (kind) params.kind = kind;
  const data = await get("page/memory/list", params);
  const items = data.items || [];
  const sessions = data.sessions || [];
  const important = sessions.reduce((sum, item) => sum + Number(item.important || 0), 0);

  view.innerHTML = `
    <div class="mem-stats">
      <div class="mem-stat"><div class="num">${esc(data.total || 0)}</div><div class="lbl">记忆总数</div></div>
      <div class="mem-stat"><div class="num">${sessions.length}</div><div class="lbl">来源会话</div></div>
      <div class="mem-stat"><div class="num">${important}</div><div class="lbl">重要记忆</div></div>
      <div class="mem-stat"><div class="num">${esc(data.tier || "—")}</div><div class="lbl">检索档位</div></div>
    </div>

    <div class="mem-toolbar">
      <input class="grow" type="search" id="m-key" placeholder="按关键词过滤，比如「插件」「熬夜」" value="${esc(keyword || "")}" />
      <select id="m-kind">
        ${["", "fact", "pref", "event", "promise", "relation", "emotion"]
          .map((key) => `<option value="${key}" ${kind === key ? "selected" : ""}>${key ? memKindCN(key) : "全部类型"}</option>`)
          .join("")}
      </select>
      <button class="ghost" id="m-go">筛选</button>
    </div>

    <div class="mem-body" style="--mem-view:440px">
      <aside class="mem-sessions mem-scroll">
        <button class="mem-session ${sessionId ? "" : "is-active"}" data-session="">
          <span class="lbl">全部会话</span>
          <span class="meta"><span class="n">${esc(data.total || 0)}</span></span>
        </button>
        ${sessions
          .map(
            (item) => `<button class="mem-session ${sessionId === item.session_id ? "is-active" : ""}" data-session="${esc(item.session_id)}">
              <span class="lbl">${esc(item.label)}</span>
              <span class="meta"><span class="n">${esc(item.count)}</span>${item.important ? `<span class="dot" title="含 ${esc(item.important)} 条重要记忆"></span>` : ""}</span>
              <span class="stamp mono">${esc(item.last_text || "")}</span>
            </button>`
          )
          .join("")}
      </aside>
      <section class="mem-list mem-scroll">
        ${items.length ? items.map(memCard).join("") : '<div class="empty">这里还没有记忆，聊几句、等两分钟再看</div>'}
        ${
          items.length >= shown && Number(data.total || 0) > items.length
            ? `<div style="padding:14px 0;text-align:center"><button class="ghost" id="mem-more">再看一些（已显示 ${items.length} / ${esc(data.total || 0)}）</button></div>`
            : ""
        }
      </section>
    </div>

    <details class="adv" id="mem-settings" style="margin-top:22px">
      <summary>记忆设置</summary>
      <div class="pad">
        ${configCard(pickGroup(settings, "memory"), {
          title: "记忆设置",
          desc: "注入条数决定它一次想起多少；向量那项留空就只用关键词检索",
        })}
        ${starmapCardHtml(starmap)}
        ${pageActions()}
      </div>
    </details>

    <details class="adv" id="inbox-details" style="margin-top:14px">
      <summary>归档消息（收到过的原文）</summary>
      <div id="inbox-box" class="pad"><div class="hint">展开后自动加载</div></div>
    </details>
  `;

  bindConfigCards(view);
  bindPageSave();
  bindStarmapSync(starmap);

  const current = () => document.getElementById("m-key").value.trim();
  const currentKind = () => document.getElementById("m-kind").value;
  document.getElementById("m-go").onclick = () => {
    window.__memShown = 150;
    renderMemory(current(), sessionId, currentKind());
  };
  const moreBtn = document.getElementById("mem-more");
  if (moreBtn) {
    moreBtn.onclick = () => {
      window.__memShown = Number(window.__memShown || 150) + 150;
      renderMemory(current(), sessionId, currentKind());
    };
  }
  document.getElementById("m-key").onkeydown = (event) => {
    if (event.key === "Enter") renderMemory(current(), sessionId, currentKind());
  };
  document.getElementById("m-kind").onchange = () => renderMemory(current(), sessionId, currentKind());
  view.querySelectorAll("[data-session]").forEach((btn) => {
    btn.onclick = () => renderMemory(current(), btn.dataset.session || "", currentKind());
  });
  view.querySelectorAll("[data-forget]").forEach((btn) => {
    btn.onclick = async () => {
      if (!(await askConfirm("让它忘掉这一条？"))) return;
      try {
        await post("page/memory/delete", { id: Number(btn.dataset.forget) });
        renderMemory(current(), sessionId, currentKind());
      } catch (err) {
        askToast(err.message, "err");
      }
    };
  });

  const details = document.getElementById("inbox-details");
  let loaded = false;
  if (details) details.addEventListener("toggle", async () => {
    if (!details.open || loaded) return;
    loaded = true;
    const box = document.getElementById("inbox-box");
    try {
      const inbox = await get("page/inbox", { limit: 20 });
      box.innerHTML = (inbox.items || []).length
        ? `<table class="list">
            <thead><tr><th>时间</th><th>来源</th><th>内容</th></tr></thead>
            <tbody>${(inbox.items || [])
              .map(
                (row) => `<tr>
                  <td class="dim mono">${esc(row.time)}</td>
                  <td class="dim">${esc(row.sender_name || row.session_id)}</td>
                  <td class="txt">${esc(row.text)}</td>
                </tr>`
              )
              .join("")}</tbody></table>`
        : '<div class="hint">还没有归档消息</div>';
    } catch (err) {
      box.innerHTML = `<div class="hint">${esc(err.message)}</div>`;
    }
  });
}

/* ------------------------------------------------------------------ 工具 */
async function renderTools() {
  if (isNightUI() && typeof njTools === "function") return njTools();
  const settings = await loadSettings();
  const data = await get("page/tools");
  const items = data.items || [];

  /* 按分组归拢：同组的能力放一起，光看名字看不出它们是干嘛的 */
  const groups = [];
  const index = {};
  items.forEach((it) => {
    const g = it.group || "其他";
    if (!(g in index)) {
      index[g] = { name: g, rows: [] };
      groups.push(index[g]);
    }
    index[g].rows.push(it);
  });

  const usable = items.filter((it) => it.available).length;

  const card = (row) => `<div class="tk-card${row.available ? "" : " is-off"}">
    <div class="tk-head">
      <b>${esc(row.name)}</b>
      <span class="tk-state ${row.available ? "ok" : "off"}">${
        row.available ? "✓ 可用" : "× 已关闭"
      }</span>
    </div>
    <p class="tk-desc">${esc(firstSentence(row.description, 80))}</p>
    ${
      (row.parameters || []).length
        ? `<div class="tk-params">${row.parameters
            .map((p) => `<code>${esc(typeof p === "string" ? p : p.name || JSON.stringify(p))}</code>`)
            .join("")}</div>`
        : ""
    }
    <div class="tk-foot">
      <span>调用 ${esc(row.calls)} 次</span>
      ${row.errors ? `<span class="warn">失败 ${esc(row.errors)}</span>` : ""}
      ${row.avg_ms ? `<span>均 ${esc(row.avg_ms)}ms</span>` : ""}
    </div>
  </div>`;

  view.innerHTML = `
    ${configCard(pickGroup(settings, "capability"), {
      title: "工具设置",
      desc: "分组决定开放哪些能力；限流是每会话每分钟的次数上限",
    })}
    ${pageActions()}

    <h2 class="sec">能力一览 <span class="cb-count">${items.length} 项 · 可用 ${usable}</span></h2>
    ${
      items.length
        ? groups
            .map(
              (g) => `<h3 class="tk-group">${esc(g.name)}
                <span>${g.rows.length} 项 · 可用 ${g.rows.filter((r) => r.available).length}</span></h3>
                <div class="tk-grid">${g.rows.map(card).join("")}</div>`
            )
            .join("")
        : '<div class="empty">能力模块未启用</div>'
    }
    <div class="cb-tip">这里只展示能力做了什么、能不能用。想试跑就去聊天里让它调用。</div>

    <style>
      .tk-group{display:flex;align-items:baseline;gap:10px;font-size:14px;font-weight:600;
        color:var(--ink-soft);margin:24px 0 10px;padding-bottom:7px;
        border-bottom:1px solid var(--line-soft)}
      .tk-group span{margin-left:auto;font-size:11.5px;font-weight:400;color:var(--ink-faint)}
      .tk-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:12px}
      .tk-card{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);
        padding:14px 16px;display:flex;flex-direction:column;gap:7px}
      .tk-card.is-off{opacity:.72;background:var(--bg-soft)}
      .tk-head{display:flex;align-items:baseline;gap:8px}
      .tk-head b{font-size:14px;color:var(--ink);font-family:var(--v6-mono)}
      .tk-card.is-off .tk-head b{color:var(--ink-soft)}
      .tk-state{margin-left:auto;font-size:11px;white-space:nowrap}
      .tk-state.ok{color:var(--accent)}
      .tk-state.off{color:var(--ink-faint)}
      .tk-desc{margin:0;font-size:12.5px;color:var(--ink-soft);line-height:1.65}
      .tk-params{display:flex;gap:6px;flex-wrap:wrap}
      .tk-params code{font-family:var(--v6-mono);font-size:10.5px;color:var(--accent);
        background:var(--accent-soft);padding:1px 6px;border-radius:4px}
      .tk-foot{display:flex;gap:10px;flex-wrap:wrap;font-size:11px;color:var(--ink-faint);
        padding-top:7px;border-top:1px solid var(--line-soft)}
      .tk-foot .warn{color:var(--warn)}
    </style>
  `;

  bindConfigCards(view);
  bindPageSave();
}

async function renderQQ() {
  if (isNightUI() && typeof njQQ === "function") return njQQ();
  const settings = await loadSettings();
  const qzone = await get("page/qzone");
  const auth = qzone.auth || {};
  const modeText = { auto: "自动", builtin: "内置", off: "关闭" };
  const canWrite = !!qzone.write_allowed;

  view.innerHTML = `
    ${(() => {
      /* 按「要不要 cookie」分区：前两组的能力完全不碰登录态，
         空间那组离开 cookie 就是摆设。分区比罗列清楚得多。 */
      const qe = settings.qq_extra || {};
      const on = (k) => !!qe[k];
      const card = (opt) => {
        const live = on(opt.key);
        return `<div class="qq-card${live ? " is-on" : ""}">
          <div class="qq-head">
            <b>${esc(opt.title)}</b>
            <span class="qq-state ${live ? "ok" : "off"}">${live ? "✓ 已开" : "× 已关"}</span>
          </div>
          <p class="qq-desc">${esc(opt.desc)}</p>
          <div class="qq-meta">${esc(opt.meta || "")}</div>
          <button class="qq-toggle${live ? " is-on" : ""}" data-qq-key="${esc(opt.key)}" data-qq-on="${
            live ? "1" : "0"
          }">${live ? "关闭" : "开启"}</button>
        </div>`;
      };

      const basic = [
        { key: "avatar_auto_change", title: "头像更换",
          desc: "允许她自己换头像，她挑好了就换上",
          meta: `每天最多 ${qe.avatar_daily_limit ?? 3} 次 · 不碰 cookie` },
        { key: "signature_auto_update", title: "个性签名",
          desc: "心情变了会自己改签名",
          meta: "协议端直接改 · 不碰 cookie" },
        { key: "poke_enabled", title: "戳一戳",
          desc: "被人戳了有反应，也可以反戳回去",
          meta: qe.poke_antipoke ? "反戳已开" : "只回应不反戳" },
      ];

      const space = [
        { key: "qzone_allow_write", title: "允许写空间",
          desc: "关着的话发说说、评论、点赞全都不动",
          meta: auth.ok ? "登录态已就绪" : "⚠ 还没有登录态" },
        { key: "qzone_auto_post", title: "每日自动发",
          desc: "按心情自己发一条说说",
          meta: `每天 ${qe.qzone_daily_min ?? 1}–${qe.qzone_daily_max ?? 2} 条` },
        { key: "qzone_feed_browse", title: "刷好友动态",
          desc: "会主动去看别人最近发了什么",
          meta: `每天最多 ${qe.qzone_feed_browse_max ?? 3} 次` },
      ];

      const other = [
        { key: "profile_card_enabled", title: "资料卡",
          desc: "需要时生成一张用户资料卡",
          meta: "不碰 cookie" },
      ];

      const section = (title, hint, list) => `<h2 class="sec">${title}
        <span class="cb-count">${hint}</span></h2>
        <div class="qq-grid">${list.map(card).join("")}</div>`;

      return `
        ${section("基础能力", "不碰 cookie，随时能用", basic)}
        ${section("空间说说", auth.ok ? "登录态已就绪" : "缺登录态，这组暂时用不了", space)}
        ${section("其他", "独立开关", other)}
      `;
    })()}

    <h2 class="sec">扩展设置 <span class="cb-count">上面的开关之外的细项</span></h2>
    <div class="qq-cfgwrap">
      ${configCard(pickGroup(settings, "qq_extra"), {
        title: "详细参数",
        desc: "上面开关之外的细项都在这里，全部铺开、不用展开",
        expandAll: true,
        exclude: ["qzone_allow_write", "qzone_auto_post", "qzone_feed_browse",
                  "avatar_auto_change", "signature_auto_update", "poke_enabled",
                  "profile_card_enabled"],
      })}
    </div>
    ${pageActions()}

    <h2 class="sec">空间登录态</h2>
    <div class="qq-status">
      <span><em>模式</em>${esc(modeText[qzone.mode] || qzone.mode || "—")}</span>
      <span><em>登录态</em>${
        auth.ok ? `已就绪 · ${esc(auth.uin)}` : "未获取"
      }</span>
      <span><em>来源</em>${esc(auth.source || "—")}</span>
      <span><em>获取于</em>${esc(auth.refreshed_text || "—")}</span>
      <span><em>写权限</em>${canWrite ? "已开" : "关闭"}</span>
      <span><em>外部空间插件</em>${qzone.external ? "已装（可共存）" : "未装"}</span>
    </div>
    ${qzone.note ? `<p class="hint" style="margin:10px 0 0">${esc(qzone.note)}</p>` : ""}

    <h2 class="sec">看谁的空间</h2>
    <div class="row" style="margin-bottom:14px">
      <input class="grow" type="text" id="qz-target" placeholder="留空 = 我自己；也可以填 QQ 号" />
      <button class="ghost" id="qz-read">读说说</button>
      <button class="plain" id="qz-auth">重新获取登录态</button>
      <span id="qz-msg" class="hint"></span>
    </div>
    <p class="hint" style="margin:-6px 0 14px">群里让机器人看某人的空间时，它会自己认人（@、QQ 号、群名片）；这里只是手动指定</p>
    <div id="qz-feed"><div class="empty">还没读</div></div>

    <h2 class="sec">发说说</h2>
    <div class="cfg-group">
      <div class="pad">
        <div class="field" style="margin:0 0 12px">
          <textarea id="qz-content" placeholder="写点什么…" style="min-height:110px"></textarea>
          <div class="hint"><span id="qz-count">0</span> / 1000</div>
        </div>
        <div class="row">
          <button class="primary" id="qz-publish" ${canWrite ? "" : "disabled"}>发出去</button>
          <span class="saved" id="qz-pub-msg">${
            canWrite ? "" : "先在上面打开「允许写入空间」并保存"
          }</span>
        </div>
      </div>
    </div>

    <style>
      .qq-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(232px,1fr));gap:12px}
      .qq-card{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);
        padding:14px 16px;display:flex;flex-direction:column;gap:7px;
        transition:border-color .16s}
      .qq-card.is-on{border-color:var(--accent-line)}
      .qq-head{display:flex;align-items:baseline;gap:8px}
      .qq-head b{font-size:14px;color:var(--ink)}
      .qq-card.is-on .qq-head b{color:var(--accent)}
      .qq-state{margin-left:auto;font-size:11px;white-space:nowrap}
      .qq-state.ok{color:var(--accent)}
      .qq-state.off{color:var(--ink-faint)}
      .qq-desc{margin:0;font-size:12.5px;color:var(--ink-soft);line-height:1.65}
      .qq-meta{font-size:11px;color:var(--ink-faint)}
      .qq-toggle{margin-top:auto;font:inherit;font-size:12.5px;padding:5px 0;width:100%;
        border-radius:7px;border:1px solid var(--line);background:transparent;
        color:var(--ink-soft);cursor:pointer;transition:.16s}
      .qq-toggle:hover{border-color:var(--accent);color:var(--accent)}
      .qq-toggle.is-on{color:var(--ink-faint)}
      .qq-toggle.is-on:hover{border-color:var(--warn);color:var(--warn)}
      .qq-toggle:disabled{opacity:.5;cursor:default}
      .qq-cfgwrap .cfg-group{background:var(--panel);border:1px solid var(--line);
        border-radius:var(--radius);padding:16px 18px;margin:0}
      .qq-cfgwrap .adv{margin-top:10px;border-top:1px solid var(--line-soft);padding-top:10px}
      .qq-status{display:flex;flex-wrap:wrap;gap:8px 20px;background:var(--panel);
        border:1px solid var(--line);border-radius:var(--radius);padding:13px 16px;
        font-size:12.5px;color:var(--ink-soft)}
      .qq-status em{font-style:normal;color:var(--ink-faint);margin-right:6px}
    </style>
  `;

  bindConfigCards(view);
  bindPageSave();

  /* 卡片上的开关：直接写配置，写完重画这一页 */
  view.querySelectorAll("[data-qq-key]").forEach((btn) => {
    btn.onclick = async () => {
      const key = btn.dataset.qqKey;
      const cur = btn.dataset.qqOn === "1";
      btn.disabled = true;
      try {
        await post("settings/save", { changes: { [`qq_extra.${key}`]: !cur } });
        askToast(!cur ? "已开启" : "已关闭", "ok");
        await renderQQ();
      } catch (err) {
        askToast(err.message || "没改上", "err");
        btn.disabled = false;
      }
    };
  });

  const msg = document.getElementById("qz-msg");
  const feedBox = document.getElementById("qz-feed");

  function renderFeed(items) {
    if (!items.length) {
      feedBox.innerHTML = '<div class="empty">最近没什么动静</div>';
      return;
    }
    feedBox.innerHTML = `<table class="list">
      <thead><tr><th>时间</th><th>谁</th><th>内容</th><th>互动</th></tr></thead>
      <tbody>
        ${items
          .map(
            (item) => `<tr>
              <td class="dim mono">${esc(item.created_text || "—")}</td>
              <td class="dim">${esc(item.nickname || item.uin || "")}</td>
              <td class="txt">${esc(item.content)}</td>
              <td class="dim mono">赞 ${esc(item.like_count || 0)} · 评 ${esc(item.comment_count || 0)}</td>
            </tr>`
          )
          .join("")}
      </tbody></table>`;
  }

  document.getElementById("qz-read").onclick = async () => {
    msg.textContent = "读取中…";
    feedBox.innerHTML = loadingHtml(4);
    try {
      const target = document.getElementById("qz-target").value.trim();
      const data = await get("page/qzone/feed", target ? { target } : {});
      renderFeed(data.items || []);
      const who = (data.target || {}).label || "";
      msg.textContent = `${who ? who + " · " : ""}读到 ${(data.items || []).length} 条`;
    } catch (err) {
      feedBox.innerHTML = `<div class="empty">${esc(err.message)}</div>`;
      msg.textContent = "";
    }
  };

  document.getElementById("qz-auth").onclick = async () => {
    msg.textContent = "获取中…";
    try {
      await post("page/qzone/auth", {});
      msg.textContent = "登录态已更新";
      setTimeout(() => renderQQ(), 400);
    } catch (err) {
      msg.textContent = err.message;
    }
  };

  const content = document.getElementById("qz-content");
  const counter = document.getElementById("qz-count");
  content.oninput = () => {
    counter.textContent = String(content.value.length);
  };

  const publishBtn = document.getElementById("qz-publish");
  publishBtn.onclick = async () => {
    const pubMsg = document.getElementById("qz-pub-msg");
    const text = content.value.trim();
    if (!text) {
      pubMsg.textContent = "内容是空的";
      return;
    }
    if (!(await askConfirm(`确认发这条说说？\n\n${text.slice(0, 120)}`))) return;
    pubMsg.textContent = "发送中…";
    publishBtn.disabled = true;
    try {
      await post("page/qzone/publish", { content: text });
      pubMsg.textContent = "发出去了";
      content.value = "";
      counter.textContent = "0";
    } catch (err) {
      pubMsg.textContent = err.message;
    } finally {
      publishBtn.disabled = !canWrite;
    }
  };
}

/* ------------------------------------------------------------------ 系统 */
async function renderSettingsAll() {
  if (isNightUI() && typeof njSettingsAll === "function") return njSettingsAll();
  /* 非夜航皮肤的兜底：只读平铺。要改还是去各板块自己的页面。 */
  const data = await get("page/settings");
  settingsCache = data;
  const fmt = (item) => {
    const v = item.value;
    if (String(item.type) === "bool") {
      const on = v === true || v === 1 || String(v).toLowerCase() === "true";
      return on ? "开" : "关";
    }
    if (Array.isArray(v)) return v.length ? `${v.slice(0, 3).join("、")}${v.length > 3 ? ` 等 ${v.length} 项` : ""}` : "（空）";
    if (v === null || v === undefined || v === "") return "—";
    const text = String(v);
    return text.length > 30 ? text.slice(0, 30) + "…" : text;
  };
  view.innerHTML = (data.groups || [])
    .map(
      (group) => `<section class="cfg-group">
        <div class="cfg-head"><h3>${esc(group.title || group.name)}</h3><p>${esc((group.items || []).length)} 项</p></div>
        ${(group.items || [])
          .map((item) => `<div class="cfg-row"><label>${esc(item.label || item.key)}</label><code>${esc(fmt(item))}</code></div>`)
          .join("")}
      </section>`
    )
    .join("");
}


async function renderSettingsRead() {
  if (isNightUI() && typeof njSettingsRead === "function") return njSettingsRead();
  /* 非夜航皮肤兜底：同样只读，不给控件 */
  const data = await get("page/settings");
  const fmt = (item) => {
    const v = item.value;
    if (String(item.type) === "bool") {
      const on = v === true || v === 1 || String(v).toLowerCase() === "true";
      return on ? "开" : "关";
    }
    if (Array.isArray(v)) return v.length ? v.join("、") : "（空）";
    if (v === null || v === undefined || v === "") return "—";
    return String(v);
  };
  view.innerHTML = (data.groups || [])
    .map(
      (group) => `<section class="cfg-group">
        <div class="cfg-head"><h3>${esc(group.title || group.name)}</h3><p>${(group.items || []).length} 项 · 只读</p></div>
        ${(group.items || [])
          .map((item) => `<div class="cfg-row"><label>${esc(item.label || item.key)}</label><code>${esc(fmt(item))}</code></div>`)
          .join("")}
      </section>`
    )
    .join("");
}


async function renderSystem() {
  if (isNightUI() && typeof njSystem === "function") return njSystem();
  const settings = await loadSettings();
  const admins = await get("page/admins");
  const compat = settings.compat || { yield: {}, present: {} };
  const present = Object.keys(compat.present || {});

  let mmx = null;
  try {
    const overview = await get("page/overview");
    mmx = overview.mmx || null;
  } catch (err) {
    mmx = null;
  }

  const basicGroup = pickGroup(settings, "basic");
  const basicForCard = basicGroup
    ? {
        ...basicGroup,
        items: basicGroup.items.filter(
          (item) => !["extra_admins", "include_group_role"].includes(item.key)
        ),
      }
    : null;

  const astrBotList = admins.astrbot || [];
  const effective = admins.effective || [];

  view.innerHTML = `
    <div class="settings-intro">这里是插件本身怎么跑：生效范围、谁能管、和别的插件怎么共存、日志。</div>

    <h2 class="sec">MiniMax 多模态工具</h2>
    <div class="model-head">
      <span class="badge ${mmx && mmx.available ? "on" : "warn"}">${mmx && mmx.available ? "可用" : "不可用"}</span>
      <span class="dim">${esc(
        mmx && mmx.available
          ? "语音识别、语音合成、看图缺 provider 时会自动用它"
          : (mmx && mmx.reason) || "没读到状态"
      )}</span>
    </div>

    <h2 class="sec">管理员</h2>
    <div class="cfg-group">
      <div class="cfg-head">
        <h3>谁能用管理功能</h3>
        <p>发说说、看别人的空间、读调试信息</p>
      </div>
      <div class="pad">
        <div class="field" style="margin-bottom:16px">
          <label>来自 AstrBot 全局配置（只读）</label>
          <div class="chips">
            ${
              astrBotList.length
                ? astrBotList.map((id) => `<span class="chip on">${esc(id)}</span>`).join("")
                : '<span class="hint">没有配置，去 WebUI 全局配置的 admins_id 里加</span>'
            }
          </div>
          <div class="hint">这部分跟着 AstrBot 走，避免两套名单打架</div>
        </div>
        <div class="field" style="margin-bottom:16px">
          <label>插件额外管理员（一行一个 QQ 号）</label>
          <textarea id="adm-extra" placeholder="123456789" style="min-height:70px">${esc(
            (admins.extra || []).join("\n")
          )}</textarea>
          <div class="hint">只补额外的人，AstrBot 名单里的自动算</div>
        </div>
        <label class="switch" style="margin-bottom:4px">
          <input type="checkbox" id="adm-role" ${admins.include_group_role ? "checked" : ""} />
          <span>群主 / 群管也算管理员</span>
        </label>
        <div class="hint">默认不算：群管理员不等于机器人管理员，开了之后他们能发说说</div>
        <div class="row" style="margin-top:16px">
          <button class="primary" id="adm-save">保存管理员设置</button>
          <span class="saved" id="adm-msg"></span>
        </div>
        <div class="hint" style="margin-top:12px">现在生效：${
          effective.length ? esc(effective.join("、")) : "只有群主/群管（如果开了上面那个开关）"
        }</div>
      </div>
    </div>

    ${configCard(basicForCard, {
      title: "生效范围",
      desc: "哪些平台、私聊还是群聊；不加平台名就完全不工作",
    })}

    <h2 class="sec">与其他插件共存</h2>
    <div class="compat-grid">
      ${["humanize", "memory", "rhythm"]
        .map(
          (key) => `<div class="compat-cell"><div class="k">${esc(key)}</div><div class="v">${
            compat.yield && compat.yield[key]
              ? '<span class="badge warn">让位</span>'
              : '<span class="badge on">本插件负责</span>'
          }</div></div>`
        )
        .join("")}
    </div>
    <p class="hint" style="margin:10px 0 0">检测到的外部插件：${esc(present.join("、") || "无")}</p>

    ${configCard(pickGroup(settings, "compat"), {
      title: "让位策略",
      desc: "auto 会检测到别的插件就自动让位，避免双人格和双延时",
    })}

    ${configCard(pickGroup(settings, "debug"), {
      title: "调试",
      desc: "决策日志记录它为什么回、为什么不回",
    })}
    ${pageActions()}
  `;
  bindConfigCards(view);
  bindPageSave();

  document.getElementById("adm-save").onclick = async () => {
    const msg = document.getElementById("adm-msg");
    const extra = document
      .getElementById("adm-extra")
      .value.split(/[\n,，\s]+/)
      .map((item) => item.trim())
      .filter(Boolean);
    const includeRole = document.getElementById("adm-role").checked;
    msg.textContent = "保存中…";
    try {
      await post("page/settings/save", {
        changes: {
          "basic.extra_admins": extra,
          "basic.include_group_role": includeRole,
        },
      });
      settingsCache = null;
      msg.textContent = "已保存";
      setTimeout(() => renderSystem(), 500);
    } catch (err) {
      msg.textContent = err.message;
    }
  };
}

/* ------------------------------------------------------------------ 侧栏 */
function updateCompatLine() {
  if (!state.compat) return;
  const present = Object.keys(state.compat.present || {});
  const yielding = Object.keys(state.compat.yield || {}).filter((k) => state.compat.yield[k]);
  compatLine.textContent = `外部 ${present.length ? present.join(" / ") : "无"}${
    yielding.length ? `\n让位 ${yielding.join(" / ")}` : "\n全部自管"
  }`;
}

try {
  syncBrandVersion();
} catch (_) {}

document.querySelectorAll(".nav-item").forEach((btn) => {
  btn.onclick = () => setView(btn.dataset.view);
});
document.getElementById("refresh").onclick = () => {
  settingsCache = null;
  render();
};

try {
  initLook();
} catch (err) {
  /* 外观起不来不影响主流程 */
}

/* 官方群：点一下把群号复制走 */
const GROUP_NO = "577084969";
const GROUP_NO_2 = "951213204";
/* 复制时两个号一起给，用空格分隔，粘到 QQ 里能直接搜 */
const GROUP_COPY = `${GROUP_NO} ${GROUP_NO_2}`;
const GROUP_SHOW = `${GROUP_NO} / ${GROUP_NO_2}`;

async function copyGroupNo(btn) {
  let ok = false;
  try {
    await navigator.clipboard.writeText(GROUP_COPY);
    ok = true;
  } catch (err) {
    try {
      const ta = document.createElement("textarea");
      ta.value = GROUP_COPY;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      ok = document.execCommand("copy");
      document.body.removeChild(ta);
    } catch (err2) {
      ok = false;
    }
  }
  if (btn) {
    const old = btn.textContent;
    btn.textContent = ok ? "已复制" : GROUP_SHOW;
    setTimeout(() => { btn.textContent = old; }, 2000);
  }
  return ok;
}
function bindGroupCard() {
  const card = document.getElementById("group-card");
  if (!card) return;
  card.addEventListener("click", async () => {
    const hint = card.querySelector(".group-card-hint");
    let ok = false;
    try {
      await navigator.clipboard.writeText(GROUP_COPY);
      ok = true;
    } catch (err) {
      // 没权限（比如不在 https / 被 iframe 策略拦了）就退到老办法
      try {
        const ta = document.createElement("textarea");
        ta.value = GROUP_COPY;
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        ok = document.execCommand("copy");
        document.body.removeChild(ta);
      } catch (err2) {
        ok = false;
      }
    }
    if (hint) {
      hint.textContent = ok ? `已复制 ${GROUP_COPY}` : `群号 ${GROUP_SHOW}`;
    }
    card.classList.toggle("is-copied", ok);
    setTimeout(() => {
      if (hint) hint.textContent = "有问题来群里喊";
      card.classList.remove("is-copied");
    }, 2200);
  });
}

view.addEventListener("click", (ev) => {
  const btn = ev.target.closest && ev.target.closest("#group-copy");
  if (btn) copyGroupNo(btn);
});


/* ------------------------------------------------------------------ 记忆 2.0 */
const LEVEL_NAMES = ["不可忘", "随口", "细节", "平常", "在意", "关键"];
let subjectKey = "";

function levelTag(level) {
  const n = Math.max(0, Math.min(5, Number(level) || 0));
  const name = LEVEL_NAMES[n] || "";
  if (n === 0) return `<span class="lv lv0" title="0 级 · ${esc(name)}"><i></i></span>`;
  const dots = Array.from({ length: 5 }, (_, i) => `<i class="${i < n ? "on" : ""}"></i>`).join("");
  return `<span class="lv lv${n}" title="${n} 级 · ${esc(name)}">${dots}</span>`;
}

function stageChip(stage, name) {
  const n = Math.max(0, Math.min(5, Number(stage) || 0));
  return `<span class="stage stage-${n}">${esc(name || "")}</span>`;
}

async function renderMemorySummary() {
  const [levels, curve, aff] = await Promise.all([
    get("page/memory/levels"),
    get("page/memory/forgetting", { days: 45 }),
    get("page/affinity"),
  ]);
  const items = levels.levels || [];
  const maxCount = Math.max(1, ...items.map((x) => Number(x.count) || 0));
  const bars = items
    .map((x) => {
      const count = Number(x.count) || 0;
      const width = Math.round((count / maxCount) * 100);
      return `<div class="bar-row">
        <span class="bar-key">${levelTag(x.level)}</span>
        <span class="bar"><i style="width:${width}%"></i></span>
        <span class="bar-num mono">${count}</span>
      </div>`;
    })
    .join("");
  const ranking = (aff.ranking || [])
    .slice(0, 6)
    .map(
      (row, index) =>
        `<li><span class="mono muted">${index + 1}</span><span class="grow">${esc(
          row.name || row.subject_key
        )}</span>${stageChip(row.stage, row.stage_name)}<span class="mono">${Math.round(row.score)}</span></li>`
    )
    .join("");
  const locked = items.filter((x) => Number(x.level) === 0).reduce((sum, x) => sum + (Number(x.count) || 0), 0);
  view.innerHTML = `
    <div class="grid-stats">
      <div class="stat"><div class="num">${esc(levels.total || 0)}</div><div class="lbl">活跃记忆</div></div>
      <div class="stat"><div class="num">${esc(locked)}</div><div class="lbl">不可忘</div></div>
      <div class="stat"><div class="num small">${esc(curve.label || "")}</div><div class="lbl">衰减档位</div></div>
      <div class="stat"><div class="num">${esc(curve.due_now || 0)}</div><div class="lbl">待复习</div></div>
    </div>
    <section class="cfg-group">
      <div class="cfg-head"><h3>等级分布</h3><p>等级越高越不容易忘，也越优先被想起来</p></div>
      <div class="pad">${bars || '<p class="hint">还没有记忆</p>'}</div>
    </section>
    <section class="cfg-group">
      <div class="cfg-head"><h3>谁跟我最好</h3><p>按好感度排，具体数值可以在「好感度」里手改</p></div>
      <div class="pad">${ranking ? `<ol class="rank-list">${ranking}</ol>` : '<p class="hint">还没有好感度记录</p>'}</div>
    </section>`;
}

/* ------------------------------------------------ 用户识别库 */
async function renderMemoryPeople() {
  if (subjectKey) return renderSubjectDetail(subjectKey);
  const data = await get("memory/subjects", { limit: 100 });
  const items = data.items || [];
  const rows = items
    .map((item) => {
      const aff = item.affinity || {};
      return `<button class="person" data-key="${esc(item.user_id)}">
        <span class="person-name">${esc(item.display_name || item.user_id)}</span>
        ${stageChip(aff.stage, aff.stage_name)}
        <span class="mono muted">${esc(item.atom_count)} 条</span>
        ${item.has_profile ? '<span class="chip">有画像</span>' : ""}
        <span class="mono muted small">${esc(item.last_text || "")}</span>
      </button>`;
    })
    .join("");
  view.innerHTML = `
    <section class="cfg-group">
      <div class="cfg-head"><h3>用户识别库</h3><p>${items.length} 个人被记住过；昵称会变，QQ 号不会</p></div>
      <div class="pad">
        <div class="row" style="margin-bottom:12px;align-items:center">
          <div class="field grow" style="margin:0">
            <input type="text" id="subj-search" placeholder="搜名字或 QQ 号，回车" />
          </div>
          <label class="switch"><input type="checkbox" id="subj-whitelist" ${
            data.whitelist_enabled ? "checked" : ""
          } /><span>仅白名单</span></label>
          <button class="ghost" id="subj-reload">刷新</button>
        </div>
        <p class="hint" style="margin:0 0 10px">
          「仅白名单」打开后，只有名单里的人会被画像；名单在下面这个面板里加，也可以去设置页改
        </p>
        <div class="person-list">${rows || '<p class="hint">还没识别到人，聊几句就有了</p>'}</div>
      </div>
    </section>
    <section class="cfg-group">
      <div class="cfg-head"><h3>画像名单</h3><p>白名单放行，不再构建名单拦住</p></div>
      <div class="pad">
        <div class="field"><label>白名单（一行一个 QQ 号）</label>
          <textarea id="prof-whitelist" data-type="list" style="min-height:80px">${esc(
            (data.whitelist || []).join("\n")
          )}</textarea></div>
        <div class="field"><label>不再构建名单</label>
          <textarea id="prof-blocklist" data-type="list" style="min-height:80px">${esc(
            (data.blocklist || []).join("\n")
          )}</textarea>
          <div class="hint">删画像时会自动加进来，清空这一栏就恢复</div></div>
        ${pageActions("保存名单")}
      </div>
    </section>`;

  document.querySelectorAll("[data-key]").forEach((btn) => {
    btn.onclick = () => {
      subjectKey = btn.dataset.key;
      render();
    };
  });
  const box = document.getElementById("subj-whitelist");
  if (box)
    box.onchange = async () => {
      await post("page/memory/profile/config", { whitelist_enabled: box.checked });
      settingsCache = null;
    };
  const search = document.getElementById("subj-search");
  if (search)
    search.onkeydown = async (ev) => {
      if (ev.key !== "Enter") return;
      const keyword = search.value.trim();
      const found = await get("memory/subjects", { keyword, limit: 100 });
      const list = document.querySelector(".person-list");
      if (list) {
        list.innerHTML = (found.items || [])
          .map(
            (item) =>
              `<button class="person" data-key="${esc(item.user_id)}"><span class="person-name">${esc(
                item.display_name || item.user_id
              )}</span><span class="mono muted">${esc(item.atom_count)} 条</span></button>`
          )
          .join("") || '<p class="hint">没找到</p>';
        list.querySelectorAll("[data-key]").forEach((btn) => {
          btn.onclick = () => {
            subjectKey = btn.dataset.key;
            render();
          };
        });
      }
    };
  const save = document.getElementById("page-save");
  if (save)
    save.onclick = async () => {
      const msg = document.getElementById("page-msg");
      const white = (document.getElementById("prof-whitelist") || {}).value || "";
      const block = (document.getElementById("prof-blocklist") || {}).value || "";
      const toList = (text) => text.split(/\s+/).map((x) => x.trim()).filter(Boolean);
      await post("page/memory/profile/config", {
        whitelist: toList(white),
        blocklist: toList(block),
      });
      settingsCache = null;
      if (msg) msg.textContent = "已保存";
    };
}

async function renderSubjectDetail(key) {
  const data = await get("page/memory/subject", { key });
  const aff = data.affinity || {};
  const profile = data.profile || {};
  const atoms = (data.atoms || []).slice(0, 80);
  const rows = atoms
    .map(
      (row) => `<div class="atom-row">
        ${levelTag(row.mem_level)}
        <span class="atom-text">${esc(firstSentence(row.text, 70))}</span>
        <select class="lv-pick" data-id="${row.id}" title="改等级">
          ${[0, 1, 2, 3, 4, 5]
            .map(
              (n) =>
                `<option value="${n}" ${Number(row.mem_level) === n ? "selected" : ""}>${LEVEL_NAMES[n]}</option>`
            )
            .join("")}
        </select>
      </div>`
    )
    .join("");
  const fields = profile.fields || {};
  const fieldRows = Object.entries(fields).filter(([, v]) => v).length
    ? Object.entries(fields)
        .filter(([, v]) => v)
        .map(([name, value]) => `<div class="kv"><span>${esc(name)}</span><p>${esc(value)}</p></div>`)
        .join("")
    : '<p class="hint">还没有画像</p>';
  const words = (profile.keywords || []).map((w) => `<span class="chip">${esc(w)}</span>`).join("");
  view.innerHTML = `
    <div class="page-actions">
      <button class="ghost" id="subj-back">返回列表</button>
      <span class="saved">${esc(data.name || key)}　好感度 ${Math.round(Number(aff.score) || 0)}</span>
    </div>
    <section class="cfg-group">
      <div class="cfg-head"><h3>关系</h3><p>${esc((data.stage_names || [])[aff.stage] || "")}</p></div>
      <div class="pad">
        <div class="row" style="align-items:center">
          <input type="range" id="aff-range" min="0" max="1000" step="10" value="${Math.round(
            Number(aff.score) || 0
          )}" style="flex:1" />
          <span class="mono" id="aff-num">${Math.round(Number(aff.score) || 0)}</span>
          <button class="primary" id="aff-save">保存分数</button>
        </div>
        <p class="hint" style="margin:8px 0 0">${affFrozenHint(data)}${data.blocked ? "；当前在不再构建名单里" : ""}</p>
      </div>
    </section>
    <section class="cfg-group">
      <div class="cfg-head"><h3>画像</h3><p>${profile.exists ? esc(profile.updated_text || "") : "还没生成"}</p></div>
      <div class="pad">
        <p class="profile-summary">${esc(profile.summary || "这个人还没有画像")}</p>
        <div class="chip-row">${words}</div>
        ${fieldRows}
        <div class="row" style="margin-top:12px">
          <button class="primary" id="prof-build">重新生成</button>
          <button class="ghost" id="prof-delete">删除画像并不再构建</button>
          ${data.blocked ? '<button class="ghost" id="prof-unblock">解除不再构建</button>' : ""}
        </div>
      </div>
    </section>
    <section class="cfg-group">
      <div class="cfg-head"><h3>记忆（${atoms.length}）</h3><p>改等级会立刻影响它忘得多快</p></div>
      <div class="pad">${rows || '<p class="hint">没有记忆</p>'}</div>
    </section>`;

  document.getElementById("subj-back").onclick = () => {
    subjectKey = "";
    render();
  };
  const range = document.getElementById("aff-range");
  const num = document.getElementById("aff-num");
  if (range)
    range.oninput = () => {
      if (num) num.textContent = range.value;
    };
  const affSave = document.getElementById("aff-save");
  if (affSave)
    affSave.onclick = async () => {
      await post("page/affinity/save", { key, score: Number(range.value) });
      render();
    };
  document.querySelectorAll(".lv-pick").forEach((sel) => {
    sel.onchange = async () => {
      await post("page/memory/level/set", { atom_id: Number(sel.dataset.id), level: Number(sel.value) });
      render();
    };
  });
  const build = document.getElementById("prof-build");
  if (build)
    build.onclick = async () => {
      build.textContent = "生成中…";
      try {
        await post("memory/profile/build", { key });
      } catch (err) {
        build.textContent = err.message;
        return;
      }
      render();
    };
  const del = document.getElementById("prof-delete");
  if (del)
    del.onclick = async () => {
      await post("page/memory/profile/delete", { key, block: true });
      render();
    };
  const unblock = document.getElementById("prof-unblock");
  if (unblock)
    unblock.onclick = async () => {
      await post("page/memory/profile/unblock", { key });
      render();
    };
}

/* ------------------------------------------------ 1.4.0 人物：关系与画像
   这一页不另造视觉。名册用「记忆库」的 mem-card 人卡，详情用「会话记忆」的
   mem-body 两栏（左边会话、右边记忆卡片），统计用 mem-stats 四格，
   等级用 levelTag 点阵，阶段用 stageChip。跟那几个页面是同一套零件。 */

let relationKey = "";
let relPickerTypes = [];
let relSessionId = "";   // 详情页里看哪个会话的记忆，空 = 全部
let relDetailTab = "profile";  // 详情页两个页签：profile 档案 / memory 记忆
let relStatusFilter = "active"; // 记忆状态：active 只看活着的 / with_archived 含归档 / all 全部

const REL_FIELDS = [
  ["my_call", "我叫对方", "比如「望山」"],
  ["their_call", "对方叫我", "比如「洛水」"],
  ["tone", "相处语气", "比如「不用客气，可以撒娇」"],
  ["boundary", "禁区", "比如「不许提别人名字」"],
];

/* 从别的页面（好感度榜、记忆条目）跳到某个人的档案页。
   不能直接调 setView：它会把 relationKey 清掉，跳过去只会看到名册。 */
function jumpToPerson(uid) {
  if (!uid) return;
  relationKey = String(uid);
  relDetailTab = "profile";
  relSessionId = "";
  settingsCache = null;
  currentView = "people";
  currentSub = "";
  try {
    titleEl.textContent = VIEWS.people.title;
    document.querySelectorAll(".nav-item").forEach((btn) => {
      btn.classList.toggle("is-active", btn.dataset.view === "people");
    });
    applyHash("#people");
    paintSubtabs();
  } catch (err) {}
  render();
  try {
    view.scrollIntoView({ block: "start" });
  } catch (err) {}
}

async function renderPeople() {
  if (relationKey) return renderRelationDetail(relationKey);
  return renderRelationRoster();
}

function relTypeOptions(types, current) {
  return (types || [])
    .map((t) => `<option value="${esc(t.key)}"${t.key === current ? " selected" : ""}>${esc(t.label)}</option>`)
    .join("");
}

function relWhen(ts) {
  return ts ? esc(m3When(ts)) : "—";
}

/* 关系标签。形状 + 符号 + 尺寸三层区分，样式见 style.css 里 .rel-tag 那段。
  传 opts.person 就变成可点的按钮（跳那个人的档案）。 */
function relTag(rel, opts) {
  const o = opts || {};
  const r = rel || {};
  const type = String(r.primary_type || r.rel_type || "other");
  const label = r.label || r.rel_label || "未设定";
  const cls = ["rel-tag", o.big ? "is-big" : "", o.person ? "rel-tag-btn" : ""].filter(Boolean).join(" ");
  const full = o.person ? "plain " + cls : cls;
  const tag = o.person ? "button" : "span";
  const attrs = o.person ? ` data-person="${esc(o.person)}" title="点开这个人的档案"` : "";
  return `<${tag} class="${full}" data-rel="${esc(type)}"${attrs}><i></i>${esc(label)}</${tag}>`;
}

/* 好感度进度条。不要复用 memImpBar：那个的 title 写的是「重要度」，
   好感度不是记忆重要度，混用会让悬浮提示在骗人。 */
function relScoreBar(score) {
  const n = Math.max(0, Math.min(1000, Number(score) || 0));
  const pct = Math.max(2, Math.min(100, n / 10));
  return `<span class="mem-imp" title="好感度 ${Math.round(n)} / 1000">` + `<i style="width:${pct}%"></i></span>`;
}

/* 一个人一张卡：跟记忆卡片同一副骨架，只是把"记忆"换成"人" */
function relPersonCard(it) {
  const bits = [`${it.msg_count} 条记忆`, it.my_call ? `你叫「${it.my_call}」` : "", it.their_call ? `TA 叫「${it.their_call}」` : ""]
    .filter(Boolean)
    .join(" · ");
  return `<article class="mem-card" data-key="${esc(it.user_id)}" style="cursor:pointer">
    <div class="mem-card-head">
      ${avatarHtml("user", it.user_id, it.name)}
      <b style="font-size:15.5px">${esc(it.name)}</b>
      ${stageChip(it.stage, it.stage_name)}
      ${relTag(it)}
      <span class="mem-time mono">${Math.round(Number(it.score) || 0)}</span>
      ${relScoreBar(it.score)}
      ${it.pinned ? '<span class="mem-kind" style="color:var(--warn)">置顶</span>' : ""}
    </div>
    <p class="mem-text" style="font-size:14px;color:var(--ink-soft)">${esc(bits)}</p>
  </article>`;
}

/* ---------------------------------------------------------- 名册
   三档密度，不是一屏一样的卡：
     最亲的人   → 大卡，称呼/禁区/最后互动全在
     常联系     → 中卡，一行读完
     点头之交   → 无框行，只有名字和日期
   重量递减，滚下去才有节奏。 */

const REL_CORE_TYPES = ["partner", "family", "best_friend"];
const REL_MID_TYPES = ["friend", "colleague", "mentor"];

function relTierOf(type) {
  if (REL_CORE_TYPES.indexOf(type) >= 0) return "core";
  if (REL_MID_TYPES.indexOf(type) >= 0) return "mid";
  return "edge";
}

function relCoreCard(it) {
  const calls = [it.my_call ? `你叫「${it.my_call}」` : "", it.their_call ? `TA 叫「${it.their_call}」` : ""]
    .filter(Boolean)
    .join(" · ");
  return `<article class="mem-card rel-core" data-key="${esc(it.user_id)}">
    <div class="rel-core-top">
      ${avatarHtml("user", it.user_id, it.name, "lg")}
      <div class="rel-core-id">
        <div class="rel-core-name">${esc(it.name)}
          ${stageChip(it.stage, it.stage_name)}
          ${relTag(it)}
          ${it.source === "auto" ? '<span class="mem-kind" style="color:var(--ink-faint)">自动</span>' : ""}
          ${it.pinned ? '<span class="mem-kind" style="color:var(--warn)">置顶</span>' : ""}
        </div>
        ${calls ? `<div class="rel-core-call">${esc(calls)}</div>` : ""}
        ${it.boundary ? `<div class="rel-core-bound">禁区 · ${esc(it.boundary)}</div>` : ""}
        ${it.tone ? `<div class="rel-core-tone">${esc(it.tone)}</div>` : ""}
      </div>
      <div class="rel-core-side">
        <div class="rel-core-score">${Math.round(Number(it.score) || 0)}</div>
        <div class="mem-time">${it.last_talk_at ? esc(m3When(it.last_talk_at)) : "还没说过话"}</div>
        <div class="mem-time">${esc(it.msg_count)} 条记忆</div>
      </div>
    </div>
    ${relScoreBar(it.score)}
  </article>`;
}

function relMidCard(it) {
  const note = it.my_call || it.tone || (it.their_call ? `TA 叫「${it.their_call}」` : "");
  return `<article class="mem-card" data-key="${esc(it.user_id)}" style="cursor:pointer">
    <div class="mem-card-head">
      ${avatarHtml("user", it.user_id, it.name)}
      <b style="font-size:15.5px">${esc(it.name)}</b>
      ${stageChip(it.stage, it.stage_name)}
      ${relTag(it)}
      ${it.source === "auto" ? '<span class="mem-kind" style="color:var(--ink-faint)">自动</span>' : ""}
      ${note ? `<span class="mem-where">${esc(note)}</span>` : ""}
      <span class="mem-time mono" style="margin-left:auto">${esc(it.msg_count)} 条 · ${
        it.last_talk_at ? esc(m3When(it.last_talk_at)) : "很久没说话"
      }</span>
      <span class="mem-time mono">${Math.round(Number(it.score) || 0)}</span>
      ${relScoreBar(it.score)}
    </div>
  </article>`;
}

function relEdgeRow(it) {
  return `<button class="mem-session" data-key="${esc(it.user_id)}" style="width:100%">
    ${avatarHtml("user", it.user_id, it.name)}
    <span class="lbl">${esc(it.name)}</span>
    <span class="mem-kind">${esc(it.label || "未设定")}</span>
    <span class="meta"><span class="n">${Math.round(Number(it.score) || 0)}</span></span>
    <span class="stamp mono">${it.last_talk_at ? esc(m3When(it.last_talk_at)) : "没说过话"}</span>
  </button>`;
}

async function renderRelationRoster() {
  if (relationKey) return renderRelationDetail(relationKey);
  const data = (await get("page/relation/list")) || {};
  const items = data.items || [];
  const types = data.types || [];
  const capacity = data.capacity || {};
  relPickerTypes = types;

  const partnerCap = capacity.partner || { used: 0, max: 0 };
  const core = items.filter((it) => relTierOf(it.primary_type) === "core");
  const mid = items.filter((it) => relTierOf(it.primary_type) === "mid");
  const edge = items.filter((it) => relTierOf(it.primary_type) === "edge");
  const weekAgo = Date.now() / 1000 - 7 * 86400;
  const recent = items.filter((it) => Number(it.last_talk_at || 0) >= weekAgo).length;
  const stale = items.filter((it) => {
    const t = Number(it.last_talk_at || 0);
    return !t || t < Date.now() / 1000 - 30 * 86400;
  }).length;

  const section = (title, hint, body, cls) =>
    body
      ? `<div class="m3-blk-h" style="margin-top:26px"><h2>${title}</h2><span>${hint}</span></div>${body}`
      : "";

  view.innerHTML = `
    <div class="mem-stats">
      <div class="mem-stat"><div class="num">${items.length}</div><div class="lbl">标了关系</div></div>
      <div class="mem-stat"><div class="num">${partnerCap.used}<small style="font-size:15px;font-weight:400"> / ${partnerCap.max || "∞"}</small></div><div class="lbl">恋人</div></div>
      <div class="mem-stat"><div class="num">${recent}</div><div class="lbl">最近 7 天聊过</div></div>
      <div class="mem-stat"><div class="num">${stale}</div><div class="lbl">一个月没说话</div></div>
    </div>
    ${
      items.length
        ? section("最亲的人", `${core.length} 个 · 按好感排`,
            `<div class="mem-list" style="max-height:460px;min-height:0">${core.map(relCoreCard).join("")}</div>`)
        : ""
    }
    ${items.length ? section("常联系", `${mid.length} 个`,
        `<div class="mem-list" style="max-height:460px;min-height:0">${mid.map(relMidCard).join("")}</div>`) : ""}
    ${items.length ? section("点头之交", `${edge.length} 个`,
        `<div class="mem-sessions" style="position:static;max-height:none">${edge.map(relEdgeRow).join("")}</div>`) : ""}
    ${
      items.length
        ? ""
        : `<div class="empty">还没有标过关系。<br>点下面「添加关系」，从聊过的人里挑一个。</div>`
    }
    <div class="row" style="margin-top:22px">
      <button class="primary" id="rel-add">添加关系</button>
      <span class="saved" id="rel-msg"></span>
    </div>
    <div id="rel-form"></div>`;

  document.querySelectorAll("[data-key]").forEach((el) => {
    if (!el.dataset.key) return;
    el.onclick = () => {
      relationKey = el.dataset.key;
      relSessionId = "";
      relDetailTab = "profile";
      render();
    };
  });
  const add = document.getElementById("rel-add");
  if (add) add.onclick = () => paintRelationPicker();
}

/* ---------------------------------------------------------- 选人 */
function paintRelationPicker() {
  const box = document.getElementById("rel-form");
  if (!box) return;
  box.innerHTML = `
    <div class="m3-blk-h" style="margin-top:26px"><h2>给谁标关系</h2><span>从有记忆的人里挑</span></div>
    <div class="mem-toolbar">
      <input class="grow" id="rel-q" placeholder="输 QQ 号或昵称，留空看最近聊过的" />
      <button class="ghost" id="rel-search">查找</button>
    </div>
    <div id="rel-hits"></div>`;
  const q = document.getElementById("rel-q");
  const btn = document.getElementById("rel-search");
  if (btn) btn.onclick = () => searchRelationTarget();
  if (q) {
    q.onkeydown = (e) => {
      if (e.key === "Enter") searchRelationTarget();
    };
    q.focus();
  }
  searchRelationTarget("");
}

async function searchRelationTarget(keyword) {
  const hits = document.getElementById("rel-hits");
  if (!hits) return;
  const word = keyword != null ? keyword : (document.getElementById("rel-q") || {}).value || "";
  hits.innerHTML = `<p class="hint">查找中…</p>`;
  let data = {};
  try {
    data = await get("page/memory/subjects", { keyword: word, limit: 24 });
  } catch (err) {
    hits.innerHTML = `<p class="hint">${esc(err.message)}</p>`;
    return;
  }
  const list = (data.items || []).slice(0, 24);
  if (!list.length) {
    hits.innerHTML = `<p class="hint">没找到。得先有对话记录才会进主体库。</p>`;
    return;
  }
  hits.innerHTML = `<div class="mem-list" style="max-height:420px;min-height:0">${list
    .map((it) => {
      const aff = it.affinity || {};
      const name = it.display_name || it.user_id;
      return `<article class="mem-card" data-key="${esc(it.user_id)}" data-name="${esc(name)}" style="cursor:pointer">
        <div class="mem-card-head">
          ${avatarHtml("user", it.user_id, name)}
          <b style="font-size:15.5px">${esc(name)}</b>
          ${stageChip(aff.stage, aff.stage_name || "")}
          <span class="mem-time mono">${Math.round(Number(aff.score) || 0)}</span>
          ${relScoreBar(aff.score)}
        </div>
      </article>`;
    })
    .join("")}</div>`;
  hits.querySelectorAll(".mem-card[data-key]").forEach((el) => {
    el.onclick = () => paintRelationEditor(el.dataset.key, el.dataset.name, null);
  });
}

/* ---------------------------------------------------------- 编辑表单 */
async function paintRelationEditor(key, name, current, types) {
  const box = document.getElementById("rel-form");
  if (!box) return;
  const options = types || relPickerTypes;

  let hint = {};
  if (!current) {
    try {
      hint = (await get("page/relation/suggest", { key })) || {};
    } catch (err) {
      hint = {};
    }
  }
  const rel = Object.assign({}, hint, current || {});
  const cur = rel.primary_type || (options[0] || {}).key || "friend";
  const fields = REL_FIELDS.map(
    ([field, label, ph]) => `<div class="kv">
      <span>${label}</span>
      <input data-field="${field}" value="${esc(rel[field] || "")}" placeholder="${esc(ph)}" />
    </div>`
  ).join("");

  box.innerHTML = `
    <article class="mem-card" style="margin-top:20px">
      <div class="mem-card-head">
        ${avatarHtml("user", key, name || key)}
        <b style="font-size:16px">${esc(name || key)}</b>
        <span class="mem-where">${esc(key)}</span>
      </div>
      <div class="kv"><span>关系</span><select id="rel-type">${relTypeOptions(options, cur)}</select></div>
      <div class="kv" id="rel-custom-wrap" style="${cur === "other" ? "" : "display:none"}">
        <span>关系名</span>
        <input id="rel-custom" value="${esc(rel.custom_label || "")}" placeholder="比如「青梅竹马」" />
      </div>
      <p class="hint">下面几格可选，填了更像那么回事，不填也能存</p>
      ${fields}
      <div class="row" style="margin-top:12px">
        <button class="primary" id="rel-save">保存</button>
        <button class="ghost" id="rel-cancel">取消</button>
        <span class="saved" id="rel-msg"></span>
      </div>
    </article>`;

  const sel = document.getElementById("rel-type");
  if (sel)
    sel.onchange = () => {
      const wrap = document.getElementById("rel-custom-wrap");
      if (wrap) wrap.style.display = sel.value === "other" ? "" : "none";
    };
  const cancel = document.getElementById("rel-cancel");
  if (cancel)
    cancel.onclick = () => {
      const f = document.getElementById("rel-form");
      if (f) f.innerHTML = "";
    };
  const save = document.getElementById("rel-save");
  if (save)
    save.onclick = async () => {
      const msg = document.getElementById("rel-msg");
      const body = { key, primary_type: (document.getElementById("rel-type") || {}).value || "friend" };
      const custom = document.getElementById("rel-custom");
      if (custom) body.custom_label = custom.value || "";
      body.rel_types = [body.primary_type];
      document.querySelectorAll("#rel-form [data-field]").forEach((el) => {
        body[el.dataset.field] = el.value || "";
      });
      if (msg) msg.textContent = "保存中…";
      try {
        const res = await post("page/relation/save", body);
        if (msg) msg.textContent = res && res.over_capacity ? "已保存（超过设定人数）" : "已保存";
        relationKey = key;
        render({ silent: true });
      } catch (err) {
        if (msg) msg.textContent = err.message;
      }
    };
}

/* ---------------------------------------------------------- 关系网 */
const REL_RINGS = {
  inner: ["partner", "family", "best_friend"],
  mid: ["friend", "colleague", "mentor"],
  outer: ["rival", "acquaintance", "other"],
};

async function renderRelationMap() {
  const data = (await get("page/relation/list")) || {};
  const items = data.items || [];
  view.innerHTML = `
    <div class="m3-blk-h"><h2>关系网</h2><span>${items.length ? "内圈最亲，线越粗越熟；点一个人进去" : "还没有人标关系"}</span></div>
    ${items.length ? `<div class="rel-map-wrap"><canvas id="rel-map"></canvas></div>` : `<div class="empty">一个关系都没标。</div>`}`;
  if (items.length) drawRelationMap(items);
}

function drawRelationMap(items) {
  const canvas = document.getElementById("rel-map");
  if (!canvas || !canvas.getContext) return;
  const style = getComputedStyle(document.documentElement);
  const accent = (style.getPropertyValue("--accent") || "#5f9e83").trim();
  const inkFaint = (style.getPropertyValue("--ink-soft") || "rgba(128,128,128,.8)").trim();
  const lineColor = (style.getPropertyValue("--line") || "rgba(128,128,128,.2)").trim();

  const wrap = canvas.parentElement;
  const width = Math.max(320, wrap.clientWidth || 640);
  const height = Math.max(360, Math.min(520, width * 0.72));
  const dpr = window.devicePixelRatio || 1;
  canvas.width = width * dpr;
  canvas.height = height * dpr;
  canvas.style.width = width + "px";
  canvas.style.height = height + "px";
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

  const cx = width / 2;
  const cy = height / 2;
  const maxR = Math.min(width, height) / 2 - 42;

  const buckets = { inner: [], mid: [], outer: [] };
  items.forEach((it) => {
    const type = it.primary_type || "other";
    if (REL_RINGS.inner.indexOf(type) >= 0) buckets.inner.push(it);
    else if (REL_RINGS.mid.indexOf(type) >= 0) buckets.mid.push(it);
    else buckets.outer.push(it);
  });

  const rings = [
    { key: "inner", r: maxR * 0.36 },
    { key: "mid", r: maxR * 0.66 },
    { key: "outer", r: maxR * 0.94 },
  ];
  ctx.strokeStyle = lineColor;
  ctx.lineWidth = 1;
  rings.forEach((ring) => {
    if (!buckets[ring.key].length) return;
    ctx.beginPath();
    ctx.setLineDash([3, 5]);
    ctx.arc(cx, cy, ring.r, 0, Math.PI * 2);
    ctx.stroke();
  });
  ctx.setLineDash([]);

  const nodes = [];
  rings.forEach((ring, ringIdx) => {
    const list = buckets[ring.key];
    if (!list.length) return;
    list.forEach((it, i) => {
      const angle = -Math.PI / 2 + (Math.PI * 2 * i) / list.length + ringIdx * 0.18;
      nodes.push({ x: cx + Math.cos(angle) * ring.r, y: cy + Math.sin(angle) * ring.r, it, angle });
    });
  });

  nodes.forEach((node) => {
    const score = Math.max(0, Math.min(1000, Number(node.it.score) || 0));
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.lineTo(node.x, node.y);
    ctx.strokeStyle = lineColor;
    ctx.lineWidth = 0.7 + (score / 1000) * 3;
    ctx.stroke();
  });

  ctx.beginPath();
  ctx.arc(cx, cy, 22, 0, Math.PI * 2);
  ctx.fillStyle = accent;
  ctx.globalAlpha = 0.12;
  ctx.fill();
  ctx.globalAlpha = 1;
  ctx.strokeStyle = accent;
  ctx.lineWidth = 1.2;
  ctx.stroke();
  ctx.fillStyle = inkFaint;
  ctx.font = "600 13px system-ui,-apple-system,'Segoe UI',sans-serif";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText("我", cx, cy);

  nodes.forEach((node) => {
    const score = Math.max(0, Math.min(1000, Number(node.it.score) || 0));
    const rad = 4 + (score / 1000) * 5;
    const isPartner = node.it.primary_type === "partner";
    ctx.beginPath();
    ctx.arc(node.x, node.y, rad, 0, Math.PI * 2);
    ctx.fillStyle = isPartner ? accent : inkFaint;
    ctx.fill();
    const label = String(node.it.name || node.it.user_id || "").slice(0, 5);
    ctx.fillStyle = inkFaint;
    ctx.font = (isPartner ? "600 12px" : "12px") + " system-ui,-apple-system,'Segoe UI',sans-serif";
    const below = Math.sin(node.angle) > 0.15;
    ctx.textBaseline = below ? "top" : "bottom";
    ctx.fillText(label, node.x, node.y + (below ? rad + 11 : -(rad + 11)));
  });

  canvas.onclick = (ev) => {
    const rect = canvas.getBoundingClientRect();
    const mx = (ev.clientX - rect.left) * (width / rect.width);
    const my = (ev.clientY - rect.top) * (height / rect.height);
    let hit = null;
    let best = 26 * 26;
    nodes.forEach((node) => {
      const d = (node.x - mx) * (node.x - mx) + (node.y - my) * (node.y - my);
      if (d < best) {
        best = d;
        hit = node;
      }
    });
    if (hit) {
      relationKey = hit.it.user_id;
      relSessionId = "";
      render({ silent: true });
    }
  };
  canvas.style.cursor = "pointer";
}

/* ---------------------------------------------------------- 单人详情
   字段一律「标签 + 输入框 + 改」的行式，不再用卡片装字段：
   卡片适合装一段话，不适合装七个短字段，装着反而散。 */

/* 一行可编辑字段：label + input(readonly) + 按钮 */
function relRow(scope, key, label, value, placeholder) {
  return `<div class="kv rel-row">
    <span>${esc(label)}</span>
    <input data-row="${esc(scope)}:${esc(key)}" value="${esc(value || "")}"
      placeholder="${esc(placeholder || "")}" readonly />
    <button class="plain rel-row-btn" data-row-btn="${esc(scope)}:${esc(key)}">改</button>
  </div>`;
}

/* 把一组 rel-row 绑上「改 → 存」两态 */
function bindRowEditors(root, save) {
  root.querySelectorAll("[data-row-btn]").forEach((btn) => {
    const id = btn.dataset.rowBtn;
    const input = root.querySelector(`[data-row="${id}"]`);
    if (!input) return;
    btn.onclick = async () => {
      if (input.readOnly) {
        input.readOnly = false;
        input.classList.add("is-editing");
        input.focus();
        input.select && input.select();
        btn.textContent = "存";
        return;
      }
      btn.textContent = "…";
      try {
        await save(id, input.value || "");
        btn.textContent = "改";
        input.readOnly = true;
        input.classList.remove("is-editing");
      } catch (err) {
        btn.textContent = "改";
        alert(err.message);
      }
    };
    // 回车直接存
    input.onkeydown = (ev) => {
      if (ev.key === "Enter") {
        ev.preventDefault();
        btn.click();
      }
    };
  });
}

/* 记忆页签的分页状态：滚到底就续拉，一直到这个人所有记忆都出来 */
const relAtomState = { cursor: 0, more: false, loading: false, loaded: 0, total: 0 };

/* 原子条展开/收起。新追加的节点也要绑，所以抽出来单独调。 */
function bindAtomToggle() {
  document.querySelectorAll(".nj-ev[data-id]").forEach((el) => {
    if (el.dataset.bound) return;
    el.dataset.bound = "1";
    el.onclick = (ev) => {
      if (ev.target.closest("[data-forget]")) return;
      el.classList.toggle("is-open");
    };
  });
}

/* 把新拉到的一批接到时间轴末尾。
   注意新批次的第一天可能还是「今天」，这时要并进最后一个组，
   否则会出现两个「11月17日」。 */
function appendTimeline(rows) {
  const tl = document.getElementById("rel-timeline");
  if (!tl || !rows.length) return;
  const groups = [];
  rows.forEach((row) => {
    const ts = Number(row.created_at || 0) || Date.now() / 1000;
    const dk = njDayKey(ts);
    let g = groups.find((x) => x.key === dk);
    if (!g) {
      g = { key: dk, ts, rows: [] };
      groups.push(g);
    }
    g.rows.push(row);
  });
  const lastGroup = tl.querySelector(".nj-tl-group:last-child");
  groups.forEach((g, idx) => {
    const evHtml = g.rows.map(njMemEvent).join("");
    if (idx === 0 && lastGroup && lastGroup.dataset.day === g.key) {
      lastGroup.insertAdjacentHTML("beforeend", evHtml);
      return;
    }
    const div = document.createElement("div");
    div.className = "nj-tl-group";
    div.dataset.day = g.key;
    div.innerHTML = `<div class="nj-tl-date">
      <b>${esc(njDayLabel(g.ts))}</b><span>${g.rows.length} 条</span><em>${esc(njClock(g.ts))}</em>
    </div>${evHtml}`;
    tl.appendChild(div);
  });
  bindAtomToggle();
}

async function relLoadMore() {
  const st = relAtomState;
  if (st.loading || !st.more) return;
  st.loading = true;
  const note = document.getElementById("rel-tl-count");
  if (note) note.textContent = `加载中… ${st.loaded} / ${st.total} 条`;
  try {
    const params = { key: relationKey, limit: 60, cursor: st.cursor, status: relStatusFilter };
    if (relSessionId) params.session = relSessionId;
    const r = await get("page/memory/person_atoms", params);
    st.cursor = r.next_cursor || 0;
    st.more = !!r.has_more;
    st.loaded += (r.items || []).length;
    appendTimeline(r.items || []);
    if (note)
      note.textContent = st.more
        ? `${st.loaded} / ${st.total} 条 · 滚到底继续加载`
        : `已全部加载 ${st.loaded} 条`;
  } catch (err) {
    if (note) note.textContent = "加载失败：" + err.message;
  } finally {
    st.loading = false;
  }
}

async function renderRelationDetail(key) {
  const sessParam = Object.assign({ status: relStatusFilter }, relSessionId ? { session: relSessionId } : {});
  const [detail, atomsData, sectionData, reflectData] = await Promise.all([
    get("page/memory/subject", { key }),
    get("page/memory/person_atoms", Object.assign({ key, limit: 60 }, sessParam)).catch(() => ({})),
    get("page/memory/profile/sections").catch(() => ({})),
    get("page/memory/reflect", { key }).catch(() => ({})),
  ]);

  const rel = detail.relation || {};
  const profile = detail.profile || {};
  const aff = detail.affinity || {};
  const name = detail.name || key;
  const fields = profile.fields || {};
  const customFields = profile.custom_fields || {};
  const customDefs = (sectionData.custom || []).filter((s) => s.enabled);
  const groups = atomsData.groups || [];
  const kinds = atomsData.kinds || [];
  const totalAtoms = Number(atomsData.total_atoms) || groups.reduce((a, g) => a + Number(g.count || 0), 0);
  const label = rel.label || "";
  const maxKind = Math.max(1, ...kinds.map((k) => Number(k.count || 0)));
  const tab =
    relDetailTab === "memory" ? "memory" : relDetailTab === "recent" ? "recent" : "profile";

  /* ---------- 档案 ---------- */
  const words = (profile.keywords || [])
    .slice(0, 18)
    .map((w) => `<span class="m3-chip p">${esc(w)}</span>`)
    .join(" ");

  const builtinRows = Object.keys(fields).length
    ? Object.entries(fields).map(([k, v]) => relRow("f", k, k, v)).join("")
    : '<p class="hint">还没有画像</p>';

  const customRows = customDefs
    .map(
      (s) => `<div class="kv rel-row rel-row-4">
        <span>${esc(s.title)}</span>
        <input data-row="c:${esc(s.key)}" value="${esc(customFields[s.key] || "")}"
          placeholder="${esc(s.prompt_hint || "让 AI 写什么")}" readonly />
        <button class="plain rel-row-btn" data-row-btn="c:${esc(s.key)}">改</button>
        <button class="plain rel-row-del" data-del-section="${esc(s.key)}" title="删掉这个板块">×</button>
      </div>`
    )
    .join("");

  const relRows = ["my_call", "their_call", "tone", "boundary"]
    .map((k, i) => relRow("r", k, ["我叫对方", "对方叫我", "相处语气", "禁区"][i], rel[k]))
    .join("");

  const kindBars = kinds.length
    ? kinds
        .map(
          (k) => `<div class="m3-bar"><div class="k">${esc(m3KindCN(k.kind))}</div>
            <div class="tr"><i style="width:${Math.round((Number(k.count) / maxKind) * 100)}%"></i></div>
            <div class="n">${esc(k.count)}</div></div>`
        )
        .join("")
    : '<p class="hint">没有类型统计</p>';

  const profileBody = `
    <div class="mem-stats">
      <div class="mem-stat"><div class="num">${Math.round(Number(aff.score) || 0)}</div><div class="lbl">好感度 / 1000</div></div>
      <div class="mem-stat"><div class="num">${totalAtoms}</div><div class="lbl">记忆条数</div></div>
      <div class="mem-stat"><div class="num">${groups.length}</div><div class="lbl">来源会话</div></div>
      <div class="mem-stat"><div class="num">${profile.source_count || 0}</div><div class="lbl">画像依据</div></div>
    </div>

    <div class="m3-cols">
      <div>
        <div class="m3-blk-h">
          <h2>画像</h2><span>${profile.exists ? esc(profile.updated_text || "") : "还没生成"}</span>
          <button class="plain" id="rel-add-block" style="margin-left:12px;font-size:13px">+ 板块</button>
        </div>
        ${
          profile.summary
            ? `<div class="m3-note"><em>它心里的样子</em><p>${esc(profile.summary)}</p></div>`
            : `<p class="hint">还没有画像，点右边「重新生成」让它先写一遍</p>`
        }
        ${words ? `<div style="margin-top:12px;line-height:2.2">${words}</div>` : ""}
        <div id="rel-field-rows" style="margin-top:14px">${builtinRows}${customRows}</div>
        <div id="rel-block-form"></div>
      </div>
      <div>
        <div class="m3-blk-h"><h2>关系</h2><span>${rel.exists ? "手写的，不会自己变" : "还没标"}</span></div>
        <div id="rel-rel-rows">${relRows}</div>
        <div class="row" style="margin-top:8px">
          <button class="ghost" id="rel-edit">${rel.exists ? "改关系类型" : "标关系"}</button>
          ${rel.exists ? '<button class="ghost" id="rel-unset">解除</button>' : ""}
          <span class="saved" id="rel-dmsg"></span>
        </div>
        <div id="rel-form"></div>

        <!-- 「每日反思」挪到「近期」页签了，这里原本重复一份同样的文字 -->
        <div class="m3-blk-h" style="margin-top:22px"><h2>记忆构成</h2><span>按类型</span></div>
        ${kindBars}


        <div class="row" style="margin-top:14px">
          <button class="ghost" id="rel-build">重新生成画像</button>
          <span class="saved" id="rel-bmsg"></span>
        </div>
      </div>
    </div>`;

  /* ---------- 记忆：直接用「记忆时间轴」那一套（nj-*），不另造 ----
     原子条就是 njMemEvent()，容器就是 nj-card + nj-scroll + nj-timeline，
     按天分组用 nj-tl-group / nj-tl-date。框内上下滑，整页不动。 */
  const items = (atomsData.items || [])
    .slice()
    .sort((a, b) => Number(b.created_at || 0) - Number(a.created_at || 0));
  const dayGroups = [];
  items.forEach((row) => {
    const ts = Number(row.created_at || 0) || Date.now() / 1000;
    const dk = njDayKey(ts);
    let g = dayGroups.find((x) => x.key === dk);
    if (!g) {
      g = { key: dk, ts, rows: [] };
      dayGroups.push(g);
    }
    g.rows.push(row);
  });
  dayGroups.sort((a, b) => b.ts - a.ts);

  const timeline = dayGroups.length
    ? dayGroups
        .map(
          (g) => `<div class="nj-tl-group" data-day="${esc(g.key)}">
            <div class="nj-tl-date">
              <b>${esc(njDayLabel(g.ts))}</b>
              <span>${g.rows.length} 条</span>
              <em>${esc(njClock(g.ts))}</em>
            </div>
            ${g.rows.map(njMemEvent).join("")}
          </div>`
        )
        .join("")
    : '<div class="nj-empty">这里还没有记忆</div>';

  const sessionItems = `
    <button class="nj-session ${relSessionId ? "" : "is-on"}" data-sid="">
      <span class="label">全部会话</span><b>${totalAtoms}</b>
    </button>
    ${groups
      .slice(0, 20)
      .map(
        (g) => `<button class="nj-session ${relSessionId === g.session_id ? "is-on" : ""}"
          data-sid="${esc(g.session_id)}">
          ${njAvatar(g.session_id, g.session_label || g.session_id, { kind: g.session_kind })}
          <span class="label">${esc(g.session_label || g.session_id)}</span>
          <b>${esc(g.count)}</b>
          <small>${esc(m3When(g.last_at))}</small>
        </button>`
      )
      .join("")}`;

  const memoryBody = `
    <div class="nj-mem-body rel-mem-body2"
         style="grid-template-columns:minmax(0,220px) minmax(0,1fr); align-items:stretch;
                height:clamp(380px, calc(100dvh - 330px), 680px)">
      <aside class="nj-card nj-session-col" style="height:100%;min-height:0">
        <div class="nj-card-head"><h3>来源会话</h3><span class="note">${totalAtoms} 条</span></div>
        <div class="nj-session-list">${sessionItems}</div>
      </aside>
      <section class="nj-card nj-timeline-card nj-mem-card" style="height:100%;min-height:0">
        <div class="nj-card-head">
          <h3>记忆时间轴</h3>
          <span class="note" id="rel-tl-count">${items.length} / ${totalAtoms} 条${
            atomsData.has_more ? " · 滚到底继续加载" : " · 已全部加载"
          }</span>
        </div>
        <div class="nj-seg" id="rel-status" style="margin:0 0 8px">
          <button data-st="active" class="${relStatusFilter === "active" ? "is-on" : ""}">只看活着的</button>
          <button data-st="with_archived" class="${relStatusFilter === "with_archived" ? "is-on" : ""}">含归档</button>
          <button data-st="all" class="${relStatusFilter === "all" ? "is-on" : ""}">全部</button>
        </div>
        <div class="nj-scroll nj-mem-scroll" id="rel-tl-scroll">
          <div class="nj-timeline" id="rel-timeline">${timeline}</div>
        </div>
        <div class="nj-scroll-fade"></div>
      </section>
    </div>
    ${atomsData.unread ? `<p class="hint">另有 ${atomsData.unread} 条未读，长夜补读后才显示正文</p>` : ""}`;

  /* ---------- 近期 ----------
     画像本身就是「她对他的判断」，配上它的更新时间和最近发生的事，
     放在一起才看得出「这份判断是基于什么、什么时候形成的」。 */
  const recentAtoms = (atomsData.items || [])
    .slice()
    .sort((a, b) => Number(b.created_at || 0) - Number(a.created_at || 0))
    .slice(0, 20);

  const recentList = recentAtoms.length
    ? recentAtoms
        .map(
          (row) => `<div class="rel-recent-row">
            <span class="rel-recent-time">${esc(row.created_text || njWhen(row.created_at))}</span>
            <span class="rel-recent-kind">${esc(m3KindCN(row.kind))}</span>
            <span class="rel-recent-text">${esc(firstSentence(row.text, 90))}</span>
          </div>`
        )
        .join("")
    : '<p class="hint">最近没有新记忆</p>';

  const recentBody = `
    <div class="rel-recent-top">
      <div class="rel-recent-stat">
        <span class="k">画像更新于</span>
        <b>${esc(profile.updated_text || "还没生成")}</b>
      </div>
      <div class="rel-recent-stat">
        <span class="k">依据记忆</span>
        <b>${(profile.source_atom_ids || []).length || "—"} 条</b>
      </div>
      <div class="rel-recent-stat">
        <span class="k">当前阶段</span>
        <b>${esc((detail.stage_names || [])[Math.round(Number(aff.stage) || 0)] || label || "—")}</b>
      </div>
      <div class="rel-recent-stat">
        <span class="k">好感度</span>
        <b>${Math.round(Number(aff.score) || 0)}</b>
      </div>
    </div>

    <div class="rel-recent-sum">
      <div class="rel-recent-sumhead">她心里的样子</div>
      <p class="profile-summary" style="margin:0">${esc(profile.summary || "这个人还没有画像")}</p>
      ${words ? `<div class="chip-row" style="margin-top:10px">${words}</div>` : ""}
    </div>

    ${
      reflectData && reflectData.text
        ? `<div class="rel-recent-reflect">
            <div class="rel-recent-sumhead">每日反思 · ${esc(
              reflectData.ts ? njWhen(reflectData.ts) : "最近"
            )}</div>
            <p class="profile-summary" style="margin:0">${esc(reflectData.text)}</p>
            <div class="rel-recent-reflect-meta">依据 ${Number(reflectData.count) || 0} 条记忆
              · 每天凌晨重写一次</div>
          </div>`
        : ""
    }

    <div class="rel-recent-h">最近发生的事 <span>按时间倒序，取最近 ${recentAtoms.length} 条</span></div>
    <div class="rel-recent-list">${recentList}</div>
  `;

  view.innerHTML = `
    <style>
      .rel-recent-top{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));
        gap:1px;background:var(--line);border:1px solid var(--line);border-radius:10px;
        overflow:hidden;margin-bottom:16px}
      .rel-recent-stat{background:var(--panel);padding:12px 14px;display:flex;
        flex-direction:column;gap:3px}
      .rel-recent-stat .k{font-size:11.5px;color:var(--ink-faint)}
      .rel-recent-stat b{font-size:19px;font-family:var(--v6-mono);font-weight:650;
        color:var(--ink);line-height:1.25}
      .rel-recent-sum{background:var(--panel);border:1px solid var(--line);
        border-radius:10px;padding:14px 16px;margin-bottom:18px}
      .rel-recent-sumhead{font-size:12px;color:var(--ink-faint);margin-bottom:8px}
      .rel-recent-reflect{background:var(--panel);border:1px solid var(--line);
        border-left:3px solid var(--accent);border-radius:0 10px 10px 0;
        padding:14px 16px;margin-bottom:18px}
      .rel-recent-reflect-meta{font-size:11px;color:var(--ink-faint);margin-top:9px}
      .rel-recent-h{display:flex;align-items:baseline;gap:10px;font-size:14px;
        font-weight:620;color:var(--ink);padding-bottom:8px;
        border-bottom:1px solid var(--line);margin-bottom:10px}
      .rel-recent-h span{margin-left:auto;font-size:11.5px;font-weight:400;color:var(--ink-faint)}
      .rel-recent-row{display:grid;grid-template-columns:96px 64px minmax(0,1fr);
        gap:12px;align-items:baseline;padding:8px 0;
        border-bottom:1px solid var(--line-soft);font-size:13px}
      .rel-recent-row:last-child{border-bottom:0}
      .rel-recent-time{font-family:var(--v6-mono);font-size:11.5px;color:var(--ink-faint)}
      .rel-recent-kind{font-size:10.5px;padding:1px 7px;border-radius:999px;
        color:var(--cb-fish);border:1px solid var(--cb-fish-line);
        background:var(--cb-fish-soft);text-align:center}
      .rel-recent-text{color:var(--ink-soft);line-height:1.6;
        overflow:hidden;text-overflow:ellipsis}
    </style>

    <div class="m3-hero">
      ${avatarHtml("user", key, name, "lg")}
      <div>
        <b>${esc(name)}</b>
        <div class="row" style="gap:8px;margin-top:7px;align-items:center">
          ${relTag(rel, { big: true })}
          ${stageChip(aff.stage, aff.stage_name)}
          <span class="hint">${totalAtoms} 条记忆 · ${groups.length} 个会话</span>
        </div>
      </div>
      <div style="margin-left:auto" class="row">
        <button class="ghost" id="rel-back">回名册</button>
      </div>
    </div>

    <div class="m3-tabs">
      <button class="m3-tab ${tab === "profile" ? "is-on" : ""}" data-rtab="profile">档案 <b>${customDefs.length + 7}</b></button>
      <button class="m3-tab ${tab === "memory" ? "is-on" : ""}" data-rtab="memory">记忆 <b>${totalAtoms}</b></button>
      <button class="m3-tab ${tab === "recent" ? "is-on" : ""}" data-rtab="recent">近期</button>
    </div>


    <div id="rel-tab-body">${
      tab === "profile" ? profileBody : tab === "memory" ? memoryBody : recentBody
    }</div>`;

  /* ---- 公共绑定 ---- */
  const back = document.getElementById("rel-back");
  if (back) back.onclick = () => { relationKey = ""; relSessionId = ""; relDetailTab = "profile"; render(); };

  document.querySelectorAll("[data-rtab]").forEach((btn) => {
    btn.onclick = () => {
      if (relDetailTab === btn.dataset.rtab) return;
      relDetailTab = btn.dataset.rtab;
      render({ silent: true });
    };
  });

  if (tab === "memory") {
    // 会话切换：跟记忆时间轴一样用 nj-session
    document.querySelectorAll(".nj-session[data-sid]").forEach((el) => {
      el.onclick = () => { relSessionId = el.dataset.sid || ""; render({ silent: true }); };
    });
    // 三档切换：只看活着的 / 含归档 / 全部
    document.querySelectorAll("#rel-status [data-st]").forEach((btn) => {
      btn.onclick = () => {
        if (relStatusFilter === btn.dataset.st) return;
        relStatusFilter = btn.dataset.st;
        render({ silent: true });
      };
    });

    // 原子条点一下展开：露出重要度/强度那一行（跟时间轴同一个交互）
    bindAtomToggle();

    // 滚到底自动续拉，直到这个人所有记忆都出来
    relAtomState.cursor = atomsData.next_cursor || 0;
    relAtomState.more = !!atomsData.has_more;
    relAtomState.loaded = items.length;
    relAtomState.total = totalAtoms;
    const scroller = document.getElementById("rel-tl-scroll");
    if (scroller) {
      scroller.onscroll = () => {
        if (!relAtomState.more || relAtomState.loading) return;
        // 距底 240px 就预加载，别等真到底再转圈
        if (scroller.scrollTop + scroller.clientHeight < scroller.scrollHeight - 240) return;
        relLoadMore();
      };
    }
    return;
  }

  /* ---- 档案页的绑定 ---- */
  const fieldBox = document.getElementById("rel-field-rows");
  if (fieldBox) {
    bindRowEditors(fieldBox, async (id, value) => {
      const [scope, ...rest] = id.split(":");
      const k = rest.join(":");
      if (scope === "f") await post("page/memory/profile/save", { key, fields: { [k]: value } });
      else await post("page/memory/profile/save", { key, custom_fields: { [k]: value } });
    });
    fieldBox.querySelectorAll("[data-del-section]").forEach((btn) => {
      btn.onclick = async () => {
        if (!confirm("删掉这个板块？已经写下的内容会保留，只是以后不再自动更新。")) return;
        try {
          await post("page/memory/profile/sections/save", { delete_keys: [btn.dataset.delSection] });
          render({ silent: true });
        } catch (err) { alert(err.message); }
      };
    });
  }

  const relBox = document.getElementById("rel-rel-rows");
  if (relBox) {
    bindRowEditors(relBox, async (id, value) => {
      const k = id.split(":")[1];
      await post("page/relation/save", { key, [k]: value });
    });
  }

  const addBlock = document.getElementById("rel-add-block");
  if (addBlock) addBlock.onclick = () => paintNewBlockForm(key);
  const edit = document.getElementById("rel-edit");
  if (edit) edit.onclick = () => paintRelationEditor(key, name, rel, relPickerTypes);
  const unset = document.getElementById("rel-unset");
  if (unset)
    unset.onclick = async () => {
      try { await post("page/relation/delete", { key }); render({ silent: true }); }
      catch (err) { alert(err.message); }
    };
  const build = document.getElementById("rel-build");
  if (build)
    build.onclick = async () => {
      const msg = document.getElementById("rel-bmsg");
      if (msg) msg.textContent = "生成中…";
      try { await post("page/memory/profile/build", { key }); render({ silent: true }); }
      catch (err) { if (msg) msg.textContent = err.message; }
    };
}

/* 就地编辑一格板块 */
function paintBlockEditor(subjectKey, block) {
  const cards = document.querySelectorAll("[data-block]");
  let card = null;
  cards.forEach((el) => {
    if (el.dataset.block === block.kind + "|" + block.key) card = el;
  });
  if (!card) return;
  card.innerHTML = `
    <div class="mem-card-head">
      <span class="mem-kind">${esc(block.title)}</span>
    </div>
    <textarea data-box style="width:100%;min-height:76px;box-sizing:border-box;padding:8px 10px;
      border-radius:var(--radius-sm);background:var(--panel-2);border:1px solid var(--line);
      color:var(--ink);font:inherit;font-size:14.5px;line-height:1.6">${esc(block.value || "")}</textarea>
    <div class="row" style="margin-top:8px">
      <button class="primary" data-save>保存</button>
      <button class="ghost" data-cancel>取消</button>
      <span class="saved" data-msg></span>
    </div>`;
  const box = card.querySelector("[data-box]");
  card.querySelector("[data-cancel]").onclick = () => render({ silent: true });
  card.querySelector("[data-save]").onclick = async () => {
    const msg = card.querySelector("[data-msg]");
    const value = box.value || "";
    const body = { key: subjectKey };
    // 内置 7 格写 fields，自定义板块写 custom_fields，后端分开收
    if (block.kind === "field") body.fields = { [block.key]: value };
    else body.custom_fields = { [block.key]: value };
    if (msg) msg.textContent = "保存中…";
    try {
      await post("page/memory/profile/save", body);
      render({ silent: true });
    } catch (err) {
      if (msg) msg.textContent = err.message;
    }
  };
  if (box) box.focus();
}

/* 新增一个自定义板块：给它一个标题和一句提示，AI 下次生成画像就会填它 */
function paintNewBlockForm(subjectKey) {
  const host = document.getElementById("rel-block-form");
  if (!host) return;
  host.innerHTML = `
    <article class="mem-card" style="margin-top:12px">
      <div class="mem-card-head"><span class="mem-kind">新增板块</span></div>
      <div class="kv"><span>标题</span><input id="nb-title" placeholder="比如「说话习惯」" /></div>
      <div class="kv"><span>让 AI 写什么</span><input id="nb-hint" placeholder="常用的词、语气、标点，举例" /></div>
      <div class="row" style="margin-top:10px">
        <button class="primary" id="nb-save">建好</button>
        <button class="ghost" id="nb-cancel">取消</button>
        <span class="saved" id="nb-msg"></span>
      </div>
    </article>`;
  const cancel = document.getElementById("nb-cancel");
  if (cancel) cancel.onclick = () => { host.innerHTML = ""; };
  const save = document.getElementById("nb-save");
  if (save)
    save.onclick = async () => {
      const msg = document.getElementById("nb-msg");
      const title = (document.getElementById("nb-title") || {}).value || "";
      const hint = (document.getElementById("nb-hint") || {}).value || "";
      if (!title.trim()) {
        if (msg) msg.textContent = "标题不能空";
        return;
      }
      // key 用时间戳，简单且不会和内置撞
      const secKey = "s" + Date.now().toString(36);
      if (msg) msg.textContent = "创建中…";
      try {
        await post("page/memory/profile/sections/save", {
          sections: [{ key: secKey, title: title.trim(), prompt_hint: hint.trim(), sort_order: 50 }],
        });
        render({ silent: true });
      } catch (err) {
        if (msg) msg.textContent = err.message;
      }
    };
}


/* ------------------------------------------------ 等级与遗忘 */
async function renderPermanentMemory() {
  if (isNightUI() && typeof njPermanentMemory === "function") return njPermanentMemory();
  /* 非夜航皮肤兜底：只读列表 */
  const data = await get("page/memory/list", { level: 0, limit: 200 }).catch(() => ({}));
  const items = data.items || [];

  view.innerHTML = `
    <h2 class="sec">永久记忆 · ${items.length} 条</h2>
    <p class="hint">这一档不衰减、不会被淡忘，检索时永远排最前。</p>
    ${items.length
      ? `<div class="list">${items.map((r) => `
          <div class="row">
            <div>${esc(r.text || "")}</div>
            <div class="dim mono">${esc(r.created_text || "")}</div>
          </div>`).join("")}</div>`
      : '<div class="empty">还没有永久记忆</div>'}
  `;
}

async function renderMemoryLevels() {
  if (isNightUI() && typeof njMemoryLevels === "function") return njMemoryLevels();
  const [levels, curve, protect] = await Promise.all([
    get("page/memory/levels"),
    get("page/memory/forgetting", { days: 45 }),
    get("page/memory/protect").catch(() => ({})),
  ]);
  const prot = protect || {};
  /* 接口没起来（比如插件还没重载）时这边是空对象。
     别让弹窗顺着说「0 条」——那会让人以为库是空的。 */
  const protKnown = typeof prot.active === "number";
  const protCounts = protKnown
    ? `活记忆 ${esc(prot.active)} 条 · 归档 ${esc(prot.archived)} 条 · 遗忘 ${esc(prot.forgotten)} 条`
    : "读不到当前状态——插件大概还没重载";
  const modes = curve.modes || ["off", "dream", "balanced", "ebbinghaus"];
  const modeText = {
    off: "不衰减",
    dream: "长夜式",
    balanced: "均衡",
    ebbinghaus: "保守",
  };
  const modeBtns = modes
    .map(
      (mode) =>
        `<button class="seg${mode === curve.mode ? " is-active" : ""}" data-mode="${mode}">${esc(
          modeText[mode] || mode
        )}</button>`
    )
    .join("");
  const marks = [7, 14, 30, 45];
  const head = marks.map((day) => `<th class="mono">${day} 天</th>`).join("");
  const body = [1, 2, 3, 4, 5]
    .map((level) => {
      const series = (curve.series || {})[String(level)] || [];
      const cells = marks
        .map((day) => `<td class="mono">${Math.round((series[day] || 0) * 100)}%</td>`)
        .join("");
      const review = (curve.review_days || {})[String(level)];
      return `<tr><td>${levelTag(level)} ${LEVEL_NAMES[level]}</td>${cells}<td class="mono">${
        review ? review + " 天" : "—"
      }</td></tr>`;
    })
    .join("");
  const dist = (levels.levels || [])
    .map((x) => `<li>${levelTag(x.level)} ${esc(x.name)}<span class="mono muted">${esc(x.count)} 条</span></li>`)
    .join("");
  view.innerHTML = `
    <section class="cfg-group">
      <div class="cfg-head"><h3>记忆保护</h3><p>打开后全库停止衰减：不归档、不遗忘，并且把已经归档的全部捞回来</p></div>
      <div class="pad">
        <div class="page-actions">
          <button class="${prot.enabled ? "" : "primary"}" id="pr-toggle">${
            prot.enabled ? "关闭记忆保护" : "打开记忆保护"
          }</button>
          ${
            Number(prot.forgotten || 0) > 0
              ? `<button id="pr-forgotten">连遗忘池一起捞回来</button>`
              : ""
          }
          <span class="saved" id="pr-msg"></span>
        </div>
        <p class="hint">${protCounts}${prot.enabled ? " · <b>保护中，正在停止衰减</b>" : ""}</p>
      </div>
    </section>
    <section class="cfg-group">
      <div class="cfg-head"><h3>衰减档位</h3><p>决定一条记忆多久被忘掉。改完立刻生效，不用重启</p></div>
      <div class="pad">
        <div class="segmented" id="mode-row">${modeBtns}</div>
        <div class="row" style="margin-top:14px">
          <div class="field" style="margin:0"><label>归档阈值</label>
            <input type="number" step="0.01" id="fa-archive" value="${esc(curve.archive_ratio)}" /></div>
          <div class="field" style="margin:0"><label>遗忘阈值</label>
            <input type="number" step="0.01" id="fa-forget" value="${esc(curve.forget_ratio)}" /></div>
          <div class="field" style="margin:0"><label>命中加成</label>
            <input type="number" step="0.1" id="fa-boost" value="${esc(curve.hit_boost)}" /></div>
        </div>
        ${pageActions("保存衰减设置")}
      </div>
    </section>
    <section class="cfg-group">
      <div class="cfg-head"><h3>还能记住多久</h3><p>按当前档位模拟，数字是保留率</p></div>
      <div class="pad">
        <table class="mini-table"><thead><tr><th>等级</th>${head}<th>该复习</th></tr></thead>
        <tbody>${body}</tbody></table>
      </div>
    </section>
    <section class="cfg-group">
      <div class="cfg-head"><h3>等级定义</h3><p>0 级永不忘，1 级最容易被忘</p></div>
      <div class="pad"><ul class="plain-list">${dist}</ul></div>
    </section>`;

  const prBtn = document.getElementById("pr-toggle");
  if (prBtn)
    prBtn.onclick = async () => {
      if (!prot.enabled) {
        const yes = await askConfirm(
          protKnown
            ? `打开记忆保护会把现在归档的 ${Number(prot.archived || 0)} 条记忆全部捞回来，并从此停止衰减。继续？`
            : "打开记忆保护会把归档的记忆全部捞回来，并从此停止衰减。继续？",
          { ok: "打开", cancel: "算了" }
        );
        if (!yes) return;
      }
      prBtn.disabled = true;
      try {
        const res = await post("page/memory/protect/save", { enabled: !prot.enabled });
        settingsCache = null;
        await renderMemoryLevels();
        askToast(
          prot.enabled ? "已关闭，衰减从今天接着算" : `已打开，捞回 ${Number((res && res.restored) || 0)} 条`,
          "ok"
        );
      } catch (err) {
        prBtn.disabled = false;
        askToast(err.message || "没成功", "err");
      }
    };
  const prForgotten = document.getElementById("pr-forgotten");
  if (prForgotten)
    prForgotten.onclick = async () => {
      const total = Number(prot.forgotten || 0);
      const yes = await askConfirm(
        `把遗忘池里的 ${total} 条也全部捞回来？这些大多是很久以前、已经淡到看不见的记忆，捞回来会一并算进检索范围。`,
        { ok: "一起捞", cancel: "算了" }
      );
      if (!yes) return;
      prForgotten.disabled = true;
      try {
        const res = await post("page/memory/protect/save", { enabled: true, include_forgotten: true });
        settingsCache = null;
        await renderMemoryLevels();
        askToast(`又捞回 ${Number((res && res.restored) || 0)} 条`, "ok");
      } catch (err) {
        prForgotten.disabled = false;
        askToast(err.message || "没成功", "err");
      }
    };
  document.querySelectorAll("[data-mode]").forEach((btn) => {
    btn.onclick = async () => {
      await post("page/memory/forgetting/save", { mode: btn.dataset.mode });
      settingsCache = null;
      render();
    };
  });
  const save = document.getElementById("page-save");
  if (save)
    save.onclick = async () => {
      const msg = document.getElementById("page-msg");
      await post("page/memory/forgetting/save", {
        archive_ratio: Number((document.getElementById("fa-archive") || {}).value),
        forget_ratio: Number((document.getElementById("fa-forget") || {}).value),
        hit_boost: Number((document.getElementById("fa-boost") || {}).value),
      });
      settingsCache = null;
      if (msg) msg.textContent = "已保存";
    };
}

/* ------------------------------------------------ 好感度 */
// 小工具：把任意值安全地转义成 HTML 文本（主体合并那边在用）
function pfEsc(s) {
  return esc(String(s == null ? "" : s));
}

/* ------------------------------------------------------------------ 主体合并
   同一个人的不同叫法（QQ 号 / 群名片 / 模型抽出来的称呼）会各算一个主体，
   好感度也因此重复结算。这里让人自己确认哪几个是同一个。 */
let mergeCache = null;
let lastMergeRunId = "";

async function renderSubjectMerge() {
  const host = view;
  const head = `
    <section class="cfg-group">
      <div class="cfg-head">
        <h3>主体合并</h3>
        <p>把同一个人的不同叫法合到一起。合并会迁移相关记忆、合并好感度，且不可撤销（执行前后台自动备份）。</p>
      </div>
      <div class="pad">
        <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
          <button class="primary" id="merge-scan">扫描重复主体</button>
          <span id="merge-tip" class="hint" style="margin:0"></span>
        </div>
        <div id="merge-list" style="margin-top:12px"></div>
        <div id="merge-actions" style="margin-top:12px;display:none">
          <button class="primary" id="merge-apply">合并选中</button>
        </div>
      </div>
    </section>`;
  if (host) host.innerHTML = head; else return;

  const listEl = document.getElementById("merge-list");
  const tipEl = document.getElementById("merge-tip");
  const actions = document.getElementById("merge-actions");

  const paint = () => {
    if (!mergeCache) return;
    if (mergeCache.error) {
      listEl.innerHTML = `<p class="hint">扫描失败：${esc(mergeCache.error)}</p>`;
      actions.style.display = "none";
      return;
    }
    const items = mergeCache.items || [];
    if (!items.length) {
      listEl.innerHTML = `<p class="hint">没有发现可合并的主体</p>`;
      actions.style.display = "none";
      return;
    }
    listEl.innerHTML = items
      .map((x, i) => `<label data-merge-row style="display:flex;gap:8px;align-items:center;padding:6px 0;border-bottom:1px solid rgba(255,255,255,.05);cursor:pointer">
        <input type="checkbox" data-merge-idx="${i}" ${x.atoms > 0 ? "checked" : ""} style="flex:none">
        <span style="flex:0 0 26%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(x.from)}">${esc(x.from)}</span>
        <span style="flex:none;opacity:.4">→</span>
        <span style="flex:0 0 26%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(x.to_name)}">${esc(x.to_name)}</span>
        <span class="hint" style="flex:1;min-width:0;margin:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(x.why)}</span>
        <span class="mono" style="flex:none;opacity:.6">${x.atoms}</span>
      </label>`)
      .join("");
    actions.style.display = "block";
  };

  document.getElementById("merge-scan").onclick = async (ev) => {
    const btn = ev.currentTarget;
    btn.disabled = true;
    btn.textContent = "扫描中…";
    try {
      const data = await get("subjects/merge_candidates");
      mergeCache = { items: (data && data.items) || [] };
    } catch (err) {
      mergeCache = { items: [], error: String((err && err.message) || err) };
    }
    btn.disabled = false;
    btn.textContent = "重新扫描";
    tipEl.textContent = mergeCache.error ? "" : `共 ${(mergeCache.items || []).length} 组候选`;
    paint();
  };

  let armed = false;
  document.getElementById("merge-apply").onclick = async (ev) => {
    const btn = ev.currentTarget;
    const picks = [...listEl.querySelectorAll("[data-merge-idx]:checked")].map((el) => {
      const it = (mergeCache.items || [])[Number(el.dataset.mergeIdx)] || {};
      return { from: it.from, to: it.to };
    }).filter((x) => x.from && x.to);
    if (!picks.length) {
      askToast("先勾选要合并的项", "err");
      return;
    }
    // iframe 里 confirm() 常常被浏览器静默拦掉（返回 false），所以用二次点击确认
    if (!armed) {
      armed = true;
      btn.textContent = `确定合并 ${picks.length} 组？再点一次`;
      setTimeout(() => {
        if (!armed) return;
        armed = false;
        btn.textContent = "合并选中";
      }, 6000);
      return;
    }
    armed = false;
    btn.disabled = true;
    btn.textContent = "合并中…";
    try {
      const r = await post("subjects/merge", { pairs: picks });
      const rid = (r && r.run_id) || "";
      lastMergeRunId = rid;
      askToast(`合并完成：${(r && r.merged) || 0} 组，迁移 ${(r && r.atoms) || 0} 条记忆`, "ok");
      mergeCache = null;
      if (tipEl) tipEl.textContent = "";
      if (listEl) listEl.innerHTML = "";
      if (actions) {
        actions.style.display = "block";
        actions.innerHTML = rid
          ? `<button class="danger" id="merge-undo">撤销这次合并</button>
             <span class="hint" style="margin-left:10px">run_id ${pfEsc(rid)}　只要之后没新写入就能整批退回</span>`
          : "";
        const undo = document.getElementById("merge-undo");
        if (undo) {
          undo.onclick = async () => {
            undo.disabled = true;
            undo.textContent = "撤销中…";
            try {
              const res = await post("subjects/rollback", { run_id: rid });
              askToast(res && res.already ? "这条已经撤销过了" : `已撤销 ${(res && res.reversed) || 0} 组`, "ok");
              mergeCache = null;
              renderSubjectMerge();
            } catch (err) {
              askToast((err && err.message) || "撤销失败", "err");
              undo.disabled = false;
              undo.textContent = "撤销这次合并";
            }
          };
        }
      }
      btn.textContent = "合并选中";
      btn.disabled = false;
    } catch (err) {
      askToast((err && err.message) || "合并失败", "err");
      btn.disabled = false;
      btn.textContent = "合并选中";
    }
  };

  if (mergeCache) paint();
}

async function renderAffinityPage() {
  if (isNightUI() && typeof njAffinityPage === "function") return njAffinityPage();
  const data = await get("page/affinity");
  const names = data.names || [];
  const thresholds = data.thresholds || [];
  const nameInputs = names
    .map(
      (name, index) =>
        `<div class="field" style="margin:0"><label>${index} 档</label>
          <input type="text" class="aff-name" data-index="${index}" value="${esc(name)}" /></div>`
    )
    .join("");
  const thresholdsInputs = thresholds
    .map(
      (value, index) =>
        `<div class="field" style="margin:0"><label>门槛 ${index}</label>
          <input type="number" class="aff-th" data-index="${index}" value="${esc(value)}" /></div>`
    )
    .join("");
  const ranking = (data.ranking || [])
    .map((row, index) => {
      const uid = esc(row.subject_key || "");
      const rel = row.rel_label
        ? relTag(row, { person: row.subject_key })
        : `<button class="plain rel-tag rel-tag-btn" data-rel="other" data-person="${uid}"
             title="这个人还没标关系">标关系</button>`;
      return `<li><span class="mono muted">${index + 1}</span><span class="grow">${esc(
        row.name || row.subject_key
      )}</span>${rel}${stageChip(row.stage, row.stage_name)}<span class="mono">${Math.round(
        row.score
      )}</span></li>`;
    })
    .join("");
  view.innerHTML = `
    <section class="cfg-group">
      <div class="cfg-head"><h3>阶段</h3><p>六个阶段的名字和分数门槛都能改</p></div>
      <div class="pad">
        <div class="row" style="margin-bottom:12px">${nameInputs}</div>
        <div class="row" style="margin-bottom:12px">${thresholdsInputs}</div>
        <div class="row">
          <div class="field" style="margin:0"><label>单日最大变化</label>
            <input type="number" step="1" id="aff-max" value="${esc(data.max_daily_delta)}" /></div>
          <div class="field" style="margin:0"><label>多少天不说话开始掉</label>
            <input type="number" step="1" id="aff-neglect" value="${esc(data.neglect_days)}" /></div>
        </div>
        ${pageActions("保存好感度设置")}
        <p class="hint" style="margin:10px 0 0">当前状态：${data.enabled ? "启用" : "关闭"}；${
          data.editable ? "面板可手改" : "面板只读"
        }</p>
      </div>
    </section>
    <section class="cfg-group">
      <div class="cfg-head"><h3>排行</h3><p>按分数从高到低</p></div>
      <div class="pad">
        ${ranking ? `<ol class="rank-list">${ranking}</ol>` : '<p class="hint">还没有记录</p>'}
        <div class="row" style="margin-top:12px"><button class="ghost" id="aff-settle">立刻结算一次</button></div>
      </div>
    </section>`;
  const save = document.getElementById("page-save");
  if (save)
    save.onclick = async () => {
      const msg = document.getElementById("page-msg");
      const names = [...document.querySelectorAll(".aff-name")].map((el) => el.value);
      const ths = [...document.querySelectorAll(".aff-th")].map((el) => Number(el.value));
      await post("page/affinity/config", {
        stage_names: names,
        stage_thresholds: ths,
        max_daily_delta: Number((document.getElementById("aff-max") || {}).value),
        neglect_days: Number((document.getElementById("aff-neglect") || {}).value),
      });
      settingsCache = null;
      if (msg) msg.textContent = "已保存";
    };
  const settle = document.getElementById("aff-settle");
  if (settle)
    settle.onclick = async () => {
      settle.textContent = "结算中…";
      try {
        await post("page/affinity/settle", {});
      } catch (err) {
        settle.textContent = err.message;
        return;
      }
      render();
    };
  // 榜单上那个关系标：点一下直接跳这个人的档案页
  view.querySelectorAll("[data-person]").forEach((el) => {
    el.onclick = (ev) => {
      ev.stopPropagation();
      jumpToPerson(el.dataset.person);
    };
  });
}

/* ------------------------------------------------ 头像 */
async function renderAvatarPage() {
  if (isNightUI() && typeof njAvatarPage === "function") return njAvatarPage();
  const data = await get("page/avatar");
  const items = data.items || [];
  const pending = data.pending || [];
  const card = (item, isPending) => `<div class="avatar-card">
      <img src="file://${esc(item.path)}" alt="" onerror="this.style.opacity=0.25" />
      <div class="avatar-meta">
        <span class="mono small">${esc(item.source)}</span>
        <span class="mono small muted">${esc(item.used_text || "")}</span>
      </div>
      <div class="avatar-actions">
        ${isPending ? `<button class="primary tiny" data-trust="${item.id}">允许</button>` : ""}
        <button class="ghost tiny" data-use="${item.id}">换成这张</button>
        <button class="ghost tiny" data-drop="${item.id}">删</button>
      </div>
    </div>`;
  const last = data.last || {};
  const lastText = last.at ? `${fmtTime(last.at)}　来自 ${esc(last.reason || "user")}` : "还没换过";
  view.innerHTML = `
    <section class="cfg-group">
      <div class="cfg-head"><h3>换头像</h3><p>${data.available ? "通道可用" : "现在拿不到 bot 客户端"}</p></div>
      <div class="pad">
        <p class="hint" style="margin:0 0 10px">上次更换：${lastText}；今天已自动换 ${esc(
          data.used_today || 0
        )} / ${esc(data.daily_limit || 0)} 次</p>
        <div class="row">
          <button class="primary" id="avatar-random">从库里挑一张换</button>
          <span class="saved" id="avatar-msg"></span>
        </div>
        <p class="hint" style="margin:10px 0 0">
          自动换只用「可信」库里的图：你主动存进来的，或者你点过「允许」的。她自己扒到的图只会待在待审区
        </p>
      </div>
    </section>
    <section class="cfg-group">
      <div class="cfg-head">
        <h3>可信库（${items.length}）</h3><p>能被自动换用到的图</p>
        <button class="primary tiny" id="avatar-upload">存一张</button>
        <input type="file" id="avatar-file" accept="image/*" hidden />
      </div>
      <div class="pad"><div class="avatar-grid">${
        items.map((item) => card(item, false)).join("") || '<p class="hint">库里还是空的，先把喜欢的图存进来</p>'
      }</div></div>
    </section>
    <section class="cfg-group">
      <div class="cfg-head"><h3>待审（${pending.length}）</h3><p>她自己找的图，你允许了才会被用</p></div>
      <div class="pad"><div class="avatar-grid">${
        pending.map((item) => card(item, true)).join("") || '<p class="hint">没有待审的图</p>'
      }</div></div>
    </section>`;

  document.querySelectorAll("[data-use]").forEach((btn) => {
    btn.onclick = async () => {
      const msg = document.getElementById("avatar-msg");
      try {
        await post("page/avatar/set", { id: Number(btn.dataset.use) });
        if (msg) msg.textContent = "换好了";
      } catch (err) {
        if (msg) msg.textContent = err.message;
      }
    };
  });

  /* 存图：读成 dataURL 传给后端入库 */
  const uploadBtn = document.getElementById("avatar-upload");
  const fileInput = document.getElementById("avatar-file");
  if (uploadBtn && fileInput) {
    uploadBtn.onclick = () => fileInput.click();
    fileInput.onchange = async () => {
      const file = fileInput.files && fileInput.files[0];
      if (!file) return;
      uploadBtn.disabled = true;
      uploadBtn.textContent = "上传中…";
      try {
        if (file.size > 8 * 1024 * 1024) throw new Error("图片超过 8MB，先压一下");
        const dataUrl = await new Promise((resolve, reject) => {
          const reader = new FileReader();
          reader.onload = () => resolve(String(reader.result || ""));
          reader.onerror = () => reject(new Error("读文件失败"));
          reader.readAsDataURL(file);
        });
        const suffix = (file.name.split(".").pop() || "jpg").toLowerCase();
        await post("page/avatar/pool", { action: "add", data: dataUrl, suffix });
        render();
      } catch (err) {
        uploadBtn.disabled = false;
        uploadBtn.textContent = "存一张";
        window.alert(err.message || "存不进去");
      }
    };
  }
  document.querySelectorAll("[data-trust]").forEach((btn) => {
    btn.onclick = async () => {
      await post("page/avatar/pool", { action: "trust", id: Number(btn.dataset.trust) });
      render();
    };
  });
  document.querySelectorAll("[data-drop]").forEach((btn) => {
    btn.onclick = async () => {
      await post("page/avatar/pool", { action: "delete", id: Number(btn.dataset.drop) });
      render();
    };
  });
  const random = document.getElementById("avatar-random");
  if (random)
    random.onclick = async () => {
      const msg = document.getElementById("avatar-msg");
      try {
        await post("page/avatar/set", { id: 0, pool_id: 0 });
        // id=0 时后端会从库里随机挑
        const picked = items[0];
        if (picked) await post("page/avatar/set", { id: picked.id });
        if (msg) msg.textContent = "换好了";
        render();
      } catch (err) {
        if (msg) msg.textContent = err.message;
      }
    };
}

(async function boot() {
  bindGroupCard();
  try {
    await ensureBridge();
  } catch (err) {
    view.innerHTML = `<div class="empty">${esc(err.message)}</div>`;
    return;
  }
  const start = parseHash();
  setView(start.view, start.sub);
})();


/* ==================================================================
   v6 · 记忆三板块：记忆总览 / 按用户分 / 按会话分
   ================================================================== */

const M3_KIND_CN = { pref: "偏好", preference: "偏好", event: "事件", relation: "关系", emotion: "情绪", promise: "约定", fact: "事实" };

function m3KindCN(kind) {
  return M3_KIND_CN[kind] || memKindCN(kind) || "事实";
}
function m3KindClass(kind) {
  if (kind === "event") return "m";
  if (kind === "relation") return "v";
  return "p";
}

/* 头像：私聊圆形、群聊方形；取不到就回落首字。
   session_id 可能是纯号码（msg_archive 的存法），也可能是 umo，两种都认。 */
function avatarParts(kind, id, sessionId) {
  const raw = String(id == null ? "" : id).trim();
  const sid = String(sessionId || "").trim();
  const group = (sid.match(/GroupMessage[:_](\d{5,12})/i) || sid.match(/group[:_](\d{5,12})/i) || [])[1];
  const user = (sid.match(/(?:FriendMessage|PrivateMessage|private|friend)[:_](\d{5,12})/i) || [])[1];
  if (kind === "group") return { kind: "group", key: group || (/^\d{5,12}$/.test(raw) ? raw : "") };
  if (group) return { kind: "group", key: group };
  if (user) return { kind: "user", key: user };
  if (/^\d{5,12}$/.test(raw)) return { kind: kind || "user", key: raw };
  return { kind: kind || "user", key: "" };
}

function avatarUrl(kind, id, sessionId) {
  const parts = avatarParts(kind, id, sessionId);
  /* 只有纯数字才是 QQ 号或群号，昵称类主体直接回落首字 */
  if (!parts.key) return "";
  // 尺寸从 640 降到 140：列表里显示的就这么点大，拉 640 的图等于把流量放大 20 倍，
  // 「按会话分」一屏十几张图全靠它，卡顿主要来自这里。
  // 140 的图会被浏览器缓存，第二次进来就不发请求了。
  if (parts.kind === "group") return `https://p.qlogo.cn/gh/${parts.key}/${parts.key}/140`;
  return `https://q1.qlogo.cn/g?b=qq&nk=${parts.key}&s=140`;
}

function avatarHtml(kind, id, name, cls, sessionId) {
  const url = avatarUrl(kind, id, sessionId);
  const parts = avatarParts(kind, id, sessionId);
  const initial = esc(String(name || id || "?").slice(0, 1));
  const klass = `v6-av${parts.kind === "group" ? " sq" : ""}${cls ? " " + cls : ""}`;
  if (!url) return `<span class="${klass}"><span class="fb">${initial}</span></span>`;
  return `<span class="${klass}"><img src="${esc(url)}" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer" data-fb="${initial}" onerror="var p=this.parentNode;this.remove();p.textContent=this.dataset.fb"></span>`;
}

function m3Day(ts) {
  if (!ts) return "";
  const d = new Date(Number(ts) * 1000);
  return `${d.getMonth() + 1}-${String(d.getDate()).padStart(2, "0")}`;
}
function m3When(ts) {
  if (!ts) return "";
  const now = Date.now() / 1000;
  const diff = now - Number(ts);
  const d = new Date(Number(ts) * 1000);
  const hm = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  if (diff < 86400) return `今天 ${hm}`;
  if (diff < 172800) return `昨天 ${hm}`;
  if (diff < 7 * 86400) return `${Math.floor(diff / 86400)} 天前`;
  return m3Day(ts);
}
function m3Remain(atom) {
  if (atom.expire_at == null) return "未设置";
  if (Number(atom.expire_at) === 0) return "永久";
  const left = Math.round((Number(atom.expire_at) - Date.now() / 1000) / 86400);
  if (left <= 0) return "已过期";
  return `剩 ${left} 天`;
}

function m3AtomRow(atom) {
  const kind = m3KindCN(atom.kind);
  return `<div class="m3-ev">
    <div class="pt"><i></i></div>
    <div class="bd">
      <div class="meta">
        <span class="m3-chip ${m3KindClass(atom.kind)}">${esc(kind)}</span>
        <em>${esc(m3Remain(atom))} · ${esc(m3When(atom.created_at))}</em>
      </div>
      <p>${esc(atom.text || "")}</p>
    </div>
  </div>`;
}

/* ------------------------------------------------------------ 记忆总览 */
async function renderM3Overview() {
  if (isNightUI() && typeof njM3Overview === "function") return njM3Overview();
  const data = await get("page/memory/m3/overview");
  const total = Number(data.total || 0);
  const kinds = data.kinds || [];
  const maxKind = Math.max(1, ...kinds.map((k) => Number(k.count || 0)));
  const heat = data.heatmap || {};
  const recent = data.recent || [];

  /* 最近 182 天按周聚合成 26 格 */
  const cells = [];
  const today = new Date();
  for (let w = 25; w >= 0; w--) {
    let sum = 0;
    for (let d = 0; d < 7; d++) {
      const day = new Date(today.getTime() - (w * 7 + d) * 86400000);
      const key = `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}-${String(day.getDate()).padStart(2, "0")}`;
      sum += Number(heat[key] || 0);
    }
    cells.push(sum);
  }
  const maxCell = Math.max(1, ...cells);
  const heatHtml = cells
    .map((n) => {
      const ratio = n / maxCell;
      const alpha = n === 0 ? 0.06 : 0.18 + ratio * 0.72;
      return `<i style="background:rgba(155,196,177,${alpha.toFixed(2)})" title="${n} 条"></i>`;
    })
    .join("");

  const kindHtml = kinds.length
    ? kinds
        .map(
          (k) => `<div class="m3-bar">
            <div class="k">${esc(m3KindCN(k.kind))}</div>
            <div class="tr"><i style="width:${Math.round((Number(k.count) / maxKind) * 100)}%"></i></div>
            <div class="n">${esc(k.count)}</div>
          </div>`
        )
        .join("")
    : '<p class="hint">还没有记忆，聊几句就会开始记</p>';

  view.innerHTML = `
    <div class="m3-strip">
      <div class="m3-st"><div class="n">记忆总条数</div><div class="v">${esc(total)}<small>条</small></div>
        <div class="t">近 30 天新增 ${esc(data.month_new || 0)}</div></div>
      <div class="m3-st"><div class="n">永久记忆</div><div class="v">${esc(data.permanent_pct || 0)}<small>%</small></div>
        <div class="t">${esc(data.permanent || 0)} 条不会淡</div></div>
      <div class="m3-st"><div class="n">快忘掉的</div><div class="v">${esc(data.fading || 0)}<small>条</small></div>
        <div class="t">7 天内会淡出</div></div>
      <div class="m3-st"><div class="n">认识的人 / 会话</div><div class="v">${esc(data.people || 0)}<small>/ ${esc(data.sessions || 0)}</small></div>
        <div class="t">${data.pending ? `待确认 ${esc(data.pending)} 条` : "没有待确认"}</div></div>
    </div>

    <div class="m3-cols">
      <div>
        <div class="m3-blk-h"><h2>记忆类型</h2><span>按条数</span></div>
        ${kindHtml}
        <div class="m3-blk-h" style="margin-top:22px"><h2>记过话的日子</h2><span>近 26 周 · 颜色越深条数越多</span></div>
        <div class="m3-heat">${heatHtml}</div>
        <div class="m3-heatlbl"><span>半年前</span><span>3 个月前</span><span>现在</span></div>
        <div class="m3-note">
          <em>记忆系统的自述</em>
          <p>${esc(data.attitude || "")}</p>
        </div>
      </div>
      <div>
        <div class="m3-blk-h"><h2>最近写入</h2><span>新的在上面</span></div>
        ${recent.length ? recent.map((a) => m3AtomRow(a, true)).join("") : '<p class="hint">还没有最近写入</p>'}
      </div>
    </div>
  `;
}

/* ------------------------------------------------------------ 按用户分 */
let m3UserId = "";
/* @deprecated 0.7.0 起不再挂 tab（「按用户分」取消）。函数留着，回溯用。 */
async function renderM3Users() {
  if (isNightUI() && typeof njM3Users === "function") return njM3Users();
  const list = await get("memory/subjects", { limit: 200 });
  const items = (list.items || []).map((x) => ({ ...x, key: x.user_id || x.subject_id || "" }));
  if (!items.length) {
    view.innerHTML = '<div class="empty">还没有记住任何人</div>';
    return;
  }
  if (!m3UserId || !items.some((x) => x.key === m3UserId)) m3UserId = items[0].key;
  const detail = await get("page/memory/subject", { key: m3UserId });
  const atoms = (detail.atoms || []).slice(0, 6);
  const aff = detail.affinity || {};
  const profile = detail.profile || {};
  const prof = profile.data || profile.fields || profile || {};
  const score = aff.score != null ? aff.score : aff.value != null ? aff.value : 0;
  const stageName = aff.stage_name || aff.stage || "—";

  const rows = items
    .slice(0, 12)
    .map((x) => {
      const name = x.display_name || x.name || x.nickname || x.key;
      const cnt = x.atom_count != null ? x.atom_count : x.count != null ? x.count : 0;
      const affObj = x.affinity || {};
      const own = affObj.score != null ? affObj.score : affObj.value != null ? affObj.value : affObj;
      const lv = x.level || affObj.level || "";
      return `<div class="m3-row ${x.key === m3UserId ? "is-on" : ""}" data-m3-uid="${esc(x.key)}">
        ${avatarHtml("user", x.key, name)}
        <div><b>${esc(name)}</b>
          <span>${esc(cnt)} 条${lv ? ` · Lv.${esc(lv)}` : ""}</span></div>
        <em>${typeof own === "number" ? esc(Math.round(own)) : ""}</em>
      </div>`;
    })
    .join("");

  const profItems = [
    ["称呼", prof.call || prof.nickname || "—"],
    ["作息", prof.sleep || prof.routine || "—"],
    ["忌口", prof.food || prof.taste || "—"],
    ["雷点", prof.taboo || prof.dislike || "—"],
  ]
    .map(([k, v]) => `<div><span class="m3-chip">${esc(k)}</span><div style="font-size:15.5px;margin-top:6px">${esc(v)}</div></div>`)
    .join("");

  const stageBars = (detail.stage_names || ["陌生", "眼熟", "常聊", "熟", "很近", "亲近", "现在"])
    .map((name, i, arr) => {
      const on = aff.stage_index != null ? i <= Number(aff.stage_index) : i >= arr.length - 1;
      return `<i class="${on ? "hi" : ""}" style="height:${28 + i * 8}%" title="${esc(name)}"></i>`;
    })
    .join("");

  view.innerHTML = `
    <div style="display:grid;grid-template-columns:296px 1fr;gap:26px">
      <div class="m3-list">
        <div class="hd"><h2>认识的人</h2><span>${esc(list.total || items.length)}</span></div>
        ${rows}
      </div>
      <div>
        <div class="m3-hero">
          ${avatarHtml("user", m3UserId, detail.name || m3UserId, "lg")}
          <div><b>${esc(detail.name || m3UserId)}</b>
            <span>${esc(atoms.length)} 条近期记忆 · Lv.${esc(aff.level || "-")} · ${esc(stageName)} · 好感 ${esc(Math.round(score))}</span></div>
        </div>
        <div style="display:grid;grid-template-columns:minmax(0,1.15fr) minmax(0,1fr);gap:26px">
          <div>
            <div class="m3-blk-h"><h2>这个人她记住了什么</h2><span>最近 ${esc(atoms.length)} 条</span></div>
            ${atoms.length ? atoms.map((a) => m3AtomRow(a, false)).join("") : '<p class="hint">关于这个人还没有记忆</p>'}
          </div>
          <div>
            <div class="m3-blk-h"><h2>画像与好感</h2><span>她的判断</span></div>
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:14px">${profItems}</div>
            <div class="m3-bars">${stageBars}</div>
            <div class="m3-barlbl"><span>陌生</span><span>熟</span><span>现在</span></div>
            <div class="m3-note">
              <em>她私下记的一句</em>
              <p>${esc(prof.summary || prof.note || "还没有形成判断，多聊几次就有了。")}</p>
            </div>
          </div>
        </div>
      </div>
    </div>
  `;

  view.querySelectorAll("[data-m3-uid]").forEach((row) => {
    row.onclick = () => {
      m3UserId = row.dataset.m3Uid;
      render();
    };
  });
}

/* ------------------------------------------------------------ 按会话分 */
let m3SessionId = "";
async function renderM3Sessions() {
  if (isNightUI() && typeof njM3Sessions === "function") return njM3Sessions();
  const data = await get("page/memory/sessions");
  const items = data.items || [];
  if (!items.length) {
    view.innerHTML = '<div class="empty">还没有按会话记下东西</div>';
    return;
  }
  if (!m3SessionId || !items.some((x) => x.session_id === m3SessionId)) m3SessionId = items[0].session_id;
  const detail = await get("page/memory/session", { session_id: m3SessionId });
  const atoms = (detail.atoms || []).slice(0, 6);
  const kinds = detail.kinds || [];
  const hours = detail.hours || {};
  const maxKind = Math.max(1, ...kinds.map((k) => Number(k.count || 0)));
  const maxHour = Math.max(1, ...Object.values(hours).map((n) => Number(n || 0)));

  const rows = items
    .slice(0, 12)
    .map((x) => {
      const isGroup = x.kind === "group" || String(x.label || "").includes("群");
      return `<div class="m3-row ${x.session_id === m3SessionId ? "is-on" : ""}" data-m3-sid="${esc(x.session_id)}">
        ${avatarHtml(isGroup ? "group" : "user", isGroup ? x.session_id : x.session_id, x.label)}
        <div><b>${esc(x.label || x.session_id)}</b>
          <span>${esc(x.count)} 条 · ${esc(m3When(x.last_at))}</span></div>
        <em>›</em>
      </div>`;
    })
    .join("");

  const kindHtml = kinds.length
    ? kinds
        .map(
          (k) => `<div class="m3-bar"><div class="k">${esc(m3KindCN(k.kind))}</div>
            <div class="tr"><i style="width:${Math.round((Number(k.count) / maxKind) * 100)}%"></i></div>
            <div class="n">${esc(k.count)}</div></div>`
        )
        .join("")
    : '<p class="hint">没有类型统计</p>';

  const hourBars = Array.from({ length: 24 }, (_, h) => {
    const n = Number(hours[String(h)] || 0);
    return `<i class="${n === maxHour && n > 0 ? "hi" : ""}" style="height:${Math.max(6, Math.round((n / maxHour) * 100))}%" title="${h} 点 ${n} 条"></i>`;
  }).join("");

  const spanDays = items.find((x) => x.session_id === m3SessionId)?.days || 1;
  const lastAt = items.find((x) => x.session_id === m3SessionId)?.last_at;

  view.innerHTML = `
    <div style="display:grid;grid-template-columns:320px 1fr;gap:26px">
      <div class="m3-list">
        <div class="hd"><h2>会话</h2><span>${esc(data.total || items.length)} 个</span></div>
        ${rows}
      </div>
      <div>
        <div class="m3-hero">
          ${avatarHtml(String(detail.kind || "").includes("group") ? "group" : "user", m3SessionId, detail.label, "lg")}
          <div><b>${esc(detail.label || m3SessionId)}</b>
            <span>跨度 ${esc(spanDays)} 天 · ${esc((detail.atoms || []).length)} 条记忆 · 最近 ${esc(m3When(lastAt))}</span></div>
        </div>
        <div style="display:grid;grid-template-columns:minmax(0,1.1fr) minmax(0,1fr);gap:26px">
          <div>
            <div class="m3-blk-h"><h2>这个会话里记住的事</h2><span>按时间倒序</span></div>
            ${atoms.length ? atoms.map((a) => m3AtomRow(a, true)).join("") : '<p class="hint">这个会话还没有记忆</p>'}
          </div>
          <div>
            <div class="m3-blk-h"><h2>这个会话的形状</h2><span>活跃时段 / 类型</span></div>
            <p class="hint" style="margin:0 0 4px">她在这个会话最活跃的时段</p>
            <div class="m3-bars" style="height:88px">${hourBars}</div>
            <div class="m3-barlbl"><span>0 点</span><span>6</span><span>12</span><span>18</span><span>24 点</span></div>
            <div class="m3-blk-h" style="margin-top:20px"><h2>记忆类型</h2><span>这个会话</span></div>
            ${kindHtml}
          </div>
        </div>
      </div>
    </div>
  `;

  view.querySelectorAll("[data-m3-sid]").forEach((row) => {
    row.onclick = () => {
      m3SessionId = row.dataset.m3Sid;
      render();
    };
  });
}


/* ------------------------------------------------------------------ 夜航分发门
   data-ui="night" 时所有页面走 night.js 的全量实现（概览/人格/行为/记忆/长夜/工具/QQ/系统）
   这里只留判断，具体渲染在 night.js，文件更短也更好改
   ------------------------------------------------------------------ */
function isNightUI() {
  return document.documentElement.dataset.ui === "night";
}


/* ------------------------------------------------------------------ tooltip
   全局面板里每个 data-tip 都走这一个 fixed 层。
   为什么不用 CSS ::after：父容器一旦有 overflow:hidden 就会被裁掉（设置卡片
   里那张"高级"折叠面板就是），而且贴近屏幕边缘时会直接溢出屏幕。 */
(function initTooltip() {
  let layer = null;

  function ensure() {
    if (layer && layer.isConnected) return layer;
    layer = document.createElement("div");
    layer.id = "cg-tip";
    document.body.appendChild(layer);
    return layer;
  }

  function show(target) {
    const text = target.getAttribute("data-tip");
    if (!text || !text.trim()) return;
    const tip = ensure();
    tip.textContent = text;
    tip.style.display = "block";
    tip.style.opacity = "0";

    const box = target.getBoundingClientRect();
    const size = tip.getBoundingClientRect();
    let left = box.left + box.width / 2 - size.width / 2;
    left = Math.max(8, Math.min(window.innerWidth - size.width - 8, left));
    let top = box.top - size.height - 9;
    if (top < 8) top = box.bottom + 9;      // 上方放不下就翻到下方
    tip.style.left = `${left}px`;
    tip.style.top = `${top}px`;
    requestAnimationFrame(() => { tip.style.opacity = "1"; });
  }

  function hide() {
    if (layer) layer.style.opacity = "0";
  }

  const pick = (node) => (node && node.closest ? node.closest("[data-tip]") : null);

  /* 触屏设备没有 hover：以前只绑 mouseover，手机上这些提示永远看不到。
     触屏改成"点一下显示、再点自己或点别处收起"；桌面仍然走 hover。 */
  const coarse = (() => {
    try {
      return window.matchMedia("(hover: none), (pointer: coarse)").matches;
    } catch (err) {
      return false;
    }
  })();
  let pinned = null;

  if (coarse) {
    document.addEventListener(
      "click",
      (e) => {
        const target = pick(e.target);
        if (target) {
          if (pinned === target) {
            hide();
            pinned = null;
          } else {
            show(target);
            pinned = target;
          }
        } else {
          hide();
          pinned = null;
        }
      },
      true
    );
  } else {
    document.addEventListener("mouseover", (e) => {
      const target = pick(e.target);
      if (target) show(target);
    });
    document.addEventListener("mouseout", (e) => {
      if (pick(e.target)) hide();
    });
  }

  document.addEventListener("focusin", (e) => {
    const target = pick(e.target);
    if (target) show(target);
  });
  document.addEventListener("focusout", () => {
    hide();
    pinned = null;
  });
  window.addEventListener("scroll", () => {
    hide();
    pinned = null;
  }, true);
  window.addEventListener("resize", () => {
    hide();
    pinned = null;
  });
})();

/* 预热桥接：脚本一落地就去握手，别等第一次 get() 才开始等那 4 秒 */
setTimeout(() => {
  try {
    ensureBridge().catch(() => {});
  } catch (err) {}
}, 0);
