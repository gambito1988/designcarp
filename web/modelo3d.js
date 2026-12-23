"use strict";
// Vista 3D (Fase 8, §12): dibuja con WebGL, sin librerías, los sólidos que arma el servidor
// (muebleia/modelo3d/ensamble.py) a partir del modelo paramétrico. Cada sólido es una pieza de la receta con
// sus medidas de corte. Ver docs/POC_3D.md para la comparación con Three.js y otras opciones.
const vista3d = { yaw: -0.65, pitch: 0.38, zoom: 1, explotar: 0, ocultos: new Set(), arrastre: null };
let visor3d = null; // { gl, canvas, ... } del canvas montado

const PALETA = [[0.86, 0.80, 0.68], [0.66, 0.76, 0.86], [0.80, 0.70, 0.84], [0.72, 0.84, 0.70], [0.90, 0.74, 0.62], [0.70, 0.82, 0.82]];
const SIN_MATERIAL = [0.78, 0.78, 0.78];

function colores3d(solidos) {
  const nombres = [...new Set(solidos.map((s) => s.material).filter(Boolean))].sort();
  return Object.fromEntries(nombres.map((n, i) => [n, PALETA[i % PALETA.length]]));
}

function vistaModelo3d(modelo) {
  if (!modelo) return `<p class="suave">Todavía no hay receta para armar el 3D.</p>`;
  const componentes = [...new Set(modelo.solidos.map((s) => s.componente))];
  const colores = colores3d(modelo.solidos);
  const hex = (c) => "#" + c.map((v) => Math.round(v * 255).toString(16).padStart(2, "0")).join("");
  return `<div class="linea herramientas">
      <span class="suave">Mirar:</span>${[["iso", "en perspectiva"], ["frente", "de frente"], ["lateral", "de costado"], ["planta", "desde arriba"]].map(([k, t]) => `<button type="button" class="chico" data-camara3d="${k}">${t}</button>`).join("")}
      <label>Explotar<input type="range" min="0" max="1" step="0.05" value="${vista3d.explotar}" data-explotar3d></label>
    </div>
    <div class="linea herramientas">${componentes.map((c) => `<label class="tilde"><input type="checkbox" data-ocultar3d="${esc(c)}" ${vista3d.ocultos.has(c) ? "" : "checked"}> ${esc(c)}</label>`).join("")}</div>
    <canvas id="visor3d" class="visor3d" aria-label="Modelo 3D del mueble"></canvas>
    <p class="suave">Arrastrá para girar, rueda para acercar. Tocá una pieza para elegirla.
      Colores: ${Object.entries(colores).map(([n, c]) => `<span class="muestra" style="background:${hex(c)}"></span> ${esc(n)}`).join(" · ") || ""}
      ${modelo.solidos.some((s) => !s.material) ? ` · <span class="muestra" style="background:${hex(SIN_MATERIAL)}"></span> sin material` : ""}</p>
    ${modelo.coherencia.length ? `<p class="aviso error"><strong>2D, 3D y despiece no coinciden:</strong><br>${modelo.coherencia.map(esc).join("<br>")}</p>`
      : `<p class="aviso ok">2D, 3D y despiece coinciden: ${modelo.solidos.length} piezas con sus medidas de corte.</p>`}
    ${modelo.sin_ubicar.length ? `<p class="suave">Sin lugar conocido en el modelo (se muestran al costado): ${modelo.sin_ubicar.map(esc).join(", ")}.</p>` : ""}
    ${modelo.solidos.some((s) => s.aproximado && !s.sin_ubicar) ? `<p class="suave">Estantes, divisiones y bandejas van en posición aproximada: el plano no la indica.</p>` : ""}`;
}

// --- matemática mínima (matrices 4×4 en columnas, como las usa WebGL) ---
function perspectiva(fov, aspecto, cerca, lejos) {
  const f = 1 / Math.tan(fov / 2), nf = 1 / (cerca - lejos);
  return [f / aspecto, 0, 0, 0, 0, f, 0, 0, 0, 0, (lejos + cerca) * nf, -1, 0, 0, 2 * lejos * cerca * nf, 0];
}
function mirar(ojo, centro, arriba) {
  const sub = (a, b) => a.map((v, i) => v - b[i]);
  const norm = (a) => { const l = Math.hypot(...a) || 1; return a.map((v) => v / l); };
  const cruz = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const z = norm(sub(ojo, centro)), x = norm(cruz(arriba, z)), y = cruz(z, x);
  const pt = (a) => -(a[0] * ojo[0] + a[1] * ojo[1] + a[2] * ojo[2]);
  return [x[0], y[0], z[0], 0, x[1], y[1], z[1], 0, x[2], y[2], z[2], 0, pt(x), pt(y), pt(z), 1];
}
function multiplicar(a, b) {
  const r = new Array(16).fill(0);
  for (let c = 0; c < 4; c++) for (let f = 0; f < 4; f++) for (let k = 0; k < 4; k++) r[c * 4 + f] += a[k * 4 + f] * b[c * 4 + k];
  return r;
}

const VERTICES3D = `attribute vec3 p; attribute vec3 n; uniform mat4 u_vp; uniform vec3 u_pos; uniform vec3 u_tam;
  varying vec3 v_n; void main() { v_n = n; gl_Position = u_vp * vec4(u_pos + p * u_tam, 1.0); }`;
const FRAGMENTOS3D = `precision mediump float; varying vec3 v_n; uniform vec3 u_color; uniform float u_plano;
  void main() {
    if (u_plano > 0.5) { gl_FragColor = vec4(u_color, 1.0); return; }
    vec3 n = normalize(v_n);
    float luz = 0.42 + 0.48 * max(dot(n, normalize(vec3(0.45, 0.8, 0.6))), 0.0) + 0.15 * max(dot(n, normalize(vec3(-0.6, 0.2, -0.4))), 0.0);
    gl_FragColor = vec4(u_color * luz, 1.0);
  }`;

function cubo() {
  // 6 caras de un cubo unitario [0,1]³ con su normal, y las 12 aristas
  const caras = [[[0, 0, 1], [[0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]]], [[0, 0, -1], [[1, 0, 0], [0, 0, 0], [0, 1, 0], [1, 1, 0]]],
    [[1, 0, 0], [[1, 0, 1], [1, 0, 0], [1, 1, 0], [1, 1, 1]]], [[-1, 0, 0], [[0, 0, 0], [0, 0, 1], [0, 1, 1], [0, 1, 0]]],
    [[0, 1, 0], [[0, 1, 1], [1, 1, 1], [1, 1, 0], [0, 1, 0]]], [[0, -1, 0], [[0, 0, 0], [1, 0, 0], [1, 0, 1], [0, 0, 1]]]];
  const tri = [];
  for (const [n, v] of caras) for (const i of [0, 1, 2, 0, 2, 3]) tri.push(...v[i], ...n);
  const lineas = [];
  const esquinas = [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]];
  for (const [a, b] of [[0, 1], [1, 2], [2, 3], [3, 0], [4, 5], [5, 6], [6, 7], [7, 4], [0, 4], [1, 5], [2, 6], [3, 7]])
    lineas.push(...esquinas[a], 0, 0, 1, ...esquinas[b], 0, 0, 1);
  return { tri: new Float32Array(tri), lineas: new Float32Array(lineas) };
}

function montar3d() {
  const canvas = document.getElementById("visor3d");
  const modelo = modeloActual3d();
  if (!canvas || !modelo) { visor3d = null; return; }
  const gl = canvas.getContext("webgl", { antialias: true, preserveDrawingBuffer: true });
  if (!gl) { canvas.outerHTML = `<p class="aviso">Esta computadora no permite dibujar en 3D (WebGL). Usá las vistas Frente, Planta y Lateral.</p>`; return; }
  const compilar = (tipo, fuente) => { const s = gl.createShader(tipo); gl.shaderSource(s, fuente); gl.compileShader(s); return s; };
  const prog = gl.createProgram();
  gl.attachShader(prog, compilar(gl.VERTEX_SHADER, VERTICES3D));
  gl.attachShader(prog, compilar(gl.FRAGMENT_SHADER, FRAGMENTOS3D));
  gl.linkProgram(prog);
  const { tri, lineas } = cubo();
  const buffer = (datos) => { const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, datos, gl.STATIC_DRAW); return b; };
  visor3d = { gl, canvas, prog, bTri: buffer(tri), bLin: buffer(lineas), u: {} };
  for (const n of ["u_vp", "u_pos", "u_tam", "u_color", "u_plano"]) visor3d.u[n] = gl.getUniformLocation(prog, n);
  visor3d.aP = gl.getAttribLocation(prog, "p");
  visor3d.aN = gl.getAttribLocation(prog, "n");
  canvas.addEventListener("pointerdown", (e) => { vista3d.arrastre = { x: e.clientX, y: e.clientY, movio: false }; canvas.setPointerCapture(e.pointerId); });
  canvas.addEventListener("pointermove", (e) => {
    const a = vista3d.arrastre;
    if (!a) return;
    const dx = e.clientX - a.x, dy = e.clientY - a.y;
    if (Math.abs(dx) + Math.abs(dy) > 3) a.movio = true;
    vista3d.yaw -= dx * 0.008; vista3d.pitch = Math.max(-1.5, Math.min(1.5, vista3d.pitch + dy * 0.008));
    a.x = e.clientX; a.y = e.clientY;
    pintar3d();
  });
  canvas.addEventListener("pointerup", (e) => {
    const a = vista3d.arrastre; vista3d.arrastre = null;
    if (a && !a.movio) elegir3d(e);
  });
  canvas.addEventListener("wheel", (e) => { e.preventDefault(); vista3d.zoom = Math.max(0.3, Math.min(4, vista3d.zoom * (e.deltaY > 0 ? 1.1 : 0.9))); pintar3d(); }, { passive: false });
  pintar3d();
}

function modeloActual3d() {
  if (typeof editorDatos === "undefined" || !editorDatos) return null;
  return (editorPrevia ? editorPrevia.modelo3d : editorDatos.modelo3d) || null;
}

function solidosVisibles(modelo) {
  const m = modelo.medidas, desplazar = Math.max(m.ancho, m.alto, m.profundidad, 1) * 0.35 * vista3d.explotar;
  return modelo.solidos.map((s, i) => ({ ...s, i })).filter((s) => !vista3d.ocultos.has(s.componente)).map((s) => ({
    ...s, wx: s.x + s.explosion[0] * desplazar, wy: s.y + s.explosion[1] * desplazar,
    // el eje z del modelo va de adelante hacia atrás; en WebGL el frente mira hacia +z
    wz: -(s.z + s.dz) - s.explosion[2] * desplazar,
  }));
}

function camara3d(modelo, aspecto) {
  const m = modelo.medidas, radio = Math.hypot(m.ancho, m.alto, m.profundidad) || 1000;
  const centro = [m.ancho / 2, m.alto / 2, -m.profundidad / 2], d = radio * (1.9 + 0.9 * vista3d.explotar) * vista3d.zoom;
  const ojo = [centro[0] + d * Math.cos(vista3d.pitch) * Math.sin(vista3d.yaw), centro[1] + d * Math.sin(vista3d.pitch),
    centro[2] + d * Math.cos(vista3d.pitch) * Math.cos(vista3d.yaw)];
  const arriba = Math.abs(vista3d.pitch) > 1.45 ? [0, 0, -1] : [0, 1, 0];
  return multiplicar(perspectiva(0.62, aspecto, d / 50, d * 10), mirar(ojo, centro, arriba));
}

function pintar3d(paraElegir = false) {
  const v = visor3d, modelo = modeloActual3d();
  if (!v || !modelo || !document.body.contains(v.canvas)) return;
  const { gl, canvas, u } = v, dpr = window.devicePixelRatio || 1;
  const ancho = Math.round(canvas.clientWidth * dpr), alto = Math.round(canvas.clientHeight * dpr);
  if (canvas.width !== ancho || canvas.height !== alto) { canvas.width = ancho; canvas.height = alto; }
  gl.viewport(0, 0, ancho, alto);
  gl.clearColor(paraElegir ? 0 : 0.97, paraElegir ? 0 : 0.975, paraElegir ? 0 : 0.98, 1);
  gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
  gl.enable(gl.DEPTH_TEST);
  gl.useProgram(v.prog);
  gl.uniformMatrix4fv(u.u_vp, false, new Float32Array(camara3d(modelo, ancho / Math.max(alto, 1))));
  const colores = colores3d(modelo.solidos);
  const elegidos = typeof editorSel !== "undefined" && editorSel && !editorSel.todos ? editorSel.codigos : [];
  const atributos = (b) => {
    gl.bindBuffer(gl.ARRAY_BUFFER, b);
    gl.enableVertexAttribArray(v.aP); gl.vertexAttribPointer(v.aP, 3, gl.FLOAT, false, 24, 0);
    gl.enableVertexAttribArray(v.aN); gl.vertexAttribPointer(v.aN, 3, gl.FLOAT, false, 24, 12);
  };
  const solidos = solidosVisibles(modelo);
  atributos(v.bTri);
  gl.enable(gl.POLYGON_OFFSET_FILL); gl.polygonOffset(1, 1);
  for (const s of solidos) {
    let color = colores[s.material] || SIN_MATERIAL;
    if (paraElegir) color = [((s.i + 1) & 255) / 255, (((s.i + 1) >> 8) & 255) / 255, 0];
    else if (elegidos.includes(s.codigo)) color = [0.86, 0.33, 0.25];
    else if (s.aproximado) color = color.map((c) => c * 0.85 + 0.15);
    gl.uniform3f(u.u_pos, s.wx, s.wy, s.wz); gl.uniform3f(u.u_tam, s.dx, s.dy, s.dz);
    gl.uniform3fv(u.u_color, color); gl.uniform1f(u.u_plano, paraElegir ? 1 : 0);
    gl.drawArrays(gl.TRIANGLES, 0, 36);
  }
  gl.disable(gl.POLYGON_OFFSET_FILL);
  if (paraElegir) return;
  atributos(v.bLin);
  gl.uniform1f(u.u_plano, 1);
  for (const s of solidos) {
    gl.uniform3f(u.u_pos, s.wx, s.wy, s.wz); gl.uniform3f(u.u_tam, s.dx, s.dy, s.dz);
    gl.uniform3fv(u.u_color, elegidos.includes(s.codigo) ? [0.55, 0.1, 0.05] : [0.25, 0.28, 0.32]);
    gl.drawArrays(gl.LINES, 0, 24);
  }
}

function elegir3d(e) {
  // se pinta cada pieza con un color que es su número y se lee el píxel tocado
  const v = visor3d, modelo = modeloActual3d();
  if (!v || !modelo) return;
  pintar3d(true);
  const r = v.canvas.getBoundingClientRect(), dpr = window.devicePixelRatio || 1;
  const px = new Uint8Array(4);
  v.gl.readPixels(Math.round((e.clientX - r.left) * dpr), Math.round((r.bottom - e.clientY) * dpr), 1, 1, v.gl.RGBA, v.gl.UNSIGNED_BYTE, px);
  pintar3d();
  const i = px[0] + (px[1] << 8) - 1;
  if (i >= 0 && modelo.solidos[i]) elegirPieza(modelo.solidos[i].codigo);
}

const CAMARAS3D = { iso: [-0.65, 0.38], frente: [0, 0], lateral: [Math.PI / 2, 0], planta: [0, 1.5] };

document.addEventListener("click", (e) => {
  const c = e.target.closest("button")?.dataset?.camara3d;
  if (!c) return;
  [vista3d.yaw, vista3d.pitch] = CAMARAS3D[c];
  pintar3d();
});
document.addEventListener("input", (e) => {
  if (e.target.dataset?.explotar3d === undefined) return;
  vista3d.explotar = Number(e.target.value);
  pintar3d();
});
document.addEventListener("change", (e) => {
  const c = e.target.dataset?.ocultar3d;
  if (!c) return;
  if (e.target.checked) vista3d.ocultos.delete(c); else vista3d.ocultos.add(c);
  pintar3d();
});
window.addEventListener("resize", () => pintar3d());

// después de cada redibujo de la pantalla, el canvas es nuevo: se vuelve a montar el visor
const dibujarSin3d = dibujar;
dibujar = function () { dibujarSin3d(); montar3d(); };
