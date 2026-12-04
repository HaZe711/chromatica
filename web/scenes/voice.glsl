// title: Голос
// palette: Неон
// bloom: 1.0
// threshold: 0.3
// exposure: 1.0
// param: glow = 0.8 [0.2, 2] Яркость
// param: scroll = 1.0 [0.3, 2.5] Скорость ленты
// param: trail = 0.996 [0.98, 0.999] Длина следа
// param: overtones = 0.5 [0, 1] Обертоны
//
// Светящееся перо пишет мелодию (обычно вокал) на нотном стане: высота линии —
// высота тона, толщина — громкость, яркость — насколько уверенно мелодия
// слышна. Лента уходит влево, как запись. Тонкие линии стана — ноты До разных
// октав. Удар бочки ставит на ленте вертикальный штрих, как тактовую черту, а
// над основной линией тлеют обертоны — октава и квинта выше.

const float PEN_X = 0.78;    // где перо (доля ширины)
const float LOW = 0.12;      // E2 на экране
const float HIGH = 0.88;     // C6 на экране
const float SEMITONES = 44.0;  // E2..C6

float penY(float pitch) { return LOW + (HIGH - LOW) * pitch; }

float segment(vec2 p, vec2 a, vec2 b) {
    vec2 pa = p - a, ba = b - a;
    float h = clamp(dot(pa, ba) / max(dot(ba, ba), 1e-8), 0.0, 1.0);
    return length(pa - ba * h);
}

// Нотный стан: линии каждой До и слабые линии полутонов — неподвижны,
// поэтому их можно вычитать из обратной связи.
vec3 staff(vec2 uv) {
    float semi = (uv.y - LOW) / (HIGH - LOW) * SEMITONES + 4.0;  // 0 — C2
    float line = abs(fract(semi / 12.0 + 0.5 / 12.0) - 0.5 / 12.0);
    float w = fwidth(semi / 12.0);
    float octave = 1.0 - smoothstep(0.0, w * 1.5, abs(fract(semi / 12.0 + 0.5) - 0.5));
    float minor = 1.0 - smoothstep(0.0, fwidth(semi) * 1.2, abs(fract(semi + 0.5) - 0.5));
    float inside = step(LOW - 0.02, uv.y) * step(uv.y, HIGH + 0.02);
    return (pal(0.6) * octave * 0.035 + vec3(0.006) * minor) * inside;
}

vec3 render(vec2 uv) {
    float shift = scroll * 0.07 * uDelta;  // доля ширины за кадр
    vec3 bg = staff(uv);
    vec3 prev = texture(uPrev, uv + vec2(shift, 0.0)).rgb - bg;
    vec3 col = max(prev, 0.0) * perFrame(trail);
    // За пером ленты ещё нет.
    col *= step(uv.x, PEN_X);

    vec2 asp = vec2(aspect(), 1.0);
    vec2 p = uv * asp;
    float strength = uMelody * smoothstep(0.05, 0.4, uPitchConf);
    vec3 ink = pal(uChordHue + uPitch * 0.35);
    float width = (0.0015 + 0.008 * uLevel) * (0.5 + strength);

    // Основная линия: отрезок от прошлой точки пера (уже сдвинутой) до текущей.
    vec2 a = vec2(PEN_X - shift, penY(uPitchPrev)) * asp;
    vec2 b = vec2(PEN_X, penY(uPitch)) * asp;
    float d = segment(p, a, b);
    float pen = exp(-d * d / (width * width));
    col += ink * pen * strength * glow * 0.6;

    // Обертоны: октава (+12) и квинта над ней (+19), тусклее.
    for (int k = 1; k <= 2; k++) {
        float up = (k == 1 ? 12.0 : 19.0) / SEMITONES;
        vec2 ao = a + vec2(0.0, up * (HIGH - LOW));
        vec2 bo = b + vec2(0.0, up * (HIGH - LOW));
        float dd = segment(p, ao, bo);
        float wo = width * 0.6;
        col += pal(uChordHue + uPitch * 0.35 + 0.15 * float(k)) * exp(-dd * dd / (wo * wo))
             * strength * glow * overtones * (k == 1 ? 0.18 : 0.1);
    }

    // Удар — штрих тактовой черты у пера в кадр, когда он случился.
    for (int i = 0; i < DROPS; i++) {
        vec4 dr = uDrops[i];
        if (dr.w < 0.5 || dr.y >= uDelta || dr.z < 0.9) continue;
        float dx = abs(uv.x - PEN_X) * aspect();
        float bar = (1.0 - smoothstep(0.0, 0.0025, dx)) * step(LOW, uv.y) * step(uv.y, HIGH);
        col += pal(0.6) * bar * 0.12;
    }

    // Головка пера горит, пока звучит мелодия.
    float head = length(p - b);
    col += ink * exp(-head * head / 0.0004) * strength * glow * 0.8;
    // В паузах — едва заметная точка там, где перо ждёт.
    col += pal(0.6) * exp(-head * head / 0.00005) * 0.15 * (1.0 - strength);

    return col + bg;
}
