// title: Космос
// palette: Закат
// palettes: Закат, Лава, Полночь, Океан, Медь и чернила, Гранат, Синтвейв, Янтарь
// bloom: 1.0
// threshold: 0.45
// exposure: 1.0
// param: speed = 1.0 [0, 2.5] Вращение диска auto=energy:0.4..1.8
// param: tilt = 0.12 [0.02, 0.6] Взгляд над диском
// param: glow = 1.0 [0.3, 2] Яркость
// param: haze = 1.0 [0, 2] Туманность
//
// Чёрная дыра с аккреционным диском. Лучи по-настоящему трассируются: от
// камеры каждый луч летит шагами, и тяготение изгибает его (приближение
// Шварцшильда: ускорение −1.5·h²·r/|r|⁵). Если луч пересёк плоскость диска —
// берёт её свет; упал за горизонт — тьма; улетел — звёзды. Поэтому дальняя
// сторона диска сама видна дугой над тенью и под ней, а у края тени —
// фотонное кольцо. По дороге луч собирает свет газа, раздутого над диском и
// под ним, — это толщина и туманность.
//
// Диск — история спектра: звук попадает на внешний край и за ~4 секунды
// закручивается к горизонту, так что кольца — то, что звучало секунду, две,
// три назад; по кругу диск разложен по частотам. Внутри вращение быстрее и
// газ горячее; сторона, летящая к нам, ярче и голубее (доплер). Каждый удар —
// горячий сгусток, падающий по спирали; дроп выстреливает джетами вдоль оси.

const float RIN = 3.0;       // внутренний край диска (последняя устойчивая орбита), в радиусах горизонта
const float ROUT = 12.0;
const float DIST = 30.0;     // камера
const float FOCAL = 1.45;
const int STEPS = 110;
const float HISTORY = 4.0;

// Свет диска в точке плоскости (xz).
vec3 diskLight(vec2 xz, float t) {
    float rd = length(xz);
    float x = (rd - RIN) / (ROUT - RIN);  // 0 — у горизонта, 1 — снаружи
    float omega = 0.5 * pow(RIN / rd, 1.5);
    vec2 q = rot(-t * omega) * xz;
    float ang = atan(q.y, q.x);

    // Кольца — прошлое, по кругу — частоты.
    float s = spectrumAt(abs(fract(ang / TAU) * 2.0 - 1.0), (1.0 - x) * HISTORY * 0.97);
    // Волокна газа, вытянутые вдоль орбит.
    float streak = fbm(vec2(rd * 3.5, 0.0) + q * 0.35) * 0.85 + 0.15 * noise(vec2(rd * 11.0, ang * 2.0));
    float edges = smoothstep(0.0, 0.1, x) * (1.0 - smoothstep(0.7, 1.0, x));
    float bright = (0.12 + 1.5 * s * s) * (0.45 + 0.9 * streak) * edges;
    vec3 tint = mix(pal(0.02 + x * 0.3 + uChordHue * 0.12), vec3(1.0, 0.95, 0.88), pow(1.0 - x, 3.0) * 0.85);
    vec3 col = tint * bright;

    // Сгустки от ударов: рождаются снаружи и за пару секунд падают по спирали.
    for (int i = 0; i < DROPS; i++) {
        vec4 d = uDrops[i];
        if (d.w < 0.5 || d.y > 3.0) continue;
        float k = clamp(d.y / 3.0, 0.0, 1.0);
        float rb = mix(ROUT * 0.9, RIN * 1.05, k * k);
        float ab = hash12(vec2(d.x, 6.1)) * TAU + d.y * 2.2 * RIN / rb + t * 0.5 * pow(RIN / rb, 1.5);
        vec2 dd = xz - rb * vec2(cos(ab), sin(ab));
        float size = 0.35 + 0.35 * d.z;
        col += mix(pal(uChordHue + 0.1), vec3(1.0), 0.4) * exp(-dot(dd, dd) / (size * size)) * d.z * 1.6 * (1.0 - k * 0.5);
    }
    return col;
}

// Газ над и под диском: раздувается к краю, светится тем же спектром, но мягче.
float gasDensity(vec3 pos, float t) {
    float rd = length(pos.xz);
    float height = 0.15 + 0.09 * rd;
    float window = smoothstep(RIN * 0.8, RIN * 1.4, rd) * (1.0 - smoothstep(ROUT * 0.75, ROUT * 1.25, rd));
    float layer = exp(-pow(pos.y / height, 2.0));
    if (layer * window < 0.01) return 0.0;
    vec2 q = rot(-t * 0.5 * pow(RIN / max(rd, RIN), 1.5)) * pos.xz;
    float clumps = noise(q * 0.5 + pos.y) * 0.6 + noise(q * 1.3 - pos.y * 2.0) * 0.4;
    return layer * window * (0.25 + 1.1 * clumps * clumps);
}

vec3 stars(vec3 dir) {
    vec2 sph = vec2(atan(dir.x, dir.z), asin(clamp(dir.y, -1.0, 1.0)));
    vec3 col = vec3(0.0);
    for (int j = 0; j < 2; j++) {
        float layer = float(j);
        float scale = 120.0 + 90.0 * layer;
        vec2 c = floor(sph * scale) + layer * 17.0;
        float r = hash12(c);
        if (r < 0.975 - 0.025 * layer) continue;
        vec2 pos = (floor(sph * scale) + 0.2 + 0.6 * vec2(hash12(c + 3.1), hash12(c + 5.7))) / scale;
        float d = length(sph - pos) * scale;
        float bright = (pow(hash12(c + 9.3), 8.0) * 2.0 + 0.1) * (1.0 - 0.5 * layer);
        float size = 0.06 + 0.05 * min(bright, 1.5);
        vec3 tint = mix(vec3(1.0, 0.85, 0.7), vec3(0.75, 0.85, 1.0), hash12(c + 1.9));
        col += tint * bright * exp(-d * d / (size * size));
    }
    col += pal(0.6) * 0.02 * pow(fbm(sph * 2.2 + 3.0), 3.0) * 2.0;
    col += pal(0.75) * 0.012 * pow(fbm(sph * 5.0 - 1.7), 4.0) * 3.0;
    return col;
}

vec3 render(vec2 uv) {
    vec2 p = aspectPos(uv);
    float t = uSceneTime;

    // Камера чуть над плоскостью диска, смотрит в центр.
    vec3 ro = DIST * vec3(0.0, sin(tilt), -cos(tilt));
    vec3 fwd = normalize(-ro);
    vec3 right = normalize(cross(vec3(0.0, 1.0, 0.0), fwd));
    vec3 up = cross(fwd, right);
    vec3 dir = normalize(fwd * FOCAL + right * p.x + up * p.y);

    vec3 pos = ro, vel = dir;
    float h2 = dot(cross(pos, vel), cross(pos, vel));
    vec3 col = vec3(0.0);
    float transmit = 1.0;
    float jitter = hash12(gl_FragCoord.xy + fract(uTime) * 37.0);
    bool escaped = false;
    float jet = uDrop + 0.25 * uBuild;

    for (int i = 0; i < STEPS; i++) {
        float r = length(pos);
        float dt = clamp(0.09 * r, 0.04, 2.0) * (i == 0 ? jitter + 0.5 : 1.0);
        vel += -1.5 * h2 * pos / pow(r, 5.0) * dt;
        vec3 next = pos + vel * dt;

        // Пересечение плоскости диска.
        if (pos.y * next.y < 0.0) {
            vec3 hit = mix(pos, next, pos.y / (pos.y - next.y));
            float rd = length(hit.xz);
            if (rd > RIN && rd < ROUT) {
                vec3 light = diskLight(hit.xz, t);
                // Доплер: газ летит по орбите со скоростью ~sqrt(1/2r); к нам — ярче и голубее.
                vec3 orbit = normalize(vec3(-hit.z, 0.0, hit.x));
                float beta = sqrt(0.5 / rd);
                float g = 1.0 + beta * dot(orbit, -normalize(vel));
                light *= g * g * g * sqrt(1.0 - 1.0 / rd);
                light = mix(light, light * vec3(0.8, 0.95, 1.25), clamp(g - 1.0, 0.0, 1.0));
                col += transmit * light * glow;
                transmit *= 0.25;  // диск плотный, но не совсем: сквозь край видна дуга
            }
        }

        // Газ и джеты по дороге.
        if (haze > 0.0) {
            float dens = gasDensity(next, t);
            if (dens > 0.0) {
                float rd = length(next.xz);
                vec3 gasCol = mix(pal(0.05 + uChordHue * 0.1), vec3(1.0, 0.9, 0.8), 0.3)
                            * (0.3 + 0.9 * spectrum(clamp((rd - RIN) / (ROUT - RIN), 0.0, 1.0)));
                col += transmit * gasCol * dens * dt * 0.12 * haze * glow;
                transmit *= exp(-dens * dt * 0.08 * haze);
            }
        }
        if (jet > 0.01) {
            float axis = length(next.xz);
            float width = 0.25 + 0.08 * abs(next.y);
            float beam = exp(-pow(axis / width, 2.0)) * smoothstep(1.5, 3.0, abs(next.y)) * exp(-abs(next.y) / 14.0);
            col += transmit * mix(pal(0.6), vec3(0.8, 0.9, 1.0), 0.5) * beam * dt * jet * 0.6 * glow;
        }

        pos = next;
        r = length(pos);
        if (r < 1.0) break;  // за горизонтом
        if (r > DIST * 1.4 && dot(pos, vel) > 0.0) { escaped = true; break; }
    }
    if (escaped) col += transmit * stars(normalize(vel));
    return col;
}
