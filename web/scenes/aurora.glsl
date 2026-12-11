// title: Аврора
// palette: Аврора
// palettes: Аврора, Океан, Полночь, Патина, Перламутр, Неон, Синтвейв
// adapt: warmth=0, light=0.7
// bloom: 0.7
// threshold: 0.4
// exposure: 1.0
// chromatic: 0
// param: glow = 0.4 [0.1, 1.5] Яркость
// param: speed = 1.0 [0, 2.5] Колыхание auto=energy:0.4..1.6
// param: lake = 1.0 [0, 1] Отражение в озере
// param: shore = 1.0 [0, 1] Дымка вдали
// param: foregroundAmount = 0.0 [0, 1] Фактура камня
// param: rays = 0.7 [0, 1] Контраст лучей
// param: tall = 0.8 [0.3, 1.5] Высота занавесей
// param: near = 0.6 [0, 1] Яркость ближних занавесей
// param: pulses = 1.0 [0, 2] Волны по лентам
//
// Низкий каменный мыс и открытая вода. Объёмные ленты дрейфуют над
// берегом, озеро отражает их через рябь.
const float HORIZON = 0.255;

const int STEPS = 32;
const float BASE = 1.0;     // высота нижней кромки сияния
const float THICK = 1.4;    // толщина слоя, сквозь который идёт луч

float fbm3(vec2 p) {
    float v = 0.0, a = 0.5;
    mat2 m = mat2(1.6, 1.2, -1.2, 1.6);
    for (int i = 0; i < 3; i++) { v += a * noise(p); p = m * p; a *= 0.5; }
    return v / 0.875;
}

// Ленты сияния на плоскости xz: тонкая изолиния искажённого шума, мелкие
// лучи вдоль неё и мягкий ореол вокруг.
float ribbons(vec2 xz, float dist, float t) {
    vec2 w = vec2(noise(xz * 0.15 + vec2(t * 0.06, 0.0)), noise(xz * 0.15 + vec2(3.7, t * 0.05)));
    float f = fbm3(xz * 0.22 + w * 1.4 + vec2(0.0, t * 0.04));
    float d = abs(f - 0.5);
    // Вдали шаги луча по плоскости реже, и тонкая лента проскакивала бы между
    // ними зерном — поэтому дальняя лента шире и во столько же раз тусклее.
    float wide = 1.0 + 0.12 * dist;
    float core = exp(-d * d * 500.0 / (wide * wide)) / sqrt(wide);
    float haze = exp(-d * d * 60.0) * 0.05;
    float rayDetail = mix(1.0, 0.3 + 0.7 * pow(noise(xz * 3.0 + vec2(t * 0.3, 0.0)), 2.0), rays);
    // Сияние горит пятнами: крупная медленная маска оставляет пару-тройку
    // ярких дуг, остальное небо — слабые отсветы.
    float spots = 0.3 + 0.7 * smoothstep(0.35, 0.75, noise(xz * 0.07 + vec2(t * 0.02, 1.3)));
    return (core * rayDetail + haze) * spots;
}


vec3 aurora(vec3 rd, float t, vec2 pix) {
    vec3 col = vec3(0.0);
    float jitter = hash12(pix + fract(uTime) * 61.0);
    vec2 drift = vec2(t * 0.25, t * 0.4);
    float rim = 1.0 + 1.2 * uKick;
    // Полоса спектра по направлению взгляда «пилой» туда-обратно по ширине
    // неба, без скачка с верхов на бас. Вся занавесь живёт от общей громкости,
    // спектр задаёт её рост по небу.
    float band = abs(fract(rd.x / rd.z * 0.6 + 0.5) * 2.0 - 1.0);
    float s = mix(uLevel * 0.7, spectrum(band), 0.5);
    // Волны по лентам: от каждого удара по небу (по азимуту) расходятся в обе
    // стороны два импульса света; ленты дугами, так что импульс бежит вдоль них.
    float az = rd.x / rd.z;
    float pulse = 0.0;
    for (int i = 0; i < DROPS; i++) {
        vec4 d = uDrops[i];
        if (d.w < 0.5 || d.y > 2.5 || d.z < 0.9) continue;
        float x0 = (hash12(vec2(d.x, 4.2)) - 0.5) * 1.6;
        float run = d.y * 0.7;
        float w = 0.06 + 0.05 * d.y;
        pulse += (exp(-pow((az - x0 - run) / w, 2.0)) + exp(-pow((az - x0 + run) / w, 2.0))) * exp(-d.y * 1.4);
    }
    pulse *= pulses;
    for (int i = 0; i < STEPS; i++) {
        float k = (float(i) + jitter) / float(STEPS);
        float h = BASE + k * THICK;
        vec2 xz = rd.xz * (h / rd.y);
        float v = ribbons(xz + drift, h / rd.y, t);
        // Свет тает с высотой; громкая полоса вытягивает занавесь выше.
        float profile = exp(-k / ((0.08 + 0.25 * s) * tall));
        // Нижняя кромка: на ударе вспыхивает вторым оттенком (как розовая
        // кайма у сильного сияния).
        float edge = exp(-k * 14.0);
        vec3 tint = pal(k * 0.7 + band * 0.05 + uMusicTime * 0.0025);
        tint = mix(tint, pal(0.62), edge * 0.6 * uKick);
        col += tint * v * (profile * (0.4 + 0.6 * s) + edge * rim * 0.4) * (1.0 + 2.0 * pulse);
    }
    // Над головой луч идёт сквозь занавесь почти вертикально и собирает её
    // во всю высоту экрана — эти занавеси приглушаются.
    col *= mix(1.0, near, smoothstep(0.2, 0.6, rd.y));
    return col * (10.0 / float(STEPS));
}

vec3 sky(vec2 uv) {
    float altitude = max(0.0, uv.y - HORIZON);
    vec3 night = vec3(0.0015, 0.002, 0.008) + vec3(0.009, 0.027, 0.038) * exp(-altitude * 10.0);
    vec2 grid = aspectPos(uv) * 92.0;
    vec2 cell = floor(grid);
    float seed = hash12(cell);
    vec2 off = fract(grid) - (0.2 + 0.6 * vec2(hash12(cell + 5.3), hash12(cell + 9.1)));
    float star = step(0.976, seed) * exp(-dot(off, off) * 110.0) * smoothstep(0.02, 0.23, altitude);
    vec3 rd = normalize(vec3(aspectPos(uv).x, altitude * 1.3 + 0.01, 1.0));
    vec3 ribbonsLight = aurora(rd, uSceneTime * 0.35, gl_FragCoord.xy);
    vec3 col = night + star * vec3(0.19, 0.21, 0.25)
             + ribbonsLight * glow * smoothstep(0.0, 0.2, rd.y);
    col = mix(col, texture(uPrev, uv).rgb, perFrame(0.35));
    return col;
}

vec3 water(vec2 uv, float t) {
    float depth = HORIZON - uv.y;
    float scale = 1.0 / (0.05 + depth);
    vec2 surface = vec2((uv.x - 0.5) * aspect(), 1.0) * scale;
    float ripple = noise(surface * vec2(0.92, 3.8) + vec2(t * 0.24, uTime * 0.22));
    float crest = noise(surface * vec2(1.7, 8.7) - vec2(t * 0.19, uTime * 0.27));
    vec2 mirror = vec2(uv.x + (ripple - 0.5) * (0.028 + depth * 0.42),
                       HORIZON + depth * 1.38 + (crest - 0.5) * (0.018 + depth * 0.55));
    vec3 reflected = texture(uPrev, clamp(mirror, vec2(0.0, HORIZON + 0.003), vec2(1.0))).rgb;
    float streak = smoothstep(0.43, 0.76, 0.55 * ripple + 0.45 * crest);
    vec3 base = mix(vec3(0.006, 0.021, 0.032), vec3(0.002, 0.006, 0.014), depth / HORIZON);
    return base * (0.68 + 0.5 * ripple) + lake * reflected * (0.06 + 0.65 * streak);
}

// Slabs share a world-space water plane. The same geometry is traced from
// above the water, through the shallows and in the broken reflection.
const int SLABS = 8;
const vec2 OUTCROP[SLABS] = vec2[SLABS](
    vec2(-0.09, 3.65), vec2(0.005, 4.65), vec2(0.083, 5.70),
    vec2(0.145, 6.35), vec2(0.215, 7.55), vec2(0.285, 8.45),
    vec2(0.345, 8.85), vec2(0.397, 9.40));
const vec3 RADII[SLABS] = vec3[SLABS](
    vec3(1.75, 1.36, 1.58), vec3(1.22, 1.12, 1.25), vec3(1.12, 0.87, 1.10),
    vec3(0.96, 0.64, 1.10), vec3(0.90, 0.55, 1.04), vec3(0.73, 0.39, 0.84),
    vec3(0.54, 0.30, 0.66), vec3(0.33, 0.18, 0.40));

// Return the nearest positive intersection and the normal at that point.
float findRock(vec3 eye, vec3 ray, out vec3 normal) {
    float hit = 1000.0;
    for (int i = 0; i < SLABS; i++) {
        vec2 site = OUTCROP[i];
        vec3 size = RADII[i];
        vec3 center = vec3((site.x - 0.5) * aspect() * site.y, -0.12 * size.y, site.y);
        float tilt = -0.20 + 0.15 * sin(float(i) * 2.8);
        mat2 slope = rot(tilt);
        vec3 o = eye - center, d = ray;
        o.xy = slope * o.xy;
        d.xy = slope * d.xy;
        o /= size;
        d /= size;
        float a = dot(d,d), b = dot(o,d);
        float disc = b*b - a*(dot(o,o) - 1.0);
        if (disc <= 0.0) continue;
        float root = (-b - sqrt(disc)) / a;
        if (root <= 0.001 || root >= hit) continue;
        hit = root;
        normal = (o + d * root) / size;
        normal.xy = transpose(slope) * normal.xy;
        normal = normalize(normal);
    }
    return hit;
}

vec3 stone(vec3 pos, vec3 n) {
    float seam = abs(fract(dot(pos, vec3(0.8, 2.8, 0.47)) + noise(pos.xz * 4.0) * 0.28) - 0.5);
    float grain = noise(pos.xz * 17.0 + pos.y * 8.0);
    float facet = smoothstep(-0.28, 0.70, dot(n, normalize(vec3(0.35, 0.72, 0.9))));
    float wet = 1.0 - smoothstep(0.01, 0.18, pos.y);
    vec3 dry = vec3(0.003, 0.005, 0.009) + vec3(0.016, 0.027, 0.033) *
               facet * (0.50 + grain * (0.45 + foregroundAmount)) * smoothstep(0.01, 0.13, seam);
    return dry * (1.0 - 0.48 * wet);
}

vec3 render(vec2 uv) {
    float t = uSceneTime * 0.18;
    vec3 col = uv.y < HORIZON ? water(uv, t) : sky(uv);
    float mist = noise(vec2(uv.x * 4.0, 7.0));
    float reach = 0.025 + shore * (0.025 + 0.035 * mist);
    vec3 air = vec3(0.008, 0.022, 0.033) * (0.88 + 0.24 * mist);
    col = mix(air, col, smoothstep(0.0, reach, abs(uv.y - HORIZON)));
    if (uv.x > 0.49 || uv.y > 0.48) return col;

    vec3 eye = vec3(0.0, 1.0, 0.0);
    vec3 ray = vec3((uv.x - 0.5) * aspect(), uv.y - HORIZON, 1.0);
    vec3 n;
    float rockHit = findRock(eye, ray, n);
    float surfaceHit = ray.y < -0.001 ? -eye.y / ray.y : 1000.0;
    vec3 point = eye + ray * min(surfaceHit, rockHit);
    float ripple = noise(point.xz * vec2(2.5, 6.0) + vec2(uTime * 0.36, -uTime * 0.49));
    float lift = (ripple - 0.5) * 0.055;
    if (ray.y < -0.001) surfaceHit = (lift - eye.y) / ray.y;
    if (rockHit < surfaceHit) return stone(eye + ray * rockHit, n);
    if (surfaceHit > 18.0) return col;

    vec3 surface = eye + ray * surfaceHit;
    vec3 waveNormal = normalize(vec3((noise(surface.xz * 5.0 + t) - 0.5) * 0.065,
                                     1.0, (ripple - 0.5) * 0.105));
    vec3 incident = normalize(ray);
    vec3 below = refract(incident, waveNormal, 0.75);
    vec3 mirrored = reflect(incident, waveNormal);
    vec3 bedN, mirrorN;
    float bed = findRock(surface, below, bedN);
    float reflection = findRock(surface, mirrored, mirrorN);
    if (bed < 3.0) {
        float clarity = exp(-2.2 * bed);
        vec3 bottom = stone(surface + below * bed, bedN) + vec3(0.004, 0.014, 0.013);
        col = mix(col, bottom, 0.78 * clarity);
    }
    if (reflection < 12.0) {
        vec3 reflectedRock = stone(surface + mirrored * reflection, mirrorN);
        col = mix(col, reflectedRock, lake * 0.82 * exp(-0.32 * reflection));
    }
    return col;
}
