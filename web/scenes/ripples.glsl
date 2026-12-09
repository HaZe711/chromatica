// title: Рябь
// palette: Океан
// palettes: Океан, Полночь, Аврора, Патина, Перламутр, Медь и чернила, Закат, Синтвейв
// adapt: warmth=0.4
// bloom: 0.75
// threshold: 0.42
// exposure: 1.05
// param: speed = 1.0 [0.3, 2.0] Течение auto=energy:0.5..1.5
// param: waves = 1.0 [0.3, 2.0] Сила ударов auto=punch:0.6..1.6
// param: lights = 1.0 [0, 2.0] Огни в воде
// param: caustics = 0.6 [0, 2.0] Каустика на дне
// param: rain = 0.5 [0, 1.5] Мелкий дождь auto=density:0.2..1.0
//
// Ночная вода как тёмное зеркало: в глубине отражаются звёзды, мягкое небо и
// далёкие цветные огни-боке (дышат в такт спектру), а на дне мерцает ячейковая
// каустика. Удары бросают в воду камни — дисперсионные волны расходятся,
// отражаются от краёв и живо ломают отражения огней в светящиеся дуги.

vec2 dropPos(float seed) {
    return (vec2(hash12(vec2(seed, 1.7)), hash12(vec2(seed, 8.3))) - 0.5) * vec2(aspect() * 0.82, 0.76);
}

// Дисперсионный волновой пакет с аналитической производной (dw/dr) и кривизной (-d²w/dr²):
// позволяет считать нормаль и фокусировку воды за 1 проход вместо 5.
vec2 wavePacketGrad(float r, float age, float strength) {
    float front = age * (0.28 + 0.08 * strength);
    float behind = front - r;
    float width = 0.045 + 0.055 * age + 0.025 * strength;
    float mainEnv = exp(-pow((r - front) / width, 2.0));
    float wakeEnv = 0.42 * smoothstep(-0.01, 0.04, behind) * exp(-max(behind, 0.0) * (10.0 - 4.0 * strength));
    float env = mainEnv + wakeEnv;
    float k = (50.0 - 16.0 * strength) + max(behind, 0.0) * 60.0;
    float amp = env * exp(-age * (0.78 - 0.14 * strength)) / (1.0 + r * 4.0) * smoothstep(0.0, 0.045, age) * strength;
    float ph = (r - front) * k;
    float dwdr = cos(ph) * k * amp;
    float curv = sin(ph) * k * k * amp;
    return vec2(dwdr, curv);
}

// Один проход по волнам, отражениям от краёв и дождю -> vec3(dh/dx, dh/dy, кривизна).
vec3 waterField(vec2 p, float t) {
    // Тихая живая зыбь (аналитический конечный шаг только по 2 лёгким шумам).
    const float e = 0.004;
    vec2 p1 = p * 4.8 + vec2(t * 0.35, t * 0.24);
    vec2 p2 = p * 10.5 - vec2(t * 0.48, -t * 0.30);
    float n0 = noise(p1) + 0.5 * noise(p2);
    float nX = noise(p1 + vec2(e * 4.8, 0.0)) + 0.5 * noise(p2 + vec2(e * 10.5, 0.0));
    float nY = noise(p1 + vec2(0.0, e * 4.8)) + 0.5 * noise(p2 + vec2(0.0, e * 10.5));
    vec2 grad = vec2(nX - n0, nY - n0) * (0.007 / e);
    float curv = 0.0;

    float halfW = aspect() * 0.5;
    float halfH = 0.5;
    float wobble = (noise(p * 4.5 + vec2(t * 0.22, -t * 0.16)) - 0.5) * 0.014;
    float wScale = 0.056 * waves;

    for (int i = 0; i < DROPS; i++) {
        vec4 d = uDrops[i];
        if (d.w < 0.5 || d.y > 4.5) continue;
        vec2 o = dropPos(d.x);
        float s = 0.42 + 0.58 * d.z;

        vec2 dv = p - o;
        float r = length(dv);
        vec2 dir = dv / max(r, 1e-4);
        vec2 wg = wavePacketGrad(r + wobble, d.y, s);
        grad += dir * (wg.x * wScale);
        curv += wg.y * wScale;

        // Отражение от ближайшей границы экрана.
        float dxEdge = halfW - abs(o.x);
        float dyEdge = halfH - abs(o.y);
        vec2 mirror = dxEdge < dyEdge
            ? vec2(sign(o.x) * (halfW * 2.0) - o.x, o.y)
            : vec2(o.x, sign(o.y) * (halfH * 2.0) - o.y);
        vec2 mv = p - mirror;
        float mr = length(mv);
        vec2 mdir = mv / max(mr, 1e-4);
        vec2 mwg = wavePacketGrad(mr + wobble, d.y, s * 0.85);
        grad += mdir * (mwg.x * wScale * 0.32);
        curv += mwg.y * wScale * 0.32;
    }

    // Мелкий дождь (1 проход 3×3 вместо 5).
    float rainAmt = rain * (0.12 + 0.88 * clamp(uHigh * 0.7 + uDensity * 0.5, 0.0, 1.0));
    if (rainAmt > 0.01) {
        vec2 g = p * 3.5;
        vec2 id = floor(g);
        vec2 f = fract(g);
        vec2 rGrad = vec2(0.0);
        float rCurv = 0.0;
        for (int j = -1; j <= 1; j++) {
            for (int i = -1; i <= 1; i++) {
                vec2 off = vec2(float(i), float(j));
                vec2 cid = id + off;
                float phase = hash12(cid * 1.37 + 2.1);
                float cycle = floor(t * 0.52 + phase);
                float age = fract(t * 0.52 + phase);
                if (hash12(cid + cycle * 7.13) > clamp(0.10 + 0.34 * rainAmt, 0.0, 0.50)) continue;
                vec2 center = off + 0.22 + 0.56 * vec2(hash12(cid + cycle * 3.1), hash12(cid + cycle * 9.7));
                vec2 dv = f - center;
                float r = length(dv);
                float front = age * 0.62;
                float env = exp(-pow((r - front) / (0.14 + 0.10 * age), 2.0))
                          * exp(-age * 3.4) * smoothstep(0.0, 0.14, age);
                float ph = (r - front) * 20.0;
                rGrad += (dv / max(r, 1e-4)) * (cos(ph) * 20.0 * env);
                rCurv += sin(ph) * 400.0 * env;
            }
        }
        // Коэффициент 3.5 от масштаба сетки g = p * 3.5.
        float rScale = 0.0045 * rainAmt * waves;
        grad += rGrad * (rScale * 3.5);
        curv += rCurv * (rScale * 12.25);
    }

    return vec3(grad, curv);
}

// Ячейковая каустика Вороного с мягким искажением воды.
float voronoiCaustic(vec2 p, float t) {
    p += 0.28 * (vec2(noise(p * 1.4 + vec2(t * 0.3, 0.0)), noise(p * 1.4 + vec2(4.7, -t * 0.25))) - 0.5);
    vec2 n = floor(p);
    vec2 f = fract(p);
    float d1 = 8.0, d2 = 8.0;
    for (int j = -1; j <= 1; j++) {
        for (int i = -1; i <= 1; i++) {
            vec2 g = vec2(float(i), float(j));
            vec2 rnd = vec2(hash12(n + g), hash12(n + g + 17.3));
            vec2 pt = g + 0.5 + 0.38 * sin(t * 0.7 + TAU * rnd) - f;
            float d = dot(pt, pt);
            if (d < d1) { d2 = d1; d1 = d; }
            else if (d < d2) { d2 = d; }
        }
    }
    float edge = sqrt(d2) - sqrt(d1);
    return exp(-edge * 13.0);
}

// Отражение ночного неба, звёзд и огней-боке за 1 проход (с лёгкой хроматической дисперсией внутри).
vec3 reflectedWorld(vec2 q, vec2 disp, float t) {
    // 1. Ночное небо и мягкая туманность.
    vec3 dark = palDark();
    float cloud1 = fbm(q * 1.45 + vec2(t * 0.04, -t * 0.03));
    float cloud2 = fbm(q * 2.9 - vec2(t * 0.05, t * 0.04) + cloud1 * 0.6);
    vec3 sky = mix(dark * 0.10,
                   mix(dark, pal(uChordHue + 0.18), 0.55) * 0.18,
                   smoothstep(0.28, 0.82, cloud1));
    sky += pal(uChordHue + 0.52) * smoothstep(0.45, 0.88, cloud2) * (0.08 + 0.13 * uEnergy);

    // 2. Звёзды (с деликатным цветовым разложением R/G/B на крутых гребнях волн).
    vec3 starCol = vec3(0.0);
    for (int layer = 0; layer < 2; layer++) {
        float sc = layer == 0 ? 22.0 : 38.0;
        vec2 g = q * sc + vec2(t * 0.05, 0.0);
        vec2 id = floor(g);
        vec2 f = fract(g);
        float r = hash12(id + float(layer) * 31.7);
        if (r > 0.945) {
            vec2 c = 0.2 + 0.6 * vec2(hash12(id + 3.1), hash12(id + 8.7));
            vec2 df = f - c;
            vec2 dShift = disp * sc * 0.9;
            vec3 sp = vec3(
                exp(-dot(df + dShift, df + dShift) * 95.0),
                exp(-dot(df, df) * 95.0),
                exp(-dot(df - dShift, df - dShift) * 95.0)
            );
            float twinkle = 0.65 + 0.35 * sin(t * 2.5 + r * 40.0);
            vec3 tint = mix(vec3(0.85, 0.92, 1.0), pal(hash12(id + 12.0)), 0.45);
            starCol += tint * sp * twinkle * (layer == 0 ? 1.15 : 0.65);
        }
    }

    // 3. Далёкие мягкие огни-боке в отражении (1 проход с лёгкой дисперсией края).
    vec3 bokeh = vec3(0.0);
    if (lights > 0.01) {
        for (int i = 0; i < 9; i++) {
            float fi = float(i);
            float band = (fi + 0.5) / 9.0;
            float s = spectrum(band);
            vec2 base = vec2(
                sin(fi * 2.399 + 0.7) * aspect() * 0.42 + sin(t * (0.08 + 0.02 * fi) + fi) * 0.08,
                cos(fi * 1.618 + 0.4) * 0.38 + cos(t * (0.07 + 0.015 * fi) + fi * 2.0) * 0.06
            );
            float rad = 0.055 + 0.055 * hash12(vec2(fi, 4.2)) + 0.03 * s;
            vec2 dv = (q - base) / rad;
            float d = length(dv);
            float shift = dot(dv, disp * (1.2 / rad));
            vec3 dd = vec3(d + shift, d, d - shift);
            vec3 disc = (1.0 - smoothstep(0.65, 1.15, dd)) * (0.65 + 0.45 * smoothstep(0.45, 0.85, dd));
            vec3 halo = exp(-dd * dd * 0.85) * 0.35;
            vec3 orbCol = mix(pal(uChordHue + band * 0.85), vec3(1.0, 0.96, 0.9), 0.16);
            bokeh += orbCol * (disc * 0.52 + halo * 0.48) * (0.28 + 1.25 * s * s) * lights;
        }
    }

    return sky + starCol * (0.45 + 0.55 * lights) + bokeh;
}

vec3 render(vec2 uv) {
    vec2 p = aspectPos(uv);
    float t = uSceneTime * 0.45;

    // 1 проход по воде -> нормаль и кривизна.
    vec3 wf = waterField(p, t);
    vec2 grad = wf.xy;
    vec3 n = normalize(vec3(-grad * 0.95, 1.0));
    float focus = pow(clamp(wf.z * 0.010, 0.0, 2.0), 1.35);

    // 1. Глубина воды и мягкая ячейковая каустика на дне (2 вызова вместо 4 + аппаратная RGB-дисперсия).
    vec2 refr = p - clamp(grad * 0.06, vec2(-0.14), vec2(0.14));
    vec2 disp = clamp(grad * 0.0055, vec2(-0.01), vec2(0.01));

    vec3 deepCol = palDark() * 0.065;
    vec3 floorCol = deepCol;
    if (caustics > 0.01) {
        float c1 = voronoiCaustic(refr * 4.5 + vec2(t * 0.12, -t * 0.08), t);
        float c2 = voronoiCaustic(refr * 7.2 - vec2(t * 0.09, t * 0.11), t * 1.2);
        vec2 dc = vec2(dFdx(c1), dFdy(c1)) * (uResolution.y * 0.012);
        float dShift = clamp(dot(dc, disp * 120.0), -0.35, 0.35);
        vec3 caust = clamp(vec3(c1 + dShift, c1, c1 - dShift), 0.0, 1.5) * 0.65 + vec3(c2) * 0.35;
        vec3 caustTint = mix(palBright(), pal(uChordHue + 0.28), 0.45);
        floorCol += caustTint * caust * (0.055 + 0.095 * uLevel) * caustics;

        float dirShade = 0.35 + 0.65 * smoothstep(-0.3, 0.8, dot(normalize(grad + 1e-4), normalize(vec2(-0.55, 0.48))));
        floorCol += mix(caustTint, vec3(1.0), 0.3) * focus * dirShade * 0.22 * caustics;
    }

    // 2. Отражение ночного мира в тёмном зеркале воды (1 проход вместо 3!).
    vec3 view = vec3(0.0, 0.0, 1.0);
    vec3 refl = reflect(-view, n);
    vec2 reflPos = p + refl.xy * 0.42;
    vec3 mirrorCol = reflectedWorld(reflPos, disp * 1.1, t);

    float fres = 0.22 + 0.78 * pow(1.0 - max(n.z, 0.0), 2.4);
    vec3 col = mix(floorCol, mirrorCol, fres);

    // 3. Короткий цветной отблеск на свежем кольце удара (на дропе — ярче).
    for (int i = 0; i < DROPS; i++) {
        vec4 d = uDrops[i];
        if (d.w < 0.5 || d.y > 1.6) continue;
        float dist = length(p - dropPos(d.x));
        float r = d.y * (0.28 + 0.08 * (0.42 + 0.58 * d.z));
        float ring = exp(-pow((dist - r) / (0.03 + 0.035 * d.y), 2.0));
        float fade = exp(-d.y * 2.1) * d.z;
        col += pal(uChordHue + uDropBands[i] * 0.4) * ring * fade * (0.16 + 0.14 * uDrop);
    }

    // 4. Острые стеклянные блики на крутых гребнях волн.
    vec3 l1 = normalize(vec3(-0.55, 0.48, 0.68));
    vec3 l2 = normalize(vec3(0.62, -0.38, 0.68));
    float s1 = pow(max(dot(reflect(-l1, n), view), 0.0), 150.0);
    float s2 = pow(max(dot(reflect(-l2, n), view), 0.0), 120.0);
    col += mix(pal(uChordHue), vec3(1.0), 0.55) * s1 * 1.45;
    col += mix(pal(uChordHue + 0.48), vec3(1.0), 0.4) * s2 * 1.05;

    return col;
}
