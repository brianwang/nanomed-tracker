const $ = id => document.getElementById(id);
const coord = point => `(${point.map(v => v.toFixed(2)).join(', ')}) mm`;
const metric = value => value == null ? '—' : value.toFixed(3);

export function setup() {
  document.title = '视觉闭环 · NanoMed';
  document.querySelector('nav [aria-current]').removeAttribute('aria-current');
  document.querySelector('nav a[href="/vision"]').setAttribute('aria-current','page');
  document.querySelector('.eyebrow').textContent = 'M1 / VISUAL FEEDBACK';
  document.querySelector('h1').textContent = '视觉闭环导航';
  document.querySelector('.intro p').textContent = '虚拟相机 · OpenCV 识别 · PID 反馈';
  $('scene').action = '/api/vision';
  $('gains').querySelector('summary').textContent = 'PID 控制增益';
  document.querySelector('.editor').prepend($('cameraTemplate').content.cloneNode(true));
  document.querySelector('.monitor').replaceChildren($('visionReport').content.cloneNode(true));
  document.querySelector('.note').replaceChildren($('visionNotes').content.cloneNode(true));
  document.querySelector('.legend .p').textContent = '收到的位置 ✛';
  document.querySelector('.legend .pid').textContent = '真实轨迹';
  document.querySelector('label[for=round]').hidden = $('round').hidden = true;
}

export function report(experiment, labels, tableRow) {
  const run = experiment?.runs[0];
  $('stops').replaceChildren();
  $('standby').hidden = !!run;
  $('centroid').setAttribute('visibility','hidden');
  $('capture').removeAttribute('href');
  $('frameNumber').textContent = '等待采集';
  $('observation').textContent = '白色为球，十字为 OpenCV 识别中心。';
  $('identified').textContent = run ? `${run.detected} / ${run.frames.length}` : '—';
  $('received').textContent = run ? `${run.received} / ${run.frames.length}` : '—';
  $('opticalError').textContent = metric(run?.detection_rmse_mm);
  $('feedbackError').textContent = metric(run?.feedback_rmse_mm);
  $('nextMiss').disabled = !run || run.detected === run.frames.length;
  $('nextMiss').onclick = null;
  if (!run) {
    $('verdict').textContent = '单次 PID 仿真 · 仅根据收到的图像检测结果控制运动，真实坐标用于评分。';
    return;
  }
  const goals = experiment.scene.waypoints;
  $('verdict').textContent = `${labels[run.status]} · ${run.time_s.toFixed(2)} s · 声明停靠 ${run.declarations.length} 次，实际达标 ${run.visited} / ${goals.length} · 路径 RMSE ${metric(run.rmse_mm)} mm`;
  goals.forEach(([gx,gy],i) => {
    const row = run.samples[run.declarations[i]];
    if (!row) return tableRow($('stops'),[i+1,'—','—','—','未判定']);
    const [time,x,y,speed] = row;
    const distance = Math.hypot(x-gx,y-gy);
    tableRow($('stops'),[i+1,metric(time),metric(distance),metric(speed),run.stop_passed[i]?'达标':'误停']);
  });
  $('nextMiss').onclick = () => {
    const timeline = $('timeline');
    const missed = (f,i) => i > timeline.valueAsNumber && f.center === null;
    const next = run.frames.findIndex(missed);
    timeline.value = next < 0 ? run.frames.findIndex(f => f.center === null) : next;
    timeline.dispatchEvent(new Event('input'));
  };
}

export function showFrame(experiment, index, svg) {
  const frames = experiment.runs[0].frames;
  const {center, png, source} = frames[index];
  $('capture').setAttribute('href', `data:image/png;base64,${png}`);
  $('frameNumber').textContent = `帧 ${index} · ${center ? '已识别' : '漏检'}`;
  $('centroid').setAttribute('visibility',center ? 'visible' : 'hidden');
  if (center) $('centroid').setAttribute('transform',`translate(${2*center[0]+.5} ${2*center[1]+.5})`);
  $('observation').textContent = center ? `识别中心 ${coord(center)}` : '未找到唯一亮球，无检测坐标。';
  const feedback = document.createElement('span');
  feedback.className = 'p';
  if (source !== null) {
    const point = frames[source].center;
    feedback.textContent = `反馈来自帧 ${source} · ${coord(point)}`;
    // Keep all four arms visible around the numbered waypoint when centers coincide.
    svg($('tracks'), 'path', {d:'M-4.5 0H4.5 M0 -4.5V4.5', transform:`translate(${point.join(' ')})`,stroke:'var(--series)','stroke-width':.8});
  } else {
    feedback.textContent = index < experiment.scene.delay ? '等待首帧 · 零驱动' : '无有效反馈 · 零驱动';
  }
  $('positions').append(feedback);
}
