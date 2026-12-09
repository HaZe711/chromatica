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
// param: shore = 1.0 [0, 1] Лес на берегу
// param: foregroundAmount = 0.0 [0, 1] Ближний план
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
// Тёмные хребты стоят за лесным озером, а ближние ели обрамляют кадр.
// У ближнего берега отражение дробится на полосы ряби.

const float HORIZON = -0.22;
const float WATERLINE = HORIZON - 0.06;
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

const int PROFILE_POINTS = 10;

// Координаты хребтов заданы относительно ширины кадра и уровня воды.
const vec2 DISTANT_RIDGE[PROFILE_POINTS] = vec2[PROFILE_POINTS](
    vec2(-0.56, 0.125), vec2(-0.42, 0.19), vec2(-0.31, 0.157), vec2(-0.164, 0.23), vec2(-0.11, 0.181),
    vec2(-0.027, 0.205), vec2(0.015, 0.173), vec2(0.113, 0.221), vec2(0.226, 0.146), vec2(0.56, 0.154)
);
const vec2 VALLEY_RIDGE[PROFILE_POINTS] = vec2[PROFILE_POINTS](
    vec2(-0.56, 0.098), vec2(-0.36, 0.127), vec2(-0.213, 0.075), vec2(-0.089, 0.159), vec2(-0.051, 0.145),
    vec2(-0.028, 0.151), vec2(0.064, 0.087), vec2(0.142, 0.124), vec2(0.258, 0.082), vec2(0.56, 0.105)
);
const vec2 LEFT_RIDGE[PROFILE_POINTS] = vec2[PROFILE_POINTS](
    vec2(-0.56, 0.118), vec2(-0.487, 0.178), vec2(-0.432, 0.235), vec2(-0.393, 0.209), vec2(-0.342, 0.28856),
    vec2(-0.293, 0.365), vec2(-0.255, 0.3195567), vec2(-0.196, 0.249), vec2(-0.104, 0.141), vec2(0.025, -0.02)
);
const vec2 RIGHT_RIDGE[PROFILE_POINTS] = vec2[PROFILE_POINTS](
    vec2(0.005, -0.025), vec2(0.114, 0.096), vec2(0.201, 0.183), vec2(0.241, 0.158), vec2(0.297, 0.254),
    vec2(0.337, 0.321), vec2(0.381, 0.239), vec2(0.416, 0.219), vec2(0.458, 0.267), vec2(0.56, 0.135)
);
const vec2 LEFT_BANK[PROFILE_POINTS] = vec2[PROFILE_POINTS](
    vec2(-0.56, -0.040), vec2(-0.48, -0.045), vec2(-0.422, -0.071), vec2(-0.392, -0.067), vec2(-0.326, -0.107),
    vec2(-0.278, -0.132), vec2(-0.254, -0.127), vec2(-0.204, -0.171), vec2(-0.115, -0.203), vec2(0.040, -0.305)
);
const vec2 RIGHT_BANK[PROFILE_POINTS] = vec2[PROFILE_POINTS](
    vec2(0.044, -0.34), vec2(0.222, -0.236), vec2(0.258, -0.212), vec2(0.310, -0.207), vec2(0.339, -0.164),
    vec2(0.382, -0.145), vec2(0.412, -0.15), vec2(0.456, -0.109), vec2(0.484, -0.091), vec2(0.56, -0.08)
);

vec2 landscapePos(vec2 p) {
    return vec2(p.x / max(0.76, aspect()), p.y - HORIZON);
}

float profileHeight(float x, const vec2 points[PROFILE_POINTS]) {
    if (x < points[0].x || x > points[PROFILE_POINTS - 1].x) return -1.0;
    for (int i = 1; i < PROFILE_POINTS; i++) {
        vec2 a = points[i - 1], b = points[i];
        if (x <= b.x) return mix(a.y, b.y, (x - a.x) / (b.x - a.x));
    }
    return -1.0;
}

float coverage(float y, float edge) {
    float aa = 1.10 / uResolution.y;
    return 1.0 - smoothstep(edge - aa, edge + aa, y);
}

float edgeDistance(vec2 p, vec2 a, vec2 b) {
    vec2 edge = b - a, rel = p - a;
    return (edge.x * rel.y - edge.y * rel.x) / length(edge);
}

float facet(vec2 p, vec2 a, vec2 b, vec2 c) {
    float side = sign(edgeDistance(c, a, b));
    float d = min(side * edgeDistance(p, a, b), min(side * edgeDistance(p, b, c), side * edgeDistance(p, c, a)));
    float aa = 0.8 / uResolution.y;
    return smoothstep(-aa, aa, d);
}

vec3 mountainRanges(vec3 skyColor, vec2 p) {
    if (p.y > 0.370) return skyColor;
    vec3 distant = vec3(0.009, 0.017, 0.032);
    vec3 foothills = vec3(0.0054, 0.0105, 0.021);
    vec3 silhouette = vec3(0.0028, 0.0048, 0.012);
    vec3 col = mix(skyColor, distant, coverage(p.y, profileHeight(p.x, DISTANT_RIDGE)));
    col = mix(col, foothills, coverage(p.y, profileHeight(p.x, VALLEY_RIDGE)));
    float summits = max(profileHeight(p.x, LEFT_RIDGE), profileHeight(p.x, RIGHT_RIDGE));
    col = mix(col, silhouette, coverage(p.y, summits));

    // У воды рельеф растворяется в общей приземной дымке.
    float mist = 0.36 * exp(-p.y * 22.0);
    vec3 valley = vec3(0.009, 0.018, 0.035) + pal(0.05) * 0.018;
    return mix(col, valley, mist);
}

float treeBase(float x, float seed, bool foreground) {
    if (foreground) {
        float bankX = x / max(0.76, aspect());
        float bank = max(profileHeight(bankX, LEFT_BANK), profileHeight(bankX, RIGHT_BANK));
        return HORIZON + bank - 0.008;
    }
    return WATERLINE + shore * (0.006 + 0.016 * fbm3(vec2(x * 2.2, seed)));
}

// Деревья растут группами. Высота, ширина и форма кроны меняются
// от дерева к дереву, а основание каждого ствола следует рельефу берега.
float spruces(vec2 p, float cell, float size, float seed, bool foreground) {
    float aa = 1.5 / uResolution.y;
    float cover = foreground ? 0.0 : coverage(p.y, treeBase(p.x, seed, false));
    float base = floor(p.x / cell);
    for (int i = -2; i <= 2; i++) {
        float id = base + float(i);
        float r = hash12(vec2(id, seed));
        float grove = noise(vec2(id * 0.18, seed + 2.3));
        if (r < mix(0.49, 0.06, grove)) continue;
        float variation = hash12(vec2(id, seed + 1.0));
        float cx = (id + 0.5 + (variation - 0.5) * 0.8) * cell;
        if (foreground && abs(cx / max(0.76, aspect())) < 0.24) continue;
        float h = cell * size * (0.36 + 0.88 * r) * (0.72 + 0.40 * grove);
        float y = (p.y - treeBase(cx, seed, foreground)) / h;
        if (y < -0.1 || y > 1.0) continue;
        // Крона: конус из ярусов — каждый ярус расширяется книзу лапами,
        // нижние ярусы шире; ствол торчит из-под нижнего.
        float tiers = (foreground ? 6.0 : 5.0) + floor(r * 4.0);
        float tier = fract(y * tiers + r * 7.0 + 0.12 * noise(vec2(y * 8.0, id)));
        float branchProfile = foreground ? 1.0 - tier : tier;
        float cone = (1.0 - y) * (0.50 + 0.50 * branchProfile) * h * mix(0.23, 0.34, variation);
        float crown = cone * step(0.12, y);
        float trunk = h * 0.025 * step(y, 0.2);
        float halfWidth = max(crown, trunk);
        float lean = (variation - 0.5) * 0.18 * h * y;
        float branch = p.x < cx + lean ? -1.0 : 1.0;
        halfWidth *= 0.70 + 0.47 * noise(vec2(p.y / cell * 6.0, id * 3.1 + branch));
        cover = max(cover, 1.0 - smoothstep(halfWidth - aa, halfWidth + aa, abs(p.x - cx - lean)));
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
        if (r < 0.983 - 0.016 * layer) continue;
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

vec3 sky(vec2 p) {
    float h = p.y - HORIZON;
    vec3 zenith = vec3(0.004, 0.004, 0.020);
    vec3 dusk = vec3(0.027, 0.042, 0.079) + pal(0.59) * 0.055;
    vec3 col = mix(zenith, dusk, exp(-h * 4.25));
    // Дымка у горизонта подсвечена сиянием.
    col += pal(0.05) * 0.05 * (0.3 + uLevel) * exp(-h * 9.0);
    col += stars(p) * 0.46 * smoothstep(0.04, 0.25, h);
    return col;
}

vec3 lakeSurface(vec2 p) {
    float depth = WATERLINE - p.y;
    float foreground = smoothstep(0.016, 0.26, depth);
    float perspective = 1.0 / (0.035 + depth);
    vec2 surface = vec2(p.x, 0.55) * perspective;
    vec2 flow = vec2(uTime * 0.12, -uTime * 0.31);
    float ripple = noise(surface * vec2(0.78, 3.5) + flow) - 0.5;
    float streak = noise(surface * vec2(0.38, 7.8) - flow * 0.73);
    vec2 mirror = vec2(p.x + (ripple * 0.035 + (streak - 0.5) * 0.014) * foreground,
                       WATERLINE + depth + ripple * foreground * 0.005);
    vec2 reflectedUv = posToUv(mirror);
    float width = mix(0.0008, 0.021, foreground) * (0.46 + 0.54 * streak);
    vec2 across = vec2(width / aspect(), 0.0);
    vec3 reflection = texture(uPrev, reflectedUv).rgb * 0.56
                    + (texture(uPrev, reflectedUv - across).rgb + texture(uPrev, reflectedUv + across).rgb) * 0.22;
    float fresnel = 0.65 * exp(-depth * 2.5);
    vec3 shallows = vec3(0.012, 0.020, 0.042) + pal(0.57) * 0.015;
    vec3 water = mix(shallows, vec3(0.003, 0.007, 0.018), foreground);
    return water + reflection * lake * fresnel * mix(1.0, 0.67 + 0.43 * streak, foreground);
}

vec3 foregroundBanks(vec3 col, vec2 p) {
    vec2 land = landscapePos(p);
    float leftEdge = profileHeight(land.x, LEFT_BANK);
    float rightEdge = profileHeight(land.x, RIGHT_BANK);
    vec3 bank = vec3(0.003, 0.005, 0.017);
    float leftFacet = facet(land, LEFT_BANK[2], LEFT_BANK[7], vec2(-0.49, -0.18));
    float rightFacet = facet(land, RIGHT_BANK[6], RIGHT_BANK[2], vec2(0.49, -0.195));
    col = mix(col, bank + vec3(0.009, 0.014, 0.030) * leftFacet, coverage(land.y, leftEdge));
    col = mix(col, bank + vec3(0.011, 0.027, 0.054) * rightFacet, coverage(land.y, rightEdge));
    return col;
}

vec3 render(vec2 uv) {
    vec2 p = aspectPos(uv);

    if (p.y < WATERLINE) return lakeSurface(p);

    // Полоса суши между лесным берегом и подножием гор.
    float slope = smoothstep(WATERLINE, HORIZON, p.y);
    vec3 col = mix(vec3(0.003, 0.005, 0.010), vec3(0.005, 0.009, 0.018), slope);
    if (p.y >= HORIZON) {
        vec3 rd = normalize(vec3(p.x, (p.y - HORIZON) * 1.3 + 0.01, 1.0));
        float t = uSceneTime * 0.35;
        col = sky(p) + aurora(rd, t, gl_FragCoord.xy) * glow * smoothstep(0.0, 0.2, rd.y);
        col = mix(col, texture(uPrev, uv).rgb, perFrame(0.35));
        col = mountainRanges(col, landscapePos(p));
    }

    if (shore > 0.0) {
        float farTrees = spruces(p, 0.018, 4.1 * shore, 11.0, false);
        vec3 fog = mix(vec3(0.007, 0.013, 0.023), pal(0.05) * 0.05 * (0.3 + uLevel), 0.27);
        col = mix(col, fog, farTrees);
        float nearTrees = spruces(p, 0.029, 4.45 * shore, 3.0, false);
        col = mix(col, vec3(0.0016, 0.0031, 0.006), nearTrees);
    }
    return col;
}

vec3 present(vec2 uv) {
    vec3 background = texture(uFrame, uv).rgb;
    if (foregroundAmount <= 0.0) return background;

    vec2 p = aspectPos(uv);
    vec3 col = p.y < HORIZON ? foregroundBanks(background, p) : background;

    // Ближние ели стоят на берегах перед камерой. Рисуем их поверх
    // готового кадра: озеро отражает дальний берег и небо.
    if (shore > 0.0 && p.y <= HORIZON + 0.29) {
        float cell = 0.055 * sqrt(max(0.76, aspect()) / (16.0 / 9.0));
        float seed = p.x < 0.0 ? 3.8 : 9.5;
        float trees = spruces(p, cell, 0.232 * shore / cell, seed, true);
        col = mix(col, vec3(0.0015, 0.0023, 0.0065), trees);
    }
    return mix(background, col, foregroundAmount);
}
