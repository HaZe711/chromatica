// Панель высоты мелодии: ось нот E2..C6 и «капля», которая стоит на текущей
// ноте. Чем увереннее высота и громче звук, тем капля выше; при движении её
// вершина отстаёт на пружинке и покачивается, на бочку основание чуть
// приплющивается. Нет уверенной высоты — капля оседает там, где была.
// Бледный след на оси — где была мелодия последние полторы секунды.

import { fit } from "/static/core.js";

const LOW = 40, HIGH = 84;  // MIDI E2..C6 — как Pitch.height в pitch.py
const NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
const TRAIL_SECONDS = 1.5;
const noteName = (midi) => `${NAMES[Math.round(midi) % 12]}${Math.floor(Math.round(midi) / 12) - 1}`;

export function createPitchBar(canvas) {
  let midi = 57;  // где стоит капля (сглаженно)
  let tip = 57, tipSpeed = 0;  // вершина на пружинке
  let height = 0, sure = 0, squash = 0;
  let lastTime = performance.now();
  let lastKicks = null;
  const trail = [];  // {t, midi, sure}

  function draw(frame) {
    const { ctx, width, height: h, dpr } = fit(canvas);
    const now = performance.now();
    const dt = Math.min((now - lastTime) / 1000, 0.1);
    lastTime = now;
    const pitch = frame?.pitch;
    const confidence = pitch && pitch.hz > 0 ? pitch.confidence : 0;

    // Капля едет к новой ноте быстро, если уверенность есть, и стоит, если нет.
    if (confidence > 0.15) midi += (pitch.midi - midi) * (1 - Math.exp(-dt / 0.05));
    sure += (confidence - sure) * (1 - Math.exp(-dt / 0.12));
    const level = frame?.level ?? 0;
    const target = sure * (0.35 + 0.65 * level);
    height += (target - height) * (1 - Math.exp(-dt / (target > height ? 0.05 : 0.25)));
    // Пружинка: вершина догоняет основание с перелётом — капля «желейная».
    tipSpeed += ((midi - tip) * 180 - tipSpeed * 14) * dt;
    tip += tipSpeed * dt;
    if (frame && lastKicks !== null && frame.kick_count !== lastKicks) squash = 1;
    lastKicks = frame?.kick_count ?? lastKicks;
    squash *= Math.exp(-dt / 0.12);
    if (confidence > 0.3) trail.push({ t: now, midi: pitch.midi, sure: confidence });
    while (trail.length && now - trail[0].t > TRAIL_SECONDS * 1000) trail.shift();

    ctx.fillStyle = "#000";
    ctx.fillRect(0, 0, width, h);
    const pad = 18 * dpr;
    const x = (m) => pad + (Math.min(Math.max(m, LOW), HIGH) - LOW) / (HIGH - LOW) * (width - 2 * pad);
    const axis = h - 18 * dpr;

    // Ось: полутона мелкими засечками, «до» — крупными с подписью октавы.
    ctx.fillStyle = "#2c303a";
    ctx.fillRect(pad, axis, width - 2 * pad, 2 * dpr);
    ctx.font = `${10 * dpr}px system-ui, sans-serif`;
    ctx.textAlign = "center";
    for (let m = LOW; m <= HIGH; m++) {
      const c = m % 12 === 0;
      ctx.fillStyle = c ? "#5a6070" : "#2c303a";
      ctx.fillRect(x(m) - 0.5 * dpr, axis + 2 * dpr, dpr, (c ? 6 : 3) * dpr);
      if (c) ctx.fillText(noteName(m), x(m), h - 2 * dpr);
    }

    // След: где была мелодия, старое бледнее.
    for (const p of trail) {
      const age = (now - p.t) / (TRAIL_SECONDS * 1000);
      ctx.fillStyle = `rgba(127,231,255,${0.5 * (1 - age) * p.sure})`;
      ctx.fillRect(x(p.midi) - 1.5 * dpr, axis - 3 * dpr, 3 * dpr, 3 * dpr);
    }

    // Капля: кривая Безье от основания к вершине и обратно.
    const base = x(midi);
    const top = axis - 6 * dpr - height * (axis - 22 * dpr);
    const lean = Math.max(-40, Math.min(40, (x(tip) - base) / dpr)) * dpr;
    const half = (26 + 10 * squash) * dpr;
    const gradient = ctx.createLinearGradient(0, axis, 0, top);
    gradient.addColorStop(0, `rgba(40,90,255,${0.35 + 0.6 * sure})`);
    gradient.addColorStop(1, `rgba(127,231,255,${0.35 + 0.6 * sure})`);
    ctx.fillStyle = gradient;
    ctx.beginPath();
    ctx.moveTo(base - half, axis);
    ctx.bezierCurveTo(base - half * 0.55, axis - 2 * dpr, base + lean - half * 0.45, top, base + lean, top);
    ctx.bezierCurveTo(base + lean + half * 0.45, top, base + half * 0.55, axis - 2 * dpr, base + half, axis);
    ctx.closePath();
    ctx.fill();

    if (sure > 0.2) {
      ctx.fillStyle = `rgba(230,240,255,${Math.min(1, sure * 1.3)})`;
      ctx.font = `600 ${12 * dpr}px system-ui, sans-serif`;
      ctx.fillText(noteName(midi), base + lean, Math.max(top - 6 * dpr, 12 * dpr));
    }
  }

  return { draw };
}
