// title: Витраж
// palette: Собор
// palettes: Собор, Медь и чернила, Гранат, Полночь, Патина, Закат, Перламутр, Океан, Аврора
// bloom: 0.44
// threshold: 0.64
// exposure: 1.0
// param: style = 0.0 [0, 4] Стиль (0=авто)
// param: react = 1.0 [0, 2] Выразительность
// param: speed = 1.0 [0, 2.5] Движение света auto=energy:0.4..1.5
// param: cells = 10.0 [5, 18] Мелкость стёкол
// param: folds = 8.0 [4, 14] Лучи симметрии
// param: lead = 1.0 [0, 2] Свинцовые линии
// param: waves = 0.7 [0, 1.5] Волны света
// param: scatter = 0.25 [0, 1] Разброс частот
// param: beams = 0.55 [0, 1.5] Лучи в воздухе
//
// Монументальный соборный витраж с 4 архитектурами:
// 1. Готическая роза — концентрические кольца, стрельчатые лепестки и вставки.
// 2. Мозаика Тиффани — органические стёкла Вороного с симметрией.
// 3. Кристалл Ар-деко — гранёная ромбовидная решётка.
// 4. Витражная спираль — лепестки по логарифмической спирали.
// Сама свинцовая рама стоит неподвижно и не пульсирует размером — оживает свет
// за окном: медленно плывущее солнце и лучи в пыльном воздухе, волны подсветки
// от ударов и аккордов, дыхание колец от баса, вокала и верхов. На сменах
// частей трека и дропах архитектура перестраивается волной тёплого света.

const float MORPH_DUR = 2.4;

struct GlassCell {
    float dCent;    // расстояние до центра стекла
    float dEdge;    // расстояние до свинцовой перемычки
    vec2  id;       // уникальный идентификатор стекла
    float ringBand; // радиальное положение стекла 0..1 (единое для всего стекла)
};

vec2 hash22(vec2 p) {
    return vec2(hash12(p), hash12(p + 19.19));
}

float readSlot(int slot) { return texelFetch(uPrev, ivec2(slot, 0), 0).a; }

// Сглаженный спектр по истории — убирает резкое стробоскопическое мерцание стёкол.
float smoothSpec(float band) {
    float b = clamp(band, 0.02, 0.96);
    return 0.42 * spectrumAt(b, 0.00)
         + 0.30 * spectrumAt(b, 0.07)
         + 0.18 * spectrumAt(b, 0.15)
         + 0.10 * spectrumAt(b, 0.25);
}

// Статичный 3×3 Вороной для неподвижной мозаики Тиффани.
GlassCell voronoiStatic(vec2 x, float seed, float sc) {
    vec2 n = floor(x), f = fract(x);
    vec2 best = vec2(0.0), bestCell = vec2(0.0);
    float d1 = 8.0;
    for (int j = -1; j <= 1; j++)
    for (int i = -1; i <= 1; i++) {
        vec2 g = vec2(float(i), float(j));
        vec2 o = hash22(n + g + seed);
        vec2 r = g + 0.5 + 0.34 * sin(TAU * o) - f;
        float d = dot(r, r);
        if (d < d1) { d1 = d; best = r; bestCell = n + g; }
    }
    float edge = 8.0;
    for (int j = -1; j <= 1; j++)
    for (int i = -1; i <= 1; i++) {
        vec2 g = vec2(float(i), float(j));
        vec2 cell = n + g;
        if (cell == bestCell) continue;
        vec2 o = hash22(cell + seed);
        vec2 r = g + 0.5 + 0.34 * sin(TAU * o) - f;
        edge = min(edge, dot(0.5 * (best + r), normalize(r - best)));
    }
    float rb = clamp(length(bestCell + 0.5) / max(sc * 0.85, 1.0), 0.0, 1.0);
    return GlassCell(sqrt(d1), edge, bestCell, rb);
}

// ---------- 4 неподвижные архитектуры витража ----------

// 0. Готическая роза: медальон + кольца стрельчатых лепестков + вставки в уголках.
GlassCell archRose(vec2 p, float r, float a, float n, float sc, float seed) {
    float rr = pow(max(r, 1e-4), 0.80) * sc * 0.56;
    float ring = floor(rr);
    float fr = fract(rr);

    if (ring < 0.5) {
        return GlassCell(fr * 0.55, 1.0 - fr, vec2(0.0, seed), 0.05);
    }

    float mult = ring < 1.5 ? 1.0 : (ring < 3.5 ? 2.0 : 4.0);
    float petals = n * mult;
    float ang = mod(a, TAU);
    float u = (ang / TAU) * petals;
    float pid = mod(floor(u), petals);
    float fa = fract(u);

    float arch = 1.0 - 0.24 * pow(abs(fa - 0.5) * 2.0, 1.7);
    float arcScale = clamp(rr * TAU / petals, 0.45, 2.2);
    float dAng = min(fa, 1.0 - fa) * arcScale;
    float rb = clamp(ring / max(sc * 0.50, 2.0), 0.08, 0.96);

    if (fr <= arch) {
        float dRad = min(fr, arch - fr);
        float dEdge = min(dRad, dAng);
        float dCent = length(vec2(fr - 0.44, (fa - 0.5) * 0.85));
        return GlassCell(dCent, dEdge, vec2(ring * 1.7 + seed, pid + ring * 13.0), rb);
    } else {
        float dRad = min(fr - arch, 1.0 - fr);
        float dEdge = min(dRad, dAng);
        float side = step(0.5, fa);
        return GlassCell(0.32, dEdge, vec2(ring * 1.7 + seed + 3.3, pid * 2.0 + side + ring * 19.0), clamp(rb + 0.08, 0.0, 0.98));
    }
}

// 1. Мозаика Тиффани: органические стёкла Вороного в зеркальной симметрии.
GlassCell archTiffany(vec2 p, float r, float a, float n, float sc, float seed) {
    float wedge = TAU / n;
    float af = mod(a, wedge);
    af = abs(af - wedge * 0.5);
    vec2 q = r * vec2(cos(af), sin(af));
    return voronoiStatic(q * sc * 0.85, seed, sc);
}

// 2. Кристалл Ар-деко: гранёные ромбы и треугольные фасеты с центральным медальоном.
GlassCell archDeco(vec2 p, float r, float a, float n, float sc, float seed) {
    float hubR = 0.105;
    if (r < hubR) {
        return GlassCell(r / hubR * 0.5, (hubR - r) * sc * 1.4, vec2(0.2, seed + 5.0), 0.05);
    }
    float wedge = TAU / n;
    float af = mod(a, wedge);
    af = abs(af - wedge * 0.5);
    vec2 q = r * vec2(cos(af), sin(af));

    vec2 uv = vec2(q.x + q.y, q.x - q.y) * sc * 0.68;
    vec2 cid = floor(uv);
    vec2 f = fract(uv);
    float dEdge = min(min(f.x, 1.0 - f.x), min(f.y, 1.0 - f.y));
    float sub = 0.0;
    if (mod(cid.x + cid.y, 2.0) < 0.5) {
        dEdge = min(dEdge, abs(f.x - f.y) * 0.7071);
        sub = step(f.x, f.y);
    }
    dEdge = min(dEdge, (r - hubR) * sc * 1.4);
    float dCent = length(f - 0.5);
    float rb = clamp(length(cid + 0.5) / max(sc * 0.85, 1.0), 0.08, 0.96);
    return GlassCell(dCent, dEdge, vec2(cid.x + sub * 0.41 + seed, cid.y * 1.31), rb);
}

// 3. Витражная спираль: перекрещивающиеся логарифмические лепестки вокруг ядра (бесшовная).
GlassCell archSpiral(vec2 p, float r, float a, float n, float sc, float seed) {
    float hubR = 0.075;
    if (r < hubR) {
        return GlassCell(r / hubR * 0.5, (hubR - r) * sc * 1.8, vec2(0.4, seed + 9.0), 0.05);
    }
    float k = max(3.0, floor(n * 0.75 + 0.5));  // целое число витков — без шва на переходе atan
    float lr = log(r / hubR) * (sc * 0.20);
    float ang = (a / TAU) * k;
    vec2 suv = vec2(lr + ang, lr - ang);
    vec2 cid = floor(suv);
    vec2 f = fract(suv);
    float dEdge = min(min(f.x, 1.0 - f.x), min(f.y, 1.0 - f.y));
    dEdge = min(dEdge, (r - hubR) * sc * 1.8);
    float dCent = length(f - 0.5);
    // Инварианты при переходе через ±π: (cid.x + cid.y) и mod(cid.x - cid.y, 2*k).
    float shell = cid.x + cid.y;
    float sector = mod(cid.x - cid.y, 2.0 * k);
    float rb = clamp(shell / max(sc * 0.92, 2.0), 0.08, 0.96);
    return GlassCell(dCent, dEdge, vec2(shell + seed, sector + 7.3), rb);
}

GlassCell evalArch(int idx, vec2 p, float r, float a, float n, float sc, float seed) {
    if (idx == 0) return archRose(p, r, a, n, sc, seed);
    if (idx == 1) return archTiffany(p, r, a, n, sc, seed);
    if (idx == 2) return archDeco(p, r, a, n, sc, seed);
    return archSpiral(p, r, a, n, sc, seed);
}

// Световые волны, привязанные к целым кольцам стёкол (g.ringBand):
// загораются именно сами стёкла от центра наружу, без «радарных» кругов поверх окна.
float paneLightWaves(float rb, float chordAge) {
    if (waves < 0.01) return 0.0;
    float beatWave = 0.0;
    for (int k = 0; k < DROPS; k++) {
        vec4 d = uDrops[k];
        if (d.w < 0.5 || d.y > 1.8) continue;
        float front = d.y * 0.72;
        float ring = exp(-pow((rb - front) / (0.11 + 0.06 * d.y), 2.0));
        beatWave += ring * exp(-d.y * 2.2) * d.z;
    }
    float chordFront = chordAge * 1.30 - 0.10;
    float chordGlow = chordAge >= 0.99 ? 0.0 : exp(-pow((rb - chordFront) / 0.18, 2.0)) * sin(chordAge * PI);
    return (clamp(beatWave, 0.0, 1.2) * 0.34 + chordGlow * 0.22) * waves;
}

// Окраска и живое освещение самого стекла (без свинцовых перемычек).
vec3 shadePane(GlassCell g, vec2 p, float r, vec2 sunPos, float chordAge, float seed) {
    vec2 id = g.id;
    float h = hash12(id + seed * 1.13);

    // Частотная привязка единая для всего стекла:
    // scatter = 0 — строго по кольцам (бас -> вокал -> верха);
    // scatter = 1 — каждое стекло слушает свою независимую полосу спектра.
    float randBand = hash12(id * 1.7 + 3.3);
    float band = clamp(mix(g.ringBand, randBand, scatter), 0.02, 0.96);
    float s = smoothSpec(band);

    // Деликатный акцент на кольце, близком к текущей высоте мелодии (сильнее в структурированном режиме).
    float melRing = uMelody * smoothstep(0.18, 0.50, uPitchConf)
                  * exp(-pow((g.ringBand - uPitch) * 5.2, 2.0))
                  * mix(1.0, 0.35, scatter);

    // Кольцевая гармония цвета от текущего аккорда (цельный цвет внутри каждого стекла).
    float hue = uChordHue + g.ringBand * 0.72 + (h - 0.5) * 0.075 + 0.04 * uChordMinor;
    if (h > 0.91) hue += 0.45;  // редкие драгоценные стёкла-акценты

    vec3 glassCol = pal(hue);
    glassCol = pow(max(glassCol, 0.001), vec3(1.38)) * 1.08;
    glassCol *= 0.84 + 0.30 * hash12(id + 2.7);

    // Неоднородная фактура стекла: тянутые разводы и редкие пузырьки воздуха.
    vec2 sq = rot(hash12(id + 5.0) * PI) * p * cells;
    float streaks = fbm(sq * vec2(7.0, 1.2) + id * 0.37);
    float mottle = 0.68 + 0.46 * streaks;
    vec2 bc = floor(p * 125.0);
    float bubble = step(0.986, hash12(bc + id)) * (1.0 - smoothstep(0.15, 0.36, length(fract(p * 125.0) - 0.5)));

    // Сдержанное «соборное» освещение + музыкальная выразительность (react = 0 -> спокойный ровный свет).
    float kickCenter = uKick * exp(-g.ringBand * 4.5) * 0.28 * mix(1.0, 0.4, scatter);
    float waveBoost = paneLightWaves(g.ringBand, chordAge);
    float specGain = mix(0.58, 0.78, scatter);
    float baseLight = mix(0.44, 0.19, clamp(react, 0.0, 1.0));
    float musicLight = (specGain * pow(s, 1.35) + 0.26 * melRing + kickCenter + waveBoost) * react;
    float light = (baseLight + musicLight) * mottle;
    light *= 0.66 + 0.34 * smoothstep(0.0, 0.30, g.dEdge);  // к краю стекло толще и глубже
    light *= 1.0 - 0.20 * smoothstep(0.18, 0.62, g.dCent);
    light *= 0.76 + 0.38 * exp(-r * 1.25);                  // мягкий свет из центра розетки

    // Плывущее солнце за окном: плавно переливает яркость и теплоту по стёклам.
    float sunGlow = exp(-length(p - sunPos) * 1.85);
    light *= 0.72 + 0.62 * sunGlow;

    vec3 col = glassCol * light * (1.0 - 0.45 * bubble) + glassCol * bubble * 0.32 * (0.3 + s);
    col += mix(glassCol, vec3(1.0, 0.94, 0.82), 0.45) * sunGlow * sunGlow * 0.14;
    return col;
}

// «Кинцуги»-акцент на свинце: спокойный бронзово-золотой блик на сильной бочке +
// нарастающий жар у центра на разгоне (uBuild) + золотой импульс по решётке на дропе (uDrop).
float leadKintsugi(float rb, float r) {
    float kickLead = 0.0;
    if (waves > 0.01) {
        for (int k = 0; k < DROPS; k++) {
            vec4 d = uDrops[k];
            if (d.w < 0.5 || d.z < 0.65 || d.y > 1.4) continue;
            float front = d.y * 0.76;
            float ring = exp(-pow((rb - front) / (0.10 + 0.05 * d.y), 2.0));
            kickLead += ring * exp(-d.y * 2.8) * d.z;
        }
        kickLead = clamp(kickLead, 0.0, 1.0) * 0.44 * min(waves, 1.2);
    }
    float buildEmber = uBuild * exp(-r * 2.5) * 0.48;
    float dropFront = (1.0 - clamp(uDrop, 0.0, 1.0)) * 1.25;
    float dropSurge = (exp(-pow((r - dropFront) / 0.24, 2.0)) * 0.85 + 0.35) * smoothstep(0.06, 0.45, uDrop);
    return clamp(max(kickLead, max(buildEmber, dropSurge)), 0.0, 1.0);
}

// Свинцовые перемычки: умеют разогреваться до расплавленного золота, таять и остывать обратно.
vec3 applyLead(vec3 col, float dEdge, float sunGlow, float leadScale, float moltenHeat, float kintsugi) {
    if (lead < 0.01 || leadScale < 0.01) return col;
    float w = 0.032 * lead * leadScale;
    float aa = clamp(fwidth(dEdge) * 1.35, 0.004, 0.035);
    float leadMask = (1.0 - smoothstep(w, w + aa, dEdge)) * min(lead, 1.0) * smoothstep(0.0, 0.25, leadScale);
    float crest = exp(-pow(dEdge / (w * 0.48 + 0.002), 2.0));

    float reactLead = clamp(react, 0.0, 1.6);
    float k = kintsugi * reactLead;
    float heat = max(moltenHeat, k * 0.82);
    vec3 moltenCol = mix(pal(uChordHue + 0.10), vec3(1.0, 0.84, 0.52), 0.72);
    // При переплавке и на дропе тёмный свинец разогревается в расплавленное золото;
    // на обычной бочке контур остаётся тёмным, вспыхивает только тонкий металлический гребень.
    vec3 baseLead = mix(vec3(0.008, 0.007, 0.007), moltenCol * 0.42, max(moltenHeat * moltenHeat, k * k * 0.55));
    vec3 metalTint = mix(vec3(0.065, 0.060, 0.058), moltenCol * 0.95, max(heat, sunGlow * 0.32));
    vec3 leadCol = baseLead + metalTint * crest * (0.40 + 0.55 * sunGlow + 0.45 * uKick * reactLead + 0.95 * heat);

    // Тёмный налёт у свинца исчезает при расплавлении.
    float patina = (1.0 - smoothstep(w, w * 2.6, dEdge)) * (1.0 - moltenHeat) * smoothstep(0.15, 0.7, leadScale);
    col *= 1.0 - 0.38 * patina;
    col = mix(col, leadCol, leadMask);
    // Мягкий золотистый ореол вдоль расплавленных/кинцуги-жил.
    col += moltenCol * exp(-dEdge / (w * 2.1 + 0.008)) * max(moltenHeat, k * 0.55) * leadScale * 0.24;
    return col;
}

// Выбор следующей архитектуры под характер музыки (всегда отличной от текущей).
int pickMusicalArch(int cur, float seed) {
    int pref;
    if (uDrop > 0.35 || uEnergy > 0.62) {
        pref = hash12(vec2(seed, 3.1)) > 0.45 ? 2 : 3;
    } else if (uBreakdown > 0.35 || uChordMinor > 0.55) {
        pref = hash12(vec2(seed, 5.7)) > 0.5 ? 0 : 1;
    } else {
        pref = int(mod(floor(seed * 1.618 + uEnergy * 3.0), 4.0));
    }
    if (pref == cur) pref = int(mod(float(cur + 1 + int(hash12(vec2(seed, 9.2)) > 0.5)), 4.0));
    return pref;
}

vec3 render(vec2 uv) {
    float dt = clamp(uDelta, 0.001, 0.05);
    vec2 p = aspectPos(uv);
    float t = uSceneTime;

    // Читаем состояние переходов из служебной строки uPrev.a (слоты 0..6, маркер 0.421 в слоте 7).
    bool init = abs(readSlot(7) - 0.421) > 0.02;
    int curArch    = init ? 0   : clamp(int(floor(readSlot(0) * 4.0)), 0, 3);
    int prevArch   = init ? 0   : clamp(int(floor(readSlot(1) * 4.0)), 0, 3);
    float morphT   = init ? 1.0 : readSlot(2);
    float lastKey  = init ? 0.0 : readSlot(3);
    float cool     = init ? 0.0 : readSlot(4);
    float chordAge = init ? 1.0 : readSlot(5);  // 0..1 волна света на смене аккорда
    float seedCur  = init ? 1.0 : readSlot(6) * 100.0;
    float lastChd  = init ? fract(floor(uChordCount) * 0.01) : readSlot(8);

    cool = max(0.0, cool - dt / 24.0);
    chordAge = min(1.0, chordAge + dt / 1.4);

    // Волна мягкой подсветки по неподвижному стеклу на каждой смене аккорда.
    float curChd = fract(floor(uChordCount) * 0.01);
    if (!init && abs(curChd - lastChd) > 0.0005) {
        chordAge = 0.0;
        lastChd = curChd;
    }

    // Ручной режим (style 1..4) или музыкальный автомат (style = 0):
    // перестраивается только на смене части трека или сильном дропе, не чаще раза в ~22 с.
    int manualIdx = int(floor(style + 0.5)) - 1;
    float musicKey = fract(floor(uPartCount) * 0.01);
    bool partChanged = abs(musicKey - lastKey) > 0.0005;
    bool dropTrig = uDrop > 0.78 && cool <= 0.01;

    if (manualIdx >= 0) {
        int want = clamp(manualIdx, 0, 3);
        if (want != curArch) {
            prevArch = curArch;
            curArch = want;
            morphT = 0.0;
            seedCur = fract(seedCur * 0.01 + 0.173) * 100.0;
        }
    } else if (!init && morphT >= 0.99 && (partChanged || dropTrig) && cool <= 0.01) {
        prevArch = curArch;
        curArch = pickMusicalArch(curArch, floor(uPartCount) * 7.1 + floor(uChordCount) * 1.3);
        morphT = 0.0;
        lastKey = musicKey;
        cool = 0.92;  // минимум ~22 с между перестройками архитектуры
        seedCur = fract(seedCur * 0.01 + 0.217) * 100.0;
    } else if (init) {
        lastKey = musicKey;
    }

    morphT = min(1.0, morphT + dt / MORPH_DUR);

    // Записываем состояние обратно в альфу нижней строки.
    ivec2 px = ivec2(gl_FragCoord.xy);
    sceneState = 1.0;
    if (px.y == 0) {
        if (px.x == 0)      sceneState = (float(curArch) + 0.5) / 4.0;
        else if (px.x == 1) sceneState = (float(prevArch) + 0.5) / 4.0;
        else if (px.x == 2) sceneState = clamp(morphT, 0.0, 1.0);
        else if (px.x == 3) sceneState = lastKey;
        else if (px.x == 4) sceneState = clamp(cool, 0.0, 1.0);
        else if (px.x == 5) sceneState = clamp(chordAge, 0.0, 1.0);
        else if (px.x == 6) sceneState = clamp(seedCur / 100.0, 0.0, 1.0);
        else if (px.x == 7) sceneState = 0.421;
        else if (px.x == 8) sceneState = lastChd;
    }

    // Неподвижная архитектура: строгая вертикальная ось симметрии и постоянный масштаб.
    float n = floor(folds + 0.5);
    float r = length(p);
    float a = atan(p.y, p.x) + PI * 0.5;
    float sc = cells;

    // Живой свет за окном: плывущее солнце (при speed = 0 замирает в красивом положении).
    vec2 sunPos = vec2(sin(t * 0.14 - 0.6) * 0.55 * aspect(), 0.26 + 0.20 * cos(t * 0.10 - 0.3));
    float sunGlow = exp(-length(p - sunPos) * 1.85);

    GlassCell gNew = evalArch(curArch, p, r, a, n, sc, seedCur);
    vec3 col;

    if (morphT < 0.999 && curArch != prevArch) {
        // Органическая переплавка витража (без круговой «шторки»):
        // мягкие тепловые потоки + лёгкий разброс по отдельным стёклам.
        float seedOld = max(0.0, seedCur - 21.7);
        GlassCell gOld = evalArch(prevArch, p, r, a, n, sc, seedOld);

        float heatFlow = fbm(p * 2.4 + vec2(seedCur * 0.13, -seedCur * 0.19));
        float paneLag = hash12(gOld.id + seedOld) * 0.22 + heatFlow * 0.44;
        float m = smoothstep(0.0, 1.0, clamp(morphT * 1.62 - paneLag * 0.62, 0.0, 1.0));

        // 1) Стекло плавно размягчается и перетекает в новые грани.
        vec3 paneOld = shadePane(gOld, p, r, sunPos, chordAge, seedOld);
        vec3 paneNew = shadePane(gNew, p, r, sunPos, chordAge, seedCur);
        col = mix(paneOld, paneNew, smoothstep(0.24, 0.76, m));

        // 2) Старый свинец разогревается до золота и тает ДО того, как застывает новый.
        float oldScale = smoothstep(0.56, 0.08, m);
        float oldHeat  = smoothstep(0.00, 0.42, m);
        col = applyLead(col, gOld.dEdge, sunGlow, oldScale, oldHeat, 0.0);

        // 3) Из тонких золотистых жил кристаллизуется и остывает новая архитектура.
        float newScale = smoothstep(0.42, 0.88, m);
        float newHeat  = smoothstep(1.00, 0.48, m);
        col = applyLead(col, gNew.dEdge, sunGlow, newScale, newHeat, 0.0);
    } else {
        vec3 pane = shadePane(gNew, p, r, sunPos, chordAge, seedCur);
        float kintsugi = leadKintsugi(gNew.ringBand, r);
        col = applyLead(pane, gNew.dEdge, sunGlow, 1.0, 0.0, kintsugi);
    }

    // Мягкие фоновые лучи высокого соборного солнца: почти параллельные диагональные
    // полосы света и медленная пыль в воздухе (без «прожектора» на краю экрана).
    if (beams > 0.01) {
        float rayAng = -0.44 + 0.08 * sin(t * 0.022);
        vec2 rp = rot(rayAng) * p;
        float broad = smoothstep(0.28, 0.86, noise(vec2(rp.x * 2.6 + t * 0.010, 1.7)));
        float fine  = pow(noise(vec2(rp.x * 7.2 - t * 0.014, rp.y * 0.30 + 4.3)), 2.2);
        float shafts = (broad * 0.55 + fine * 0.70) * smoothstep(-0.80, 0.65, rp.y);
        vec2 dp = p * 165.0 + vec2(t * 0.28, t * 0.45);
        float dust = step(0.992, hash12(floor(dp))) * smoothstep(0.44, 0.08, length(fract(dp) - 0.5));
        vec3 sunTint = mix(vec3(1.0, 0.94, 0.82), pal(uChordHue), 0.18);
        float beamBreath = 0.78 + 0.22 * uLevel * clamp(react, 0.0, 1.4);
        col += sunTint * (shafts * 0.055 + dust * shafts * 0.15) * beams * beamBreath;
    }

    return col;
}
