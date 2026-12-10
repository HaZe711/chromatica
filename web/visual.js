// Полноэкранная визуализация на WebGL2.
//
// Кадр: [частицы: обновление состояния → отрисовка точек в слой uParticles] →
// сцена (GLSL из web/scenes) рисует в HDR-буфер и видит свой прошлый кадр
// (uPrev) → bloom (dual-filter: даунсемпл с порогом, затем апсемпл с
// накоплением) → композит: тональная компрессия ACES, виньетка, дизеринг.

import { createPaletteUI } from "/static/palette-ui.js";
import { createImageScene } from "/static/image-scene.js";
import { createScreenUI, setRangeFill } from "/static/ui.js";

const SPECTRUM_BINS = 64;
const HISTORY_ROWS = 256;   // история спектра: строка на каждые 1/60 с, ~4.3 с
const HISTORY_RATE = 60;
const LUT_SIZE = 60;
const BLOOM_LEVELS = 6;
const DROPS = 12;  // сколько последних ударов знает сцена

const HASH = `
float hash12(vec2 p) {
  vec3 p3 = fract(vec3(p.xyx) * 0.1031);
  p3 += dot(p3, p3.yzx + 33.33);
  return fract((p3.x + p3.y) * p3.z);
}`;

const SCENE_PRELUDE = `#version 300 es
precision highp float;

uniform sampler2D uPrev;        // прошлый кадр сцены (HDR)
uniform sampler2D uSpectrum;    // мел-спектр 64×1, 0..1, от низких к высоким
uniform sampler2D uHistory;     // история спектра: 64 × ${HISTORY_ROWS} строк
uniform float uHistoryHead;     // строка с самым свежим спектром
uniform sampler2D uPaletteLut;  // градиент общей палитры (по кругу)
uniform vec3 uColors[6];        // опорные цвета палитры
uniform sampler2D uParticles;   // слой с частицами этого кадра (если они есть)
uniform sampler2D uState;       // состояние частиц (для updateParticle)
uniform sampler2D uFrame;       // в present(): кадр, только что посчитанный render()
uniform vec2 uResolution;
uniform float uTime;            // секунды
uniform float uMusicTime;       // «музыкальное время»: идёт быстрее, когда громче
uniform float uSceneTime;       // музыкальное время, накопленное со скоростью параметра speed
uniform float uDelta;
uniform float uBass, uMid, uHigh, uLevel;
uniform float uOnset, uKick;    // огибающие ударов: 1 в момент удара, затем затухают
uniform float uKickCount, uOnsetCount;
uniform float uEnergy, uPunch, uDensity, uBrightness;  // характер музыки за ~10 с
// Мелодия (обычно вокал): высота 0..1 на шкале E2..C6 (в паузах держится
// последняя), она же кадр назад — чтобы рисовать отрезок без разрывов,
// уверенность 0..1 и «звучит ли мелодия» 0..1 (сглажено).
uniform float uPitch, uPitchPrev, uPitchConf, uMelody;
// Фразы мелодии: номер текущей фразы (для hash), сколько секунд в ней уже
// спето и сколько секунд прошло с тех пор, как мелодия замолкла.
uniform float uVoiceSeed, uVoiceLength, uVoiceIdle;
// Гармония: корень аккорда по квинтовому кругу 0..1 (соседние аккорды — соседние
// цвета; сглажено по кругу), минорный ли он (0/1, сглажено), сколько раз
// сменился, мажорность звучания 0..1.
uniform float uChordHue, uChordMinor, uChordCount, uMood;
uniform float uBeatPhase;       // фаза доли 0..1 (плавная: между сообщениями часы идут по темпу)
uniform float uBarPhase;        // фаза такта 0..1 (4 доли)
uniform float uBeat;            // номер доли (для hash)
uniform float uBeatConf;        // уверенность в темпе и фазе 0..1; без неё помощники доли молчат
uniform float uPartCount;       // сколько раз сменилась часть трека
uniform float uPartAge;         // секунд с последней смены части (для плавных перестроек)
// Драматургия (сглажено, 0..1): нарастание, провал, дроп (гаснет за ~такт),
// громкость доли относительно обычной для трека.
uniform float uBuild, uBreakdown, uDrop, uIntensity;
// Последние удары (бочка и прочие атаки): x — номер (для hash), y — сколько
// секунд прошло, z — сила (бочка 1, остальные ~0.4), w — 1, если удар был.
#define DROPS ${DROPS}
uniform vec4 uDrops[DROPS];
// Для тех же ударов: в какой полосе спектра (0..1) был самый резкий рост и
// насколько резким он был (0..1) — «акцентность» удара в его диапазоне.
uniform float uDropBands[DROPS], uDropAccents[DROPS];

in vec2 vUv;
out vec4 outColor;

#define PI 3.14159265359
#define TAU 6.28318530718

float aspect() { return uResolution.x / uResolution.y; }
vec2 aspectPos(vec2 uv) { return (uv - 0.5) * vec2(aspect(), 1.0); }
vec2 posToUv(vec2 p) { return p / vec2(aspect(), 1.0) + 0.5; }
mat2 rot(float a) { float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }

// Коэффициент, заданный «на кадр при 60 fps», пересчитанный на реальный dt:
// без этого обратная связь на мониторе 144 Гц затухала бы в 2.4 раза быстрее.
float perFrame(float k) { return pow(k, uDelta * 60.0); }
float perFrameAmount(float x) { return x * uDelta * 60.0; }

// Цвет общей палитры: t по кругу, опорный цвет k стоит в t = k / 6.
vec3 pal(float t) { return texture(uPaletteLut, vec2(t + 0.5 / ${LUT_SIZE}.0, 0.5)).rgb; }

// Самый тёмный цвет палитры (приглушается, если вся палитра светлая — для глубины воды, неба и теней).
vec3 palDark() {
  vec3 best = uColors[0];
  float bestL = dot(best, vec3(0.2126, 0.7152, 0.0722));
  for (int i = 1; i < 6; i++) {
    float l = dot(uColors[i], vec3(0.2126, 0.7152, 0.0722));
    if (l < bestL) { bestL = l; best = uColors[i]; }
  }
  return best * min(1.0, 0.28 / max(bestL, 0.08));
}

// Самый яркий и выразительный акцент палитры (для бликов, каустики и искр).
vec3 palBright() {
  vec3 best = uColors[0];
  float bestS = -1.0;
  for (int i = 0; i < 6; i++) {
    vec3 c = uColors[i];
    float mx = max(c.r, max(c.g, c.b)), mn = min(c.r, min(c.g, c.b));
    float l = dot(c, vec3(0.2126, 0.7152, 0.0722));
    float score = l * 0.5 + (mx > 1e-4 ? (mx - mn) / mx : 0.0) * 0.5;
    if (score > bestS) { bestS = score; best = c; }
  }
  return best;
}

vec3 palette(float t, vec3 a, vec3 b, vec3 c, vec3 d) { return a + b * cos(TAU * (c * t + d)); }
vec3 rainbow(float t) { return palette(t, vec3(0.5), vec3(0.5), vec3(1.0), vec3(0.0, 0.33, 0.67)); }
${HASH}

float noise(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  vec2 u = f * f * (3.0 - 2.0 * f);
  return mix(mix(hash12(i), hash12(i + vec2(1, 0)), u.x),
             mix(hash12(i + vec2(0, 1)), hash12(i + vec2(1, 1)), u.x), u.y);
}

float fbm(vec2 p) {
  float v = 0.0, a = 0.5;
  mat2 m = mat2(1.6, 1.2, -1.2, 1.6);
  for (int i = 0; i < 5; i++) { v += a * noise(p); p = m * p; a *= 0.5; }
  return v / 0.96875;
}

float spectrum(float x) {
  return texture(uSpectrum, vec2(clamp(x, 0.0, 1.0) * (63.0 / 64.0) + 0.5 / 64.0, 0.5)).r;
}

// Спектр age секунд назад (до ~4 с).
float spectrumAt(float x, float age) {
  float row = uHistoryHead - age * ${HISTORY_RATE}.0;
  return texture(uHistory, vec2(clamp(x, 0.0, 1.0) * (63.0 / 64.0) + 0.5 / 64.0, (row + 0.5) / ${HISTORY_ROWS}.0)).r;
}

// ---------- доля, драматургия, дыхание (обоснование — docs/research) ----------
// Помощники доли предсказаны по часам, поэтому попадают в долю без задержки
// анализа и позволяют готовиться к удару. Все они умножены на beatDrive():
// пока темп не найден или пульс в музыке не бьёт, они молчат, и сцена
// держится на откликах uKick / uDrops.

// Насколько музыка «качает» долей 0..1: уверенность часов × как часто бьёт
// бочка (uPunch усреднён за секунды, поэтому не мигает). Спокойной плавной
// музыке рывки на долю не идут — там движение должно быть протяжным.
float beatDrive() { return uBeatConf * smoothstep(0.15, 0.6, uPunch); }
// Удар на долю: 1 ровно на доле, гаснет за ~четверть доли.
float beatImpact() { return exp(-uBeatPhase * 9.0) * beatDrive(); }
// То же на первую долю такта.
float barImpact() { return exp(-uBarPhase * 36.0) * beatDrive(); }
// Прыгающий мяч: 0 на доле, вершина посередине, быстрее всего у удара. Глаз
// считывает долю по такому движению почти как ухо, а по миганию — плохо.
float beatBounce() { float x = 2.0 * uBeatPhase - 1.0; return (1.0 - x * x) * beatDrive(); }
// Замах: 0 большую часть доли, растёт в последней четверти и сбрасывается на
// доле. Сцена «готовится» (сжимается, приглушается), удар её отпускает.
float anticipation() { return smoothstep(0.7, 1.0, uBeatPhase) * beatDrive(); }
// Сдерживание перед дропом 0..1. Нарастания детектор находит часто, поэтому
// реагировать мягко: сжатие и приглушение, а не рост, — чтобы дропу было куда раскрыться.
float holdBack() { return uBuild * (1.0 - uDrop); }
// Медленное дыхание -1..1, ~10 с на вдох и выдох (ритм покоя); в брейкдауне глубже.
float breath() { return sin(TAU * uTime / 10.0) * mix(0.35, 1.0, uBreakdown); }

float particleId(ivec2 cell) { return hash12(vec2(cell) + 0.5); }

// Своё состояние сцены между кадрами: что render положит сюда, то в следующем
// кадре придёт в texture(uPrev, uv).a (на экран альфа не попадает). Пример — ink.glsl.
float sceneState = 1.0;

#line 1
`;

// Необязательный второй проход: если в сцене есть `vec3 present(vec2 uv)`,
// render() считает только состояние (оно копится через uPrev), а на экран идёт
// present(), который читает это состояние из uFrame. Так затенение и прочая
// «подача» не копятся в обратной связи. Пример — ink.glsl.
const PRESENT_MAIN = `
void main() { outColor = vec4(max(present(vUv), 0.0), 1.0); }
`;

const SCENE_MAIN = `
void main() {
  vec3 color = max(render(vUv), 0.0);
  outColor = vec4(color, sceneState);
}
`;

const UPDATE_MAIN = `
void main() {
  ivec2 cell = ivec2(gl_FragCoord.xy);
  vec4 s = texelFetch(uState, cell, 0);
  vec2 pos = s.xy, vel = s.zw;
  updateParticle(pos, vel, particleId(cell));
  outColor = vec4(pos, vel);
}
`;

const PARTICLE_MAIN = `
in vec2 vPos;
in vec2 vVel;
in float vId;
void main() {
  vec2 d = gl_PointCoord * 2.0 - 1.0;
  float r2 = dot(d, d);
  if (r2 > 1.0) discard;
  vec4 c = particleColor(vPos, vVel, vId);
  outColor = vec4(c.rgb * c.a * exp(-r2 * 3.0), 1.0);
}
`;

const PARTICLE_VERTEX = `#version 300 es
precision highp float;
uniform sampler2D uState;
uniform vec2 uResolution;
uniform float uPointSize;
uniform float uStateWidth;
out vec2 vPos;
out vec2 vVel;
out float vId;
out vec2 vUv;
${HASH}
void main() {
  int width = int(uStateWidth);
  ivec2 cell = ivec2(gl_VertexID % width, gl_VertexID / width);
  vec4 s = texelFetch(uState, cell, 0);
  float aspect = uResolution.x / uResolution.y;
  vPos = s.xy;
  vVel = s.zw;
  vId = hash12(vec2(cell) + 0.5);
  vUv = s.xy / vec2(aspect, 1.0) + 0.5;
  gl_Position = vec4(s.x * 2.0 / aspect, s.y * 2.0, 0.0, 1.0);
  gl_PointSize = max(1.0, uPointSize * uResolution.y / 1080.0);
}`;

const VERTEX = `#version 300 es
out vec2 vUv;
void main() {
  vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
  vUv = p;
  gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}`;

const DOWNSAMPLE = `#version 300 es
precision highp float;
uniform sampler2D uSrc;
uniform vec2 uTexel;
uniform float uThreshold;  // < 0: без порога
in vec2 vUv;
out vec4 outColor;
vec3 tap(vec2 uv) {
  vec3 c = texture(uSrc, uv).rgb;
  if (uThreshold >= 0.0) {
    float l = max(c.r, max(c.g, c.b));
    c *= max(l - uThreshold, 0.0) / max(l, 1e-4);
  }
  return c;
}
void main() {
  vec2 h = uTexel * 0.5;
  vec3 sum = tap(vUv) * 4.0 + tap(vUv - h) + tap(vUv + h) + tap(vUv + vec2(h.x, -h.y)) + tap(vUv - vec2(h.x, -h.y));
  outColor = vec4(sum / 8.0, 1.0);
}`;

const UPSAMPLE = `#version 300 es
precision highp float;
uniform sampler2D uSrc;
uniform vec2 uTexel;
in vec2 vUv;
out vec4 outColor;
vec3 tap(vec2 o) { return texture(uSrc, vUv + o * uTexel).rgb; }
void main() {
  vec3 sum = tap(vec2(-1, 0)) + tap(vec2(1, 0)) + tap(vec2(0, -1)) + tap(vec2(0, 1))
           + 2.0 * (tap(vec2(-0.5, 0.5)) + tap(vec2(0.5, 0.5)) + tap(vec2(0.5, -0.5)) + tap(vec2(-0.5, -0.5)));
  outColor = vec4(sum / 12.0, 1.0);
}`;

const COMPOSITE = `#version 300 es
precision highp float;
uniform sampler2D uScene;
uniform sampler2D uBloom;
uniform vec2 uResolution;
uniform float uBloomStrength, uExposure, uKick, uTime;
uniform float uExact;  // 0 — киношная обработка (ACES + гамма), 1 — цвета сцены как есть
in vec2 vUv;
out vec4 outColor;
vec3 aces(vec3 x) { return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), 0.0, 1.0); }
float hash(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
void main() {
  vec2 d = vUv - 0.5;
  float ca = 0.006 * uKick * (1.0 - uExact);  // хроматическая аберрация на ударе
  vec3 col = vec3(texture(uScene, vUv - d * ca).r, texture(uScene, vUv).g, texture(uScene, vUv + d * ca).b);
  col += texture(uBloom, vUv).rgb * uBloomStrength * (1.0 - 0.7 * uExact);
  // Цвета палитры заданы в экранных значениях: в точном режиме выводим их без
  // тональной компрессии и повторной гаммы, иначе они выцветают.
  vec3 graded = pow(aces(col * uExposure), vec3(1.0 / 2.2));
  col = mix(graded, clamp(col, 0.0, 1.0), uExact);
  float vignette = smoothstep(1.25, 0.35, length(d * vec2(uResolution.x / uResolution.y, 1.0)));
  col *= mix(1.0, vignette, 0.45 * (1.0 - 0.8 * uExact));
  col += (hash(gl_FragCoord.xy + fract(uTime) * 100.0) - 0.5) / 255.0;
  outColor = vec4(col, 1.0);
}`;

// ---------- WebGL ----------

const canvas = document.getElementById("screen");
const gl = canvas.getContext("webgl2", { antialias: false, alpha: false, preserveDrawingBuffer: false });
if (!gl) throw new Error("WebGL2 недоступен");
const floatTargets = !!gl.getExtension("EXT_color_buffer_float");
gl.bindVertexArray(gl.createVertexArray());

function compile(type, source) {
  const shader = gl.createShader(type);
  gl.shaderSource(shader, source);
  gl.compileShader(shader);
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
    const log = gl.getShaderInfoLog(shader);
    gl.deleteShader(shader);
    throw new Error(log);
  }
  return shader;
}

const fullscreenVertex = compile(gl.VERTEX_SHADER, VERTEX);
const particleVertex = compile(gl.VERTEX_SHADER, PARTICLE_VERTEX);

function program(fragmentSource, vertexShader = fullscreenVertex) {
  const fragment = compile(gl.FRAGMENT_SHADER, fragmentSource);
  const prog = gl.createProgram();
  gl.attachShader(prog, vertexShader);
  gl.attachShader(prog, fragment);
  gl.linkProgram(prog);
  gl.deleteShader(fragment);
  if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog));
  return { prog, locations: new Map() };
}

// Сборка сцены в фоне: с KHR_parallel_shader_compile драйвер компилирует и
// линкует без блокировки, а мы лишь опрашиваем готовность, пока прежняя сцена
// продолжает рисоваться. Тяжёлые шейдеры (у «Орбиты» — секунды) иначе
// замораживали экран целиком. Без расширения ведёт себя как program().
const parallelCompile = gl.getExtension("KHR_parallel_shader_compile");

function programAsync(fragmentSource, vertexShader = fullscreenVertex) {
  const fragment = gl.createShader(gl.FRAGMENT_SHADER);
  gl.shaderSource(fragment, fragmentSource);
  gl.compileShader(fragment);
  const prog = gl.createProgram();
  gl.attachShader(prog, vertexShader);
  gl.attachShader(prog, fragment);
  gl.linkProgram(prog);
  const finish = () => {
    let error = null;
    if (!gl.getShaderParameter(fragment, gl.COMPILE_STATUS)) error = gl.getShaderInfoLog(fragment);
    else if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) error = gl.getProgramInfoLog(prog);
    gl.deleteShader(fragment);
    if (error) {
      gl.deleteProgram(prog);
      throw new Error(error);
    }
    return { prog, locations: new Map() };
  };
  if (!parallelCompile) return Promise.resolve().then(finish);
  return new Promise((resolve, reject) => {
    const poll = () => {
      if (!gl.getProgramParameter(prog, parallelCompile.COMPLETION_STATUS_KHR)) return setTimeout(poll, 16);
      try { resolve(finish()); } catch (error) { reject(error); }
    };
    poll();
  });
}

function deleteProgram(p) {
  if (p) gl.deleteProgram(p.prog);
}

function use(p, uniforms = {}, textures = {}) {
  gl.useProgram(p.prog);
  const loc = (name) => {
    if (!p.locations.has(name)) p.locations.set(name, gl.getUniformLocation(p.prog, name));
    return p.locations.get(name);
  };
  for (const [name, value] of Object.entries(uniforms)) {
    const l = loc(name);
    if (l === null) continue;
    if (typeof value === "number") gl.uniform1f(l, value);
    else if (value instanceof Float32Array) gl.uniform3fv(l, value);
    else if (value.vec4) gl.uniform4fv(l, value.vec4);
    else if (value.floats) gl.uniform1fv(l, value.floats);
    else gl.uniform2f(l, value[0], value[1]);
  }
  Object.entries(textures).forEach(([name, texture], unit) => {
    gl.activeTexture(gl.TEXTURE0 + unit);
    gl.bindTexture(gl.TEXTURE_2D, texture);
    gl.uniform1i(loc(name), unit);
  });
}

function texture2d({ width, height, internal, format, type, filter = gl.LINEAR, wrapS = gl.CLAMP_TO_EDGE, wrapT = gl.CLAMP_TO_EDGE, data = null }) {
  const tex = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, tex);
  gl.texImage2D(gl.TEXTURE_2D, 0, internal, width, height, 0, format, type, data);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, filter);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, filter);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, wrapS);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, wrapT);
  return tex;
}

function withFramebuffer(texture, width, height, clear = true) {
  const fbo = gl.createFramebuffer();
  gl.bindFramebuffer(gl.FRAMEBUFFER, fbo);
  gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, texture, 0);
  gl.clearColor(0, 0, 0, 1);
  if (clear) gl.clear(gl.COLOR_BUFFER_BIT);
  return { texture, fbo, width, height };
}

function createTarget(width, height) {
  const tex = floatTargets
    ? texture2d({ width, height, internal: gl.RGBA16F, format: gl.RGBA, type: gl.HALF_FLOAT })
    : texture2d({ width, height, internal: gl.RGBA8, format: gl.RGBA, type: gl.UNSIGNED_BYTE });
  return withFramebuffer(tex, width, height);
}

function createStateTarget(width, height, data) {
  const tex = texture2d({ width, height, internal: gl.RGBA32F, format: gl.RGBA, type: gl.FLOAT, filter: gl.NEAREST, data });
  // Это начальные позиции и скорости, а не пустой буфер изображения.
  return withFramebuffer(tex, width, height, false);
}

function destroyTarget(target) {
  gl.deleteTexture(target.texture);
  gl.deleteFramebuffer(target.fbo);
}

function bindTarget(target) {
  gl.bindFramebuffer(gl.FRAMEBUFFER, target ? target.fbo : null);
  gl.viewport(0, 0, target ? target.width : canvas.width, target ? target.height : canvas.height);
}

function draw(target) {
  bindTarget(target);
  gl.drawArrays(gl.TRIANGLES, 0, 3);
}

const post = {
  down: program(DOWNSAMPLE),
  up: program(UPSAMPLE),
  composite: program(COMPOSITE),
};

// R16F фильтруется линейно без расширений, а float-данные в него грузятся напрямую.
const spectrumTexture = texture2d({ width: SPECTRUM_BINS, height: 1, internal: gl.R16F, format: gl.RED, type: gl.FLOAT });
const historyTexture = texture2d({
  width: SPECTRUM_BINS, height: HISTORY_ROWS, internal: gl.R16F, format: gl.RED, type: gl.FLOAT,
  wrapT: gl.REPEAT, data: new Float32Array(SPECTRUM_BINS * HISTORY_ROWS),
});
const paletteTexture = texture2d({ width: LUT_SIZE, height: 1, internal: gl.RGBA16F, format: gl.RGBA, type: gl.FLOAT, wrapS: gl.REPEAT });
const blackTexture = texture2d({ width: 1, height: 1, internal: gl.RGBA8, format: gl.RGBA, type: gl.UNSIGNED_BYTE, data: new Uint8Array([0, 0, 0, 255]) });
const imageScene = createImageScene(gl, blackTexture);

let targets = null;  // { scene: [A, B], particles, present, mips: [...] }

// ---------- режим ТВ / качество рендера ----------

const URL_PARAMS = new URLSearchParams(location.search);
const TV_URL_MODE = URL_PARAMS.get("tv") === "1" || URL_PARAMS.get("kiosk") === "1";
const QUALITY_MODES = ["auto", "high", "medium", "low"];
const AUTO_STEPS = [1.0, 0.78, 0.62, 0.50];

function readInitialQuality() {
  const fromUrl = URL_PARAMS.get("quality");
  if (fromUrl && QUALITY_MODES.includes(fromUrl)) return fromUrl;
  try {
    const saved = localStorage.getItem("chromatica.quality");
    if (saved && QUALITY_MODES.includes(saved)) return saved;
  } catch {}
  return TV_URL_MODE ? "auto" : "high";
}

let qualityMode = readInitialQuality();
let autoStepIndex = TV_URL_MODE ? 1 : 0;  // в ?tv=1 стартуем с комфортного 0.78×
const customScale = (() => {
  const s = parseFloat(URL_PARAMS.get("scale") || "");
  return Number.isFinite(s) ? Math.min(Math.max(s, 0.35), 1.0) : null;
})();

function effectiveScale() {
  if (customScale !== null) return customScale;
  if (qualityMode === "high") return 1.0;
  if (qualityMode === "medium") return 0.72;
  if (qualityMode === "low") return 0.50;
  return AUTO_STEPS[autoStepIndex];
}

function effectiveBloomLevels() {
  const s = effectiveScale();
  if (s <= 0.52) return 3;
  if (s <= 0.76) return 4;
  return BLOOM_LEVELS;
}

function setQualityMode(mode) {
  if (!QUALITY_MODES.includes(mode)) return;
  qualityMode = mode;
  if (mode === "auto") autoStepIndex = TV_URL_MODE ? 1 : 0;
  try { localStorage.setItem("chromatica.quality", mode); } catch {}
  resize();
  screenUI?.setQualityMode?.(qualityMode, effectiveScale());
}

let wakeLock = null;
async function syncWakeLock(active) {
  if (!("wakeLock" in navigator)) return;
  try {
    if (active && !wakeLock && document.visibilityState === "visible") {
      wakeLock = await navigator.wakeLock.request("screen");
      wakeLock.addEventListener("release", () => { wakeLock = null; });
    } else if (!active && wakeLock) {
      await wakeLock.release();
      wakeLock = null;
    }
  } catch {}
}
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && hudDisabled) syncWakeLock(true);
});

function resize() {
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const scale = effectiveScale();
  const width = Math.max(1, Math.round(canvas.clientWidth * dpr * scale));
  const height = Math.max(1, Math.round(canvas.clientHeight * dpr * scale));
  const bloomCount = effectiveBloomLevels();
  if (targets && canvas.width === width && canvas.height === height && targets.mips.length === bloomCount) return;
  canvas.width = width;
  canvas.height = height;
  if (targets) [...targets.scene, targets.particles, targets.present, ...targets.mips].forEach(destroyTarget);
  const mips = [];
  for (let i = 1; i <= bloomCount; i++) {
    mips.push(createTarget(Math.max(1, width >> i), Math.max(1, height >> i)));
  }
  targets = {
    scene: [createTarget(width, height), createTarget(width, height)],
    particles: createTarget(width, height),
    present: createTarget(width, height),
    mips,
  };
  screenUI?.setQualityMode?.(qualityMode, scale);
}

function clearScene() {
  for (const t of targets.scene) {
    bindTarget(t);
    gl.clear(gl.COLOR_BUFFER_BIT);
  }
}

// ---------- палитра ----------

const palette = { colors: new Float32Array(18) };

function setPalette(lut, colors) {
  const data = new Float32Array(LUT_SIZE * 4);
  for (let i = 0; i < LUT_SIZE; i++) {
    const c = lut[Math.floor(i * lut.length / LUT_SIZE)];
    data.set([c[0], c[1], c[2], 1], i * 4);
  }
  gl.bindTexture(gl.TEXTURE_2D, paletteTexture);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA16F, LUT_SIZE, 1, 0, gl.RGBA, gl.FLOAT, data);
  palette.colors = new Float32Array(colors.flat());
  screenUI?.setLivePalette(colors);
}

let screenUI = null;

// Пока ядро не прислало палитру — радуга.
(() => {
  const hue = (h) => [0, 2 / 3, 1 / 3].map((o) => 0.5 + 0.5 * Math.cos(2 * Math.PI * (h + o)));
  const lut = Array.from({ length: LUT_SIZE }, (_, i) => hue(i / LUT_SIZE));
  setPalette(lut, Array.from({ length: 6 }, (_, k) => hue(k / 6)));
})();

// ---------- звук ----------

const KEYS = ["bass", "mid", "high", "level", "onset", "kick"];
const MOOD = ["energy", "punch", "density", "brightness"];
const audio = {
  target: Object.fromEntries([...KEYS, ...MOOD].map((k) => [k, 0])),
  value: Object.fromEntries([...KEYS, ...MOOD].map((k) => [k, 0])),
  spectrumTarget: new Float32Array(SPECTRUM_BINS),
  spectrum: new Float32Array(SPECTRUM_BINS),
  kickCount: 0,
  onsetCount: 0,
  connected: false,
};

// Музыкальные признаки посложнее громкостей: мелодия, гармония, части, удары.
const NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
const music = {
  pitch: 0.5, pitchTarget: 0.5, pitchPrev: 0.5,
  conf: 0, confTarget: 0, melody: 0, melodyTarget: 0,
  voiceSeed: 0, voiceLength: 0, voiceIdle: 10,
  chordHue: 0, chordHueTarget: 0, minor: 0, minorTarget: 0, chord: "", chordCount: 0,
  mood: 0.5, moodTarget: 0.5,
  phase: 0, partStart: -1, partCount: 0, partTime: -1e6,
  // Часы: сервер присылает долю и темп, а между сообщениями (и с учётом
  // задержки анализа) доля идёт сама — так фаза плавная и её можно упреждать.
  beatPos: 0, beatTarget: 0, beatAt: 0, bpm: 0, beatConf: 0, beatConfTarget: 0, barOffset: 0,
  build: 0, buildTarget: 0, breakdown: 0, breakdownTarget: 0,
  drop: 0, dropTarget: 0, intensity: 0, intensityTarget: 0,
  drops: [],  // { seed, time, strength, band, accent }, новые в конце
  prevSpectrum: new Float32Array(SPECTRUM_BINS),
  dropSeed: 0,
};

function readMusic(f) {
  const p = f.pitch;
  if (p) {
    if (p.hz > 0 && p.confidence > 0.1) music.pitchTarget = p.height;
    music.confTarget = p.confidence;
    music.melodyTarget = p.melody;
  }
  const h = f.harmony;
  if (h) {
    if (h.chord && h.chord !== music.chord) {
      const minor = h.chord.endsWith("m");
      const root = NOTE_NAMES.indexOf(minor ? h.chord.slice(0, -1) : h.chord);
      if (root >= 0) {
        music.chord = h.chord;
        music.chordHueTarget = ((root * 7) % 12) / 12;
        music.minorTarget = minor ? 1 : 0;
        music.chordCount++;
      }
    }
    music.moodTarget = h.mood ?? 0.5;
  }
  const dyn = f.dynamics;
  if (dyn) {
    music.buildTarget = dyn.build ?? 0;
    music.breakdownTarget = dyn.breakdown ?? 0;
    music.dropTarget = dyn.drop ?? 0;
    music.intensityTarget = dyn.intensity ?? 0;
  }
  const c = f.clock;
  if (c) {
    const pos = (c.beat ?? 0) + (c.phase ?? 0);
    music.beatTarget = pos;
    music.beatAt = performance.now() / 1000;
    music.bpm = c.bpm ?? 0;
    music.beatConfTarget = music.bpm > 0 ? (c.confidence ?? 0) : 0;
    music.barOffset = (((c.bar_beat ?? 0) - (c.beat ?? 0)) % 4 + 4) % 4;
    if (c.part_start >= 0 && c.part_start !== music.partStart) {
      if (music.partStart >= 0) { music.partCount++; music.partTime = performance.now() / 1000; }
      music.partStart = c.part_start;
    }
  }
  const now = performance.now() / 1000;
  // Где удар: полоса с самым резким ростом спектра с прошлого кадра.
  let band = 0, accent = 0;
  for (let i = 0; i < SPECTRUM_BINS; i++) {
    const rise = (f.spectrum[i] ?? 0) - music.prevSpectrum[i];
    if (rise > accent) { accent = rise; band = (i + 0.5) / SPECTRUM_BINS; }
  }
  for (let i = 0; i < SPECTRUM_BINS; i++) music.prevSpectrum[i] = f.spectrum[i] ?? 0;
  const addDrop = (strength) => {
    music.drops.push({ seed: ++music.dropSeed, time: now, strength, band, accent: Math.min(1, accent * 2.5) });
    if (music.drops.length > DROPS) music.drops.shift();
  };
  if (f.kick_count > audio.kickCount) addDrop(1);
  else if (f.onset_count > audio.onsetCount) addDrop(0.4);
}

function smoothMusic(dt) {
  const k = (tau) => 1 - Math.exp(-dt / tau);
  music.pitchPrev = music.pitch;
  music.pitch += (music.pitchTarget - music.pitch) * k(0.04);
  music.conf += (music.confTarget - music.conf) * k(0.08);
  music.melody += (music.melodyTarget - music.melody) * k(0.15);
  // Фраза: мелодия звучит — копим длину; пауза дольше 0.6 с — следующая фраза.
  const singing = music.melody * Math.min(1, music.conf * 2);
  if (singing > 0.3) {
    if (music.voiceIdle > 0.6) { music.voiceSeed++; music.voiceLength = 0; }
    music.voiceIdle = 0;
    music.voiceLength += dt * singing;
  } else {
    music.voiceIdle += dt;
  }
  // Цвет аккорда идёт к новому по кратчайшей дуге круга.
  let d = music.chordHueTarget - music.chordHue;
  d -= Math.round(d);
  music.chordHue = (music.chordHue + d * k(0.35) + 1) % 1;
  music.minor += (music.minorTarget - music.minor) * k(0.35);
  music.mood += (music.moodTarget - music.mood) * k(1.0);
  music.build += (music.buildTarget - music.build) * k(0.3);
  music.breakdown += (music.breakdownTarget - music.breakdown) * k(0.3);
  // Дроп — вспышка: вверх мгновенно, вниз плавно (огибающая уже гаснет за такт).
  music.drop = Math.max(music.dropTarget, music.drop + (music.dropTarget - music.drop) * k(0.15));
  music.intensity += (music.intensityTarget - music.intensity) * k(0.2);
  tickBeatClock(dt);
}

// Задержка от звука до кадра, которую упреждают часы (захват + анализ + доставка).
const BEAT_LEAD = 0.04;

function tickBeatClock(dt) {
  const rate = music.bpm / 60;
  music.beatConf += (music.beatConfTarget - music.beatConf) * (1 - Math.exp(-dt / 0.5));
  if (rate <= 0) return;
  // Где доля сейчас по последнему сообщению, с упреждением задержки.
  const target = music.beatTarget + (performance.now() / 1000 - music.beatAt + BEAT_LEAD) * rate;
  const error = target - music.beatPos;
  if (Math.abs(error) > 0.5) {
    music.beatPos = target;  // сбой или новый трек — прыгаем сразу
  } else {
    // Подтягиваемся мягко и не идём назад: фаза должна течь вперёд.
    music.beatPos += Math.max(0, dt * rate + error * Math.min(1, dt * 4));
  }
  music.phase = music.beatPos - Math.floor(music.beatPos);
}

function dropUniforms() {
  const now = performance.now() / 1000;
  const data = new Float32Array(DROPS * 4), bands = new Float32Array(DROPS), accents = new Float32Array(DROPS);
  music.drops.forEach((d, i) => {
    data.set([d.seed, now - d.time, d.strength, 1], i * 4);
    bands[i] = d.band;
    accents[i] = d.accent;
  });
  return { uDrops: { vec4: data }, uDropBands: { floats: bands }, uDropAccents: { floats: accents } };
}

let socket = null;

function send(message) {
  if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify(message));
}

function connect() {
  socket = new WebSocket(`ws://${location.host}/ws`);
  socket.onopen = () => {
    audio.connected = true;
    reportScenePalette();
  };
  socket.onclose = () => { audio.connected = false; setTimeout(connect, 1000); };
  socket.onmessage = (event) => {
    const message = JSON.parse(event.data);
    if (message.type === "hello") return screenUI.setHello(message);
    if (message.type === "clients") return screenUI.setClients?.(message.count);
    if (message.type === "scene_params_all") return applyAllRemoteParams(message.scenes);
    if (message.type === "scene_params") return applyRemoteParams(message);
    if (message.type === "palette") setPalette(message.lut, message.colors);
    if (message.type === "palette_state") screenUI.setPaletteState(message);
    if (message.type === "taste_feedback") return screenUI.showTasteFeedback?.(message);
    if (paletteUI.handle(message)) return;
    if (message.type === "screen") {
      screenUI.setScreenState(message);
      return followScreen(message.current);
    }
    if (message.type !== "frame") return;
    const f = message.features;
    for (const k of [...KEYS, ...MOOD]) audio.target[k] = f[k] ?? 0;
    audio.spectrumTarget.set(f.spectrum.slice(0, SPECTRUM_BINS));
    readMusic(f);  // до обновления счётчиков: по их росту видно новые удары
    audio.kickCount = f.kick_count;
    audio.onsetCount = f.onset_count;
  };
}

// Признаки приходят 60 раз в секунду, а монитор может рисовать чаще:
// плавно подтягиваемся к последним значениям, чтобы не было ступенек.
function smoothAudio(dt) {
  const a = 1 - Math.exp(-dt / 0.012);
  for (const k of [...KEYS, ...MOOD]) audio.value[k] += (audio.target[k] - audio.value[k]) * a;
  for (let i = 0; i < SPECTRUM_BINS; i++) {
    audio.spectrum[i] += (audio.spectrumTarget[i] - audio.spectrum[i]) * a;
  }
}

// cpu — копия текстуры истории для расчётов в JS (энергия акцентов «Изображения»).
const history = { head: 0, carry: 0, cpu: new Float32Array(SPECTRUM_BINS * HISTORY_ROWS) };

function pushHistory(dt) {
  history.carry += dt * HISTORY_RATE;
  const rows = Math.min(Math.floor(history.carry), HISTORY_ROWS);
  history.carry -= Math.floor(history.carry);
  gl.bindTexture(gl.TEXTURE_2D, historyTexture);
  for (let i = 0; i < rows; i++) {
    history.head = (history.head + 1) % HISTORY_ROWS;
    history.cpu.set(audio.spectrum, history.head * SPECTRUM_BINS);
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, history.head, SPECTRUM_BINS, 1, gl.RED, gl.FLOAT, audio.spectrum);
  }
}

// То же, что spectrumAt в шейдере: линейно между полосами и между строками истории.
function historyAt(x, age) {
  const bin = Math.min(Math.max(x, 0), 1) * (SPECTRUM_BINS - 1);
  const b0 = Math.floor(bin), b1 = Math.min(b0 + 1, SPECTRUM_BINS - 1), fb = bin - b0;
  const row = history.head - age * HISTORY_RATE;
  const r0 = Math.floor(row), fr = row - r0;
  const at = (r, b) => history.cpu[(((r % HISTORY_ROWS) + HISTORY_ROWS) % HISTORY_ROWS) * SPECTRUM_BINS + b];
  const lo = at(r0, b0) + (at(r0, b1) - at(r0, b0)) * fb;
  const hi = at(r0 + 1, b0) + (at(r0 + 1, b1) - at(r0 + 1, b0)) * fb;
  return lo + (hi - lo) * fr;
}

function imageSound() {
  const now = performance.now() / 1000;
  return { spectrumAt: historyAt, drops: music.drops.map(d => ({ seed: d.seed, age: now - d.time, strength: d.strength })) };
}

// ---------- сцены ----------

const ui = {
  hud: document.getElementById("hud"),
  title: document.getElementById("scene-title"),
  stats: document.getElementById("stats"),
  error: document.getElementById("error"),
  params: document.getElementById("params"),
};

const paletteUI = createPaletteUI(document.getElementById("palette"), send);
screenUI = createScreenUI({
  send,
  paletteUI,
  onSelectScene: (name) => {
    const index = scenes.list.findIndex((s) => s.name === name);
    if (index >= 0) loadScene(index);
  },
  onStepScene: (delta) => loadScene(scenes.index + delta),
  onToggleFullscreen: () => toggleFullscreen(),
  onResetParams: () => resetCurrentParams(),
  onQualityMode: (mode) => setQualityMode(mode),
  onToggleCleanMode: (enabled) => setCleanMode(enabled),
});

const scenes = { list: [], index: 0, current: null };

function parseMeta(source) {
  const meta = { bloom: 0.8, threshold: 0.5, exposure: 1.0, particles: 65536, particle_size: 2.0, palette: "Радуга" };
  const keys = "title|palette|bloom|threshold|exposure|particles|particle_size|exact|chromatic";
  for (const [, key, value] of source.matchAll(new RegExp(`^\\/\\/\\s*(${keys})\\s*:\\s*(.+)$`, "gm"))) {
    if (key === "title" || key === "palette") meta[key] = value.trim();
    else if (Number.isFinite(parseFloat(value))) meta[key] = parseFloat(value);
  }
  return meta;
}

// Параметры сцены: `// param: имя = 1.0 [0, 2] Подпись auto=energy:0.5..1.5`
// → uniform float имя, ползунок и (если есть auto=) режим «авто» от характера музыки.
const NUM = "-?\\d*\\.?\\d+";
const PARAM_RE = new RegExp(
  `^\\/\\/\\s*param\\s*:\\s*([A-Za-z_]\\w*)\\s*=\\s*(${NUM})\\s*\\[\\s*(${NUM})\\s*,\\s*(${NUM})\\s*\\]\\s*(.*?)` +
  `\\s*(?:auto=(-?)(\\w+)(?::(${NUM})\\.\\.(${NUM}))?)?\\s*$`, "gm");

function parseParams(source) {
  return [...source.matchAll(PARAM_RE)].map(([, name, value, min, max, label, invert, source_, from, to]) => {
    const param = { name, value: +value, min: +min, max: +max, label: label.trim() || name };
    if (source_) {
      param.auto = { source: source_, invert: invert === "-", from: from !== undefined ? +from : +min, to: to !== undefined ? +to : +max };
    }
    return param;
  });
}

const paramsKey = (scene) => `chromatica.params.${scene}`;

const remoteParams = new Map();

function loadParamState(scene) {
  let local = { values: {}, auto: {} };
  try {
    const saved = JSON.parse(localStorage.getItem(paramsKey(scene)) || "{}");
    local = saved.values ? saved : { values: saved, auto: {} };  // старый формат: просто значения
  } catch {}
  const remote = remoteParams.get(scene);
  if (!remote) return local;
  return {
    values: { ...local.values, ...(remote.values || {}) },
    auto: { ...local.auto, ...(remote.auto || {}) },
  };
}

function saveParamState(scene) {
  try {
    localStorage.setItem(paramsKey(scene.name), JSON.stringify({ values: scene.values, auto: scene.auto }));
  } catch {}
}

let paramSyncTimer = 0;
function publishParamState(scene, immediate = false) {
  const push = () => send({ type: "scene_params", scene: scene.name, values: scene.values, auto: scene.auto });
  clearTimeout(paramSyncTimer);
  if (immediate) push();
  else paramSyncTimer = setTimeout(push, 40);
}

function applyAllRemoteParams(map) {
  if (!map || typeof map !== "object") return;
  for (const [name, entry] of Object.entries(map)) {
    remoteParams.set(name, { values: entry?.values || {}, auto: entry?.auto || {} });
  }
  if (scenes.current && remoteParams.has(scenes.current.name)) {
    applyRemoteParams({ scene: scenes.current.name, ...remoteParams.get(scenes.current.name) });
  }
}

function applyRemoteParams(msg) {
  const name = msg?.scene;
  if (!name) return;
  if (msg.reset) remoteParams.delete(name);
  else remoteParams.set(name, { values: msg.values || {}, auto: msg.auto || {} });
  const scene = scenes.current;
  if (!scene || scene.name !== name) return;
  for (const p of scene.params) {
    if (msg.reset) {
      scene.values[p.name] = p.value;
      if (p.auto) scene.auto[p.name] = false;
    } else {
      if (msg.values && Number.isFinite(msg.values[p.name])) {
        scene.values[p.name] = Math.min(Math.max(msg.values[p.name], p.min), p.max);
      }
      if (msg.auto && p.auto && typeof msg.auto[p.name] === "boolean") {
        scene.auto[p.name] = msg.auto[p.name];
      }
    }
  }
  saveParamState(scene);
  for (const row of ui.params.children) {
    const pName = row.dataset.name;
    const input = row.querySelector("input");
    if (input && document.activeElement !== input && Number.isFinite(scene.values[pName])) {
      input.value = scene.values[pName];
      row.querySelector(".value").textContent = scene.values[pName].toFixed(2);
      setRangeFill(input);
    }
  }
  syncAutoControls();
}

function autoValue(param) {
  const { source, invert, from, to } = param.auto;
  let x = audio.value[source] ?? 0;
  if (invert) x = 1 - x;
  return from + (to - from) * Math.min(Math.max(x, 0), 1);
}

async function fetchScene(name) {
  const response = await fetch(`/static/scenes/${name}.glsl?t=${Date.now()}`, { cache: "no-store" });
  if (!response.ok) throw new Error(`${name}.glsl: HTTP ${response.status}`);
  return response.text();
}

function showError(text) {
  ui.error.hidden = !text;
  ui.error.textContent = text || "";
  if (text) showHud();
}

function reportScenePalette() {
  if (scenes.current && scenes.current.name !== "image") {
    send({ type: "scene_palette", name: scenes.current.meta.palette, scene: scenes.current.name });
  }
}

function buildParticles(meta, update, drawProgram, previous) {
  const width = Math.max(1, Math.round(Math.sqrt(meta.particles)));
  // Состояние сохраняется при живой правке, если число частиц не поменялось.
  if (previous?.particles?.width === width) {
    const { state } = previous.particles;
    previous.particles.state = null;
    return { update, draw: drawProgram, width, state };
  }
  const aspect = canvas.width / canvas.height || 16 / 9;
  const data = new Float32Array(width * width * 4);
  for (let i = 0; i < width * width; i++) {
    data[i * 4] = (Math.random() - 0.5) * aspect * 0.8;
    data[i * 4 + 1] = (Math.random() - 0.5) * 0.8;
  }
  return { update, draw: drawProgram, width, state: [createStateTarget(width, width, data), createStateTarget(width, width, data)] };
}

function destroyScene(scene) {
  if (!scene) return;
  deleteProgram(scene.program);
  deleteProgram(scene.present);
  if (scene.particles) {
    deleteProgram(scene.particles.update);
    deleteProgram(scene.particles.draw);
    scene.particles.state?.forEach(destroyTarget);
  }
}

// Номер последней запрошенной сборки: если пока шейдер компилировался,
// попросили другую сцену, устаревший результат молча выбрасывается.
let buildToken = 0;
let buildsInFlight = 0;
let loadRequest = 0;

// Возвращает true, если сцена собрана и стала текущей, false — если сборку
// обогнала более новая. Ошибку компиляции бросает только для актуальной.
async function buildScene(name, source) {
  const token = ++buildToken;
  const params = parseParams(source);
  const declarations = params.map((p) => `uniform float ${p.name};`).join("\n");
  const prelude = SCENE_PRELUDE.replace("#line 1", `${declarations}\n#line 1`);
  const meta = parseMeta(source);
  const hasParticles = /\bvoid\s+updateParticle\s*\(/.test(source);
  // Все программы сцены компилируются одновременно.
  const jobs = [
    programAsync(prelude + source + SCENE_MAIN),
    /\bvec3\s+present\s*\(/.test(source) ? programAsync(prelude + source + PRESENT_MAIN) : null,
    hasParticles ? programAsync(prelude + source + UPDATE_MAIN) : null,
    hasParticles ? programAsync(prelude + source + PARTICLE_MAIN, particleVertex) : null,
  ];
  buildsInFlight++;
  let results;
  try {
    results = await Promise.allSettled(jobs.map((job) => job || Promise.resolve(null)));
  } finally {
    buildsInFlight--;
  }
  const built = results.map((r) => (r.status === "fulfilled" ? r.value : null));
  const failure = results.find((r) => r.status === "rejected");
  if (failure || token !== buildToken) {
    built.forEach(deleteProgram);
    if (token !== buildToken) return false;
    throw failure.reason;
  }
  const [compiled, present, update, drawProgram] = built;
  const previous = scenes.current;
  const particles = hasParticles ? buildParticles(meta, update, drawProgram, previous?.name === name ? previous : null) : null;
  destroyScene(previous);

  const saved = loadParamState(name);
  const values = Object.fromEntries(params.map((p) => {
    const v = saved.values[p.name];
    return [p.name, Number.isFinite(v) ? Math.min(Math.max(v, p.min), p.max) : p.value];
  }));
  const auto = Object.fromEntries(params.filter((p) => p.auto).map((p) => [p.name, !!saved.auto?.[p.name]]));
  // Время сцены переживает правку файла, иначе картинка прыгнет при каждом сохранении.
  const time = previous?.name === name ? previous.time : musicTime;
  scenes.current = { name, source, meta, program: compiled, present, particles, params, values, auto, time };
  ui.title.textContent = meta.title || name;
  const signature = JSON.stringify(params);
  if (previous?.name !== name || previous?.paramsSignature !== signature) buildParamControls(scenes.current);
  scenes.current.paramsSignature = signature;
  screenUI.setCurrentScene(name, meta.title || name, params.length > 0, previous !== null && previous.name !== name);
  showError("");
  reportScenePalette();
  return true;
}

function resetCurrentParams() {
  const scene = scenes.current;
  if (!scene) return;
  for (const p of scene.params) {
    scene.values[p.name] = p.value;
    if (p.auto) scene.auto[p.name] = false;
  }
  saveParamState(scene);
  remoteParams.delete(scene.name);
  send({ type: "scene_params_reset", scene: scene.name });
  buildParamControls(scene);
}

function buildParamControls(scene) {
  ui.params.replaceChildren(...scene.params.map((p) => {
    const step = (p.max - p.min) / 100;
    const input = Object.assign(document.createElement("input"),
      { type: "range", min: p.min, max: p.max, step, value: scene.values[p.name] });
    const value = Object.assign(document.createElement("span"), { className: "value" });
    const label = Object.assign(document.createElement("span"),
      { className: "label", textContent: p.label, title: "Двойной клик — сбросить" });
    input.oninput = () => {
      scenes.current.values[p.name] = Number(input.value);
      saveParamState(scenes.current);
      publishParamState(scenes.current);
      value.textContent = Number(input.value).toFixed(2);
      setRangeFill(input);
    };
    label.ondblclick = () => { input.value = p.value; input.oninput(); };
    value.textContent = Number(input.value).toFixed(2);
    setRangeFill(input);

    const row = document.createElement("div");
    row.className = "param";
    row.dataset.name = p.name;
    const autoButton = document.createElement("button");
    autoButton.type = "button";
    autoButton.className = "auto";
    autoButton.textContent = "авто";
    if (p.auto) {
      autoButton.title = `Значение следует за характером музыки (${p.auto.invert ? "обратно " : ""}${p.auto.source})`;
      autoButton.onclick = () => {
        const current = scenes.current;
        current.auto[p.name] = !current.auto[p.name];
        if (!current.auto[p.name]) input.oninput();  // фиксируем последнее авто-значение как ручное
        saveParamState(current);
        publishParamState(current, true);
        syncAutoControls();
      };
    } else {
      autoButton.hidden = true;
    }
    const head = document.createElement("div");
    head.className = "param-head";
    head.append(label, value, autoButton);
    row.append(head, input);
    return row;
  }));
  syncAutoControls();
}

// Ползунки в режиме «авто» показывают текущее значение и не двигаются вручную.
function syncAutoControls() {
  const scene = scenes.current;
  if (!scene) return;
  for (const row of ui.params.children) {
    const name = row.dataset.name;
    const on = !!scene.auto?.[name];
    const input = row.querySelector("input");
    row.querySelector(".auto").classList.toggle("on", on);
    input.disabled = on;
    if (on) {
      input.value = scene.values[name];
      row.querySelector(".value").textContent = scene.values[name].toFixed(2);
      setRangeFill(input);
    }
  }
}

// Сцену можно выбрать на пульте (страница «Экран») или здесь стрелками;
// сервер помнит текущую и рассылает её всем открытым экранам.
let serverScene = null;

function followScreen(name) {
  serverScene = name;
  const index = scenes.list.findIndex((s) => s.name === name);
  if (index >= 0 && name !== scenes.current?.name) loadScene(index);
}

async function loadScene(index) {
  if (!scenes.list.length) return;
  scenes.index = (index + scenes.list.length) % scenes.list.length;
  const { name } = scenes.list[scenes.index];
  const request = ++loadRequest;
  try {
    // Пока новая сцена собирается, прежняя продолжает играть.
    const source = await fetchScene(name);
    if (request !== loadRequest) return;
    if (!(await buildScene(name, source))) return;
    clearScene();
  } catch (error) {
    // Ошибка устаревшего запроса (например, сеть) не должна сбить более новый.
    if (request !== loadRequest) return;
    buildToken++;  // и более старая сборка, если ещё идёт, не должна её перекрыть
    destroyScene(scenes.current);
    scenes.current = { name, source: null, meta: parseMeta(""), program: null, particles: null, params: [], values: {}, auto: {}, time: musicTime };
    ui.title.textContent = scenes.list[scenes.index].title;
    ui.params.replaceChildren();
    showError(String(error.message || error));
  }
  location.hash = name;
  try { localStorage.setItem("chromatica.scene", name); } catch {}
  if (name !== serverScene) send({ type: "screen_report", name });
}

// Живая правка: раз в секунду перечитываем файл текущей сцены.
async function watchScene() {
  const current = scenes.current;
  if (current && !buildsInFlight) {
    try {
      const source = await fetchScene(current.name);
      if (source !== current.source && scenes.current === current && !buildsInFlight) {
        try {
          await buildScene(current.name, source);
        } catch (error) {
          current.source = source;  // не пересобираем ту же ошибку каждую секунду
          showError(String(error.message || error));
        }
      }
    } catch {}
  }
  setTimeout(watchScene, 1000);
}

// Сцены подхватываются на лету, а код самого экрана — нет: если поменялся
// какой-то из его скриптов, страница перезагружается, иначе новые сцены
// работали бы на старом движке.
const CODE_FILES = ["/static/visual.js", "/static/ui.js", "/static/visual.css", "/static/palette-ui.css", "/static/image-scene.js", "/static/image-analysis.js", "/static/image-worker.js", "/static/image-tools.js", "/static/palette-ui.js"];
const codeVersions = new Map();

async function watchCode() {
  for (const file of CODE_FILES) {
    try {
      const response = await fetch(file, { method: "HEAD", cache: "no-store" });
      const version = response.headers.get("ETag") || response.headers.get("Last-Modified");
      if (!version) continue;
      if (codeVersions.has(file) && codeVersions.get(file) !== version) return location.reload();
      codeVersions.set(file, version);
    } catch {}
  }
  setTimeout(watchCode, 2000);
}

async function init() {
  watchCode();
  const response = await fetch("/api/scenes");
  scenes.list = await response.json();
  screenUI.setScenes(scenes.list);
  let saved = serverScene || location.hash.slice(1);
  if (!saved) try { saved = localStorage.getItem("chromatica.scene") || ""; } catch {}
  const index = Math.max(0, scenes.list.findIndex((s) => s.name === saved));
  await loadScene(index);
  watchScene();
}

// ---------- кадр ----------

let lastTime = performance.now();
let musicTime = 0;
let frames = 0, fpsTime = lastTime, fps = 0, autoSync = 0;
let autoFpsLowSince = 0, autoFpsHighSince = 0, lastAutoScaleAt = 0;

function tickAutoQuality(now) {
  if (qualityMode !== "auto" || customScale !== null || fps <= 0) return;
  if (now - lastAutoScaleAt < 2800) return;
  if (fps < 26) {
    if (!autoFpsLowSince) autoFpsLowSince = now;
    autoFpsHighSince = 0;
    if (now - autoFpsLowSince > 1800 && autoStepIndex < AUTO_STEPS.length - 1) {
      autoStepIndex++;
      lastAutoScaleAt = now;
      autoFpsLowSince = 0;
      resize();
    }
  } else if (fps > 54) {
    if (!autoFpsHighSince) autoFpsHighSince = now;
    autoFpsLowSince = 0;
    if (now - autoFpsHighSince > 4000 && autoStepIndex > 0) {
      autoStepIndex--;
      lastAutoScaleAt = now;
      autoFpsHighSince = 0;
      resize();
    }
  } else {
    autoFpsLowSince = 0;
    autoFpsHighSince = 0;
  }
}

function frame(now) {
  const elapsed = (now - lastTime) / 1000;
  const dt = Math.min(0.1, elapsed);  // для анимации: без скачков после паузы
  lastTime = now;
  frames++;
  if (now - fpsTime > 500) {
    fps = frames * 1000 / (now - fpsTime);
    frames = 0;
    fpsTime = now;
    tickAutoQuality(now);
  }

  resize();
  smoothAudio(dt);
  smoothMusic(dt);
  const v = audio.value;
  const musicStep = dt * (0.25 + 1.5 * v.level + 0.8 * v.kick);
  musicTime += musicStep;

  gl.bindTexture(gl.TEXTURE_2D, spectrumTexture);
  gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, SPECTRUM_BINS, 1, gl.RED, gl.FLOAT, audio.spectrum);
  pushHistory(elapsed);  // история идёт по реальному времени, иначе при редких кадрах в ней дыры

  const scene = scenes.current;
  imageScene.tick(dt, scene?.name === "image", scene?.name === "image" ? imageSound() : null);
  const imageBindings = scene?.name === "image" ? imageScene.bindings() : null;
  const imageNote = document.getElementById("image-note");
  if (imageNote) {
    imageNote.hidden = scene?.name !== "image" || !imageScene.message;
    imageNote.textContent = imageScene.message;
  }
  if (scene) {
    for (const p of scene.params) if (p.auto && scene.auto[p.name]) scene.values[p.name] = autoValue(p);
    if (now - autoSync > 100) { syncAutoControls(); autoSync = now; }
    // Скорость меняет темп, а не фазу: `uMusicTime * speed` прыгал бы при каждом её изменении.
    scene.time += musicStep * (scene.values.speed ?? 1);
  }

  const [read, write] = targets.scene;
  const uniforms = {
    uResolution: [write.width, write.height],
    uTime: now / 1000,
    uMusicTime: musicTime,
    uSceneTime: scene?.time ?? musicTime,
    uDelta: dt,
    uBass: v.bass, uMid: v.mid, uHigh: v.high, uLevel: v.level,
    uOnset: v.onset, uKick: v.kick,
    uKickCount: audio.kickCount, uOnsetCount: audio.onsetCount,
    uEnergy: v.energy, uPunch: v.punch, uDensity: v.density, uBrightness: v.brightness,
    uHistoryHead: history.head,
    uColors: palette.colors,
    uPitch: music.pitch, uPitchPrev: music.pitchPrev, uPitchConf: music.conf, uMelody: music.melody,
    uVoiceSeed: music.voiceSeed, uVoiceLength: music.voiceLength, uVoiceIdle: music.voiceIdle,
    uChordHue: music.chordHue, uChordMinor: music.minor, uChordCount: music.chordCount, uMood: music.mood,
    uBeatPhase: music.phase, uBeat: Math.floor(music.beatPos), uBeatConf: music.beatConf,
    uBarPhase: ((Math.floor(music.beatPos) + music.barOffset) % 4 + music.phase) / 4,
    uPartCount: music.partCount, uPartAge: now / 1000 - music.partTime,
    uBuild: music.build, uBreakdown: music.breakdown, uDrop: music.drop, uIntensity: music.intensity,
    ...dropUniforms(),
    ...(scene?.values ?? {}),
    ...(imageBindings?.uniforms ?? {}),
  };
  const shared = { uSpectrum: spectrumTexture, uHistory: historyTexture, uPaletteLut: paletteTexture, ...(imageBindings?.textures ?? {}) };

  if (scene?.particles?.state) {
    const particles = scene.particles;
    const [stateRead, stateWrite] = particles.state;
    use(particles.update, uniforms, { ...shared, uState: stateRead.texture, uPrev: read.texture, uParticles: blackTexture });
    draw(stateWrite);
    particles.state.reverse();

    bindTarget(targets.particles);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE);
    use(particles.draw, { ...uniforms, uPointSize: scene.meta.particle_size, uStateWidth: particles.width },
      { ...shared, uState: particles.state[0].texture, uPrev: read.texture, uParticles: blackTexture });
    gl.drawArrays(gl.POINTS, 0, particles.width * particles.width);
    gl.disable(gl.BLEND);
  }

  if (scene?.program) {
    const particleLayer = scene.particles ? targets.particles.texture : blackTexture;
    use(scene.program, uniforms, { ...shared, uPrev: read.texture, uParticles: particleLayer, uState: blackTexture });
    draw(write);
    targets.scene.reverse();
  }
  let current = targets.scene[0];
  if (scene?.present) {
    const particleLayer = scene.particles ? targets.particles.texture : blackTexture;
    use(scene.present, uniforms, { ...shared, uFrame: current.texture, uPrev: current.texture, uParticles: particleLayer, uState: blackTexture });
    draw(targets.present);
    current = targets.present;
  }
  const meta = scene?.meta ?? parseMeta("");

  // Bloom: даунсемпл с порогом, затем апсемпл с накоплением в более крупный уровень.
  let source = current;
  targets.mips.forEach((mip, i) => {
    use(post.down, { uTexel: [1 / source.width, 1 / source.height], uThreshold: i === 0 ? meta.threshold : -1 },
      { uSrc: source.texture });
    draw(mip);
    source = mip;
  });
  gl.enable(gl.BLEND);
  gl.blendFunc(gl.ONE, gl.ONE);
  for (let i = targets.mips.length - 2; i >= 0; i--) {
    const smaller = targets.mips[i + 1];
    use(post.up, { uTexel: [1 / smaller.width, 1 / smaller.height] }, { uSrc: smaller.texture });
    draw(targets.mips[i]);
  }
  gl.disable(gl.BLEND);

  use(post.composite, {
    uResolution: [canvas.width, canvas.height],
    uBloomStrength: meta.bloom,
    uExposure: meta.exposure,
    uKick: v.kick * (meta.chromatic ?? 1),
    uTime: now / 1000,
    uExact: scene?.values?.exact ?? meta.exact ?? 0,  // «Точные цвета»: параметр сцены `exact` или строка `// exact: 1`
  }, { uScene: current.texture, uBloom: targets.mips[0].texture });
  draw(null);

  const scalePct = Math.round(effectiveScale() * 100);
  ui.stats.textContent = `${fps.toFixed(0)} fps · ${canvas.width}×${canvas.height}` +
    (scalePct < 100 ? ` (${scalePct}%)` : "") +
    (audio.connected ? "" : " · нет связи") + (floatTargets ? "" : " · без HDR");
  screenUI.updateMeter(v, audio.connected);
  requestAnimationFrame(frame);
}

// ---------- управление ----------

let hudDisabled = TV_URL_MODE;  // H или ?tv=1: чистый экран без дока
let idleTimer = 0;

function setCleanMode(enabled) {
  hudDisabled = !!enabled;
  document.body.classList.toggle("tv-mode", hudDisabled);
  if (hudDisabled) {
    screenUI.closePanels();
    ui.hud.classList.add("hidden");
    document.body.classList.add("idle");
  }
  syncWakeLock(hudDisabled);
  screenUI?.setCleanMode?.(hudDisabled);
  if (!hudDisabled) showHud();
}

function showHud() {
  if (hudDisabled && !screenUI.hasOpenPanel && ui.error.hidden) {
    document.body.classList.add("idle");
    ui.hud.classList.add("hidden");
    return;
  }
  document.body.classList.remove("idle");
  ui.hud.classList.toggle("hidden", hudDisabled && !screenUI.hasOpenPanel && ui.error.hidden);
  clearTimeout(idleTimer);
  idleTimer = setTimeout(() => {
    if (screenUI.hasOpenPanel || screenUI.isPointerInside()) return showHud();
    if (ui.error.hidden) ui.hud.classList.add("hidden");
    document.body.classList.add("idle");
  }, 2400);
}

function toggleFullscreen() {
  if (document.fullscreenElement) document.exitFullscreen();
  else document.documentElement.requestFullscreen();
}

window.addEventListener("mousemove", showHud);
window.addEventListener("keydown", (event) => {
  if (event.target.closest?.("input, select, textarea")) return;  // стрелки двигают ползунок, а не сцену
  // event.code — физическая клавиша + поддержка кнопок пульта Smart TV (D-Pad / Channel).
  // Медиа-клавиши треков (MediaTrackNext/Previous) не перехватываем, чтобы не мешать плееру.
  if (event.code === "ArrowRight" || event.key === "ChannelUp") {
    loadScene(scenes.index + 1);
    return;
  }
  if (event.code === "ArrowLeft" || event.key === "ChannelDown") {
    loadScene(scenes.index - 1);
    return;
  }
  if (event.code === "KeyF") toggleFullscreen();
  else if (event.code === "KeyH") {
    setCleanMode(!hudDisabled);
    return;
  } else if (event.code === "Escape" || event.key === "GoBack" || event.key === "BrowserBack") {
    screenUI.closePanels();
  } else if (event.code === "KeyS") {
    setCleanMode(false);
    screenUI.openPanel("scenes");
  } else if (event.code === "KeyC") {
    setCleanMode(false);
    screenUI.openPanel("palette");
  } else if (event.code === "KeyT") {
    setCleanMode(false);
    screenUI.openPanel("tune");
  } else if (event.code === "KeyI") {
    setCleanMode(false);
    screenUI.openPanel("images");
  } else if (event.code === "KeyV") {
    setCleanMode(false);
    screenUI.openPanel("tv");
  } else if (event.code === "KeyL") {
    send({ type: "taste_react", sign: 1 });
    return;
  } else if (event.code === "KeyX") {
    send({ type: "taste_react", sign: -1 });
    return;
  } else if (event.code === "Space" || (hudDisabled && event.code === "Enter")) {
    event.preventDefault();
    if (screenUI.hasOpenPanel) screenUI.closePanels();
    else {
      if (hudDisabled) ui.hud.classList.remove("hidden");
      screenUI.openPanel("scenes");
    }
  } else return;
  showHud();
});
canvas.addEventListener("click", () => { if (screenUI.hasOpenPanel) screenUI.closePanels(); });
canvas.addEventListener("dblclick", toggleFullscreen);

connect();
setCleanMode(TV_URL_MODE);
screenUI.setQualityMode?.(qualityMode, effectiveScale());
resize();
init().catch((error) => showError(String(error)));
requestAnimationFrame(frame);
