// title: Арфа
// palette: Синтвейв
// palettes: Синтвейв, Неон, Полночь, Океан, Закат, Аврора, Гранат, Перламутр, Медь и чернила, Радуга
// bloom: 0.45
// threshold: 0.68
// exposure: 1.0
// param: count = 12 [6, 16] Число струн
// param: amp = 0.65 [0.15, 1.6] Амплитуда струн auto=energy:0.45..1.1
// param: voice = 1.0 [0.2, 2.0] Лента голоса
// param: voices = 0.85 [0, 1.5] Бас и верха
// param: scroll = 1.0 [0.4, 2.2] Скорость ленты
// param: trail = 0.992 [0.97, 0.998] Длина ленты
// param: sparks = 0.75 [0, 1.8] Искры и резонанс
//
// Трёхголосная световая арфа-партитура на живых струнах:
// - Голос (главная шёлковая лента): следует за мелодией (uPitch), меняет
//   оттенок на новой фразе, делает глиссандо по пройденным струнам и пускает
//   кольца резонанса на протяжных нотах.
// - Бас и гармония (нижняя партия): тёплая глубокая лента на нижних струнах,
//   идёт за центром тяжести баса и корнем текущего аккорда.
// - Воздух и верха (верхняя партия): тонкая мерцающая нить на верхних струнах,
//   отслеживает пики высоких частот, хэты и арпеджио.

const float PEN_X = 0.76;
const float LOW = 0.13;
const float HIGH = 0.87;

float pitchY(float pitch) { return mix(LOW, HIGH, clamp(pitch, 0.0, 1.0)); }

float sdSeg(vec2 p, vec2 a, vec2 b) {
    vec2 pa = p - a, ba = b - a;
    float h = clamp(dot(pa, ba) / max(dot(ba, ba), 1e-8), 0.0, 1.0);
    return length(pa - ba * h);
}

// Спектральный центр тяжести в диапазоне [lo..hi] в момент age секунд назад
// (сглаженный по трём моментам — линия идёт плавно, без дрожи).
float bandCentroid(float lo, float hi, float age) {
    float num = 0.0, den = 1e-4;
    for (int i = 0; i < 6; i++) {
        float u = (float(i) + 0.5) / 6.0;
        float x = mix(lo, hi, u);
        float s = 0.5 * spectrumAt(x, age)
                + 0.3 * spectrumAt(x, age + 0.06)
                + 0.2 * spectrumAt(x, age + 0.12);
        float w = s * s;
        num += u * w;
        den += w;
    }
    return num / den;
}

// Высота басовой партии (нижняя треть арфы: 0.03..0.30) — центр баса + сдвиг аккорда.
float bassPitch(float age) {
    float c = bandCentroid(0.02, 0.28, age);
    float chordLift = 0.5 - 0.5 * cos(uChordHue * TAU);
    return mix(0.03, 0.29, clamp(c * 0.65 + chordLift * 0.35, 0.0, 1.0));
}

// Высота партии верхов (верхняя четверть арфы: 0.72..0.98) — центр высоких частот.
float highPitch(float age) {
    float c = bandCentroid(0.46, 0.96, age);
    return mix(0.72, 0.98, clamp(c, 0.0, 1.0));
}

// ---------- проход 1: три самостоятельные партии партитуры ----------

vec3 render(vec2 uv) {
    float shift = scroll * 0.088 * uDelta;
    float age = clamp((PEN_X - uv.x) / PEN_X, 0.0, 1.0);
    float mt = uSceneTime;

    // У пера линии чёткие; уходя влево, мягко распускаются шёлковыми волокнами.
    float swirlY = (noise(vec2(uv.x * 4.5 + mt * 0.25, uv.y * 5.5 - mt * 0.18)) - 0.5) * 0.0024 * age * age;
    vec2 baseUv = clamp(uv + vec2(shift, swirlY), vec2(0.001), vec2(0.999));

    float split = 0.0016 * age * age * (0.4 + 0.6 * noise(vec2(uv.x * 9.0, mt * 0.4)));
    vec3 c0 = texture(uPrev, baseUv).rgb;
    vec3 cUp = texture(uPrev, clamp(baseUv + vec2(0.0, split), vec2(0.001), vec2(0.999))).rgb;
    vec3 cDn = texture(uPrev, clamp(baseUv - vec2(0.0, split), vec2(0.001), vec2(0.999))).rgb;
    vec3 prev = mix(c0, 0.5 * (cUp + cDn), smoothstep(0.18, 0.95, age) * 0.38);

    vec3 col = prev * perFrame(trail);
    col *= smoothstep(PEN_X + 0.003, PEN_X - 0.002, uv.x);

    vec2 asp = vec2(aspect(), 1.0);
    vec2 p = uv * asp;

    // 1. ГЛАВНАЯ ПАРТИЯ: Голос / Мелодия (плетёная шёлковая лента)
    float strength = uMelody * smoothstep(0.06, 0.38, uPitchConf) * voice;
    if (strength > 0.01) {
        vec2 a = vec2(PEN_X - shift, pitchY(uPitchPrev)) * asp;
        vec2 b = vec2(PEN_X, pitchY(uPitch)) * asp;

        float phraseHue = uChordHue + fract(uVoiceSeed * 0.381966) * 0.55 + uPitch * 0.18;
        vec3 mainCol = mix(pal(phraseHue), vec3(1.0, 0.97, 0.92), 0.28);
        vec3 silkCol = pal(phraseHue + 0.22);

        float d = sdSeg(p, a, b);
        float w = (0.0016 + 0.0062 * uLevel) * (0.55 + 0.45 * clamp(strength, 0.0, 1.3));
        float core = exp(-(d * d) / (w * w));
        float glowBand = exp(-d * 56.0) * 0.16;
        col += mainCol * (core * 0.78 + glowBand) * clamp(strength, 0.0, 1.4);

        float braid = 0.0062 * (0.4 + 0.6 * uLevel);
        float ph = mt * 4.2 + uVoiceSeed * 3.1;
        vec2 off1 = vec2(0.0, sin(ph) * braid);
        vec2 off2 = vec2(0.0, -sin(ph * 0.73 + 1.4) * braid * 1.15);
        float d1 = sdSeg(p, a + off1, b + off1);
        float d2 = sdSeg(p, a + off2, b + off2);
        float wf = w * 0.44;
        col += silkCol * (exp(-(d1 * d1) / (wf * wf)) + exp(-(d2 * d2) / (wf * wf))) * 0.24 * clamp(strength, 0.0, 1.4);
    }

    // 2. НИЖНЯЯ ПАРТИЯ: Бас и гармония (мягкая глубокая виолончельная лента внизу)
    float bassStr = smoothstep(0.08, 0.55, uBass + 0.45 * uKick) * voices;
    if (bassStr > 0.01) {
        vec2 ba = vec2(PEN_X - shift, pitchY(bassPitch(uDelta))) * asp;
        vec2 bb = vec2(PEN_X, pitchY(bassPitch(0.0))) * asp;
        float db = sdSeg(p, ba, bb);
        float wb = (0.0028 + 0.0075 * uBass + 0.004 * uKick);
        vec3 bassCol = mix(pal(uChordHue + 0.02), palDark() * 1.8, 0.22);
        float bCore = exp(-(db * db) / (wb * wb));
        float bSoft = exp(-db * 38.0) * 0.18;
        col += bassCol * (bCore * 0.48 + bSoft) * clamp(bassStr, 0.0, 1.3);
    }

    // 3. ВЕРХНЯЯ ПАРТИЯ: Воздух / Верха / Перкуссия (тончайшая мерцающая нить наверху)
    float highStr = smoothstep(0.10, 0.55, uHigh + 0.5 * uOnset) * voices;
    if (highStr > 0.01) {
        vec2 ha = vec2(PEN_X - shift, pitchY(highPitch(uDelta))) * asp;
        vec2 hb = vec2(PEN_X, pitchY(highPitch(0.0))) * asp;
        float dh = sdSeg(p, ha, hb);
        float wh = 0.0010 + 0.0022 * uHigh;
        // Воздушное мерцание: в верхах линия лёгкая и «дышащая», не спорит с голосом.
        float shimmer = 0.55 + 0.45 * sin(uTime * 26.0 + uv.y * 40.0);
        vec3 hiCol = mix(pal(uChordHue + 0.52), vec3(1.0, 0.98, 0.94), 0.35);
        float hCore = exp(-(dh * dh) / (wh * wh));
        col += hiCol * (hCore * 0.55 + exp(-dh * 85.0) * 0.10) * shimmer * clamp(highStr, 0.0, 1.3);
    }

    // Тонкие искорки, срывающиеся с пера на скачках и атаках голоса.
    float jump = abs(uPitch - uPitchPrev);
    if (sparks > 0.01 && strength > 0.15 && (jump > 0.012 || uOnset > 0.35)) {
        for (int i = 0; i < 3; i++) {
            float fi = float(i);
            float rnd = hash12(vec2(floor(uTime * 20.0) + fi * 11.7, uPitch * 19.0));
            if (rnd > 0.55) {
                vec2 off = (vec2(hash12(vec2(rnd, 2.3)), hash12(vec2(rnd, 7.9))) - 0.5) * 0.036;
                float ds = length(p - (vec2(PEN_X, pitchY(uPitch)) * asp + off));
                col += palBright() * exp(-(ds * ds) / (0.0022 * 0.0022)) * strength * sparks * 0.28;
            }
        }
    }

    return min(col, vec3(1.8));
}

// ---------- проход 2: ювелирные струны + глиссандо + маркеры трёх партий ----------

vec3 present(vec2 uv) {
    vec2 p = aspectPos(uv);
    float t = uTime;
    float mt = uSceneTime;

    vec3 bg = palDark() * (0.025 + 0.018 * exp(-abs(p.y) * 2.8));
    bg += pal(uChordHue + 0.10) * exp(-length(p) * 2.8) * (0.02 + 0.045 * uBass + 0.08 * uDrop);

    int nStrings = clamp(int(floor(count + 0.5)), 6, 16);
    float pin = sin(clamp(uv.x, 0.0, 1.0) * PI);
    float melActive = uMelody * smoothstep(0.08, 0.40, uPitchConf);

    float loP = min(uPitch, uPitchPrev);
    float hiP = max(uPitch, uPitchPrev);
    float jumpP = hiP - loP;

    float curBassP = bassPitch(0.0);
    float curHighP = highPitch(0.0);
    float bassStr = smoothstep(0.08, 0.55, uBass + 0.45 * uKick) * voices;
    float highStr = smoothstep(0.10, 0.55, uHigh + 0.5 * uOnset) * voices;

    vec3 stringsCol = vec3(0.0);

    for (int i = 0; i < 16; i++) {
        if (i >= nStrings) break;
        float fi = float(i);
        float band = (fi + 0.5) / float(nStrings);
        float yBase = mix(LOW, HIGH, band);

        float s = 0.25 * spectrum(band - 0.03) + 0.5 * spectrum(band) + 0.25 * spectrum(band + 0.03);

        float pluck = 0.0;
        float wavePulse = 0.0;
        for (int k = 0; k < DROPS; k++) {
            vec4 d = uDrops[k];
            if (d.w < 0.5 || d.y > 1.25) continue;
            float isKick = step(0.85, d.z);
            float targetBand = isKick > 0.5 ? curBassP : uDropBands[k];
            float match = exp(-pow((band - targetBand) * 5.2, 2.0));
            float env = exp(-d.y * 3.4) * d.z;
            pluck = max(pluck, match * env);

            float originX = isKick > 0.5 ? 0.5 : PEN_X;
            float travel = d.y * (0.95 + 0.35 * isKick);
            float pulseX = exp(-pow((abs(uv.x - originX) - travel) / 0.042, 2.0));
            wavePulse += pulseX * match * env * sparks;
        }

        // Резонанс струн со всеми тремя партиями: голос (+глиссандо), бас и верха!
        float melTouch = melActive * exp(-pow((band - uPitch) * 9.0, 2.0));
        float gliss = melActive
            * smoothstep(loP - 0.035, loP + 0.005, band)
            * smoothstep(hiP + 0.035, hiP - 0.005, band)
            * smoothstep(0.012, 0.07, jumpP);
        float melRes = max(melTouch, gliss * 1.15);
        float bassRes = bassStr * exp(-pow((band - curBassP) * 8.5, 2.0)) * 0.55;
        float highRes = highStr * exp(-pow((band - curHighP) * 9.0, 2.0)) * 0.45;

        float energy = clamp(s * 0.80 + pluck * 0.70 + bassRes + highRes + melRes * 0.95 + uDrop * 0.45, 0.0, 1.7);

        float freq = 14.0 + band * 34.0;
        float ph = fi * 1.618;
        float wave = sin(uv.x * PI) * sin(t * freq + ph)
                   + 0.40 * sin(uv.x * 2.0 * PI) * sin(t * freq * 1.51 + ph * 1.3)
                   + 0.18 * sin(uv.x * 3.0 * PI) * sin(t * freq * 2.04 - ph);
        float penProx = exp(-pow((uv.x - PEN_X) / 0.12, 2.0));
        float disp = wave * pin * (0.002 + 0.018 * energy * energy * (1.15 - 0.45 * band)) * amp;
        disp += sin((uv.x - PEN_X) * 48.0 - t * 26.0) * penProx * melRes * 0.005 * amp;

        float dy = abs(uv.y - (yBase + disp));

        float thick = (0.00085 + 0.0007 * (1.0 - band)) * (1.0 + 0.35 * energy);
        float core = exp(-(dy * dy) / (thick * thick));
        float halo = exp(-dy * 95.0) * (0.04 + 0.11 * energy);

        vec3 strCol = pal(uChordHue + band * 0.72 + mt * 0.012);
        vec3 hotCol = mix(strCol, vec3(1.0, 0.97, 0.92), clamp(0.14 + 0.26 * energy + 0.28 * melRes, 0.0, 0.62));

        float localBoost = 1.0 + wavePulse * 1.15 + (melRes + bassRes * 0.5 + highRes * 0.5) * penProx * 1.2;
        float bright = (0.10 + 0.44 * energy) * localBoost;
        stringsCol += (hotCol * core * 0.85 + strCol * halo) * bright;

        if (sparks > 0.01 && pluck > 0.15) {
            float cell = floor(uv.x * 54.0);
            float rSpark = hash12(vec2(cell + fi * 19.0, floor(t * 14.0)));
            if (rSpark > 0.93) {
                float sx = (cell + 0.5) / 54.0;
                float ds = length((uv - vec2(sx, yBase + disp)) * vec2(aspect(), 1.0));
                stringsCol += mix(palBright(), vec3(1.0), 0.45) * exp(-(ds * ds) / (0.0032 * 0.0032)) * pluck * sparks * 0.75;
            }
        }
    }

    vec3 ribbon = texture(uFrame, uv).rgb * smoothstep(0.0, 0.12, uv.x);

    // Перо голоса (главный ювелирный звёздный блик + кольца резонанса)
    vec2 asp = vec2(aspect(), 1.0);
    vec2 penPos = vec2(PEN_X, pitchY(uPitch));
    vec2 dVec = (uv - penPos) * asp;
    float dPen = length(dVec);
    float phraseHue = uChordHue + fract(uVoiceSeed * 0.381966) * 0.55 + uPitch * 0.18;
    vec3 penCol = mix(pal(phraseHue), vec3(1.0, 0.98, 0.94), 0.50);

    float star = exp(-(dVec.x * dVec.x) / 0.00025 - (dVec.y * dVec.y) / 0.000012)
               + exp(-(dVec.y * dVec.y) / 0.00025 - (dVec.x * dVec.x) / 0.000012);
    float dotCore = exp(-(dPen * dPen) / (0.0055 * 0.0055));
    vec3 head = penCol * (dotCore * 0.95 + star * 0.45) * melActive * voice;
    head += pal(uChordHue + 0.3) * exp(-(dPen * dPen) / (0.0035 * 0.0035)) * 0.14 * (1.0 - melActive);

    // Деликатные точки касания для баса и верхов (скромнее, чем у голоса).
    float dBass = length((uv - vec2(PEN_X, pitchY(curBassP))) * asp);
    head += pal(uChordHue + 0.02) * exp(-(dBass * dBass) / (0.0075 * 0.0075)) * bassStr * 0.45;
    float dHigh = length((uv - vec2(PEN_X, pitchY(curHighP))) * asp);
    head += mix(pal(uChordHue + 0.52), vec3(1.0), 0.45) * exp(-(dHigh * dHigh) / (0.004 * 0.004)) * highStr * 0.55;

    float sustain = smoothstep(0.20, 1.15, uVoiceLength) * melActive * sparks * voice;
    if (sustain > 0.01) {
        vec3 rings = vec3(0.0);
        for (int r = 0; r < 2; r++) {
            float phase = fract(mt * 0.65 + float(r) * 0.5);
            float rad = 0.015 + phase * 0.15;
            float ring = exp(-pow((dPen - rad) / (0.0022 + 0.003 * phase), 2.0)) * (1.0 - phase) * smoothstep(0.0, 0.1, phase);
            rings += mix(pal(phraseHue + 0.15), vec3(1.0), 0.3) * ring * 0.40;
        }
        head += rings * sustain;
    }

    return bg + stringsCol + ribbon + head;
}
