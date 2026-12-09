// title: Чернила
// palette: Медь и чернила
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
// соседние аккорды — соседние цвета), бочка даёт крупную каплю, прочие
// атаки — мелкие. Вода всё время медленно течёт (ротор шума), удар толкает
// её от капли и закручивает. Мелодия ведёт по воде перо: оно ходит из
// стороны в сторону на высоте голоса и толкает воду по ходу движения, так
// что струйка мелодии ложится лентой, которую потом рвут вихри.
//
// Два прохода: render() хранит в кадре только краску (цвет палитры,
// умноженный на густоту, а в альфе — её клубистость: мелкий шум, налитый
// вместе с краской и вытянутый течением в волокна) и переносит её течением;
// present() рисует краску дымчатыми вуалями: клубистость делит её на густые
// волокна и полупрозрачные просветы, а самозатенение со стороны света даёт
// глубину — без рельефа и бликов, чтобы это было облако, а не мазок краски.
// «Светлая вода» — чернила на белом: краска поглощает свет (закон Бера).

const vec3 WATER = vec3(0.006, 0.008, 0.014);
const vec3 PAPER = vec3(0.92, 0.9, 0.86);
const vec2 LIGHT = vec2(-0.6, 0.8);  // откуда свет (в экранных координатах)

vec2 dropPos(float seed) {
    return (vec2(hash12(vec2(seed, 1.7)), hash12(vec2(seed, 8.3))) - 0.5) * vec2(aspect() * 0.8, 0.75);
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

vec3 render(vec2 uv) {
    vec2 p = aspectPos(uv);
    float t = uSceneTime * 0.08;
    vec2 vel = flow(p, t) * 0.03 * (0.3 + 0.7 * speed);

    vec3 dye = vec3(0.0);
    float amount = 0.0;
    for (int i = 0; i < DROPS; i++) {
        vec4 d = uDrops[i];
        if (d.w < 0.5 || d.y > 5.0) continue;
        vec2 off = p - dropPos(d.x);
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

    // Перо мелодии: ходит из стороны в сторону на высоте голоса и толкает
    // воду по ходу движения (и чуть вверх-вниз, когда голос меняет высоту).
    if (voice > 0.0) {
        float swing = uSceneTime * 0.12;
        vec2 src = vec2(sin(swing) * aspect() * 0.36, (uPitch - 0.5) * 0.7);
        vec2 move = vec2(cos(swing) * aspect() * 0.36 * 0.12, (uPitch - uPitchPrev) / max(uDelta, 1e-3) * 0.7);
        vec2 dir = move / max(length(move), 1e-4);
        vec2 off = p - src;
        float jet = exp(-dot(off, off) / 0.0016);
        float strength = uMelody * uPitchConf * voice;
        vel += dir * 0.3 * jet * strength;
        float a = jet * strength * 0.6;
        dye += pal(uChordHue + 0.5) * a;
        amount += a;
    }

    // Два медленно движущихся источника: широкие струи между ударами.
    for (int i = 0; i < 2; i++) {
        float side = float(i) * 2.0 - 1.0;
        vec2 src = vec2(side * aspect() * 0.28, sin(t * 1.3 + float(i) * 2.7) * 0.23);
        vec2 off = p - src;
        float jet = exp(-dot(off * vec2(0.7, 1.6), off * vec2(0.7, 1.6)) / 0.003);
        float strength = ribbons * (0.15 + 0.85 * uMid) * smoothstep(0.01, 0.12, uLevel);
        vel += vec2(-side * 0.13, 0.035 * sin(t)) * jet * strength;
        float a = jet * strength * 0.12;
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
    vec3 optical = -log(max(hue, 0.03)) * (dens * 2.2 + edge * 5.0 * veil);
    return PAPER * exp(-optical) * mix(1.0, 0.8 + 0.2 * shade, veil);
}
