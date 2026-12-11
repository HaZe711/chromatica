// title: Чернила
// palette: Синева
// scene-palette: Синева = #171638, #373286, #245ca0, #168a91, #a4d5bc, #3e5376
// palettes: Медь и чернила, Гранат, Патина, Перламутр, Океан, Закат, Полночь, Янтарь
// adapt: 0.7
// bloom: 0.5
// threshold: 0.6
// exposure: 1.0
// param: speed = 1.0 [0, 2.5] Течение auto=energy:0.4..1.8
// param: drop = 1.0 [0.3, 2] Размер капель auto=punch:0.6..1.5
// param: fade = 0.994 [0.97, 0.999] Стойкость
// param: voice = 1.0 [0, 1] Струйка мелодии
// param: ribbons = 0.45 [0, 1] Цветные струи
// param: veil = 1.0 [0, 1.5] Фактура вуалей
// param: light = 0 [0, 1] Светлая вода
//
// Капли чернил падают в воду на удары и расплываются вихрями. Цвет капли —
// текущий аккорд (корень по квинтовому кругу выбирает место в палитре:
// соседние аккорды — соседние цвета). Атаки перкуссии оставляют мелкие
// капли рядом друг с другом. Вода медленно течёт и в паузах.
// Мелодия ведёт плоское перо по дуге. Высота меняет изгиб,
// уверенность мелодии — нажим. Течение размывает написанное.
//
// Два прохода: render() хранит в кадре только краску (цвет палитры,
// умноженный на густоту, а в альфе — её клубистость: мелкий шум, налитый
// вместе с краской и вытянутый течением в волокна) и переносит её течением;
// present() рисует краску дымчатыми вуалями: клубистость делит её на густые
// волокна и полупрозрачные просветы, а самозатенение со стороны света даёт
// глубину — без рельефа и бликов, чтобы это было облако, а не мазок краски.
// «Светлая вода» — чернила на белом: краска поглощает свет (закон Бера).

const vec3 WATER = vec3(0.006, 0.008, 0.014);
const vec3 PAPER = vec3(0.72, 0.69, 0.63);
const vec2 LIGHT = vec2(-0.6, 0.8);  // откуда свет (в экранных координатах)

vec2 dropPos(float born, float seed) {
    // Время рождения фиксирует место каждой капли. За быструю серию точка
    // подачи проходит лишь край одного облака, за паузу успевает сместиться.
    // В единицах высоты экрана соседние капли разнесены примерно на радиус.
    vec2 path = vec2(0.31 * aspect() * sin(born * 0.37),
                     0.24 * sin(born * 0.53 + 1.4) + 0.06 * sin(born * 0.91));
    float angle = TAU * hash12(vec2(seed, 8.3));
    return path + vec2(cos(angle), sin(angle)) * 0.023;
}

float potential(vec2 p, float t) {
    return noise(p * 2.2 + vec2(t, 0.0)) + 0.45 * noise(p * 4.7 - vec2(0.0, t * 1.3)) + 0.2 * noise(p * 9.3 + t * 0.7)
         + 0.07 * noise(p * 19.0 - t * 1.1);  // мелкие завихрения — тонкие усики
}

// Течение без стоков: ротор потенциала.
vec2 flow(vec2 p, float t) {
    const float e = 0.01;
    float dx = potential(p + vec2(e, 0.0), t) - potential(p - vec2(e, 0.0), t);
    float dy = potential(p + vec2(0.0, e), t) - potential(p - vec2(0.0, e), t);
    return vec2(dy, -dx) / (2.0 * e);
}

// ---------- состояние: краска ----------

vec2 penPosition(float time, float pitch) {
    float swing = time * 0.33 + 2.6;
    return vec2(sin(swing) * aspect() * 0.36, (pitch - 0.5) * 0.65 + 0.055 * sin(2.0 * swing));
}

vec2 ribbonPosition(int i, float t) {
    float side = float(i) * 2.0 - 1.0;
    return vec2(side * aspect() * 0.28, sin(t * 1.3 + float(i) * 2.7) * 0.23);
}

vec3 render(vec2 uv) {
    vec2 p = aspectPos(uv);
    float t = uSceneTime * 0.08;
    vec2 vel = flow(p, t) * 0.03 * (0.3 + 0.7 * speed);

    vec3 dye = vec3(0.0);
    float amount = 0.0;
    // В альфе трёх угловых пикселей хранятся высота, нажим и наклон хода пера.
    // Высота занимает диапазон 0.1..0.9, при очистке буфера альфа равна 1.
    float savedPitch = texelFetch(uPrev, ivec2(0, 0), 0).a;
    bool hasPen = savedPitch > 0.05 && savedPitch < 0.95;
    float lastPitch = hasPen ? (savedPitch - 0.1) / 0.8 : uPitch;
    float lastPressure = hasPen ? texelFetch(uPrev, ivec2(1, 0), 0).a : 0.0;
    float travel = clamp(uPitch - lastPitch, -0.15, 0.15);
    float stepPitch = travel * (1.0 - exp(-uDelta / 0.22));
    float lastSlope = hasPen ? 2.0 * texelFetch(uPrev, ivec2(2, 0), 0).a - 1.0 : 0.0;
    float slope = lastSlope;
    float contact = voice * uMelody * smoothstep(0.08, 0.48, uPitchConf);
    float pressure = mix(lastPressure, contact, 1.0 - exp(-uDelta / 0.13));
    if (uVoiceIdle > 0.0) {
        // Между слогами сохраняем нажим. При долгой паузе ведём перо по
        // последнему наклону и сводим нажим к нулю за оставшийся ход.
        float remaining = 1.0 - smoothstep(0.16, 0.48, uVoiceIdle);
        float previous = 1.0 - smoothstep(0.16, 0.48, max(0.0, uVoiceIdle - uDelta));
        pressure = lastPressure * remaining / max(previous, 1e-5);
        stepPitch = mix(stepPitch, slope * uDelta, remaining);
    } else {
        slope = mix(lastSlope, stepPitch / max(uDelta, 1e-4), 1.0 - exp(-uDelta / 0.08));
    }
    float pitch = clamp(lastPitch + stepPitch, 0.0, 1.0);
    for (int i = 0; i < DROPS; i++) {
        vec4 d = uDrops[i];
        if (d.w < 0.5 || d.y > 5.0) continue;
        if (d.z > 0.75) continue;  // пропускаем отдельные события бочки
        vec2 off = p - dropPos(uTime - d.y, d.x);
        float r = length(off);
        float R = (0.025 + 0.07 * d.z) * drop;
        vec2 dir = off / max(r, 1e-4);
        // Капля раскрывается: толчок наружу и закрутка затухают за ~секунду.
        float push = d.z * exp(-d.y * 2.5) * exp(-r * r / (R * R * 6.0));
        float spin = hash12(vec2(d.x, 2.9)) < 0.5 ? -1.0 : 1.0;
        vel += (dir * 0.6 + vec2(-dir.y, dir.x) * spin * 0.45) * push * drop;
        // Первые доли секунды капля подливает краску; кольцо гуще середины —
        // течение рвёт его на усики.
        if (d.y < 0.25) {
            float ring = exp(-pow((r - R * 0.7) / (R * 0.25), 2.0)) + 0.3 * (1.0 - smoothstep(0.0, R * 0.6, r));
            float a = ring * (0.25 + 0.75 * noise(off * 60.0 + d.x)) * (1.0 - d.y / 0.25);
            dye += pal(uChordHue + (hash12(vec2(d.x, 4.4)) - 0.5) * 0.18) * (0.7 + 0.5 * d.z) * a;
            amount += a;
        }
    }

    // След плоского пера: один и тот же наклон среза даёт широкие и тонкие
    // участки на разных поворотах. На отрыве сужаются обе оси отпечатка.
    if (voice > 0.0 && pressure > 0.001) {
        vec2 src = penPosition(uTime, pitch);
        vec2 stroke = src - penPosition(uTime - uDelta, lastPitch);
        vec2 widths = vec2(0.034, 0.005) * mix(0.2, 1.0, pressure);
        widths = max(widths, vec2(0.8 / uResolution.y));
        mat2 nib = rot(-0.65);
        vec2 offset = (nib * (p - src)) / widths;
        vec2 stepInNib = (nib * stroke) / widths;
        float along = clamp(-dot(offset, stepInNib) / max(dot(stepInNib, stepInNib), 1e-8), 0.0, 1.0);
        vec2 gap = offset + along * stepInNib;
        float a = exp(-dot(gap, gap)) * pressure * 1.6;
        vec3 pigment = pal(uChordHue + 0.5);
        dye += mix(pigment, PAPER, 0.18 * pressure) * a;
        amount += a;
    }

    // Два медленно движущихся источника: широкие струи между ударами.
    for (int i = 0; i < 2; i++) {
        float side = float(i) * 2.0 - 1.0;
        vec2 src = ribbonPosition(i, t);
        vec2 off = p - src;
        float jet = exp(-dot(off * vec2(0.7, 1.6), off * vec2(0.7, 1.6)) / 0.003);
        float strength = ribbons * (0.15 + 0.85 * uMid) * smoothstep(0.01, 0.12, uLevel);
        vel += vec2(-side * 0.13, 0.035 * sin(t)) * jet * strength;
        float a = jet * strength * 0.12 * (1.0 - 0.65 * pressure);
        dye += pal(uChordHue * 0.3 + float(i) * 0.5) * a;
        amount += a;
    }

    // Перенос краски течением (берём, откуда она пришла) и лёгкая диффузия.
    vec2 back = uv - vel * uDelta / vec2(aspect(), 1.0);
    vec2 px = 1.0 / uResolution;
    vec4 ink = texture(uPrev, back) * 0.94
        + 0.015 * (texture(uPrev, back + vec2(px.x, 0.0)) + texture(uPrev, back - vec2(px.x, 0.0))
               + texture(uPrev, back + vec2(0.0, px.y)) + texture(uPrev, back - vec2(0.0, px.y)));
    ink.rgb *= perFrame(fade);
    float k = clamp(perFrameAmount(amount * 0.35), 0.0, 1.0);
    // Клубистость наливается вместе с краской и дальше только переносится.
    float puff = fbm(p * 26.0 + vec2(t * 3.0, 0.0));
    sceneState = mix(ink.a, puff, k);
    if (gl_FragCoord.y < 1.0 && gl_FragCoord.x < 2.0)
        sceneState = gl_FragCoord.x < 1.0 ? 0.1 + 0.8 * pitch : pressure;
    if (gl_FragCoord.y < 1.0 && int(gl_FragCoord.x) == 2)
        sceneState = 0.5 + 0.5 * slope;
    return mix(ink.rgb, dye / max(amount, 1e-4), k);
}

// ---------- подача: фактура ----------

// Густота краски, изрытая клубами: вуали плотнее и прозрачнее.
float thickness(vec2 uv) {
    vec4 s = texture(uFrame, uv);
    return max(s.r, max(s.g, s.b)) * mix(1.0, 0.25 + 1.5 * pow(s.a, 1.3), veil);
}

vec3 present(vec2 uv) {
    vec4 ink = texture(uFrame, uv);
    float h = max(ink.r, max(ink.g, ink.b));
    vec3 hue = ink.rgb / max(h, 1e-4);   // цвет краски без густоты
    float dens = thickness(uv);

    // Самозатенение, как у дыма: сколько краски лежит между точкой и светом.
    // Даёт глубину без рельефа и бликов — краска остаётся облаком, а не мазком.
    vec2 toLight = normalize(LIGHT) / vec2(aspect(), 1.0);
    float occl = 0.0;
    for (int i = 1; i <= 6; i++) occl += thickness(uv + toLight * float(i) * 0.006);
    float shade = exp(-occl * 0.3 * veil);

    if (light < 0.5) {
        // Тёмная вода: краска светится; густые волокна ярче, просветы между
        // ними темнее, глубина — от самозатенения.
        return WATER + hue * dens * mix(1.0, 0.45 + 0.55 * shade, veil);
    }
    // Светлая вода: краска поглощает свет (закон Бера); край вуали чуть гуще,
    // как у акварели.
    vec2 px = 1.5 / uResolution;
    float edge = length(vec2(thickness(uv + vec2(px.x, 0.0)) - thickness(uv - vec2(px.x, 0.0)),
                             thickness(uv + vec2(0.0, px.y)) - thickness(uv - vec2(0.0, px.y))));
    // У густых чернил есть собственная тень даже в самом светлом канале.
    // Тонкие штрихи на бумаге проявляются раньше, чем накопится плотное пятно.
    vec3 absorption = vec3(0.65) - log(clamp(hue, 0.03, 1.0));
    vec3 optical = absorption * (2.8 * sqrt(dens) + edge * 5.0 * veil);
    return PAPER * exp(-optical) * mix(1.0, 0.8 + 0.2 * shade, veil);
}
