// title: Аврора
// palette: Аврора
// palettes: Аврора, Океан, Полночь, Патина, Перламутр, Неон, Синтвейв
// bloom: 0.7
// threshold: 0.4
// exposure: 1.0
// param: glow = 0.4 [0.1, 1.5] Яркость
// param: speed = 1.0 [0, 2.5] Колыхание auto=energy:0.4..1.6
// param: lake = 1.0 [0, 1] Отражение в озере
// param: shore = 1.0 [0, 1] Лес на берегу
// param: rays = 0.7 [0, 1] Контраст лучей
// param: tall = 0.8 [0.3, 1.5] Высота занавесей
// param: near = 0.6 [0, 1] Яркость ближних занавесей
// param: pulses = 1.0 [0, 2] Волны по лентам
//
// Северное сияние над лесным озером. Сияние — объём: на «потолке» неба лежат
// извилистые ленты (изолинии шума), и луч взгляда, поднимаясь сквозь слой
// высот, собирает их свет — так ленты вытягиваются в складчатые занавеси с
// тонкими лучами, а у горизонта сжимаются перспективой. Внизу занавесь яркая
// и резкая (первый цвет палитры), вверху тает и уходит в следующие цвета.
// Каждый участок неба слушает свою полосу спектра: когда она звучит, занавесь
// там вырастает вверх. Удар бочки зажигает нижнюю кромку вторым оттенком и
// пускает вдоль лент бегущую волну света — как пульсации настоящего сияния.
// Ближние занавеси (над головой) тянутся через весь экран, поэтому их
// яркость приглушается отдельно; длина и контраст лучей — свои ползунки.
// Внизу — два ряда елей (дальний тонет в дымке) и гладь воды, которая
// отражает прошлый кадр с рябью.

const float HORIZON = -0.22;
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
    float rays = mix(1.0, 0.3 + 0.7 * pow(noise(xz * 3.0 + vec2(t * 0.3, 0.0)), 2.0), rays);
    // Сияние горит пятнами: крупная медленная маска оставляет пару-тройку
    // ярких дуг, остальное небо — слабые отсветы.
    float spots = 0.3 + 0.7 * smoothstep(0.35, 0.75, noise(xz * 0.07 + vec2(t * 0.02, 1.3)));
    return (core * rays + haze) * spots;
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

// Ряд елей: доля покрытия пикселя (0..1, со сглаживанием). cell — шаг ряда,
// size — высота ели в шагах, seed разводит ряды.
float spruces(vec2 p, float ground, float cell, float size, float seed) {
    float aa = 1.5 / uResolution.y;
    float cover = 0.0;
    float base = floor(p.x / cell);
    for (int i = -2; i <= 2; i++) {
        float id = base + float(i);
        float r = hash12(vec2(id, seed));
        if (r < 0.12) continue;  // просветы в лесу
        float cx = (id + 0.5 + (hash12(vec2(id, seed + 1.0)) - 0.5) * 0.8) * cell;
        float h = cell * size * (0.55 + 0.75 * r);
        float y = (p.y - ground) / h;  // 0 у земли, 1 — макушка
        if (y < -0.1 || y > 1.0) continue;
        // Крона: конус из ярусов — каждый ярус расширяется книзу лапами,
        // нижние ярусы шире; ствол торчит из-под нижнего.
        float tiers = 5.0 + floor(r * 4.0);
        float tier = fract(y * tiers + r * 7.0);
        float cone = (1.0 - y) * (0.6 + 0.4 * tier) * h * 0.3;
        float crown = cone * step(0.12, y);
        float trunk = h * 0.025 * step(y, 0.2);
        float halfWidth = max(crown, trunk);
        // Неровный край лап.
        halfWidth *= 0.85 + 0.3 * noise(vec2(p.y / cell * 6.0, id * 3.1));
        cover = max(cover, 1.0 - smoothstep(halfWidth - aa, halfWidth + aa, abs(p.x - cx)));
    }
    return cover;
}

// Звёзды: круглые, разной величины и чуть разного цвета, мерцают на верхних частотах.
vec3 stars(vec2 p) {
    vec3 col = vec3(0.0);
    for (int j = 0; j < 2; j++) {  // второй слой — мелкие и тусклые звёзды
        float layer = float(j);
        float scale = 90.0 + 70.0 * layer;
        vec2 c = floor(p * scale) + layer * 17.0;
        float r = hash12(c);
        if (r < 0.975 - 0.03 * layer) continue;
        // Звезда в случайном месте ячейки, подальше от краёв — соседей проверять не нужно.
        vec2 pos = (floor(p * scale) + 0.2 + 0.6 * vec2(hash12(c + 3.1), hash12(c + 5.7))) / scale;
        float d = length(p - pos) * uResolution.y;  // в пикселях
        float bright = (pow(hash12(c + 9.3), 8.0) * 2.5 + 0.12) * (1.0 - 0.5 * layer);
        float size = 0.6 + 0.8 * min(bright, 1.5);
        float twinkle = 0.6 + 0.4 * sin(uTime * (2.0 + 3.0 * r) + r * 60.0) * (0.3 + uHigh);
        vec3 tint = mix(vec3(1.0, 0.85, 0.7), vec3(0.75, 0.85, 1.0), hash12(c + 1.9));
        col += tint * bright * twinkle * exp(-d * d / (size * size));
    }
    return col;
}

vec3 sky(vec2 p, vec3 rd) {
    float h = p.y - HORIZON;
    vec3 col = mix(pal(0.55) * 0.04, vec3(0.004, 0.006, 0.018), smoothstep(0.0, 0.6, h));
    // Дымка у горизонта подсвечена сиянием.
    col += pal(0.05) * 0.05 * (0.3 + uLevel) * exp(-h * 9.0);
    col += stars(p) * 0.6 * smoothstep(0.03, 0.2, h);
    return col;
}

vec3 render(vec2 uv) {
    vec2 p = aspectPos(uv);

    if (p.y < HORIZON) {
        // Озеро: зеркальный прошлый кадр с рябью, темнее к берегу.
        float depth = HORIZON - p.y;
        vec2 ripple = vec2(fbm(vec2(p.x * 3.0, depth * 40.0 - uTime * 0.6)) - 0.5, 0.0) * 0.03 * (0.3 + depth * 4.0);
        vec2 mirror = vec2(p.x, HORIZON + depth) + ripple;
        vec3 reflection = texture(uPrev, posToUv(mirror)).rgb;
        return reflection * lake * 0.55 * exp(-depth * 3.0);
    }

    // Луч взгляда: камера чуть приподнята, горизонт — в HORIZON.
    vec3 rd = normalize(vec3(p.x, (p.y - HORIZON) * 1.3 + 0.01, 1.0));
    // Время сцены копится со скоростью «Колыхания», поэтому авто не дёргает фазу.
    float t = uSceneTime * 0.35;
    vec3 col = sky(p, rd);
    // У самого горизонта сияние уходит в дымку.
    col += aurora(rd, t, gl_FragCoord.xy) * glow * smoothstep(0.0, 0.2, rd.y);
    // Мягкая инерция: занавеси «текут», а шум шагов луча сглаживается.
    col = mix(col, texture(uPrev, uv).rgb, perFrame(0.35));

    // Берег поверх неба, без инерции: дальний ряд елей на холмах тонет в
    // подсвеченной дымке, ближний — почти чёрный.
    if (shore > 0.0) {
        float hills = HORIZON + shore * (0.006 + 0.03 * fbm3(vec2(p.x * 1.6, 4.2)));
        float far = max(spruces(p, hills, 0.008 * shore, 3.2, 11.0), step(p.y, hills));
        vec3 haze = mix(vec3(0.006, 0.008, 0.016), pal(0.05) * 0.05 * (0.3 + uLevel), 0.35);
        col = mix(col, haze, far);
        float near = max(spruces(p, HORIZON, 0.016 * shore, 4.0, 3.0), step(p.y, HORIZON + 0.004));
        col = mix(col, vec3(0.002, 0.003, 0.006), near);
    }
    return col;
}
