/* 蓝色星原 · 抽卡分析 - 逻辑 */

const POOLS = ["弦定观测", "羁点观测", "新手观测", "角色常驻", "灵子常驻"];
const STAR_NAME = { 5: "SSR", 4: "SR", 3: "R" };

let currentPool = null;

/* ===== 图片路径 ===== */
function imgFor(name, stars) {
  if (DATA.characters[name]) return "assets/avatars/" + name + ".png";
  if (DATA.souls[name]) {
    const r = STAR_NAME[stars] || DATA.souls[name].rarity;
    return "assets/soul_icons/" + name + "_" + r + ".png";
  }
  return "";
}

/* ===== 标签类型 ===== */
function typeOf(name) {
  if (DATA.characters[name]) return "角色";
  if (DATA.souls[name]) return "灵子";
  return "";
}

/* ===== 环形图 ===== */
function drawDonut(container, segments, opts = {}) {
  const { size = 170, centerText = "", centerSub = "" } = opts;
  const total = segments.reduce((a, b) => a + b.value, 0);
  if (!total) {
    container.innerHTML = '<div class="empty">无数据</div>';
    return;
  }
  const r = 58, cx = 85, cy = 85, sw = 24;
  const C = 2 * Math.PI * r;
  let offset = 0;
  let circles = "";
  for (const s of segments) {
    const len = (s.value / total) * C;
    circles += `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="${s.color}"
      stroke-width="${sw}" stroke-dasharray="${len} ${C}"
      stroke-dashoffset="${-offset}"
      transform="rotate(-90 ${cx} ${cy})"/>`;
    offset += len;
  }
  const center = centerText
    ? `<text x="${cx}" y="${cy - 2}" text-anchor="middle" fill="#e6ebf5"
             font-size="26" font-weight="700">${centerText}</text>
       <text x="${cx}" y="${cy + 18}" text-anchor="middle" fill="#7d8aa3"
             font-size="11">${centerSub}</text>`
    : "";
  const svg = `<svg class="donut" width="${size}" height="${size}" viewBox="0 0 ${cx * 2} ${cy * 2}">
    ${circles}${center}
  </svg>`;

  const legend = segments.map(s => `
    <div class="dl-row">
      <span class="dl-dot" style="background:${s.color}"></span>
      <span>${s.label}</span>
      <span class="dl-val">${s.value}</span>
      <span class="dl-pct">${((s.value / total) * 100).toFixed(1)}%</span>
    </div>
  `).join("");

  container.innerHTML = svg + `<div class="donut-legend">${legend}</div>`;
}

/* ===== 每池环形图 ===== */
function renderPoolCharts() {
  const wrap = document.getElementById("pool-charts");
  wrap.innerHTML = "";
  for (const pool of POOLS) {
    const s = DATA.pools[pool];
    if (!s) continue;

    const card = document.createElement("div");
    card.className = "pool-chart-card";
    card.innerHTML = `<div class="pcc-title">${pool}</div>`;

    const donut = document.createElement("div");
    donut.className = "donut-wrap";
    card.appendChild(donut);
    wrap.appendChild(card);

    drawDonut(donut, [
      { label: "5星", value: s.five, color: "#e8b339" },
      { label: "4星", value: s.four, color: "#a06ee8" },
      { label: "3星", value: s.three, color: "#4ea0e8" },
    ], {
      size: 150,
      centerText: s.total,
      centerSub: "抽",
    });

    card.style.cursor = "pointer";
    card.onclick = () => showPool(pool);
  }
}

/* ===== 五星时间线 ===== */
function renderTimeline(container, fiveList) {
  // fiveList 是 旧 → 新，时间线显示 新 → 旧
  const list = [...fiveList].reverse();
  if (!list.length) {
    container.innerHTML = '<div class="empty">还没有五星</div>';
    return;
  }
  container.innerHTML = list.map(f => `
    <div class="tl-item ${f.luck}" title="${f.name} · 第 ${f.draw} 抽 · 间隔 ${f.gap} 抽">
      <img src="${imgFor(f.name, 5)}" alt="${f.name}" onerror="this.style.opacity=0.2">
      <div class="tl-dot"></div>
      <div class="tl-name">${f.name}</div>
      <div class="tl-gap">${f.gap} 抽</div>
    </div>
  `).join("");
}

/* ===== 总览 ===== */
function renderOverview() {
  const recs = DATA.records;
  const total = recs.length;
  const five = recs.filter(r => r.stars === 5).length;
  const four = recs.filter(r => r.stars === 4).length;

  document.getElementById("s-total").textContent = total;
  document.getElementById("s-total-sub").textContent = recs.length ? "" : "无记录";
  document.getElementById("s-five").textContent = five;
  document.getElementById("s-five-sub").textContent =
    total ? ((five / total) * 100).toFixed(2) + "%" : "";
  document.getElementById("s-four").textContent = four;
  document.getElementById("s-four-sub").textContent =
    total ? ((four / total) * 100).toFixed(2) + "%" : "";
  document.getElementById("s-avg").textContent =
    five ? (total / five).toFixed(1) : "-";

  // 每池环形图
  renderPoolCharts();

  // 各池统计
  const table = document.getElementById("pool-table");
  table.innerHTML = "";
  for (const pool of POOLS) {
    const s = DATA.pools[pool];
    if (!s) continue;
    const rule = DATA.rules[pool] || {};
    const hard = rule.five_star ? rule.five_star.hard_pity : 90;
    const pct = Math.min(100, (s.pity / hard) * 100);

    const row = document.createElement("div");
    row.className = "pool-row";
    row.innerHTML = `
      <span class="name">${pool}</span>
      <span>${s.total} 抽</span>
      <span class="gold-text">${s.five} 金</span>
      <span class="dim">${s.avg ? "平均 " + s.avg : "未出金"}</span>
      <div class="pity-bar"><div style="width:${pct}%"></div></div>
    `;
    row.style.cursor = "pointer";
    row.onclick = () => showPool(pool);
    table.appendChild(row);
  }

  // 五星记录
  const fiveList = recs.filter(r => r.stars === 5).reverse();
  document.getElementById("five-count").textContent = `共 ${fiveList.length} 个`;

  // 时间线（按池分组，每池一行）
  const timelineEl = document.getElementById("timeline");
  timelineEl.innerHTML = "";
  let hasAny = false;
  for (const pool of POOLS) {
    const s = DATA.pools[pool];
    if (!s || !s.fiveList.length) continue;
    hasAny = true;
    const group = document.createElement("div");
    group.className = "tl-group";
    const label = document.createElement("div");
    label.className = "tl-group-name";
    label.textContent = pool;
    const tl = document.createElement("div");
    tl.className = "timeline";
    group.appendChild(label);
    group.appendChild(tl);
    timelineEl.appendChild(group);
    renderTimeline(tl, s.fiveList);
  }
  if (!hasAny) {
    timelineEl.innerHTML = '<div class="empty">还没有五星</div>';
  }

  const grid = document.getElementById("five-grid");
  grid.innerHTML = "";
  if (!fiveList.length) {
    grid.innerHTML = '<div class="empty">还没有五星</div>';
  }
  for (const r of fiveList) {
    grid.appendChild(fiveItem(r));
  }
}

/* ===== 五星卡片 ===== */
function fiveItem(r) {
  const div = document.createElement("div");
  div.className = "five-item";
  const img = imgFor(r.name, r.stars);
  div.innerHTML = `
    <img src="${img}" alt="${r.name}" onerror="this.style.opacity=0.2">
    <div class="fname">${r.name}</div>
    <div class="fdraw">${r.pool} · 第 ${r.draw} 抽</div>
  `;
  return div;
}

/* ===== 卡池详情 ===== */
function showPool(pool) {
  currentPool = pool;
  const s = DATA.pools[pool];
  if (!s) return;

  // 导航高亮
  document.querySelectorAll(".nav-item").forEach(b => {
    b.classList.toggle("active", b.dataset.pool === pool);
  });
  document.querySelectorAll(".page").forEach(p => p.classList.remove("active"));
  document.getElementById("pool-detail").classList.add("active");

  document.getElementById("pool-name").textContent = pool;
  document.getElementById("p-total").textContent = s.total;
  document.getElementById("p-five").textContent = s.five;
  document.getElementById("p-avg").textContent =
    s.avg ? `平均 ${s.avg} 抽/金` : "未出金";

  const rule = DATA.rules[pool] || {};
  const hard = rule.five_star ? rule.five_star.hard_pity : 90;
  document.getElementById("p-pity").textContent = s.pity;
  document.getElementById("p-pity-sub").textContent = `距离保底还差 ${hard - s.pity} 抽`;
  document.getElementById("p-hard").textContent = hard;

  // 五星时间线
  const fiveList = s.fiveList || [];
  document.getElementById("pf-count").textContent = `共 ${fiveList.length} 个`;
  document.getElementById("pool-legend").innerHTML = `
    <span class="lg-dot lucky"></span>欧
    <span class="lg-dot average"></span>平
    <span class="lg-dot unlucky"></span>非`;
  renderTimeline(document.getElementById("pool-timeline"), fiveList);

  renderRecords(pool);
}

/* ===== 记录列表 ===== */
function renderRecords(pool) {
  const filter = parseInt(document.getElementById("filter-star").value) || 0;
  let rows = DATA.records.filter(r => r.pool === pool);
  rows.sort((a, b) => b.draw - a.draw);   // 新 → 旧
  if (filter) rows = rows.filter(r => r.stars === filter);

  const list = document.getElementById("record-list");
  list.innerHTML = "";
  if (!rows.length) {
    list.innerHTML = '<div class="empty">没有记录</div>';
    return;
  }

  for (const r of rows) {
    const div = document.createElement("div");
    div.className = "record-row";
    div.innerHTML = `
      <img src="${imgFor(r.name, r.stars)}" alt="" onerror="this.style.opacity=0.2">
      <span class="star-${r.stars}">${r.stars}★</span>
      <span>
        <span class="rname">${r.name}</span>
        <span class="rtype">${typeOf(r.name)}</span>
      </span>
      <span class="rtype">${r.pool}</span>
      <span class="rpity">第 ${r.draw} 抽</span>
    `;
    list.appendChild(div);
  }
}

/* ===== 导航 ===== */
document.querySelectorAll(".nav-item").forEach(btn => {
  btn.addEventListener("click", () => {
    if (btn.dataset.page === "overview") {
      document.querySelectorAll(".nav-item").forEach(b => b.classList.remove("active"));
      btn.classList.add("active");
      document.querySelectorAll(".page").forEach(p => p.classList.remove("active"));
      document.getElementById("overview").classList.add("active");
      currentPool = null;
    } else if (btn.dataset.pool) {
      showPool(btn.dataset.pool);
    }
  });
});

document.getElementById("filter-star").addEventListener("change", () => {
  if (currentPool) renderRecords(currentPool);
});

/* ===== 启动 ===== */
(function init() {
  // 替换侧边栏信息
  const uidEl = document.querySelector(".uid");
  const genEl = document.querySelector(".gen");
  if (uidEl) uidEl.textContent = "UID " + DATA.uid;
  if (genEl) genEl.textContent = "数据更新于 " + DATA.generated;

  renderOverview();

  // 支持 #池名 直接打开卡池页
  const hash = decodeURIComponent(location.hash.slice(1));
  if (hash && DATA.pools[hash]) showPool(hash);
})();
