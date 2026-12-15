const COLUMNS = {
  expma: ["代码", "名称", "最新价", "总市值(亿)", "状态", "命中组", "回踩偏离%", "阶段涨幅%", "涨停次数", "回调交易日", "评分"],
  single_yang: ["代码", "名称", "最新价", "总市值(亿)", "状态", "运行模式", "形态分级", "MA20形态", "MA20_5日斜率%", "MA20_20日涨幅%", "首阳日", "横盘根数", "横盘缩量比", "突破幅度%", "评分"],
  ma520: ["代码", "名称", "最新价", "总市值(亿)", "状态", "小K根数", "偏离%", "小K前偏离%", "MA5", "MA20", "下跌幅度%", "大阴日", "评分"],
};

const FILE_LABELS = {
  expma: "EXPMA",
  single_yang: "单阳不破",
  ma520: "520战法",
};

const form = document.getElementById("scan-form");
const runBtn = document.getElementById("run");
const stopBtn = document.getElementById("stop");
const pageSize = 12;
const view = {
  expma: { page: 1, selected: -1 },
  single_yang: { page: 1, selected: -1 },
  ma520: { page: 1, selected: -1 },
};
let results = { expma: [], single_yang: [], ma520: [], files: {} };
let pollTimer = 0;
let resultTimer = 0;
let scanGen = 0;
let resultSeq = 0;
let lastStatus = null;

function esc(value) {
  return String(value).replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[ch]));
}

function show(value) {
  if (value === null || value === undefined || value === "") return "—";
  return esc(value);
}

function queryOf(name) {
  const input = document.querySelector(`[data-query="${name}"]`);
  return (input && input.value || "").trim().toLowerCase();
}

function rowsOf(name) {
  const q = queryOf(name);
  const rows = results[name] || [];
  if (!q) return rows;
  return rows.filter((row) => {
    const code = String(row["代码"] || "").toLowerCase();
    const title = String(row["名称"] || "").toLowerCase();
    return code.includes(q) || title.includes(q);
  });
}

function renderFiles(files) {
  const all = document.getElementById("files-all");
  const bits = [];
  if (files && files.composite_json) {
    bits.push(`<a href="/api/file?name=${encodeURIComponent(files.composite_json)}">两份结果 JSON</a>`);
  }
  all.innerHTML = bits.join("");
  Object.entries(FILE_LABELS).forEach(([key, label]) => {
    const box = document.querySelector(`[data-files="${key}"]`);
    const group = files && files[key];
    if (!box) return;
    if (!group) {
      box.innerHTML = "";
      return;
    }
    box.innerHTML = ["xlsx", "csv", "json"].filter((kind) => group[kind]).map((kind) =>
      `<a href="/api/file?name=${encodeURIComponent(group[kind])}">${esc(label)} ${kind}</a>`).join("");
  });
}

function renderDetail(name, row) {
  const box = document.querySelector(`[data-detail="${name}"]`);
  if (!row) {
    box.innerHTML = "<p class=\"hint\">点一行，展开这只股票的全部字段。</p>";
    return;
  }
  const items = Object.entries(row).map(([key, value]) =>
    `<dt>${esc(key)}</dt><dd>${show(value)}</dd>`).join("");
  box.innerHTML = `<h3>${show(row["名称"])} <span class="code">${show(row["代码"])}</span></h3><dl>${items}</dl>`;
}

function renderBoard(name) {
  const columns = COLUMNS[name];
  const rows = rowsOf(name);
  const state = view[name];
  const pages = Math.max(1, Math.ceil(rows.length / pageSize));
  if (state.page > pages) state.page = pages;
  const start = (state.page - 1) * pageSize;
  const slice = rows.slice(start, start + pageSize);
  document.querySelector(`[data-head="${name}"]`).innerHTML =
    `<tr>${columns.map((col) => `<th>${esc(col)}</th>`).join("")}</tr>`;
  const body = document.querySelector(`[data-body="${name}"]`);
  if (!slice.length) {
    body.innerHTML = `<tr><td class="empty" colspan="${columns.length}">这一侧还没有结果</td></tr>`;
  } else {
    body.innerHTML = slice.map((row, index) => {
      const cells = columns.map((col) => {
        const cls = col === "代码" ? "code" : (col === "状态" && row[col] === "命中" ? "hit" : "");
        return `<td class="${cls}">${show(row[col])}</td>`;
      }).join("");
      const absolute = start + index;
      const selected = absolute === state.selected ? "selected" : "";
      return `<tr data-board="${name}" data-index="${absolute}" class="${selected}">${cells}</tr>`;
    }).join("");
  }
  document.querySelector(`[data-label="${name}"]`).textContent =
    rows.length ? `第 ${state.page} / ${pages} 页，共 ${rows.length} 条` : "暂无结果";
  document.querySelectorAll(`[data-page="${name}"]`).forEach((button) => {
    const dir = Number(button.dataset.dir);
    button.disabled = dir < 0 ? state.page <= 1 : state.page >= pages;
  });
}

function renderTables() {
  renderBoard("expma");
  renderBoard("single_yang");
  renderBoard("ma520");
  document.getElementById("n-expma").textContent = (results.expma || []).length;
  document.getElementById("n-yang").textContent = (results.single_yang || []).length;
  document.getElementById("n-ma520").textContent = (results.ma520 || []).length;
}

function renderStatus(status) {
  const phase = document.getElementById("phase");
  phase.textContent = status.phase || "待命";
  const total = status.total || 0;
  const current = status.current || 0;
  const pct = total ? Math.min(100, Math.round(current / total * 100)) : 0;
  document.getElementById("bar").style.width = `${status.state === "running" && !total ? 12 : pct}%`;
  document.getElementById("counts").textContent = total
    ? `${current}/${total}`
    : "—";
  const extra = total ? ` · 缓存 ${status.cache_hits || 0} · 异常 ${status.errors || 0}` : "";
  document.getElementById("message").textContent = `${status.message || "参数保持原技能默认。"}${extra}`;
  const log = status.log || [];
  const pre = document.getElementById("log");
  pre.hidden = !log.length;
  pre.textContent = log.slice(-8).join("\n");
  if (status.expma_count !== undefined) {
    document.getElementById("n-expma").textContent = status.expma_count;
  }
  if (status.yang_count !== undefined) {
    document.getElementById("n-yang").textContent = status.yang_count;
  }
  if (status.ma520_count !== undefined) {
    document.getElementById("n-ma520").textContent = status.ma520_count;
  }
  renderFiles(status.files || results.files || {});
  const running = status.state === "running";
  runBtn.disabled = running;
  stopBtn.disabled = !running;
  runBtn.textContent = running ? "扫描中" : "开始扫描";
  document.body.classList.toggle("running", running);
}

function tally(payload) {
  return {
    expma: (payload.expma || []).length,
    yang: (payload.single_yang || []).length,
    ma520: (payload.ma520 || []).length,
  };
}

function matchesStatus(payload, status) {
  if (!status || status.state === "running") return true;
  const got = tally(payload);
  return got.expma === (status.expma_count || 0)
    && got.yang === (status.yang_count || 0)
    && got.ma520 === (status.ma520_count || 0);
}

async function refreshResults() {
  const seq = ++resultSeq;
  let response;
  try {
    response = await fetch("/api/results");
  } catch (_err) {
    return false;
  }
  if (!response.ok) return false;
  let payload;
  try {
    payload = await response.json();
  } catch (_err) {
    return false;
  }
  const finished = lastStatus && lastStatus.state && lastStatus.state !== "running";
  const expected = finished
    ? (lastStatus.expma_count || 0) + (lastStatus.yang_count || 0) + (lastStatus.ma520_count || 0)
    : 0;
  const got = tally(payload).expma + tally(payload).yang + tally(payload).ma520;
  // 结束前发出的空响应会晚到。扫描已经结束且应有结果时，空响应不能盖掉表格。
  if (finished && expected > 0 && got === 0) return false;
  // 更新的请求还在飞，但这份已经和结束时的数量对上，先画出来。
  if (seq !== resultSeq && !(finished && matchesStatus(payload, lastStatus))) return false;
  results = payload;
  renderTables();
  renderFiles(results.files || {});
  return !finished || matchesStatus(payload, lastStatus);
}

async function poll(gen) {
  let response;
  try {
    response = await fetch("/api/status");
  } catch (_err) {
    if (gen === scanGen) pollTimer = window.setTimeout(() => poll(gen), 1000);
    return;
  }
  if (gen !== scanGen || !response.ok) {
    if (gen === scanGen) pollTimer = window.setTimeout(() => poll(gen), 1000);
    return;
  }
  const status = await response.json();
  if (gen !== scanGen) return;
  lastStatus = status;
  renderStatus(status);
  if (status.state === "running") {
    pollTimer = window.setTimeout(() => poll(gen), 1000);
    return;
  }
  window.clearInterval(resultTimer);
  resultTimer = 0;
  for (let attempt = 0; attempt < 6; attempt += 1) {
    const shown = await refreshResults();
    if (gen !== scanGen || shown) return;
    await new Promise((resolve) => window.setTimeout(resolve, 400));
  }
}

async function applyDefaults() {
  try {
    const response = await fetch("/api/defaults");
    if (!response.ok) return;
    const defaults = await response.json();
    Object.entries(defaults).forEach(([key, value]) => {
      const el = form.elements[key];
      if (!el) return;
      if (el.type === "checkbox") el.checked = Boolean(value);
      else el.value = value;
    });
  } catch (_err) {
    /* 页面里的 value 已经是原技能默认值 */
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = {};
  new FormData(form).forEach((value, key) => {
    data[key] = value;
  });
  ["offline", "no_cache", "run_expma", "run_yang", "run_ma520", "loose_low", "require_consol_adhesion"]
    .forEach((key) => {
      data[key] = Boolean(form.elements[key] && form.elements[key].checked);
    });
  runBtn.disabled = true;
  const response = await fetch("/api/scan", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  const payload = await response.json();
  if (!response.ok) {
    document.getElementById("message").textContent = payload.error || "没能开始扫描";
    runBtn.disabled = false;
    return;
  }
  view.expma.page = 1;
  view.single_yang.page = 1;
  view.ma520.page = 1;
  view.expma.selected = -1;
  view.single_yang.selected = -1;
  view.ma520.selected = -1;
  results = { expma: [], single_yang: [], ma520: [], files: {} };
  renderTables();
  scanGen += 1;
  const gen = scanGen;
  window.clearTimeout(pollTimer);
  window.clearInterval(resultTimer);
  poll(gen);
  resultTimer = window.setInterval(() => {
    if (gen === scanGen) refreshResults();
  }, 3000);
});

stopBtn.addEventListener("click", () => {
  fetch("/api/stop", { method: "POST" });
});

document.querySelectorAll("[data-query]").forEach((input) => {
  input.addEventListener("input", () => {
    const name = input.dataset.query;
    view[name].page = 1;
    view[name].selected = -1;
    renderBoard(name);
    renderDetail(name, null);
  });
});

document.querySelectorAll("[data-page]").forEach((button) => {
  button.addEventListener("click", () => {
    const name = button.dataset.page;
    view[name].page = Math.max(1, view[name].page + Number(button.dataset.dir));
    renderBoard(name);
  });
});

document.querySelectorAll("[data-body]").forEach((body) => {
  body.addEventListener("click", (event) => {
    const row = event.target.closest("tr");
    if (!row || row.dataset.index === undefined) return;
    const name = row.dataset.board;
    view[name].selected = Number(row.dataset.index);
    renderDetail(name, rowsOf(name)[view[name].selected]);
    renderBoard(name);
  });
});

applyDefaults().then(() => poll(scanGen));
