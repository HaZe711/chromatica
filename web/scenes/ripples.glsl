// title: Рябь
// palette: Океан
// palettes: Океан, Полночь, Аврора, Патина, Перламутр, Медь и чернила, Закат, Синтвейв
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

// Дисперсионный волновой пакет: скорость фронта постоянна (не зависит от авто-параметров,
// поэтому волны никогда не замирают и не прыгают в размере).
float wavePacket(float r, float age, float strength) {
    float front = age * (0.28 + 0.08 * strength);
    float behind = front - r;
    float env = exp(-pow((r - front) / (0.045 + 0.055 * age + 0.025 * strength), 2.0))
              + 0.42 * smoothstep(-0.01, 0.04, behind) * exp(-max(behind, 0.0) * (10.0 - 4.0 * strength));
    float k = (50.0 - 16.0 * strength) + max(behind, 0.0) * 60.0;
    float decay = exp(-age * (0.78 - 0.14 * strength)) / (1.0 + r * 4.0);
    float rise = smoothstep(0.0, 0.045, age);
    return sin((r - front) * k) * env * decay * rise * strength;
}

// Деликатные капли дождя: время идёт строго от uSceneTime (монотонно, без остановок).
float rainLayer(vec2 p, float t, float amount) {
    if (amount < 0.01) return 0.0;
    vec2 g = p * 3.5;
    vec2 id = floor(g);
    vec2 f = fract(g);
    float sum = 0.0;
    for (int j = -1; j <= 1; j++) {
        for (int i = -1; i <= 1; i++) {
            vec2 off = vec2(float(i), float(j));
            vec2 cid = id + off;
            float phase = hash12(cid * 1.37 + 2.1);
            float cycle = floor(t * 0.52 + phase);
            float age = fract(t * 0.52 + phase);
            if (hash12(cid + cycle * 7.13) > clamp(0.10 + 0.34 * amount, 0.0, 0.50)) continue;
            vec2 center = off + 0.22 + 0.56 * vec2(hash12(cid + cycle * 3.1), hash12(cid + cycle * 9.7));
            float r = length(f - center);
            float front = age * 0.62;
            float ring = sin((r - front) * 20.0) * exp(-pow((r - front) / (0.14 + 0.10 * age), 2.0));
            sum += ring * exp(-age * 3.4) * smoothstep(0.0, 0.14, age);
        }
    }
    return sum * 0.0045 * amount;
}

float waterHeight(vec2 p, float t) {
    // Тихая живая зыбь.
    float h = 0.007 * (
        noise(p * 4.8 + vec2(t * 0.35, t * 0.24)) +
        0.5 * noise(p * 10.5 - vec2(t * 0.48, -t * 0.30)) - 0.75
    );

    float halfW = aspect() * 0.5;
    float halfH = 0.5;
    float wobble = (noise(p * 4.5 + vec2(t * 0.22, -t * 0.16)) - 0.5) * 0.014;

    for (int i = 0; i < DROPS; i++) {
        vec4 d = uDrops[i];
        if (d.w < 0.5 || d.y > 4.5) continue;
        vec2 o = dropPos(d.x);
        float s = 0.42 + 0.58 * d.z;
        float w = wavePacket(length(p - o) + wobble, d.y, s);

        // Отражение от ближайшей границы экрана.
        float dxEdge = halfW - abs(o.x);
        float dyEdge = halfH - abs(o.y);
        vec2 mirror = dxEdge < dyEdge
            ? vec2(sign(o.x) * (halfW * 2.0) - o.x, o.y)
            : vec2(o.x, sign(o.y) * (halfH * 2.0) - o.y);
        w += 0.32 * wavePacket(length(p - mirror) + wobble, d.y, s * 0.85);

        h += w * 0.056 * waves;
    }

    float rainAmt = rain * (0.12 + 0.88 * clamp(uHigh * 0.7 + uDensity * 0.5, 0.0, 1.0));
    h += rainLayer(p, t, rainAmt) * waves;
    return h;
}

// Настоящая ячейковая каустика Вороного с мягким искажением воды (без угловатых прямых).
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

// Отражение ночного неба, звёзд и далёких расфокусированных огней-боке на воде.
vec3 reflectedWorld(vec2 q, float t) {
    // 1. Ночное небо и мягкое свечение туманности (база всегда глубокая через palDark).
    vec3 dark = palDark();
    float cloud1 = fbm(q * 1.45 + vec2(t * 0.04, -t * 0.03));
    float cloud2 = fbm(q * 2.9 - vec2(t * 0.05, t * 0.04) + cloud1 * 0.6);
    vec3 sky = mix(dark * 0.10,
                   mix(dark, pal(uChordHue + 0.18), 0.55) * 0.18,
                   smoothstep(0.28, 0.82, cloud1));
    sky += pal(uChordHue + 0.52) * smoothstep(0.45, 0.88, cloud2) * (0.08 + 0.13 * uEnergy);

    // 2. Звёзды (при проходе волны они растягиваются в тонкие сияющие штрихи!).
    vec3 starCol = vec3(0.0);
    for (int layer = 0; layer < 2; layer++) {
        float sc = layer == 0 ? 22.0 : 38.0;
        vec2 g = q * sc + vec2(t * 0.05, 0.0);
        vec2 id = floor(g);
        vec2 f = fract(g);
        float r = hash12(id + float(layer) * 31.7);
        if (r > 0.945) {
            vec2 c = 0.2 + 0.6 * vec2(hash12(id + 3.1), hash12(id + 8.7));
            float d = length(f - c);
            float twinkle = 0.65 + 0.35 * sin(t * 2.5 + r * 40.0);
            vec3 tint = mix(vec3(0.85, 0.92, 1.0), pal(hash12(id + 12.0)), 0.45);
            starCol += tint * exp(-d * d * 95.0) * twinkle * (layer == 0 ? 1.15 : 0.65);
        }
    }

    // 3. Далёкие мягкие огни-боке в отражении: каждый слушает свою полосу спектра.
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
            float d = length(q - base) / rad;
            // Мягкий диск боке с чуть более ярким ободком, как у реального объектива.
            float disc = (1.0 - smoothstep(0.65, 1.15, d)) * (0.65 + 0.45 * smoothstep(0.45, 0.85, d));
            float halo = exp(-d * d * 0.85) * 0.35;
            vec3 orbCol = mix(pal(uChordHue + band * 0.85), vec3(1.0, 0.96, 0.9), 0.16);
            bokeh += orbCol * (disc * 0.52 + halo * 0.48) * (0.28 + 1.25 * s * s) * lights;
        }
    }

    return sky + starCol * (0.45 + 0.55 * lights) + bokeh;
}

vec3 render(vec2 uv) {
    vec2 p = aspectPos(uv);
    float t = uSceneTime * 0.45;

    const float e = 0.0022;
    float hC = waterHeight(p, t);
    float hL = waterHeight(p - vec2(e, 0.0), t);
    float hR = waterHeight(p + vec2(e, 0.0), t);
    float hD = waterHeight(p - vec2(0.0, e), t);
    float hU = waterHeight(p + vec2(0.0, e), t);

    vec2 grad = vec2(hR - hL, hU - hD) / (2.0 * e);
    vec3 n = normalize(vec3(-grad * 0.95, 1.0));

    // Кривизна волн для локальных световых дуг.
    float curv = -(hL + hR + hU + hD - 4.0 * hC) / (e * e);
    float focus = pow(clamp(curv * 0.010, 0.0, 2.0), 1.35);

    // 1. Глубина воды и мягкая ячейковая каустика на дне.
    vec2 refr = p - clamp(grad * 0.06, vec2(-0.14), vec2(0.14));
    vec2 disp = clamp(grad * 0.0055, vec2(-0.01), vec2(0.01));

    vec3 deepCol = palDark() * 0.065;
    vec3 floorCol = deepCol;
    if (caustics > 0.01) {
        float c1 = voronoiCaustic(refr * 4.5 + vec2(t * 0.12, -t * 0.08), t);
        float c2 = voronoiCaustic(refr * 7.2 - vec2(t * 0.09, t * 0.11), t * 1.2);
        float cR = voronoiCaustic((refr + disp * 1.5) * 4.5 + vec2(t * 0.12, -t * 0.08), t);
        float cB = voronoiCaustic((refr - disp * 1.5) * 4.5 + vec2(t * 0.12, -t * 0.08), t);
        vec3 caust = vec3(cR, c1, cB) * 0.65 + vec3(c2) * 0.35;
        vec3 caustTint = mix(palBright(), pal(uChordHue + 0.28), 0.45);
        floorCol += caustTint * caust * (0.055 + 0.095 * uLevel) * caustics;

        float dirShade = 0.35 + 0.65 * smoothstep(-0.3, 0.8, dot(normalize(grad + 1e-4), normalize(vec2(-0.55, 0.48))));
        floorCol += mix(caustTint, vec3(1.0), 0.3) * focus * dirShade * 0.22 * caustics;
    }

    // 2. Отражение ночного мира в тёмном зеркале воды (волны красиво ломают огни и звёзды!).
    vec3 view = vec3(0.0, 0.0, 1.0);
    vec3 refl = reflect(-view, n);
    // Смещение отражения по нормали: на гребнях отражённые огни растягиваются в жидкие дуги.
    vec2 reflPos = p + refl.xy * 0.42;
    vec3 reflR = reflectedWorld(reflPos + disp * 1.1, t);
    vec3 reflG = reflectedWorld(reflPos, t);
    vec3 reflB = reflectedWorld(reflPos - disp * 1.1, t);
    vec3 mirrorCol = vec3(reflR.r, reflG.g, reflB.b);

    // Базовый Френель: даже на спокойной глади видна глубина отражения, на гребнях — почти зеркало.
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
