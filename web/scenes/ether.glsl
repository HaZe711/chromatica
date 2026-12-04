// title: Эфир
// palette: Медь и чернила
// palettes: Медь и чернила, Патина, Перламутр, Гранат, Полночь, Океан, Закат, Аврора, Синтвейв, Неон
// bloom: 0.65
// threshold: 0.82
// exposure: 1.05
// param: speed = 1.0 [0.3, 2.0] Течение auto=energy:0.5..1.5
// param: trail = 0.974 [0.91, 0.992] Шлейф
// param: kick = 1.0 [0.2, 2.0] Толчок бочки auto=punch:0.6..1.6
// param: edge = 1.0 [0, 2.0] Свечение кромок auto=energy:0.6..1.5
// param: paper = 0 [0, 1] Светлая бумага
//
// Шёлковый мраморный дым (суминагаси) с плавной музыкальной геометрией:
// в центре дышит мягкий, без острых углов, контур спектра — бас надувает его,
// плавные волны частот перетекают по кругу и срываются вихрями в мраморные
// переливы. Каждый удар бочки физически толкает клубы наружу и зажигает
// кромки; два светящихся духа-нити (главная следует за мелодией) вплетают
// контрастные ленты в поток. На «Светлой бумаге» сцена становится живой
// японской тушью на тёплой бумаге.

float pot(vec2 p, float t) {
    return noise(p * 2.5 + vec2(t * 0.24, -t * 0.18))
         + 0.48 * noise(p * 5.4 - vec2(t * 0.30, t * 0.26))
         + 0.22 * noise(p * 11.5 + vec2(t * 0.18, -t * 0.35));
}

vec2 curl(vec2 p, float t) {
    const float e = 0.013;
    float dx = pot(p + vec2(e, 0.0), t) - pot(p - vec2(e, 0.0), t);
    float dy = pot(p + vec2(0.0, e), t) - pot(p - vec2(0.0, e), t);
    return vec2(dy, -dx) / (2.0 * e);
}

// Сглаженный спектр по соседним полосам: контур всегда плавный, без острых углов.
float smoothSpectrum(float b) {
    return 0.14 * spectrum(b - 0.09)
         + 0.22 * spectrum(b - 0.045)
         + 0.28 * spectrum(b)
         + 0.22 * spectrum(b + 0.045)
         + 0.14 * spectrum(b + 0.09);
}

// Две плавные орбитальные нити-духи: главная следует за мелодией, вторая — в противофазе.
vec2 spiritPos(int idx, float t) {
    float spinDir = mod(floor(uPartCount), 2.0) < 0.5 ? 1.0 : -1.0;
    if (idx == 0) {
        float a = t * 0.52 * spinDir;
        float r = 0.22 + 0.08 * sin(t * 0.85) + 0.06 * uBass;
        vec2 orbit = vec2(cos(a) * 1.25, sin(a)) * r;
        orbit.y = mix(orbit.y, (uPitch - 0.5) * 0.56, uMelody * 0.72);
        return orbit;
    }
    float a = -t * 0.40 * spinDir + 2.3;
    float r = 0.26 + 0.07 * cos(t * 0.72) + 0.05 * uMid;
    return vec2(cos(a) * 1.2, sin(a)) * r;
}

// Мягкая живая волна спектра по кругу — плавные органические лепестки без острых пиков.
vec2 spectrumRing(vec2 p, float t) {
    float r = length(p);
    float a = atan(p.y, p.x);
    float spinDir = mod(floor(uPartCount), 2.0) < 0.5 ? 1.0 : -1.0;
    float aRot = a - t * 0.15 * spinDir;
    // Плавный косинусный разворот полосы 0..1 по кругу: нет ни шва, ни острого «перелома».
    float band = 0.5 - 0.5 * cos(aRot);
    float s = smoothSpectrum(band);
    float swell = 0.022 * sin(a * 2.0 + t * 0.9) * (0.5 + uBass)
                + 0.015 * cos(a * 3.0 - t * 0.7) * (0.4 + uMid);
    float targetR = 0.135 + 0.05 * uBass + 0.115 * s + swell;
    float dist = abs(r - targetR);
    float width = 0.014 + 0.020 * s;
    float line = exp(-(dist * dist) / (width * width));
    return vec2(line * (0.28 + 1.05 * s), band);
}

// ---------- проход 1: вихревая адвекция мраморного дыма ----------

vec3 render(vec2 uv) {
    vec2 p = aspectPos(uv);
    float t = uSceneTime * 0.6;
    float spinDir = mod(floor(uPartCount), 2.0) < 0.5 ? 1.0 : -1.0;

    // Поле скоростей: вихри curl-noise + мягкое вращение + физический толчок наружу на бочку и дроп.
    vec2 vCurl = curl(p, t * 0.55) * 0.0068 * (0.4 + 0.6 * speed);

    float r = length(p);
    vec2 radDir = p / max(r, 1e-4);
    vec2 tanDir = vec2(-radDir.y, radDir.x) * spinDir;
    float push = (0.0014 + 0.0045 * uBass + 0.015 * uKick * kick + 0.024 * uDrop) * (0.45 + 0.55 * exp(-r * 2.2));
    float swirl = 0.0012 + 0.0045 * uMid + 0.008 * uDrop;
    vec2 vel = vCurl + radDir * push + tanDir * swirl;

    vec4 prev = texture(uPrev, posToUv(p - vel * perFrameAmount(1.0)));
    float decay = perFrame(trail - 0.025 * (1.0 - uLevel));
    vec3 col = prev.rgb * decay;
    float wisp = prev.a * decay;

    // 1. Впрыск мраморных чернил из мягкого кольца спектра.
    vec2 ring = spectrumRing(p, t);
    float grain = 0.45 + 0.75 * fbm(p * 9.5 + vec2(t * 0.3, -t * 0.4));
    vec3 ringCol = pal(uChordHue + ring.y * 0.55 + t * 0.025);
    float ringAmt = ring.x * grain;
    col += ringCol * ringAmt * perFrameAmount(0.15);
    wisp += ringAmt * perFrameAmount(0.22);

    // 2. Две орбитальные нити-духи вплетают контрастные ленты в общий поток.
    vec2 s0 = spiritPos(0, t);
    vec2 s1 = spiritPos(1, t);
    float d0 = length(p - s0);
    float d1 = length(p - s1);
    float w0 = exp(-(d0 * d0) / (0.028 * 0.028)) * (0.45 + 0.9 * uMelody + 0.45 * uLevel);
    float w1 = exp(-(d1 * d1) / (0.025 * 0.025)) * (0.35 + 0.75 * uMid + 0.35 * uLevel);
    col += pal(uChordHue + 0.35 + uPitch * 0.25) * w0 * grain * perFrameAmount(0.22);
    col += pal(uChordHue + 0.72) * w1 * grain * perFrameAmount(0.16);
    wisp += (w0 + w1) * perFrameAmount(0.24);

    // 3. Бочка и острые атаки впрыскивают цветные сгустки (вихрь рвёт их в тонкие усики).
    for (int i = 0; i < DROPS; i++) {
        vec4 d = uDrops[i];
        if (d.w < 0.5 || d.y > 0.16) continue;
        float ang = hash12(vec2(d.x, 4.7)) * TAU;
        float dr = 0.14 + 0.14 * hash12(vec2(d.x, 9.1));
        vec2 dp = vec2(cos(ang), sin(ang)) * dr;
        float dist = length(p - dp);
        float rad = 0.024 + 0.038 * d.z;
        float puff = exp(-(dist * dist) / (rad * rad)) * (1.0 - d.y / 0.16) * d.z;
        col += mix(pal(uChordHue + uDropBands[i] * 0.5), palBright(), 0.3) * puff * perFrameAmount(0.38);
        wisp += puff * perFrameAmount(0.42);
    }

    sceneState = clamp(wisp, 0.0, 2.4);
    return min(col, vec3(2.2));
}

// ---------- проход 2: объёмная мраморная подача + режим живой туши на бумаге ----------

vec3 present(vec2 uv) {
    vec2 p = aspectPos(uv);
    float t = uSceneTime * 0.6;

    vec4 st = texture(uFrame, uv);
    vec3 dye = st.rgb;
    float dens = length(dye);

    vec2 e = vec2(1.0 / aspect(), 1.0) * 0.0038;
    float dL = length(texture(uFrame, uv - vec2(e.x, 0.0)).rgb);
    float dR = length(texture(uFrame, uv + vec2(e.x, 0.0)).rgb);
    float dD = length(texture(uFrame, uv - vec2(0.0, e.y)).rgb);
    float dU = length(texture(uFrame, uv + vec2(0.0, e.y)).rgb);
    vec2 grad = vec2(dR - dL, dU - dD);
    float gradMag = length(grad);
    float rim = gradMag * (0.95 + 1.45 * uKick * kick + 0.65 * uMid) * edge;

    float shade = clamp(1.0 + dot(grad, normalize(vec2(-0.6, 0.8))) * 2.2, 0.55, 1.55);
    float silk = 0.58 + 0.55 * smoothstep(0.12, 0.88, st.a / max(dens, 0.14));

    vec3 softDye = dye / (1.0 + dens * 0.42);
    vec3 rimCol = mix(palBright(), vec3(1.0, 0.96, 0.90), 0.35);

    // Мягкий дышащий свет контура и двух духов поверх дыма (растворён в жидкости, без «проволоки»).
    vec2 ring = spectrumRing(p, t);
    vec3 coreRing = mix(pal(uChordHue + ring.y * 0.55 + t * 0.025), vec3(1.0, 0.97, 0.92), 0.25) * ring.x * 0.42;

    vec2 s0 = spiritPos(0, t);
    vec2 s1 = spiritPos(1, t);
    float sp0 = exp(-dot(p - s0, p - s0) / (0.017 * 0.017)) * (0.4 + 0.85 * uMelody);
    float sp1 = exp(-dot(p - s1, p - s1) / (0.015 * 0.015)) * (0.3 + 0.65 * uMid);
    vec3 spirits = mix(pal(uChordHue + 0.35 + uPitch * 0.25), vec3(1.0), 0.48) * sp0 * 0.72
                 + mix(pal(uChordHue + 0.72), vec3(1.0), 0.38) * sp1 * 0.52;

    float kickCore = exp(-length(p) * 8.0) * uKick * kick * 0.45;
    vec3 coreLight = coreRing + spirits + rimCol * kickCore;

    // 1. Тёмный режим (ночной бархат + светящиеся мраморные кромки).
    vec3 darkBg = palDark() * 0.04 * (1.15 - 0.5 * length(p));
    vec3 darkMode = darkBg + softDye * silk * shade * 0.78 + rimCol * rim * 0.42 + coreLight;

    // 2. Светлая бумага (насыщенная густая тушь суминагаси в линейном HDR:
    // цвета углублены через степень, чтобы после гаммы оставались сочными, а не пастельными).
    float paperGrain = 0.97 + 0.03 * noise(p * 42.0);
    vec3 paperBg = vec3(0.78, 0.75, 0.70) * paperGrain * (1.0 - 0.10 * dot(p, p));
    vec3 pigment = clamp(dye / max(dens, 0.03), 0.0, 1.0);
    // Глубокий густой пигмент (0.02..0.22 в линейном пространстве → богатый тёмный цвет на экране).
    vec3 deepHue = pow(pigment, vec3(2.4)) * 0.22;
    vec3 inkTint = mix(deepHue, palDark() * 0.08, 0.22);
    float inkAlpha = smoothstep(0.02, 0.42, dens * silk);
    vec3 lightMode = mix(paperBg, inkTint, inkAlpha * 0.96);
    // Резкие тёмные прожилки суминагаси по складкам мрамора.
    float inkCrease = clamp(gradMag * 3.8 * (0.7 + 0.6 * edge), 0.0, 0.95);
    lightMode = mix(lightMode, inkTint * 0.25, inkCrease * 0.82);
    // Сочный мазок живого кольца и духов.
    float stamp = clamp(ring.x * 0.55 + sp0 * 0.65 + sp1 * 0.5, 0.0, 0.92);
    vec3 stampInk = pow(clamp(pal(uChordHue + ring.y * 0.5), 0.0, 1.0), vec3(2.2)) * 0.16;
    lightMode = mix(lightMode, stampInk, stamp * 0.85);

    return mix(darkMode, lightMode, paper);
}
