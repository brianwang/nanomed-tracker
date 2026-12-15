import * as camera from './vision.js';

const vision = location.pathname === '/vision';
if (vision) camera.setup();
const $ = id => document.getElementById(id);
const form = $('scene'), arena = $('arena'), timeline = $('timeline');
const start = [26, 72];
const labels = {arrived:'到达', collision:'碰撞', timeout:'超时', lost:'持续丢失', false_stop:'误停'};
const limits = {waypoints:8, obstacles:16};
let experiment, request, frame, started;

function svg(parent, tag, attrs, text) {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [k,v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (text !== undefined) node.textContent = text;
  parent.append(node);
  return node;
}

function coordinates(kind) {
  return Array.from($(kind).children, row => Array.from(row.querySelectorAll('input'), el => el.valueAsNumber));
}

function drawMap() {
  const radius = Math.min(8, Math.max(3, $('diameter').valueAsNumber / 2 || 5));
  const terrain = $('terrain'), markers = $('markers');
  terrain.replaceChildren();
  markers.replaceChildren();
  svg(terrain, 'rect', {x:radius,y:radius,width:160-2*radius,height:100-2*radius,fill:'none',stroke:'var(--grid)','stroke-width':.4});
  coordinates('obstacles').forEach(([cx,cy,r], i) => {
    if (![cx,cy,r].every(Number.isFinite) || r < 2 || r > 30) return;
    svg(terrain, 'circle', {cx,cy,r:r+radius,fill:'var(--grid)','fill-opacity':.22,stroke:'var(--muted)','stroke-width':.3,'stroke-dasharray':'1 1'});
    svg(terrain, 'circle', {cx,cy,r,fill:'url(#hatch)',stroke:'var(--muted)','stroke-width':.45});
    svg(terrain, 'text', {x:cx,y:cy+1,stroke:'var(--field)','stroke-width':1,'paint-order':'stroke'}, `B${i+1}`);
  });
  [start,...coordinates('waypoints')].forEach(([cx,cy], i) => {
    if (!Number.isFinite(cx+cy)) return;
    if (!i) svg(terrain, 'circle', {cx,cy,r:radius,fill:'var(--grid)','fill-opacity':.5,stroke:'var(--ink)','stroke-width':.3});
    svg(markers, 'circle', {cx,cy,r:2.7,fill:'var(--paper)',stroke:i?'var(--target)':'var(--ink)','stroke-width':.7});
    svg(markers, 'text', {x:cx,y:cy+1.1}, i || 'S');
  });
}

function editRows(kind, rows, focusIndex) {
  const group = $(kind), goal = kind === 'waypoints';
  group.replaceChildren();
  rows.forEach((values, i) => {
    const row = document.createElement('div');
    row.className = 'coords';
    const name = (goal ? '航点 ' : '障碍 ') + (i+1);
    const title = document.createElement('span');
    title.textContent = goal ? name : `B${i+1}`;
    row.append(title);
    values.forEach((value, j) => {
      const input = document.createElement('input');
      Object.assign(input, {type:'number',name:`${kind}-${i}-${j}`,required:true,
        min:j===2 ? 2 : 0,max:[160,100,30][j],step:.5,defaultValue:Number.isFinite(value) ? value : ''});
      input.setAttribute('aria-label', `${name} ${['X','Y','半径'][j]} (mm)`);
      row.append(input);
    });
    const remove = document.createElement('button');
    remove.type = 'button';
    remove.textContent = '×';
    remove.setAttribute('aria-label', `删除${name}`);
    remove.disabled = goal && rows.length === 1;
    remove.onclick = () => {
      const next = coordinates(kind);
      next.splice(i, 1);
      editRows(kind, next, Math.min(i,next.length-1));
      invalidate();
    };
    row.append(remove);
    group.append(row);
  });
  const add = $(goal ? 'addGoal' : 'addBlock');
  add.disabled = rows.length >= limits[kind];
  if (focusIndex !== undefined) (group.children[focusIndex]?.querySelector('input') || add).focus();
}

function add(kind, x, y, focus) {
  const rows = coordinates(kind);
  if (rows.length >= limits[kind]) {
    $('error').textContent = '最多可设置 8 个航点和 16 个障碍。';
    return;
  }
  if (kind === 'obstacles') {
    const r = Math.max(2, Math.min(8,x,160-x,y,100-y));
    rows.push([Math.max(r,Math.min(160-r,x)), Math.max(r,Math.min(100-r,y)), r]);
  } else {
    const r = $('diameter').valueAsNumber/2 || 5;
    rows.push([Math.max(r,Math.min(160-r,x)), Math.max(r,Math.min(100-r,y))]);
  }
  editRows(kind, rows, focus ? rows.length-1 : undefined);
  invalidate();
}

function locationOnMap(event) {
  const p = new DOMPoint(event.clientX,event.clientY).matrixTransform(arena.getScreenCTM().inverse());
  return [p.x,p.y].map(v => Math.round(v*2)/2);
}
arena.onpointermove = e => { $('cursor').textContent = `(${locationOnMap(e).join(', ')}) mm`; };
arena.onpointerleave = () => { $('cursor').textContent = '起点 (26, 72)'; };
arena.onclick = e => add(form.elements.mode.value, ...locationOnMap(e), false);
$('addGoal').onclick = () => add('waypoints', 140, 20, true);
$('addBlock').onclick = () => add('obstacles', 35, 20, true);
$('clear').onclick = () => { editRows('obstacles', []); invalidate(); };

function tableRow(body, values) {
  const row = body.insertRow();
  values.forEach(v => { row.insertCell().textContent = v; });
  return row;
}
function results() {
  if (vision) return camera.report(experiment,labels,tableRow);
  $('totals').replaceChildren();
  $('trials').replaceChildren();
  for (const controller of ['P','PID']) {
    const runs = experiment?.runs.filter(r => r.controller === controller) || [];
    const arrived = runs.filter(r => r.status === 'arrived');
    const mean = (rows, key) => rows.length ? (rows.reduce((sum,r) => sum + r[key],0)/rows.length).toFixed(3) : '—';
    const row = tableRow($('totals'), [controller, runs.length ? `${arrived.length} / ${runs.length}` : '—', mean(arrived,'time_s'), mean(runs,'rmse_mm')]);
    row.cells[0].className = controller.toLowerCase();
  }
  for (const r of experiment?.runs || []) {
    tableRow($('trials'), [r.seed,r.controller,labels[r.status],`${r.visited} / ${experiment.scene.waypoints.length}`,r.time_s.toFixed(3),r.rmse_mm.toFixed(3)]);
  }
}

function state(message, action) {
  $('state').textContent = message;
  $('start').textContent = action;
  $('start').setAttribute('aria-disabled',String(!!request));
}
function invalidate() {
  cancelAnimationFrame(frame);
  request?.abort();
  frame = request = experiment = null;
  timeline.disabled = $('round').disabled = $('download').disabled = true;
  timeline.max = timeline.value = $('round').value = '0';
  $('clock').textContent = '0.00 s';
  $('error').textContent = '';
  $('positions').textContent = '点击地图添加障碍或航点，也可直接运行示例。';
  $('tracks').replaceChildren();
  $('plan').removeAttribute('points');
  state('待运行',vision ? '运行视觉闭环' : '运行对比');
  drawMap();
  results();
}
function pair() {
  const index = Number($('round').value)*2;
  return experiment.runs.slice(index,index+2);
}
function display() {
  const index = timeline.valueAsNumber;
  $('clock').textContent = `${(index/60).toFixed(2)} s`;
  $('tracks').replaceChildren();
  $('positions').replaceChildren();
  for (const run of pair()) {
    const rows = run.samples.slice(0,index+1);
    const [,cx,cy,speed,error] = rows.at(-1);
    const p = run.controller === 'P';
    const stroke = p ? 'var(--series)' : 'var(--pid)';
    const line = svg($('tracks'), 'polyline', {points:rows.map(r => `${r[1]},${r[2]}`).join(' '),fill:'none',stroke,'stroke-width':.65,'stroke-dasharray':p?'none':'2 1.4'});
    const info = `${run.controller} · (${cx.toFixed(1)}, ${cy.toFixed(1)}) · ${speed.toFixed(1)} mm/s · 偏差 ${error.toFixed(2)} mm`;
    svg(line, 'title', {}, info);
    svg($('tracks'), 'circle', {cx,cy,r:experiment.scene.diameter/2,stroke,'stroke-width':.5,'stroke-dasharray':p?'none':'1 1',fill:stroke,'fill-opacity':.14});
    const label = document.createElement('span');
    label.className = run.controller.toLowerCase();
    label.textContent = `${info} · ${index >= run.samples.length-1 ? labels[run.status] : '行进中'}`;
    $('positions').append(label);
  }
  if (vision) camera.showFrame(experiment,index,svg);
}
function tick(now) {
  timeline.value = Math.floor((now-started)*60/1000);
  display();
  if (timeline.value === timeline.max) {
    frame = null;
    state('回放结束','重新回放');
  } else frame = requestAnimationFrame(tick);
}
function pause() {
  cancelAnimationFrame(frame);
  frame = null;
  state('已暂停','继续回放');
}
function play() {
  if (timeline.value === timeline.max) timeline.value = '0';
  started = performance.now() - timeline.valueAsNumber*1000/60;
  state('回放中','暂停回放');
  frame = requestAnimationFrame(tick);
}
function selectRound() {
  cancelAnimationFrame(frame);
  timeline.max = Math.max(...pair().map(r => r.samples.length-1));
  timeline.value = '0';
  display();
  if (document.hidden || matchMedia('(prefers-reduced-motion: reduce)').matches) pause();
  else play();
}
$('round').onchange = selectRound;
timeline.oninput = () => { pause(); display(); };
document.addEventListener('visibilitychange', () => { if (document.hidden && frame) pause(); });
form.addEventListener('invalid', e => {
  if ($('gains').contains(e.target)) $('gains').open = true;
  e.target.setAttribute('aria-invalid','true');
  if (!$('error').textContent) $('error').textContent = `请检查输入。${e.target.validationMessage}`;
}, true);
form.oninput = e => {
  if (e.target.type !== 'number') return;
  if (e.target.validity.valid) e.target.removeAttribute('aria-invalid');
  invalidate();
};
form.onsubmit = async e => {
  e.preventDefault();
  if (request) return;
  if (frame) return pause();
  if (experiment) return play();
  const scene = Object.fromEntries(Array.from(form.querySelectorAll('.fields input'), el => [el.name,el.valueAsNumber]));
  for (const kind of Object.keys(limits)) scene[kind] = coordinates(kind);
  const current = request = new AbortController();
  $('error').textContent = '';
  state('计算中','计算中…');
  try {
    const res = await fetch(form.action,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(scene),signal:current.signal});
    if (!res.ok && res.status !== 422) throw Error('计算失败，请重试。');
    const data = await res.json();
    if (current.signal.aborted) return;
    if (!res.ok) throw Error(typeof data.detail === 'string' ? data.detail : '请检查坐标和控制参数。');
    if (data.blocked_leg) throw Error(`第 ${data.blocked_leg} 段没有找到可行路线。请移动障碍、调整航点或减小球径。`);
    request = null;
    experiment = {scene,columns:['time_s','x_mm','y_mm','speed_mm_s','deviation_mm'],...data};
    $('plan').setAttribute('points',data.route.join(' '));
    timeline.disabled = $('round').disabled = $('download').disabled = false;
    results();
    selectRound();
  } catch (error) {
    if (current.signal.aborted) return;
    invalidate();
    state('未运行','重试');
    $('error').textContent = error instanceof TypeError ? '无法连接本地服务，请检查后重试。' : error.message;
    $('error').focus();
  }
};
$('download').onclick = () => {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([JSON.stringify(experiment)], {type:'application/json'}));
  a.download = `M1-${vision ? 'vision' : 'navigation'}-${experiment.scene.seed}.json`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href),1000);
};
function resetScene() {
  form.reset();
  form.querySelectorAll('[aria-invalid]').forEach(el => el.removeAttribute('aria-invalid'));
  editRows('waypoints', [[88,25],[137,71]]);
  editRows('obstacles', [[56,52,12],[115,46,11],[85,76,8]]);
  invalidate();
}
$('defaults').onclick = resetScene;
resetScene();
