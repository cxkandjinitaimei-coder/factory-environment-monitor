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
  device.replaceChildren();
  const current = workshops.find(item => item.code === element("workshop").value);
  for (const id of current?.devices ?? []) option(device, id, id);
}

async function listWorkshops() {
  workshops = (await get("/api/v1/workshops")).items;
  const select = element("workshop");
  select.replaceChildren();
  workshops.forEach(item => option(select, item.code, item.name));
  selectWorkshop();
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
    element(field.value).textContent = Number.isFinite(latest) ? (latest / 1000).toFixed(1) : "—";
    const points = items.map(row => ({
      time: new Date(row.event_at),
      value: Number.isFinite(row[field.key]) ? row[field.key] / 1000 : null,
    }));
    plot(element(field.chart), points, start, end, field.color);
  });
}

async function refresh() {
  const request = ++requestNumber;
  try {
    if (!workshops.length) await listWorkshops();
    const workshop = element("workshop").value;
    const device = element("device").value;
    if (!workshop || !device) throw Error("暂无已登记终端");
    const [start, end] = timeRange();
    const base = `/api/v1/workshops/${encodeURIComponent(workshop)}/events`;
    const query = (kind, limit) => get(`${base}?${new URLSearchParams({
      kind, limit, device_id: device, start: start.toISOString(), end: end.toISOString(), order: "desc",
    })}`);
    const [environment, smoke, access] = await Promise.all([
      query("environment", 1000), query("smoke", 25), query("access", 25),
    ]);
    if (request !== requestNumber) return;
    series = { items: [...environment.items].reverse(), start, end };
    drawCharts();
    const when = row => dateTime.format(new Date(row.event_at));
    rows("smoke-log", smoke.items.map(row => [when(row), row.device_id, row.active ? "告警" : "正常"]), 3);
    rows("access-log", access.items.map(row => [when(row), row.device_id, row.card, row.direction === "in" ? "进入" : "离开"]), 4);
    const smokeState = element("smoke-state");
    const latest = smoke.items[0];
    smokeState.className = "tag" + (latest ? (latest.active ? " alarm" : " normal") : "");
    smokeState.textContent = latest ? (latest.active ? "最近事件为告警" : "最近事件为正常") : "所选时段无记录";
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
element("device").addEventListener("change", refresh);
element("period").addEventListener("change", () => { updateCustom(); refresh(); });
element("refresh").addEventListener("click", refresh);
element("start").addEventListener("change", refresh);
element("end").addEventListener("change", refresh);
window.addEventListener("resize", drawCharts);
setInterval(() => { if (element("period").value !== "custom") refresh(); }, 5000);
refresh();
