// title: Арфа
// palette: Синтвейв
// palettes: Синтвейв, Неон, Полночь, Океан, Закат, Аврора, Гранат, Перламутр, Медь и чернила, Радуга
// bloom: 0.44
// threshold: 0.68
// exposure: 1.0
// param: count = 12 [6, 16] Число струн
// param: amp = 0.65 [0.15, 1.6] Амплитуда струн auto=energy:0.45..1.1
// param: voice = 1.0 [0.2, 2.0] Комета голоса
// param: voices = 0.85 [0, 1.5] Бас и верха
// param: scroll = 1.15 [0.4, 2.2] Скорость полёта
// param: trail = 0.991 [0.97, 0.998] Длина хвостов
// param: sparks = 0.85 [0, 1.8] Звёздная пыль
// param: backdrop = 0.55 [0, 1.5] Фон космоса
//
// Кометы на живой световой арфе: три музыкальные партии скользят вдоль
// вибрирующих струн по плавным инерционным траекториям, как светящиеся кометы
// с двойными хвостами (мягкая ионная лента + дымка звёздной пыли).
// - Главная комета (Голос): не скачет резко по вертикали, а описывает плавные
//   дуги, разворачивая голову по направлению полёта, перебирая струны на пути
//   и рассыпая звёздную пыль на сменах фраз и скачках; в паузах мягко тает.
// - Нижняя комета (Бас и гармония): тёплая, инерционная, пульсирует на бочку.
// - Верхний метеор (Верха и воздух): лёгкая быстрая искра с мерцающим следом.

const float PEN_X = 0.78;
const float LOW = 0.13;
const float HIGH = 0.87;

float pitchY(float pitch) { return mix(LOW, HIGH, clamp(pitch, 0.0, 1.0)); }

float sdSeg(vec2 p, vec2 a, vec2 b) {
    vec2 pa = p - a, ba = b - a;
    float h = clamp(dot(pa, ba) / max(dot(ba, ba), 1e-8), 0.0, 1.0);
    return length(pa - ba * h);
}

// Кодирование плавного состояния комет в альфа-канал uPrev (строка y == 0, слоты 0..7).
float encPos(float y) { return 0.1 + 0.8 * clamp(y, 0.0, 1.0); }
float decPos(float r) { return clamp((r - 0.1) / 0.8, 0.0, 1.0); }
float encVel(float v) { return 0.5 + clamp(v * 0.10, -0.48, 0.48); }
float decVel(float r) { return (r - 0.5) / 0.10; }
float readSlot(sampler2D tex, int slot) { return texelFetch(tex, ivec2(slot, 0), 0).a; }

// Пружинный шаг (слегка демпфированный): плавные дуги без резких углов и дрожи.
void springStep(inout float pos, inout float vel, float target, float omega, float zeta, float dt) {
    float acc = omega * omega * (target - pos) - 2.0 * zeta * omega * vel;
    vel = clamp(vel + acc * dt, -4.5, 4.5);
    pos = clamp(pos + vel * dt, 0.0, 1.0);
}

// Компактная голова кометы, ориентированная вдоль направления полёта dir.
// Возвращает vec3(точечное ядро, мягкая каплевидная кома, тонкий звёздный блик).
vec3 cometHead(vec2 dVec, vec2 dir, float rad, float tailStretch) {
    vec2 nrm = vec2(-dir.y, dir.x);
    float along = dot(dVec, dir);
    float perp = dot(dVec, nrm);

    // Спереди (along > 0) упругий лобовой фронт, сзади — каплевидная кома, сужающаяся в хвост.
    float sx = along > 0.0 ? along * 1.95 : along / tailStretch;
    float narrow = 1.0 + max(-along, 0.0) * 18.0;
    vec2 q = vec2(sx, perp * narrow) / max(rad, 0.001);
    float dComa = length(q);
    float coma = exp(-dComa * dComa * 1.45) * 0.62 + exp(-dComa * 2.2) * 0.38;

    // Маленькое плотное ядро-жемчужина в передней части комы.
    float dNuc = length(vec2(along - rad * 0.12, perp) / max(rad * 0.40, 0.0008));
    float nucleus = exp(-dNuc * dNuc * 1.85);

    // Тонкий 4-лучевой звёздный блик (едва заметный, для кометной искристости).
    float glint = exp(-abs(dVec.x) * (1.8 / rad)) * exp(-abs(dVec.y) * (0.30 / rad))
                + exp(-abs(dVec.y) * (1.8 / rad)) * exp(-abs(dVec.x) * (0.30 / rad));
    glint *= exp(-length(dVec) / (rad * 3.2));

    return vec3(nucleus, coma, glint);
}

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

float bassPitch(float age) {
    float c = bandCentroid(0.02, 0.28, age);
    float chordLift = 0.5 - 0.5 * cos(uChordHue * TAU);
    return mix(0.04, 0.29, clamp(c * 0.65 + chordLift * 0.35, 0.0, 1.0));
}

float highPitch(float age) {
    float c = bandCentroid(0.46, 0.96, age);
    return mix(0.73, 0.97, clamp(c, 0.0, 1.0));
}

// ---------- проход 1: физика комет + двойные хвосты + пыль переходов ----------

vec3 render(vec2 uv) {
    float dt = clamp(uDelta, 0.001, 0.05);
    float shift = scroll * 0.105 * dt;
    float age = clamp((PEN_X - uv.x) / PEN_X, 0.0, 1.0);
    float mt = uSceneTime;

    // Читаем предыдущее плавное состояние 3 комет из служебной строки uPrev.a.
    // Слот 8 хранит маркер инициализации (0.421), чтобы первый кадр не стартовал с 1.0/0.0.
    bool init = abs(readSlot(uPrev, 8) - 0.421) > 0.02;
    float rawVY = readSlot(uPrev, 0);

    float vYPrev = init ? uPitch : decPos(rawVY);
    float vVel   = init ? 0.0    : decVel(readSlot(uPrev, 1));
    float vVis   = init ? 0.0    : readSlot(uPrev, 2);
    float vBurst = init ? 0.0    : readSlot(uPrev, 3);

    float targetB = bassPitch(0.0);
    float bYPrev  = init ? targetB : decPos(readSlot(uPrev, 4));
    float bVel    = init ? 0.0     : decVel(readSlot(uPrev, 5));

    float targetH = highPitch(0.0);
    float hYPrev  = init ? targetH : decPos(readSlot(uPrev, 6));
    float hVel    = init ? 0.0     : decVel(readSlot(uPrev, 7));
    float vHold   = init ? 0.0     : readSlot(uPrev, 9);

    // Плавное обновление главной кометы: мягкий легато-полёт и плавное появление/растворение.
    float melLive = uMelody * smoothstep(0.06, 0.36, uPitchConf);
    float vY = vYPrev;
    if (melLive > 0.04) {
        springStep(vY, vVel, uPitch, 15.5, 0.88, dt);
    } else {
        // В паузе комета не дёргается, а мягко доплывает по инерции, тая в звёздную пыль.
        vVel *= exp(-dt * 4.5);
        vY = clamp(vY + vVel * dt, 0.0, 1.0);
    }

    float visRate = melLive > vVis ? 9.5 : 2.5;
    vVis = mix(vVis, melLive, 1.0 - exp(-dt * visRate));

    // Импульс перехода: вспыхивает при смене фразы или заметном перелёте между нотами.
    float pitchGap = abs(uPitch - vYPrev) * step(0.05, melLive);
    float phraseOn = smoothstep(0.22, 0.0, uVoiceLength) * melLive;
    float burstTarget = clamp(pitchGap * 2.6 + phraseOn * 0.75 + uOnset * melLive * 0.35, 0.0, 1.0);
    vBurst = max(vBurst * exp(-dt * 3.4), burstTarget);

    // Плавные траектории баса (тяжёлая инерция) и верхов (лёгкий, но без ступенек).
    float bY = bYPrev;
    springStep(bY, bVel, targetB, 8.5, 0.94, dt);

    float hY = hYPrev;
    springStep(hY, hVel, targetH, 18.0, 0.92, dt);

    // Честный детектор протяжной ноты: держится высота (с допуском на вибрато) +
    // уверенная громкость голоса. При смене ноты или спаде громкости быстро гаснет.
    float voiceLoud = smoothstep(0.14, 0.44, max(uLevel, uMid * 1.15))
                    * smoothstep(0.18, 0.55, uMelody)
                    * smoothstep(0.20, 0.48, uPitchConf);
    float pitchSteady = smoothstep(0.075, 0.022, abs(uPitch - vYPrev))
                      * smoothstep(0.95, 0.28, abs(vVel));
    float holding = min(voiceLoud, pitchSteady);
    if (holding > 0.18) {
        vHold = clamp(vHold + dt * 1.15 * holding, 0.0, 1.0);
    } else {
        vHold *= exp(-dt * 5.2);
    }

    // Сохраняем новое состояние в альфу первых 10 пикселей нижней строки.
    ivec2 px = ivec2(gl_FragCoord.xy);
    sceneState = 1.0;
    if (px.y == 0) {
        if (px.x == 0)      sceneState = encPos(vY);
        else if (px.x == 1) sceneState = encVel(vVel);
        else if (px.x == 2) sceneState = clamp(vVis, 0.0, 1.0);
        else if (px.x == 3) sceneState = clamp(vBurst, 0.0, 1.0);
        else if (px.x == 4) sceneState = encPos(bY);
        else if (px.x == 5) sceneState = encVel(bVel);
        else if (px.x == 6) sceneState = encPos(hY);
        else if (px.x == 7) sceneState = encVel(hVel);
        else if (px.x == 8) sceneState = 0.421;
        else if (px.x == 9) sceneState = clamp(vHold, 0.0, 1.0);
    }

    // Дрейф хвоста влево + лёгкий солнечный ветер + плавное сужение к кончику.
    // Внешние края шлейфа тают быстрее центральной оси, поэтому хвост мягко и ровно
    // стягивается от комы в единое светящееся остриё без параллельных «волосков».
    float windY = (noise(vec2(uv.x * 3.2 + mt * 0.20, uv.y * 3.5 - mt * 0.14)) - 0.5) * 0.0014 * age * age;
    vec2 baseUv = clamp(uv + vec2(shift, windY), vec2(0.001), vec2(0.999));

    float py = 1.0 / max(uResolution.y, 360.0);
    vec3 c0 = texture(uPrev, baseUv).rgb;
    vec3 cU = texture(uPrev, clamp(baseUv + vec2(0.0, py), vec2(0.001), vec2(0.999))).rgb;
    vec3 cD = texture(uPrev, clamp(baseUv - vec2(0.0, py), vec2(0.001), vec2(0.999))).rgb;

    vec3 soft = 0.84 * c0 + 0.08 * (cU + cD);
    float lS = max(soft.r, max(soft.g, soft.b));
    float lU = max(cU.r, max(cU.g, cU.b));
    float lD = max(cD.r, max(cD.g, cD.b));
    float ridge = lS / max(max(lS, max(lU, lD)), 1e-4);

    // Плавный конус сужения: у головы шлейф полный, дальше стягивается в остриё.
    float taperRate = clamp((18.0 + 24.0 * age) * dt, 0.0, 0.72);
    float taper = mix(1.0, ridge * ridge, taperRate);
    vec3 prev = soft * taper;

    vec3 col = prev * perFrame(trail);
    col *= smoothstep(PEN_X + 0.008, PEN_X - 0.002, uv.x);

    vec2 asp = vec2(aspect(), 1.0);
    vec2 p = uv * asp;

    // 1. ХВОСТ ГЛАВНОЙ КОМЕТЫ (Голос): мягкая шёлковая ионная лента + облако пыли
    float strength = vVis * voice;
    float phraseHue = uChordHue + fract(uVoiceSeed * 0.381966) * 0.55 + vY * 0.18;

    if (strength > 0.01) {
        vec2 a = vec2(PEN_X - shift, pitchY(vYPrev)) * asp;
        vec2 b = vec2(PEN_X, pitchY(vY)) * asp;
        float d = sdSeg(p, a, b);
        float glide = clamp(abs(vVel) * 0.35 + vBurst * 0.65, 0.0, 1.2);

        // Мягкий двойной хвост без жёсткой кромки: при перелёте расширяется пылевым веером.
        float wIon = (0.0036 + 0.0048 * uLevel) * (0.72 + 0.32 * clamp(strength, 0.0, 1.2));
        float wDust = wIon * (2.5 + 1.3 * glide);
        vec3 ionCol = mix(pal(phraseHue), vec3(1.0, 0.97, 0.92), 0.22);
        vec3 dustCol = pal(phraseHue + 0.22);

        float wisp = 0.86 + 0.14 * noise(p * 7.5 + vec2(mt * 1.1, -mt * 0.6));
        float ion = exp(-(d * d) / (wIon * wIon));
        float dust = exp(-(d * d) / (wDust * wDust)) * wisp;
        col += (ionCol * ion * 0.30 + dustCol * dust * (0.14 + 0.09 * glide)) * clamp(strength, 0.0, 1.3);

        // Звёздная пыль, срывающаяся с хвоста — особенно богатая на дугах перелёта!
        float dustRate = clamp(0.30 + glide * 1.15 + uOnset * 0.45, 0.0, 1.8);
        if (sparks > 0.01) {
            for (int i = 0; i < 6; i++) {
                float fi = float(i);
                float tick = floor(uTime * 24.0);
                float rnd = hash12(vec2(tick + fi * 13.7, vY * 23.0 + uVoiceSeed * 5.0));
                if (rnd > clamp(0.86 - 0.24 * dustRate, 0.28, 0.88)) {
                    float along = hash12(vec2(rnd, 4.1));
                    vec2 base = mix(a, b, along);
                    vec2 spreadOff = (vec2(hash12(vec2(rnd, 2.3)), hash12(vec2(rnd, 7.9))) - 0.5) * (0.032 + glide * 0.065);
                    float ds = length(p - (base + spreadOff));
                    float sr = 0.0014 + 0.0018 * hash12(vec2(rnd, 9.5));
                    vec3 spCol = mix(pal(phraseHue + 0.16), vec3(1.0, 0.97, 0.90), 0.58);
                    col += spCol * exp(-(ds * ds) / (sr * sr)) * strength * sparks * 0.38;
                }
            }
        }
    }

    // 2. ХВОСТ НИЖНЕЙ КОМЕТЫ (Бас и гармония): тёплый бархатный шлейф
    float bassStr = smoothstep(0.08, 0.55, uBass + 0.45 * uKick) * voices;
    if (bassStr > 0.01) {
        vec2 ba = vec2(PEN_X - shift, pitchY(bYPrev)) * asp;
        vec2 bb = vec2(PEN_X, pitchY(bY)) * asp;
        float db = sdSeg(p, ba, bb);
        float wb = 0.0042 + 0.0068 * uBass + 0.004 * uKick;
        vec3 bassCol = mix(pal(uChordHue + 0.02), pal(uChordHue + 0.14), 0.35);
        float bIon = exp(-(db * db) / (wb * wb));
        float bDust = exp(-(db * db) / (wb * wb * 4.5)) * (0.88 + 0.12 * noise(p * 6.5 - mt * 0.7));
        col += bassCol * (bIon * 0.22 + bDust * 0.13) * clamp(bassStr, 0.0, 1.3);
    }

    // 3. ХВОСТ ВЕРХНЕГО МЕТЕОРА (Верха / воздух): тонкий серебристо-искристый шлейф
    float highStr = smoothstep(0.10, 0.55, uHigh + 0.5 * uOnset) * voices;
    if (highStr > 0.01) {
        vec2 ha = vec2(PEN_X - shift, pitchY(hYPrev)) * asp;
        vec2 hb = vec2(PEN_X, pitchY(hY)) * asp;
        float dh = sdSeg(p, ha, hb);
        float wh = 0.0018 + 0.0024 * uHigh;
        float shimmer = 0.55 + 0.45 * sin(uTime * 24.0 + uv.y * 36.0);
        vec3 hiCol = mix(pal(uChordHue + 0.52), vec3(1.0, 0.98, 0.94), 0.38);
        col += hiCol * (exp(-(dh * dh) / (wh * wh)) * 0.26 + exp(-dh * 62.0) * 0.08) * shimmer * clamp(highStr, 0.0, 1.3);
    }

    return min(col, vec3(1.35));
}

// ---------- проход 2: струны арфы + ориентированные головы комет + резонанс ----------

vec3 present(vec2 uv) {
    vec2 p = aspectPos(uv);
    float t = uTime;
    float mt = uSceneTime;

    // Читаем актуальное плавное положение и скорости комет из uFrame.a.
    float vY     = decPos(readSlot(uFrame, 0));
    float vVel   = decVel(readSlot(uFrame, 1));
    float vVis   = readSlot(uFrame, 2);
    float vBurst = readSlot(uFrame, 3);
    float bY     = decPos(readSlot(uFrame, 4));
    float bVel   = decVel(readSlot(uFrame, 5));
    float hY     = decPos(readSlot(uFrame, 6));
    float hVel   = decVel(readSlot(uFrame, 7));
    float vHold  = readSlot(uFrame, 9);

    // Глубокое ночное небо деки с мягким отсветом гармонии и параллаксом космоса.
    vec3 bg = palDark() * (0.020 + 0.015 * exp(-abs(p.y) * 2.8));
    bg += pal(uChordHue + 0.10) * exp(-length(p) * 2.8) * (0.015 + 0.032 * uBass + 0.06 * uDrop);

    if (backdrop > 0.01) {
        // Медленная космическая туманность (движется влево в ~6 раз медленнее комет — параллакс).
        vec2 nUv = vec2(p.x + mt * 0.016 * scroll, p.y);
        float w1 = fbm(nUv * 1.4 + vec2(0.0, mt * 0.008));
        float w2 = fbm(nUv * 2.6 + vec2(w1 * 1.3 - mt * 0.006, -w1 * 0.9));
        float cloud = smoothstep(0.28, 0.88, w2) * exp(-abs(p.y) * 1.15);
        float rift = smoothstep(0.35, 0.85, fbm(nUv * 1.9 + vec2(3.7, -1.9) + w2 * 0.8));
        vec3 nebA = mix(palDark(), pal(uChordHue + 0.06), 0.55);
        vec3 nebB = mix(palDark(), pal(uChordHue + 0.36), 0.50);
        vec3 nebula = (nebA * cloud * 0.65 + nebB * rift * cloud * 0.55)
                    * (0.065 + 0.045 * uBass + 0.075 * uDrop);

        // Мягкий бархатный отсвет от пролетающих комет в туманности.
        vec2 vp = (vec2(PEN_X, pitchY(vY)) - 0.5) * vec2(aspect(), 1.0);
        nebula += pal(uChordHue + 0.18) * exp(-dot(p - vp, p - vp) * 4.5) * 0.032 * vVis * voice;

        // Два слоя очень редких, тусклых далёких звёзд с разной скоростью параллакса (ниже порога bloom).
        vec3 stars = vec3(0.0);
        for (int layer = 0; layer < 2; layer++) {
            float fl = float(layer);
            float scale = mix(38.0, 24.0, fl);
            float spd = mix(0.009, 0.020, fl) * scroll;
            vec2 sg = (uv + vec2(mt * spd, fl * 0.37)) * vec2(aspect() * scale, scale);
            vec2 cid = floor(sg);
            float rnd = hash12(cid + fl * 41.3);
            float thresh = mix(0.972, 0.986, fl);
            if (rnd > thresh) {
                vec2 jit = 0.20 + 0.60 * vec2(hash12(cid + 2.1), hash12(cid + 8.7));
                float dStar = length(fract(sg) - jit);
                float rad = mix(0.055, 0.075, fl) * (0.65 + 0.7 * hash12(cid + 5.4));
                float pt = exp(-(dStar * dStar) / (rad * rad));
                float tw = 0.65 + 0.35 * sin(t * (1.8 + 2.4 * hash12(cid + 11.2)) + rnd * TAU);
                vec3 stCol = mix(pal(uChordHue + 0.25 + hash12(cid + 6.9) * 0.45), vec3(0.95, 0.96, 1.0), 0.55);
                stars += stCol * pt * tw * mix(0.18, 0.28, fl) * (0.85 + 0.25 * uHigh);
            }
        }

        bg += (nebula + stars) * backdrop;
    }

    int nStrings = clamp(int(floor(count + 0.5)), 6, 16);
    float pin = sin(clamp(uv.x, 0.0, 1.0) * PI);
    float melActive = uMelody * smoothstep(0.08, 0.40, uPitchConf);

    float bassStr = smoothstep(0.08, 0.55, uBass + 0.45 * uKick) * voices;
    float highStr = smoothstep(0.10, 0.55, uHigh + 0.5 * uOnset) * voices;

    // Протяжная нота: срабатывает после ~0.25 с удержания и сразу следует за громкостью голоса.
    float voiceLoudNow = smoothstep(0.12, 0.42, max(uLevel, uMid * 1.15))
                       * smoothstep(0.16, 0.50, uMelody);
    float sustain = smoothstep(0.22, 0.82, vHold) * voiceLoudNow * clamp(voice, 0.0, 1.4);
    float distFromPen = abs(uv.x - PEN_X);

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
            float targetBand = isKick > 0.5 ? bY : uDropBands[k];
            float match = exp(-pow((band - targetBand) * 5.2, 2.0));
            float env = exp(-d.y * 3.4) * d.z;
            pluck = max(pluck, match * env);

            float originX = isKick > 0.5 ? 0.5 : PEN_X;
            float travel = d.y * (0.95 + 0.35 * isKick);
            float pulseX = exp(-pow((abs(uv.x - originX) - travel) / 0.042, 2.0));
            wavePulse += pulseX * match * env * sparks;
        }

        // Комета физически перебирает каждую струну, через которую плавно пролетает!
        float glideBoost = 1.0 + clamp(abs(vVel) * 0.55, 0.0, 0.8);
        float melRes = vVis * exp(-pow((band - vY) * 8.5, 2.0)) * glideBoost;
        float bassRes = bassStr * exp(-pow((band - bY) * 8.5, 2.0)) * 0.55;
        float highRes = highStr * exp(-pow((band - hY) * 9.0, 2.0)) * 0.45;

        // 1. «Поющая струна»: на протяжной ноте струна под кометой разгорается по всей длине,
        // а влево и вправо от кометы по ней бегут мягкие световые импульсы-обертоны.
        float singMatch = exp(-pow((band - vY) * 10.5, 2.0)) * sustain;
        float singPulse = 0.0;
        if (singMatch > 0.01) {
            for (int r = 0; r < 2; r++) {
                float phs = fract(mt * 0.72 + float(r) * 0.5);
                float travel = phs * 0.85;
                float env = (1.0 - phs) * smoothstep(0.0, 0.08, phs);
                singPulse += exp(-pow((distFromPen - travel) / (0.032 + 0.028 * phs), 2.0)) * env;
            }
            singPulse *= singMatch;
        }

        float energy = clamp(s * 0.78 + pluck * 0.68 + bassRes + highRes + melRes * 0.85 + singMatch * 0.25 + uDrop * 0.45, 0.0, 1.55);

        float freq = 14.0 + band * 34.0;
        float ph = fi * 1.618;
        float wave = sin(uv.x * PI) * sin(t * freq + ph)
                   + 0.40 * sin(uv.x * 2.0 * PI) * sin(t * freq * 1.51 + ph * 1.3)
                   + 0.18 * sin(uv.x * 3.0 * PI) * sin(t * freq * 2.04 - ph);
        float penProx = exp(-pow((uv.x - PEN_X) / 0.13, 2.0));
        float disp = wave * pin * (0.0018 + 0.017 * energy * energy * (1.15 - 0.45 * band)) * amp;
        disp += sin((uv.x - PEN_X) * 46.0 - t * 24.0) * penProx * melRes * 0.0045 * amp;
        // Лёгкая высокочастотная обертонная дрожь поющей струны.
        disp += sin(uv.x * 5.0 * PI) * sin(t * (freq * 2.4) + ph) * pin * singMatch * 0.0020 * amp;

        float dy = abs(uv.y - (yBase + disp));

        float thick = (0.00085 + 0.0007 * (1.0 - band)) * (1.0 + 0.32 * energy + 0.16 * singMatch);
        float core = exp(-(dy * dy) / (thick * thick));
        float halo = exp(-dy * 95.0) * (0.04 + 0.10 * energy) * (1.0 + singMatch * 0.42 + singPulse * 0.65);

        vec3 strCol = pal(uChordHue + band * 0.72 + mt * 0.012);
        vec3 hotCol = mix(strCol, vec3(1.0, 0.97, 0.92), clamp(0.14 + 0.24 * energy + 0.22 * melRes + 0.15 * singMatch, 0.0, 0.64));

        float singFull = singMatch * (0.35 + 0.65 * pin);
        float localBoost = 1.0 + wavePulse * 1.10 + singFull * 0.52 + singPulse * 0.98
                         + (melRes + bassRes * 0.5 + highRes * 0.5) * penProx * 1.05;
        float bright = (0.095 + 0.40 * energy) * localBoost;
        stringsCol += (hotCol * core * 0.80 + strCol * halo) * bright;

        if (sparks > 0.01 && pluck > 0.15) {
            float cell = floor(uv.x * 54.0);
            float rSpark = hash12(vec2(cell + fi * 19.0, floor(t * 14.0)));
            if (rSpark > 0.93) {
                float sx = (cell + 0.5) / 54.0;
                float ds = length((uv - vec2(sx, yBase + disp)) * vec2(aspect(), 1.0));
                stringsCol += mix(palBright(), vec3(1.0), 0.45) * exp(-(ds * ds) / (0.0032 * 0.0032)) * pluck * sparks * 0.72;
            }
        }
    }

    // Догорающие хвосты комет + органичное мерцание звёздной пыли в шлейфах.
    vec3 tails = texture(uFrame, uv).rgb * smoothstep(0.0, 0.14, uv.x);
    float tailLuma = dot(tails, vec3(0.33));
    if (sparks > 0.01 && tailLuma > 0.015) {
        vec2 sg = (uv + vec2(mt * 0.045, 0.0)) * vec2(aspect() * 140.0, 140.0);
        vec2 cid = floor(sg);
        vec2 jitter = 0.22 + 0.56 * vec2(hash12(cid + 1.7), hash12(cid + 9.3));
        float st = step(0.915, hash12(cid)) * smoothstep(0.28, 0.05, length(fract(sg) - jitter));
        float tw = 0.40 + 0.60 * sin(t * 9.5 + hash12(cid + 4.1) * TAU);
        tails += mix(tails / max(tailLuma, 0.05), vec3(1.0), 0.55) * st * tw * tailLuma * 1.65 * sparks;
    }

    // Компактные объёмные головы комет, повёрнутые точно по вектору полёта.
    vec2 asp = vec2(aspect(), 1.0);
    float vx = scroll * 0.105 * asp.x;
    float pitchSpan = HIGH - LOW;
    vec3 heads = vec3(0.0);

    // 1. Главная комета Голоса
    float voiceVis = vVis * voice;
    float phraseHue = uChordHue + fract(uVoiceSeed * 0.381966) * 0.55 + vY * 0.18;
    vec2 dVoice = (uv - vec2(PEN_X, pitchY(vY))) * asp;
    vec2 vDir = normalize(vec2(vx, clamp(vVel * pitchSpan * 0.32, -vx * 1.4, vx * 1.4)));
    float breath = 0.92 + 0.08 * sin(mt * 10.5);
    float vRad = 0.0072 + 0.0030 * uLevel + 0.0025 * vBurst + 0.0018 * sustain * breath;
    vec3 vComet = cometHead(dVoice, vDir, vRad, 2.2 + 0.4 * scroll);
    vec3 vNucCol = mix(pal(phraseHue), vec3(1.0, 0.98, 0.94), clamp(0.68 + 0.12 * sustain, 0.0, 0.84));
    vec3 vComaCol = mix(pal(phraseHue + 0.16), vec3(1.0, 0.96, 0.88), 0.14 * sustain);
    heads += (vNucCol * vComet.x * (0.86 + 0.28 * vBurst + 0.12 * sustain)
            + vComaCol * vComet.y * (0.30 + 0.10 * sustain)
            + vNucCol * vComet.z * (0.18 + 0.30 * vBurst) * sparks) * voiceVis;
    // Едва заметная звёздочка ожидания в глубокой паузе.
    heads += pal(uChordHue + 0.3) * exp(-dot(dVoice, dVoice) / (0.0028 * 0.0028)) * 0.12 * (1.0 - min(voiceVis, 1.0));

    // 2. «Звёздная вспышка» ядра на протяжной ноте: сдержанный анаморфный лучик
    // вдоль струны + тонкий вертикальный блик (следует за громкостью и быстро гаснет).
    if (sustain > 0.01) {
        float hLen = 0.030 + 0.095 * sustain * breath;
        float vLen = 0.014 + 0.034 * sustain * breath;
        float flareH = exp(-abs(dVoice.y) / (0.0016 + 0.0007 * sustain)) * exp(-abs(dVoice.x) / hLen);
        float flareV = exp(-abs(dVoice.x) / (0.0015 + 0.0005 * sustain)) * exp(-abs(dVoice.y) / vLen);
        float warmAura = exp(-dot(dVoice, dVoice) / (0.024 * 0.024)) * 0.10;
        vec3 flareCol = mix(pal(phraseHue + 0.08), vec3(1.0, 0.98, 0.93), 0.60);
        heads += flareCol * (flareH * 0.33 + flareV * 0.21 + warmAura) * sustain * (0.55 + 0.45 * sparks);
    }

    // 2. Нижняя комета Баса (мягкая, тёплая, чуть массивнее)
    if (bassStr > 0.01) {
        vec2 dBass = (uv - vec2(PEN_X, pitchY(bY))) * asp;
        vec2 bDir = normalize(vec2(vx, clamp(bVel * pitchSpan * 0.25, -vx, vx)));
        vec3 bComet = cometHead(dBass, bDir, 0.0085 + 0.0042 * uBass + 0.0032 * uKick, 2.0);
        vec3 bNuc = mix(pal(uChordHue + 0.02), vec3(1.0, 0.94, 0.88), 0.50);
        vec3 bComa = pal(uChordHue + 0.12);
        heads += (bNuc * bComet.x * 0.65 + bComa * bComet.y * 0.30 + bNuc * bComet.z * 0.12 * sparks) * bassStr;
    }

    // 3. Верхний метеор (лёгкий, острый, искристый)
    if (highStr > 0.01) {
        vec2 dHigh = (uv - vec2(PEN_X, pitchY(hY))) * asp;
        vec2 hDir = normalize(vec2(vx, clamp(hVel * pitchSpan * 0.30, -vx * 1.3, vx * 1.3)));
        vec3 hComet = cometHead(dHigh, hDir, 0.0046 + 0.0022 * uHigh, 2.5);
        vec3 hNuc = mix(pal(uChordHue + 0.52), vec3(1.0), 0.68);
        vec3 hComa = pal(uChordHue + 0.58);
        heads += (hNuc * hComet.x * 0.72 + hComa * hComet.y * 0.28 + hNuc * hComet.z * 0.24 * sparks) * highStr;
    }

    return bg + stringsCol + tails + heads;
}
