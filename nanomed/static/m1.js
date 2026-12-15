const $ = id => document.getElementById(id);
const form = $('experiment');
const chart = $('chart');
const arena = $('arena');
const start = [26, 72];
let rows = [], index = 0, frame, pending, startedAt, phase;

function state(next, status, action) {
  phase = next;
  $('state').textContent = status;
  $('start').textContent = action;
  $('start').setAttribute('aria-disabled', String(next === 'loading'));
  $('export').disabled = !rows.length;
}

function attributes(element, values) {
  for (const [key, value] of Object.entries(values)) element.setAttribute(key, value);
}

function svg(tag, attrs, text = '') {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  attributes(node, attrs);
  node.textContent = text;
  chart.append(node);
  return node;
}

let plotWidth, timeScale, speedScale, line, cursor;
const left = 42, bottom = 119;
function drawAxes() {
  chart.replaceChildren();
  $('tip').hidden = true;
  plotWidth = Math.max(1, chart.clientWidth - left - 22);
  const duration = Math.ceil(rows.at(-1)?.[0] || 1);
  const limit = $('limit').validity.valid ? $('limit').valueAsNumber : 60;
  timeScale = plotWidth / duration;
  speedScale = 104 / limit;
  for (const fraction of [0, 0.5, 1]) {
    const y = bottom - fraction * 104;
    svg('line', {x1: left, x2: left + plotWidth, y1: y, y2: y, stroke: 'var(--line)'});
    svg('text', {x: left - 8, y: y + 4, 'text-anchor': 'end'}, limit * fraction);
    svg('text', {x: left + plotWidth * fraction, y: 140, 'text-anchor': 'middle'}, `${duration * fraction} s`);
  }
  line = svg('polyline', {stroke: 'var(--series)', 'stroke-width': 2, fill: 'none'});
  cursor = svg('line', {y1: 12, y2: bottom, stroke: 'var(--muted)', visibility: 'hidden'});
  drawLines();
}
function drawLines() {
  const visible = rows.slice(0, index + 1);
  $('trace').setAttribute('points', visible.map(r => `${r[1]},${r[2]}`).join(' '));
  line.setAttribute('points', visible.map(r => `${left + r[0] * timeScale},${bottom - r[3] * speedScale}`).join(' '));
}
new ResizeObserver(drawAxes).observe(chart);
chart.onpointermove = event => {
  if (!rows.length) return;
  const offset = event.clientX - chart.getBoundingClientRect().left - left;
  const i = Math.min(index, Math.max(0, Math.round(offset / timeScale * 60)));
  const [time, , , speed] = rows[i];
  const x = left + time * timeScale;
  attributes(cursor, {x1: x, x2: x, visibility: 'visible'});
  $('tip').textContent = `${time.toFixed(2)} s · ${speed.toFixed(2)} mm/s`;
  $('tip').hidden = false;
  $('tip').style.left = `${Math.max(0, Math.min(x + 5, chart.clientWidth - $('tip').offsetWidth))}px`;
};
chart.onpointerleave = () => {
  cursor.setAttribute('visibility', 'hidden');
  $('tip').hidden = true;
};

function table() {
  if (!$('records').open) return;
  const body = $('samples');
  for (let i = body.rows.length; i <= index && i < rows.length; i++) {
    const tr = body.insertRow();
    for (const v of rows[i]) tr.insertCell().textContent = v.toFixed(3);
  }
}
$('records').ontoggle = table;
function display() {
  const [time, x, y, speed, distance] = rows[index] ?? [0, ...start, 0,
    Math.hypot($('x').valueAsNumber - start[0], $('y').valueAsNumber - start[1])];
  $('time').textContent = time.toFixed(2);
  $('speed').textContent = speed.toFixed(2);
  $('position').textContent = `${x.toFixed(1)}, ${y.toFixed(1)}`;
  $('distance').textContent = Number.isFinite(distance) ? distance.toFixed(2) : '—';
  attributes($('body'), {cx: x, cy: y});
  drawLines();
  table();
}
function tick(now) {
  index = Math.max(0, Math.min(rows.length - 1, Math.floor((now - startedAt) * 60 / 1000)));
  display();
  if (index === rows.length - 1) state('done', '已到达容差范围', '重新仿真');
  else frame = requestAnimationFrame(tick);
}
function pause() {
  cancelAnimationFrame(frame);
  state('paused', '已暂停', '继续仿真');
}
document.addEventListener('visibilitychange', () => {
  if (document.hidden && phase === 'playing') pause();
});
function play() {
  startedAt = performance.now() - index * 1000 / 60;
  state('playing', '仿真中', '暂停');
  display();
  frame = requestAnimationFrame(tick);
}
function clearRun() {
  pending?.abort();
  cancelAnimationFrame(frame);
  rows = [];
  index = 0;
  $('error').textContent = '';
  $('samples').replaceChildren();
  state('ready', '等待开始', '开始仿真');
  const d = $('diameter').valueAsNumber;
  $('diameterValue').textContent = `${d} mm`;
  $('size').textContent = d;
  $('body').setAttribute('r', d / 2);
  attributes($('bounds'), {x: d / 2, y: d / 2, width: 160 - d, height: 100 - d});
  attributes($('x'), {min: d / 2, max: 160 - d / 2});
  attributes($('y'), {min: d / 2, max: 100 - d / 2});
  const valid = $('x').validity.valid && $('y').validity.valid;
  const x = $('x').valueAsNumber, y = $('y').valueAsNumber;
  $('target').setAttribute('visibility', valid ? 'visible' : 'hidden');
  if (valid) $('target').setAttribute('transform', `translate(${x} ${y})`);
  $('direct').setAttribute('d', valid ? `M${start.join(' ')} L${x} ${y}` : '');
  drawAxes();
  display();
}
function clamp(input, n) {
  input.value = Math.max(Number(input.min), Math.min(Number(input.max), Math.round(n * 2) / 2));
}
$('diameter').oninput = () => {
  const radius = $('diameter').valueAsNumber / 2;
  for (const [field, width] of [[$('x'), 160], [$('y'), 100]]) {
    if (field.value) field.value = Math.min(width - radius, Math.max(radius, field.valueAsNumber));
  }
  clearRun();
};
form.oninput = clearRun;
arena.onclick = event => {
  const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(arena.getScreenCTM().inverse());
  clamp($('x'), point.x);
  clamp($('y'), point.y);
  clearRun();
};
$('resetRun').onclick = () => { form.reset(); clearRun(); };
form.onsubmit = async event => {
  event.preventDefault();
  if (phase === 'playing') return pause();
  if (phase === 'paused') return play();
  if (phase === 'loading') return;
  clearRun();
  state('loading', '计算中', '计算中…');
  const request = pending = new AbortController();
  const config = Object.fromEntries(['x', 'y', 'diameter', 'limit'].map(id => [id, $(id).valueAsNumber]));
  try {
    const response = await fetch('/api/m1', {
      method: 'POST', body: JSON.stringify(config), signal: request.signal,
      headers: {'Content-Type': 'application/json'}
    });
    if (!response.ok) throw Error(response.status === 422 ? '请检查目标坐标、直径和限速。' : '仿真计算失败，请重试。');
    const data = await response.json();
    if (request.signal.aborted) return;
    rows = data.samples;
    drawAxes();
    play();
  } catch (error) {
    if (request.signal.aborted) return;
    state('ready', '未完成', '重试');
    $('error').textContent = error instanceof TypeError ? '无法连接本地服务，请检查服务后重试。' : error.message;
  }
};
$('export').onclick = () => {
  const params = ['x','y','diameter','limit'].map(id => $(id).valueAsNumber);
  const csv = ['time_s,x_mm,y_mm,speed_mm_s,error_mm,target_x_mm,target_y_mm,diameter_mm,limit_mm_s',
    ...rows.slice(0, index + 1).map(row => [...row, ...params].join(','))];
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([csv.join('\r\n')], {type: 'text/csv'}));
  link.download = 'M1-simulation.csv';
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
};
clearRun();
import('./model.js').then(module => module.mountModel($('robot'))).catch(() => {
  $('robot').hidden = true;
  $('fallback').hidden = false;
  document.querySelector('.model .hint').textContent = '模型示意 · 需要 WebGL 2 才能交互';
  document.querySelectorAll('.model button').forEach(b => b.disabled = true);
});
