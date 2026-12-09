// title: Краски
// palette: Краски
// adapt: 0.6
// bloom: 0.2
// threshold: 0.85
// exposure: 1.0
// chromatic: 0
// param: pulse = 0.6 [0, 1] Пульсация auto=punch:0.2..0.95
// param: speed = 1.0 [0, 3] Скорость auto=energy:0.4..1.8
// param: swell = 0.7 [0, 1] Точечные волны
// param: bigWaves = 0.75 [0, 1] Широкие волны
// param: lightBeat = 0.35 [0, 1] Свет в такт
//
// Густая мокрая краска (акриловая заливка): шесть слоёв палитры перетекают
// друг в друга с гладким аналитическим рельефом ступенек и глянцевыми бликами.
// - Точечные волны: локальные вязкие 3D-вспучивания на удары бочки внутри
//   полотна, мягко подкручивающие краску и раскрывающие прожилки по гребню.
// - Широкие волны: массивные валы, заходящие из-за края экрана на каждую
//   ~третью сильную бочку, резкие акценты и дроп, прокатывая рельеф и краску
//   через большую площадь полотна.
// - Свет в такт: фоновый перекат студийного света и мягкого отражения
//   софтбокса по мокрому глянцу раз в такт; мажор/минор чуть меняет высоту и
//   теплоту света, брейкдаун успокаивает, дроп раскрывает рельеф и глянец.

const int LAYERS = 6;
const float RELIEF = 2.0;
const float GLOSS = 2.0;
const float WAVE_PAINT = 0.7;

// Гладкий value-шум вместе с точным аналитическим градиентом (без 2×2-лесенок dFdx/dFdy).
vec3 noiseD(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    vec2 du = 6.0 * f * (1.0 - f);
    float a = hash12(i);
    float b = hash12(i + vec2(1.0, 0.0));
    float c = hash12(i + vec2(0.0, 1.0));
    float d = hash12(i + vec2(1.0, 1.0));
    float k1 = b - a;
    float k2 = c - a;
    float k3 = a - b - c + d;
    return vec3(
        a + k1 * u.x + k2 * u.y + k3 * u.x * u.y,
        du * vec2(k1 + k3 * u.y, k2 + k3 * u.x)
    );
}

// 5-октавный fbm с аналитическим градиентом по правилу цепочки.
vec3 fbmD(vec2 p) {
    float v = 0.0;
    vec2 g = vec2(0.0);
    float a = 0.5;
    mat2 m = mat2(1.6, 1.2, -1.2, 1.6);
    mat2 mt = transpose(m);
    mat2 j = mat2(1.0);
    for (int i = 0; i < 5; i++) {
        vec3 n = noiseD(p);
        v += a * n.x;
        g += a * (j * n.yz);
        p = m * p;
        j = j * mt;
        a *= 0.5;
    }
    return vec3(v, g) / 0.96875;
}

vec2 hitPos(float seed) {
    vec2 rnd = vec2(hash12(vec2(seed, 1.9)), hash12(vec2(seed, 7.3))) - 0.5;
    return rnd * vec2(aspect() * 0.72, 0.62);
}

// Источник массивной волны — за пределами экрана (волна заходит широкой дугой).
vec2 edgeHitPos(float seed) {
    float ang = hash12(vec2(seed, 3.3)) * TAU;
    return vec2(cos(ang) * (aspect() * 0.5 + 0.45), sin(ang) * (0.5 + 0.45));
}

// Точечные и массивные заэкранные вязкие волны на бочку:
// - grad: наклон 3D-поверхности (блик и тень);
// - disp: мягкий пластичный сдвиг краски по гребню без эффекта «линзы»;
// - crest: интенсивность проходящего гребня (для сочности пигмента и прожилок).
void swellField(vec2 p0, float react, out vec2 grad, out vec2 disp, out float crest) {
    grad = vec2(0.0);
    disp = vec2(0.0);
    crest = 0.0;
    if (swell <= 0.001 && bigWaves <= 0.001) return;
    float reactScale = 0.55 + 0.45 * react;

    for (int i = 0; i < DROPS; i++) {
        vec4 d = uDrops[i];
        if (d.w < 0.5 || d.y < 0.0) continue;

        // Берём весомые удары (бочка / сильный акцент), чтобы полотно не рябило от хэтов.
        float heavy = smoothstep(0.55, 0.90, d.z) * (1.0 - 0.45 * smoothstep(0.35, 0.75, uDropBands[i]));
        if (heavy < 0.15) continue;

        float age = d.y;
        // Примерно каждый третий сильный удар (или особо резкий басовый акцент) пускает
        // массивный вал из-за края экрана; остальные дают локальные точечные волны.
        bool isMassive = mod(floor(d.x + 0.5), 3.0) < 0.5 || (uDropAccents[i] > 0.78 && d.z > 0.9);

        // 1. Массивная волна из-за края экрана (прокатывается через большую площадь).
        if (isMassive && bigWaves > 0.001 && age < 3.8) {
            vec2 off = p0 - edgeHitPos(d.x);
            float r = length(off);
            vec2 dir = off / (r + 1e-4);

            // Начинается сразу у кромки экрана и катится через всё полотно за ~3 с.
            float front = 0.36 + age * 0.66;
            float w = 0.22 + age * 0.055;
            float env = smoothstep(0.0, 0.26, age) * exp(-age * 0.54)
                      * heavy * bigWaves * reactScale * (1.0 + 0.50 * uDrop);

            float u = (r - front) / w;
            float g = exp(-u * u);

            float amp = 1.05 * env;
            grad += dir * ((-2.0 * u / w) * g * amp);

            // Широкий мягкий прокат массы краски с лёгким боковым сносом.
            float spin = hash12(vec2(d.x, 6.7)) < 0.5 ? -1.0 : 1.0;
            vec2 tang = vec2(-dir.y, dir.x) * spin;
            float ampD = 0.052 * env * WAVE_PAINT;
            disp += (tang * 0.65 - dir * 0.55) * g * ampD;
            crest += g * env * WAVE_PAINT * 0.9;
        }

        // 2. Точечная локальная волна внутри полотна.
        if ((!isMassive || bigWaves <= 0.001) && swell > 0.001 && age < 2.4) {
            vec2 off = p0 - hitPos(d.x);
            float r = length(off);
            vec2 dir = off / (r + 1e-4);
            float centerMask = smoothstep(0.0, 0.018, r);

            float front = 0.36 * (1.0 - exp(-age * 1.35));
            float w = 0.075 + age * 0.040;
            float env = smoothstep(0.0, 0.16, age) * exp(-age * 1.25) * heavy * swell * reactScale;

            float u = (r - front) / w;
            float g1 = exp(-u * u);
            float cw = w * 1.15;
            float g0 = exp(-(r * r) / (cw * cw)) * 0.45 * exp(-age * 1.5);

            float amp = 0.42 * env;
            vec2 dg1 = dir * ((-2.0 * u / w) * g1 * centerMask);
            vec2 dg0 = off * ((-2.0 / (cw * cw)) * g0);
            grad += (dg1 - dg0) * amp;

            // Преимущественно касательное подкручивание (div ≈ 0): весомо и без «линзы».
            float spin = hash12(vec2(d.x, 5.1)) < 0.5 ? -1.0 : 1.0;
            vec2 tang = vec2(-dir.y, dir.x) * spin;
            float ampD = 0.028 * env * WAVE_PAINT * centerMask;
            disp += (tang * 0.88 - dir * 0.22) * g1 * ampD;
            crest += g1 * env * WAVE_PAINT;
        }
    }
    crest = clamp(crest, 0.0, 1.0);
}

vec3 paintColor(float x, float e0, float e1, float aa, float veinBoost) {
    float i = floor(x);
    float k = fract(x);
    vec3 a = uColors[int(mod(i, float(LAYERS)))];
    vec3 b = uColors[int(mod(i + 1.0, float(LAYERS)))];
    // Аналитическое сглаживание границы слоя на крутых складках.
    float mid = 0.5 * (e0 + e1);
    float halfEdge = clamp(max(0.5 * (e1 - e0), aa * 0.85), 0.01, min(mid, 1.0 - mid) - 0.005);
    float edge = smoothstep(mid - halfEdge, mid + halfEdge, k);
    vec3 c = mix(a, b, edge);
    float halfW = max(0.015, 0.38 * (e1 - e0));
    float veinAA = 1.0 / (1.0 + (aa * 1.1) / halfW);
    float vein = smoothstep(mid - halfW, mid, k) * (1.0 - smoothstep(mid, mid + halfW, k));
    c = mix(c, vec3(0.97, 0.95, 0.91), vein * veinAA * (0.48 + veinBoost));
    return c;
}

vec3 render(vec2 uv) {
    vec2 p0 = aspectPos(uv);
    float react = pulse;
    float hold = holdBack();
    float exhale = uBreakdown;
    float val = (clamp(uMood, 0.0, 1.0) - 0.5) * 2.0;  // -1 минор … +1 мажор
    float crisp = clamp(0.55 * uBrightness + 0.45 * uPunch, 0.0, 1.0);

    // Вязкие волны от ударов (точечные + широкие заэкранные).
    vec2 waveGrad, waveDisp;
    float waveCrest;
    swellField(p0, react, waveGrad, waveDisp, waveCrest);

    // Постоянный масштаб и положение полотна (без вращения, зума и скачков).
    const float SCALE = 1.3;
    vec2 p = (p0 + waveDisp) * SCALE;
    float t = uSceneTime * 0.08;

    // Двухуровневое искажение краски с точными аналитическими градиентами.
    vec3 w1x = fbmD(p + vec2(0.0, t));
    vec3 w1y = fbmD(p + vec2(5.2, 1.3) - t);
    vec2 w1 = vec2(w1x.x, w1y.x);

    vec2 du2x = vec2(1.0, 0.0) + 3.0 * w1x.yz;
    vec2 du2y = vec2(0.0, 1.0) + 3.0 * w1y.yz;
    vec2 u2 = p + 3.0 * w1;

    vec3 w2x = fbmD(u2 + vec2(1.7, 9.2) + 0.5 * t);
    vec3 w2y = fbmD(u2 + vec2(8.3, 2.8) - 0.4 * t);
    vec2 w2 = vec2(w2x.x, w2y.x);
    vec2 gw2x = w2x.y * du2x + w2x.z * du2y;
    vec2 gw2y = w2y.y * du2x + w2y.z * du2y;

    vec2 du3x = vec2(1.0, 0.0) + 3.5 * gw2x;
    vec2 du3y = vec2(0.0, 1.0) + 3.5 * gw2y;
    vec2 u3 = p + 3.5 * w2;

    vec3 hd = fbmD(u3);
    float h = hd.x;
    vec2 gradH = hd.y * du3x + hd.z * du3y;

    // Деликатная фактура мазков вдоль течения — без сингулярности atan.
    vec2 flowVec = w2 - 0.5;
    float flowLen = length(flowVec);
    vec2 flowDir = flowLen > 1e-3 ? flowVec / flowLen : vec2(1.0, 0.0);
    vec2 flowPerp = vec2(-flowDir.y, flowDir.x);
    float strokeMask = smoothstep(0.0, 0.09, flowLen);
    vec2 sp = vec2(dot(u3, flowDir) * 14.0, dot(u3, flowPerp) * 3.5);
    vec3 st = noiseD(sp);
    float strokeAmp = 0.0055 * strokeMask;
    h += st.x * strokeAmp;
    gradH += (st.y * 14.0 * flowDir + st.z * 3.5 * flowPerp) * (strokeAmp * 0.45);

    vec2 gradHScreen = gradH * SCALE;
    float w1Len = length(w1);
    vec2 gradW1Len = ((w1.x * w1x.yz + w1.y * w1y.yz) / max(w1Len, 1e-4)) * SCALE;

    // Чистые слои краски: монотонное плавное течение, без скачков.
    float layer = h * 14.0 + w1Len * 3.0 + uSceneTime * 0.045;
    vec2 gradLayer = gradHScreen * 14.0 + gradW1Len * 3.0;

    // Острота кромок (буба/кики: мягкий тембр → кремовее, резкий → отчётливее).
    float e0 = mix(0.79, 0.84, crisp);
    float e1 = mix(0.92, 0.905, crisp);
    float aaLayer = length(gradLayer) / uResolution.y;

    float veinBoost = waveCrest * 0.28;
    vec3 base = paintColor(layer, e0, e1, aaLayer, veinBoost);

    // На гребне волны и с ростом энергии пигмент чуть глубже; в брейкдауне мягче.
    float luma = dot(base, vec3(0.2126, 0.7152, 0.0722));
    float rich = 0.26 * waveCrest + 0.12 * uEnergy * react + 0.12 * uDrop - 0.12 * hold * react - 0.15 * exhale;
    base = max(mix(vec3(luma), base, 1.0 + rich), 0.0);

    // Аналитическая ступенька рельефа на границе слоя + вязкие 3D-волны от ударов.
    float k = fract(layer);
    float midE = 0.5 * (e0 + e1);
    float halfE = clamp(max(0.5 * (e1 - e0), aaLayer * 0.85), 0.01, min(midE, 1.0 - midE) - 0.005);
    float e0a = midE - halfE;
    float e1a = midE + halfE;
    float tk = clamp((k - e0a) / max(e1a - e0a, 1e-3), 0.0, 1.0);
    float dStep = 6.0 * tk * (1.0 - tk) / max(e1a - e0a, 1e-3);
    vec2 stepGrad = gradLayer * (0.028 * dStep);
    stepGrad /= (1.0 + length(stepGrad) * 0.22);

    float reliefDyn = RELIEF * (1.0 - 0.10 * hold * react - 0.12 * exhale + 0.14 * uDrop);
    vec2 gradTotal = gradHScreen + waveGrad * 2.4 + stepGrad;
    vec3 n = normalize(vec3(-gradTotal * (reliefDyn * 0.11), 1.0));

    // Фоновый студийный свет: мягкий перекат угла + широкое деликатное отражение
    // софтбокса раз в такт. Заметен как живая среда, но не перебивает волны.
    vec3 lightStatic = normalize(vec3(-0.5, 0.6, 0.65));
    float drive = beatDrive();
    float hasBeat = smoothstep(0.05, 0.35, drive);
    float beatNorm = drive > 1e-3 ? beatBounce() / drive : 0.0;
    float rhythmPulse = mix(clamp(uBass * 0.65, 0.0, 1.0), 1.0 - beatNorm, hasBeat);
    float sweep = mix(sin(uSceneTime * 0.42), sin(uBarPhase * TAU), hasBeat);

    float lightAz = 2.265 + 0.58 * sweep + 0.18 * (rhythmPulse - 0.5) + 0.10 * breath();
    float lightZ = clamp(0.70 + 0.10 * val - 0.18 * rhythmPulse + 0.05 * breath(), 0.38, 0.90);
    vec2 lightXY = vec2(cos(lightAz), sin(lightAz)) * sqrt(max(0.05, 1.0 - lightZ * lightZ));
    vec3 lightLive = normalize(vec3(lightXY, lightZ));
    vec3 light = normalize(mix(lightStatic, lightLive, lightBeat));
    vec3 view = vec3(0.0, 0.0, 1.0);

    // Широкая мягкая полоса отражения (софтбокс), неспешно скользящая по полотну.
    float diag = p0.x * 0.78 + p0.y * 0.52;
    float bandPos = sweep * 0.62;
    float softbox = exp(-pow((diag - bandPos) / 0.48, 2.0)) * (0.40 + 0.60 * rhythmPulse) * lightBeat;

    float lit = max(dot(n, light), 0.0);
    float cavityAA = 1.0 / (1.0 + aaLayer * 8.0);
    float cavity = 1.0 - 0.09 * cavityAA * (1.0 - tk) * smoothstep(e0a - 0.10, e0a, k);
    float drama = 1.0 - 0.08 * hold * react - 0.06 * exhale + 0.08 * uDrop;
    float beatShade = mix(1.0, 0.90 + 0.16 * rhythmPulse + 0.16 * softbox, lightBeat);
    float diffuse = (0.35 + 0.65 * lit) * cavity * drama * beatShade;

    float specPow = mix(42.0, 74.0, crisp);
    vec3 refl = reflect(-light, n);
    float specRaw = pow(max(dot(refl, view), 0.0), specPow);
    float sheenRaw = pow(max(dot(refl, view), 0.0), 8.0);
    float glossDyn = GLOSS * (1.0 - 0.12 * hold * react - 0.12 * exhale + 0.16 * uDrop)
                   * mix(1.0, 0.88 + 0.38 * rhythmPulse + 0.42 * softbox, lightBeat);
    float spec = specRaw * (0.85 * glossDyn);
    spec = spec / (1.0 + spec * 0.38);
    float sheen = sheenRaw * (0.12 * glossDyn + 0.12 * softbox);

    vec3 specTint = mix(vec3(0.96, 0.98, 1.0), vec3(1.0, 0.96, 0.90), 0.5 + 0.35 * val);
    return base * diffuse + specTint * (spec + sheen);
}
