import * as THREE from './three/three.module.min.js';

export function mountModel(canvas) {
  const context = canvas.getContext('webgl2', {alpha: true, antialias: true});
  if (!context) throw new Error('WebGL 2 unavailable');
  const renderer = new THREE.WebGLRenderer({canvas, context, alpha: true});
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  const scene = new THREE.Scene();
  const camera = new THREE.OrthographicCamera(-3, 3, 3, -3, 0.1, 30);
  camera.position.z = 10;
  const assembly = new THREE.Group();
  scene.add(assembly, new THREE.HemisphereLight(0xeaffff, 0x65979c, 1.4));
  for (const [x, y, z, strength] of [[-4, 6, 5, 2.1], [3, 2, -3, 3], [4, -3, 2, 0.65]]) {
    const light = new THREE.DirectionalLight(0xffffff, strength);
    light.position.set(x, y, z);
    scene.add(light);
  }
  function material(color, shininess = 52) {
    return new THREE.MeshPhongMaterial({color, shininess, specular: 0x627e80});
  }
  function mesh(parent, shape, finish) {
    const part = new THREE.Mesh(shape, finish);
    parent.add(part);
    return part;
  }
  const teal = material(0x0c998a), inner = material(0x135e64), edge = material(0x92e9d7);
  inner.side = THREE.BackSide;
  const halves = [1, -1].map(sign => {
    const half = new THREE.Group();
    assembly.add(half);
    if (sign < 0) half.rotation.x = Math.PI;
    for (const [radius, finish] of [[1, teal], [0.82, inner]]) {
      mesh(half, new THREE.SphereGeometry(radius, 80, 40, 0, 2 * Math.PI, 0, Math.PI / 2), finish);
    }
    mesh(half, new THREE.RingGeometry(0.82, 1, 80), edge).rotation.x = Math.PI / 2;
    mesh(half, new THREE.TorusGeometry(0.997, 0.012, 10, 80), edge).rotation.x = Math.PI / 2;
    return half;
  });
  for (const [x, y, radius] of [[0, 0.62, 0.14], [0.31, 0.5, 0.085], [0.18, 0.31, 0.06]]) {
    const dot = mesh(halves[0], new THREE.SphereGeometry(radius, 32, 20), material(0xffffff));
    dot.position.set(x, y, Math.sqrt(1 - x*x - y*y));
    dot.lookAt(dot.position.clone().multiplyScalar(2));
    dot.scale.z = 0.12;
  }
  mesh(assembly, new THREE.SphereGeometry(0.81, 80, 48), material(0xe08b3e, 38));
  const axis = new THREE.Line(new THREE.BufferGeometry().setFromPoints([
    new THREE.Vector3(0, -1.5, 0), new THREE.Vector3(0, 1.5, 0)
  ]), new THREE.LineDashedMaterial({color: 0x95e4cd, dashSize: 0.07, gapSize: 0.06}));
  axis.computeLineDistances();
  assembly.add(axis);

  let exploded = true, zoom = 1;
  const draw = () => renderer.render(scene, camera);
  function frame() {
    const {clientWidth: w, clientHeight: h} = canvas;
    if (!w || !h) return;
    const scale = (exploded ? 2.76 : 1.38) / Math.min(w, h) / zoom;
    Object.assign(camera, {left: -w * scale, right: w * scale, top: h * scale, bottom: -h * scale});
    camera.updateProjectionMatrix();
    renderer.setSize(w, h, false);
    draw();
  }
  function reset() {
    zoom = 1;
    assembly.rotation.set(0.36, -0.32, -0.35, 'YXZ');
    frame();
  }
  function separate(value) {
    exploded = value;
    halves[0].position.y = value ? 1.46 : 0;
    halves[1].position.y = -halves[0].position.y;
    axis.visible = value;
    document.getElementById('split').setAttribute('aria-pressed', String(value));
    document.getElementById('solid').setAttribute('aria-pressed', String(!value));
    frame();
  }
  function magnify(factor) {
    zoom = Math.max(0.6, Math.min(2.5, zoom * factor));
    frame();
  }
  document.getElementById('split').onclick = () => separate(true);
  document.getElementById('solid').onclick = () => separate(false);
  document.getElementById('home').onclick = reset;
  document.getElementById('plus').onclick = () => magnify(1.12);
  document.getElementById('minus').onclick = () => magnify(1 / 1.12);
  canvas.onwheel = event => {
    if (event.ctrlKey) return;
    event.preventDefault();
    magnify(event.deltaY < 0 ? 1.1 : 1 / 1.1);
  };
  let lastX, lastY;
  canvas.onpointerdown = event => {
    canvas.setPointerCapture(event.pointerId);
    lastX = event.clientX;
    lastY = event.clientY;
  };
  canvas.onpointermove = event => {
    if (!canvas.hasPointerCapture(event.pointerId)) return;
    assembly.rotation.y += (event.clientX - lastX) / 85;
    assembly.rotation.x += (event.clientY - lastY) / 85;
    lastX = event.clientX;
    lastY = event.clientY;
    draw();
  };
  canvas.onkeydown = event => {
    switch (event.key) {
      case 'ArrowUp': assembly.rotation.x -= 0.15; break;
      case 'ArrowDown': assembly.rotation.x += 0.15; break;
      case 'ArrowLeft': assembly.rotation.y -= 0.15; break;
      case 'ArrowRight': assembly.rotation.y += 0.15; break;
      case '+': case '=': magnify(1.12); break;
      case '-': magnify(1 / 1.12); break;
      case 'Home': reset(); break;
      default: return;
    }
    event.preventDefault();
    draw();
  };
  new ResizeObserver(frame).observe(canvas);
  separate(true);
  reset();
}
