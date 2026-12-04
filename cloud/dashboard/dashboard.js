const element = id => document.getElementById(id);
const fields = [
  { value: "temp", chart: "chart-temp", key: "temp_mc", color: "#ffb478" },
  { value: "humidity", chart: "chart-humidity", key: "rh_mpercent", color: "#54dfd0" },
  { value: "dust", chart: "chart-dust", key: "dust_mug_m3", color: "#94b4ff" },
];
const clock = new Intl.DateTimeFormat("zh-CN", { hour: "2-digit", minute: "2-digit", hour12: false });
const dateTime = new Intl.DateTimeFormat("zh-CN", {
  month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
});
let workshops = [];
let requestNumber = 0;
let series = null;
let simulation = {};
let scenarioPending = false;

async function get(url) {
  const response = await fetch(url, { cache: "no-store" });
  if (!response.ok) throw Error(String(response.status));
  return response.json();
}

function option(select, value, title) {
  const node = document.createElement("option");
  node.value = value;
  node.textContent = title;
  select.append(node);
}

function selectWorkshop() {
  const device = element("device");
  const selected = device.value;
  device.replaceChildren();
  const points = selectedWorkshop()?.points.filter(point => point.role !== "gate") ?? [];
  option(device, "", "全部测点");
  for (const point of points) option(device, point.device_id, point.name);
  if (points.some(point => point.device_id === selected)) device.value = selected;
}

function selectedWorkshop() {
  return workshops.find(item => item.code === element("workshop").value);
}

function updateWorkshops(items) {
  const inventory = workshop => [workshop.code, workshop.name, ...workshop.points.map(point => point.device_id)];
  const changed = JSON.stringify(workshops.map(inventory)) !== JSON.stringify(items.map(inventory));
  workshops = items;
  if (!changed) return;
  const select = element("workshop");
  const selected = select.value;
  select.replaceChildren();
  workshops.forEach(item => option(select, item.code, item.name));
  if (workshops.some(item => item.code === selected)) select.value = selected;
  selectWorkshop();
}

function addText(parent, text, style) {
  const node = document.createElement("span");
  if (style) node.className = style;
  node.textContent = text;
  parent.append(node);
  return node;
}

function formatValue(value) {
  return Number.isFinite(value) ? (value / 1000).toFixed(1) : "—";
}

function sampleState(point, workshop, now = Date.now()) {
  if (!point.sample_at) return "waiting";
  const limit = workshop.simulated ? (simulation.interval ?? 8) * 3000 : 90000;
  return now - Date.parse(point.sample_at) > limit ? "stale" : "online";
}

function renderScenario(workshop) {
  const panel = element("scenario-panel");
  panel.hidden = !simulation.available || !workshop.simulated;
  if (panel.hidden) return;
  const select = element("scenario-device");
  const points = workshop.points.filter(point => point.role === "sensor");
  const values = points.map(point => point.device_id);
  if (values.join(",") !== [...select.options].map(option => option.value).join(",")) {
    const selected = select.value || element("device").value;
    select.replaceChildren();
    points.forEach(point => option(select, point.device_id, point.name));
    if (values.includes(selected)) select.value = selected;
  }
  element("simulation-state").textContent = simulation.running ? "模拟器运行中" : "模拟器未运行";
  panel.querySelectorAll("button[data-scenario]").forEach(button => {
    button.disabled = !simulation.running || !select.value || scenarioPending;
  });
}

async function sendScenario(scenario) {
  const workshop = selectedWorkshop();
  if (!simulation.running || !workshop?.simulated || scenarioPending) return;
  scenarioPending = true;
  renderScenario(workshop);
  const feedback = element("scenario-feedback");
  try {
    const response = await fetch("/api/v1/simulation/scenario", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Factory-Simulation": "local" },
      body: JSON.stringify({ device_id: element("scenario-device").value, scenario }),
    });
    const result = await response.json();
    if (!response.ok) throw Error(typeof result.detail === "string" ? result.detail : "指令提交失败");
    feedback.textContent = scenario === "clear"
      ? "已结束手动演练，下一轮恢复自动工况"
      : `指令已提交，下一轮生效，约 ${result.duration} 秒后回到自动工况`;
  } catch (error) {
    feedback.textContent = error.message;
  } finally {
    scenarioPending = false;
    const current = selectedWorkshop();
    if (current) renderScenario(current);
  }
}

function restoreCardFocus(container, property) {
  const selected = document.activeElement?.dataset[property];
  return () => {
    if (selected) {
      [...container.querySelectorAll("button")].find(button => button.dataset[property] === selected)
        ?.focus({ preventScroll: true });
    }
  };
}

function renderFactory() {
  const grid = element("factory-grid");
  const restore = restoreCardFocus(grid, "workshop");
  grid.replaceChildren();
  const sites = workshops.filter(workshop => workshop.simulated);
  const count = sites.reduce((total, workshop) => total + workshop.points.filter(point => point.role === "sensor").length, 0);
  element("factory-count").textContent = sites.length
    ? `${sites.length} 个仿真车间 · ${count} 个环境测点`
    : `${workshops.length} 个车间`;
  for (const workshop of workshops) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "shop-card";
    button.dataset.workshop = workshop.code;
    button.setAttribute("aria-pressed", String(workshop.code === element("workshop").value));
    addText(button, workshop.name, "card-name");
    const sensors = workshop.points.filter(point => point.role !== "gate");
    const gates = workshop.points.length - sensors.length;
    const alarms = sensors.filter(point => point.smoke_active === true).length;
    const online = sensors.filter(point => sampleState(point, workshop) === "online").length;
    const stale = sensors.filter(point => sampleState(point, workshop) === "stale").length;
    const counts = `${sensors.length} 个测点${gates ? ` · ${gates} 处门禁` : ""}`;
    addText(button, counts, "card-detail");
    const occupancy = workshop.points.find(point => point.role === "gate")?.present_count;
    const state = `${online}/${sensors.length} 上报正常${stale ? ` · ${stale} 超时` : ""}`;
    addText(button, state + (occupancy == null ? "" : ` · 在场 ${occupancy} 人`),
      "card-detail" + (stale ? " card-stale" : ""));
    if (alarms) addText(button, `${alarms} 个烟感告警`, "card-detail card-alarm");
    grid.append(button);
  }
  restore();
}

function renderPoints(workshop) {
  const grid = element("point-grid");
  const restore = restoreCardFocus(grid, "device");
  grid.replaceChildren();
  element("point-title").textContent = `${workshop.name}测点`;
  element("point-count").textContent = workshop.simulated
    ? "每个环境测点包含温湿度、粉尘、烟感"
    : "";
  for (const point of workshop.points) {
    const gate = point.role === "gate";
    const card = document.createElement(gate ? "article" : "button");
    card.className = "point-card";
    if (!gate) {
      card.type = "button";
      card.dataset.device = point.device_id;
      card.setAttribute("aria-pressed", String(point.device_id === element("device").value));
    }
    addText(card, point.name, "card-name");
    if (gate) {
      const movement = point.direction === "in" ? "进入" : "离开";
      addText(card, point.access_at ? `${point.card_id} · ${movement}` : "暂无刷卡", "card-detail");
      if (point.access_at) addText(card, dateTime.format(new Date(point.access_at)), "card-detail");
      if (point.present_count != null) addText(card, `本轮在场 ${point.present_count} 人`, "card-detail");
    } else {
      const readings = document.createElement("div");
      readings.className = "point-numbers";
      const values = [[point.temp_mc, "°C 温度"], [point.rh_mpercent, "%RH 湿度"],
                      [point.dust_mug_m3, "µg/m³ 粉尘"]];
      for (const [value, unit] of values) {
        const group = document.createElement("span");
        const number = document.createElement("strong");
        const hint = document.createElement("small");
        number.textContent = formatValue(value);
        hint.textContent = unit;
        group.append(number, hint);
        readings.append(group);
      }
      card.append(readings);
      const smoke = point.smoke_active === true ? "烟感告警" :
        point.smoke_active === false ? "烟感正常" : "烟感待上报";
      const freshness = sampleState(point, workshop);
      const sample = freshness === "waiting" ? "环境待上报" :
        `${freshness === "stale" ? "数据超时" : "上报正常"} · ${clock.format(new Date(point.sample_at))}`;
      addText(card, sample, "card-detail" + (freshness === "stale" ? " card-stale" : ""));
      addText(card, smoke, "card-detail" + (point.smoke_active ? " card-alarm" : ""));
    }
    grid.append(card);
  }
  restore();
}

function averageSamples(samples) {
  const buckets = new Map();
  // 一个测点在同一时间桶内只取最后一条，避免上报频率影响均值权重。
  for (const row of samples) {
    const time = Math.floor(Date.parse(row.event_at) / 10000);
    if (!buckets.has(time)) buckets.set(time, new Map());
    buckets.get(time).set(row.device_id, row);
  }
  return [...buckets.values()].map(devices => {
    const rows = [...devices.values()];
    const combined = { event_at: rows[rows.length - 1].event_at };
    for (const { key } of fields) {
      const values = rows.map(row => row[key]).filter(Number.isFinite);
      combined[key] = values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : null;
    }
    return combined;
  });
}

function timeRange() {
  const end = element("period").value === "custom" ? new Date(element("end").value) : new Date();
  const start = element("period").value === "custom"
    ? new Date(element("start").value) : new Date(end.getTime() - Number(element("period").value) * 3600000);
  if (!(start < end)) throw Error("时间范围无效");
  return [start, end];
}

function status(label, state) {
  const badge = element("connection");
  badge.className = `status ${state}`;
  badge.querySelector("span").textContent = label;
}

function rows(id, values, columns) {
  const tbody = element(id);
  tbody.replaceChildren();
  values.forEach(row => {
    const tr = tbody.insertRow();
    row.forEach(part => { tr.insertCell().textContent = part; });
  });
  if (!values.length) {
    const cell = tbody.insertRow().insertCell();
    cell.colSpan = columns;
    cell.className = "empty";
    cell.textContent = "所选时段暂无记录";
  }
}

function plot(chart, values, start, end, color) {
  const width = chart.clientWidth;
  const height = chart.clientHeight;
  const scale = window.devicePixelRatio || 1;
  chart.width = width * scale;
  chart.height = height * scale;
  const canvas = chart.getContext("2d");
  canvas.scale(scale, scale);
  canvas.font = "11px system-ui, sans-serif";
  canvas.fillStyle = "#9fadc0";
  const valid = values.filter(point => point.value !== null);
  if (!valid.length || width < 90) {
    canvas.fillText("所选时段暂无有效读数", 4, height / 2);
    return;
  }
  let min = Math.min(...valid.map(point => point.value));
  let max = Math.max(...valid.map(point => point.value));
  if (min === max) { min -= 1; max += 1; }
  const box = { left: 48, right: width - 8, top: 13, bottom: height - 23 };
  for (let row = 0; row <= 3; row++) {
    const y = box.top + row * (box.bottom - box.top) / 3;
    canvas.strokeStyle = "#29384b";
    canvas.beginPath(); canvas.moveTo(box.left, y); canvas.lineTo(box.right, y); canvas.stroke();
    canvas.fillText((max - row * (max - min) / 3).toFixed(1), 0, y + 4);
  }
  canvas.fillText(clock.format(start), box.left, height - 5);
  const endLabel = clock.format(end);
  canvas.fillText(endLabel, box.right - canvas.measureText(endLabel).width, height - 5);
  canvas.strokeStyle = color;
  canvas.fillStyle = color;
  canvas.lineWidth = 2;
  const coordinates = point => [
    box.left + (point.time - start) / (end - start) * (box.right - box.left),
    box.bottom - (point.value - min) / (max - min) * (box.bottom - box.top),
  ];
  canvas.beginPath();
  let previous = false;
  values.forEach(point => {
    if (point.value === null) { previous = false; return; }
    const [x, y] = coordinates(point);
    if (previous) canvas.lineTo(x, y); else canvas.moveTo(x, y);
    previous = true;
  });
  canvas.stroke();
  const [x, y] = coordinates(valid[valid.length - 1]);
  canvas.beginPath(); canvas.arc(x, y, 3, 0, 2 * Math.PI); canvas.fill();
}

function drawCharts() {
  if (!series) return;
  const { items, start, end } = series;
  fields.forEach(field => {
    const latest = items[items.length - 1]?.[field.key];
    element(field.value).textContent = formatValue(latest);
    const points = items.map(row => ({
      time: new Date(row.event_at),
      value: Number.isFinite(row[field.key]) ? row[field.key] / 1000 : null,
    }));
    plot(element(field.chart), points, start, end, field.color);
  });
}

async function refresh(liveOnly = false) {
  const request = ++requestNumber;
  try {
    const overview = await get("/api/v1/overview");
    if (request !== requestNumber) return;
    updateWorkshops(overview.items);
    simulation = overview.simulation ?? {};
    const workshop = selectedWorkshop();
    if (!workshop) throw Error("暂无已登记车间");
    renderFactory();
    renderPoints(workshop);
    renderScenario(workshop);
    if (liveOnly) return;
    const device = element("device").value;
    const [start, end] = timeRange();
    const base = `/api/v1/workshops/${encodeURIComponent(workshop.code)}/events`;
    const query = (kind, limit) => {
      const params = new URLSearchParams({
        kind, limit, start: start.toISOString(), end: end.toISOString(), order: "desc",
      });
      if (device && kind === "environment") params.set("device_id", device);
      return get(`${base}?${params}`);
    };
    const [environment, smoke, access] = await Promise.all([
      query("environment", 1000), query("smoke", 25), query("access", 25),
    ]);
    if (request !== requestNumber) return;
    const data = [...environment.items].reverse();
    series = { items: device ? data : averageSamples(data), start, end };
    const pointName = id => workshop.points.find(point => point.device_id === id)?.name ?? id;
    element("trend-title").textContent = device ? `${pointName(device)} · 环境趋势` : "环境趋势 · 测点均值";
    drawCharts();
    const when = row => dateTime.format(new Date(row.event_at));
    rows("smoke-log", smoke.items.map(row => [when(row), pointName(row.device_id), row.active ? "告警" : "正常"]), 3);
    rows("access-log", access.items.map(row => [when(row), pointName(row.device_id), row.card, row.direction === "in" ? "进入" : "离开"]), 4);
    const smokeState = element("smoke-state");
    const alarms = workshop.points.filter(point => point.smoke_active === true).length;
    const reported = workshop.points.some(point => point.smoke_active === false);
    smokeState.className = "tag" + (alarms ? " alarm" : reported ? " normal" : "");
    smokeState.textContent = alarms ? `当前 ${alarms} 点告警` : reported ? "当前无告警" : "待上报";
    status("查询服务已连接", "ok");
    const sample = environment.items[0];
    const updated = sample ? `最近采样 ${when(sample)}${sample.time_source === "received" ? "（接收时间）" : ""}` : "所选时段暂无环境记录";
    element("feedback").textContent = updated + (environment.truncated ? " · 显示最近 1000 条" : "");
  } catch (error) {
    if (request !== requestNumber) return;
    status("未取得数据", "error");
    element("feedback").textContent = /^\d{3}$/.test(error.message) || error instanceof TypeError
      ? "无法查询数据，请检查云端服务" : error.message;
  }
}

function updateCustom() {
  const custom = element("period").value === "custom";
  element("custom-time").hidden = !custom;
  if (custom && !element("start").value) {
    const localTime = date => new Date(date - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
    const now = new Date();
    element("end").value = localTime(now);
    element("start").value = localTime(new Date(now - 3600000));
  }
}

element("workshop").addEventListener("change", () => { selectWorkshop(); refresh(); });
element("factory-grid").addEventListener("click", event => {
  const card = event.target.closest("button[data-workshop]");
  if (card) {
    element("workshop").value = card.dataset.workshop;
    selectWorkshop();
    refresh();
  }
});
element("point-grid").addEventListener("click", event => {
  const card = event.target.closest("button[data-device]");
  if (card) {
    element("device").value = card.dataset.device;
    refresh();
  }
});
element("device").addEventListener("change", () => refresh());
element("period").addEventListener("change", () => { updateCustom(); refresh(); });
element("refresh").addEventListener("click", () => refresh());
element("start").addEventListener("change", () => refresh());
element("end").addEventListener("change", () => refresh());
element("scenario-panel").addEventListener("click", event => {
  const button = event.target.closest("button[data-scenario]");
  if (button) sendScenario(button.dataset.scenario);
});
window.addEventListener("resize", drawCharts);
setInterval(() => refresh(element("period").value === "custom"), 5000);
refresh();
