// title: Орбита
// palette: Янтарь
// palettes: Янтарь, Медь и чернила, Закат, Полночь, Океан, Перламутр
// bloom: 0.22
// threshold: 0.90
// exposure: 1.06
// param: speed = 1.0 [0, 2.5] Скорость полёта
// param: asteroids = 1.0 [0.2, 1.8] Плотность камней
// param: height = 1.15 [0.35, 3.2] Высота над кольцом
// param: tilt = 0.08 [-0.35, 0.35] Наклон горизонта
//
// Орбитальный полёт вдоль плоскости колец газового гиганта (Сатурн).
// Единая физическая структура колец:
// - Вблизи (нет «ленты» колец, только чёрный космос): детальные угловатые
//   3D-астероиды с гранями сколов и кратерами + рой средних и мелких обломков,
//   выстроенных точно по полосам колец.
// - Переходная зона: 3D-обломки естественно уменьшаются до субпиксельного размера
//   и плавно растворяются в 3-слойном объёмном поясе микрокрошки.
// - Вдали: чёткие многополосные кольца Кассини с анизотропной многомасштабной
//   «зернистой» каменной структурой (выглядят собранными из миллионов камней,
//   не превращаясь в гладкий пластик и без мерцания).

const float R_PLANET  = 13.0;
const float R_OBLATE  = 1.075; // лёгкое полярное сжатие газового гиганта
const float R_ATMO    = 13.42;
const float R_IN      = 17.2;
const float R_OUT     = 48.0;

// ---------- Детерминированный шум и математика ----------

float hash11(float p) {
    p = fract(p * 0.1031);
    p *= p + 33.33;
    p *= p + p;
    return fract(p);
}

float hash13(vec3 p) {
    p = fract(p * 0.1031);
    p += dot(p, p.zyx + 31.32);
    return fract((p.x + p.y) * p.z);
}

vec3 hash33(vec3 p) {
    return vec3(hash13(p), hash13(p + 17.31), hash13(p + 37.97));
}

float noise1D(float x) {
    float i = floor(x);
    float f = fract(x);
    float u = f * f * (3.0 - 2.0 * f);
    return mix(hash11(i), hash11(i + 1.0), u);
}

float smax(float a, float b, float k) {
    float h = max(k - abs(a - b), 0.0) / k;
    return max(a, b) + h * h * k * 0.25;
}

vec2 raySphere(vec3 ro, vec3 rd, float rad) {
    float b = dot(ro, rd);
    float c = dot(ro, ro) - rad * rad;
    float h = b * b - c;
    if (h < 0.0) return vec2(-1.0);
    h = sqrt(h);
    return vec2(-b - h, -b + h);
}

// Пересечение со слегка сплюснутым у полюсов эллипсоидом планеты.
vec2 rayPlanet(vec3 ro, vec3 rd, float rad) {
    vec3 sro = vec3(ro.x, ro.y * R_OBLATE, ro.z);
    vec3 srd = vec3(rd.x, rd.y * R_OBLATE, rd.z);
    float a = dot(srd, srd);
    float b = dot(sro, srd);
    float c = dot(sro, sro) - rad * rad;
    float h = b * b - a * c;
    if (h < 0.0) return vec2(-1.0);
    h = sqrt(h);
    return vec2(-b - h, -b + h) / a;
}

// ---------- Единая физическая структура колец Сатурна ----------
// Используется одновременно кольцами, 3D-астероидами и тенью на облаках планеты.

// Грубая огибающая (C-кольцо, B-кольцо, щель Кассини, A-кольцо, щели Энке/Килера, F-кольцо).
float ringEnvelope(float r) {
    if (r < R_IN || r > R_OUT) return 0.0;
    float x = (r - R_IN) / (R_OUT - R_IN);

    // Внутреннее полупрозрачное пылевое C-кольцо + узкая щель Максвелла.
    float cRing = smoothstep(0.0, 0.045, x) * (1.0 - smoothstep(0.185, 0.215, x)) * 0.28;
    float maxwell = 1.0 - 0.85 * exp(-pow((x - 0.145) / 0.006, 2.0));
    cRing *= maxwell;

    // Главное плотное и яркое B-кольцо с чёткими краями.
    float bRing = smoothstep(0.195, 0.225, x) * (1.0 - smoothstep(0.548, 0.566, x)) * 1.00;

    // Тончайшее кольцо Гюйгенса внутри щели Кассини.
    float huygens = 0.24 * exp(-pow((x - 0.578) / 0.0045, 2.0))
                  + 0.10 * exp(-pow((x - 0.602) / 0.0055, 2.0));

    // Внешнее A-кольцо с резкой щелью Энке и тонкой щелью Килера.
    float aRing = smoothstep(0.618, 0.638, x) * (1.0 - smoothstep(0.946, 0.964, x)) * 0.78;
    float encke  = 1.0 - 0.94 * exp(-pow((x - 0.855) / 0.0085, 2.0));
    float keeler = 1.0 - 0.82 * exp(-pow((x - 0.935) / 0.0038, 2.0));
    aRing *= encke * keeler;

    // Нитевидное внешнее F-кольцо.
    float fRing = 0.42 * exp(-pow((x - 0.985) / 0.0032, 2.0));

    return clamp(cRing + bRing + huygens + aRing + fRing, 0.0, 1.0);
}

// Мелкие концентрические бороздки и полосы (непериодичные, с точным антиалиасингом по dx).
// Возвращает vec2(плотность_полосы 0.15..1.35, ледяной_оттенок 0..1).
vec2 ringFineBands(float r, float dx) {
    float x = clamp((r - R_IN) / (R_OUT - R_IN), 0.0, 1.0);

    // Плавное отсечение высоких частот по реальному размеру пикселя в радиальном направлении.
    float w1 = smoothstep(0.060, 0.008, dx);
    float w2 = smoothstep(0.020, 0.0028, dx);
    float w3 = smoothstep(0.0075, 0.0010, dx);
    float w4 = smoothstep(0.0030, 0.0004, dx);

    // Непериодичные многомасштабные бороздки «виниловой пластинки» Сатурна.
    float b0 = noise1D(x * 19.0 + 1.7);
    float b1 = noise1D(x * 58.0 + 9.3);
    float b2 = noise1D(x * 165.0 + 23.1);
    float b3 = noise1D(x * 420.0 + 41.7);
    float b4 = noise1D(x * 960.0 + 73.5);

    // Чёткие узкие тёмные просветы и яркие полосы плотности.
    float groove1 = smoothstep(0.18, 0.82, b1) - 0.5;
    float groove2 = (abs(b2 - 0.5) * 2.0 - 0.5);
    float groove3 = (b3 - 0.5);
    float groove4 = (b4 - 0.5);

    float density = 0.78
                  + (b0 - 0.5) * 0.44
                  + groove1 * 0.40 * w1
                  + groove2 * 0.34 * w2
                  + groove3 * 0.28 * w3
                  + groove4 * 0.20 * w4;

    // Внутреннее B-кольцо особенно богато контрастными ледяными полками.
    float bBoost = smoothstep(0.20, 0.26, x) * (1.0 - smoothstep(0.52, 0.57, x));
    density = mix(density, density * (0.86 + 0.34 * smoothstep(0.25, 0.78, b0)), bBoost);

    // Ледяной/каменный баланс цвета меняется от полосы к полосе.
    float iceMix = clamp(
        0.52
        + 0.26 * (b0 - 0.5)
        + 0.24 * groove1 * w1
        - 0.34 * (1.0 - smoothstep(0.16, 0.23, x))   // C-кольцо темнее и пыльнее
        + 0.12 * smoothstep(0.62, 0.72, x),          // A-кольцо чуть прохладнее/светлее
        0.05, 0.98
    );

    return vec2(clamp(density, 0.14, 1.38), iceMix);
}

// Естественный цвет породы/льда для данной полосы кольца.
vec3 ringAlbedoColor(float iceMix, float x) {
    vec3 darkDust = vec3(0.36, 0.33, 0.30);
    vec3 warmOchre = vec3(0.68, 0.59, 0.48);
    vec3 paleIce  = vec3(0.89, 0.85, 0.77);
    vec3 coolIce  = vec3(0.82, 0.83, 0.82);

    vec3 col = mix(darkDust, warmOchre, smoothstep(0.05, 0.50, iceMix));
    col = mix(col, paleIce, smoothstep(0.45, 0.92, iceMix));
    // Внешнее A-кольцо чуть более холодного жемчужно-каменного оттенка (как на снимках Cassini).
    col = mix(col, coolIce, smoothstep(0.62, 0.85, x) * 0.24);
    return col;
}

// ---------- Тень планеты (мягкая физическая полутень) ----------

float planetShadow(vec3 pos, vec3 sunDir) {
    float proj = dot(pos, sunDir);
    if (proj >= 0.0) return 1.0;
    vec3 perpV = pos - sunDir * proj;
    // Учитываем полярное сжатие планеты и в её тени.
    vec3 sPerp = vec3(perpV.x, perpV.y * R_OBLATE, perpV.z);
    float dist = length(sPerp);
    // Полутень чуть расширяется с расстоянием от планеты.
    float penumbra = 0.12 + 0.006 * abs(proj);
    return smoothstep(R_PLANET - penumbra, R_PLANET + penumbra, dist);
}

// ---------- Фон: глубокий чёрный космос, резкие звёзды и далёкий спутник ----------

vec3 deepSpace(vec3 rd, vec3 sunDir) {
    vec2 sph = vec2(atan(rd.x, rd.z), asin(clamp(rd.y, -1.0, 1.0)));
    vec3 col = vec3(0.0012, 0.0014, 0.0018);

    // Едва уловимый далёкий Млечный Путь (сохраняет глубокую черноту космоса).
    vec3 gDir = rd;
    gDir.yz = rot(-0.48) * gDir.yz;
    float galBand = exp(-abs(gDir.y) * 5.8);
    float dust = fbm(sph * vec2(3.0, 4.5) + 2.1);
    col += vec3(0.013, 0.012, 0.011) * smoothstep(0.45, 0.92, dust) * galBand;

    // 2 слоя чистых точечных звёзд.
    for (int j = 0; j < 2; j++) {
        float fl = float(j);
        float sc = 120.0 + 110.0 * fl;
        vec2 g = sph * sc;
        vec2 cid = floor(g);
        float rnd = hash12(cid + fl * 31.7);
        if (rnd < 0.987 - 0.010 * fl) continue;
        vec2 ctr = 0.2 + 0.6 * vec2(hash12(cid + 3.1 + fl), hash12(cid + 8.7 + fl));
        float d = length(fract(g) - ctr);
        float mag = pow(hash12(cid + 13.1 + fl), 6.0);
        float rad = (0.038 + 0.034 * mag) * (1.0 - 0.22 * fl);
        vec3 tint = mix(vec3(1.0, 0.92, 0.82), vec3(0.80, 0.89, 1.0), hash12(cid + 2.3));
        col += tint * (0.14 + 1.10 * mag) * (1.0 - 0.35 * fl) * exp(-(d * d) / (rad * rad));
    }

    return col;
}

vec4 evalMoon(vec3 ro, vec3 rd, vec3 sunDir) {
    vec3 moonPos = vec3(10.5, 9.8, 34.0);
    float moonR = 0.72;
    vec2 hm = raySphere(ro - moonPos, rd, moonR);
    if (hm.x < 0.0) return vec4(0.0);
    vec3 hit = ro + rd * hm.x;
    vec3 n = normalize(hit - moonPos);
    float ndl = max(dot(n, sunDir), 0.0);
    float cr1 = noise(n.xy * 11.0 + n.z * 7.0);
    float cr2 = noise(n.yz * 24.0 - n.x * 13.0);
    float albedo = 0.74 + 0.26 * cr1 + 0.12 * (cr2 - 0.5);
    vec3 col = vec3(0.84, 0.81, 0.76) * albedo * (smoothstep(0.0, 0.18, ndl) * pow(ndl, 0.85) * 1.18 + 0.006);
    return vec4(col, 1.0);
}

// ---------- Газовый гигант (Сатурн): зональные полосы, вихри и детальная тень колец ----------

vec3 shadePlanet(vec3 hit, vec3 rd, vec3 sunDir, float t) {
    // Нормаль эллипсоида с учётом полярного сжатия.
    vec3 n = normalize(vec3(hit.x, hit.y * R_OBLATE * R_OBLATE, hit.z));
    float lat = n.y;
    float lon = atan(n.z, hit.x) - t * 0.0035;

    // Реалистичные зональные струйные течения (лёгкое сдвиговое закручивание облаков вдоль широты).
    float shear = fbm(vec2(lon * 2.5 + sin(lat * 14.0) * 0.35, lat * 10.0));
    float microWisp = noise(vec2(lon * 9.0 + shear * 2.4, lat * 28.0));
    float y = lat + (shear - 0.5) * 0.042 + (microWisp - 0.5) * 0.008;

    float b1 = 0.5 + 0.5 * sin(y * 24.0 + 0.45);
    float b2 = 0.5 + 0.5 * sin(y * 54.0 - 1.05);
    float b3 = noise1D(y * 16.0 + 21.3);
    float eqBand = exp(-pow((y - 0.04) / 0.18, 2.0));

    vec3 cream = vec3(0.90, 0.83, 0.69);
    vec3 sand  = vec3(0.77, 0.67, 0.52);
    vec3 ochre = vec3(0.62, 0.49, 0.36);
    vec3 umber = vec3(0.45, 0.37, 0.29);
    vec3 pole  = vec3(0.50, 0.58, 0.65); // характерный сизый северный полюс Сатурна

    vec3 albedo = mix(ochre, sand, smoothstep(0.20, 0.80, b1));
    albedo = mix(albedo, cream, smoothstep(0.35, 0.85, b3) * 0.58 + eqBand * 0.32);
    albedo = mix(albedo, umber, smoothstep(0.58, 0.94, b2) * 0.30);
    albedo *= 0.94 + 0.12 * microWisp;
    albedo = mix(albedo, pole, smoothstep(0.46, 0.88, abs(lat)) * 0.64);

    // Резкое солнечное освещение + потемнение к краю диска (limb darkening).
    float ndl = dot(n, sunDir);
    float diff = smoothstep(-0.04, 0.13, ndl) * pow(max(ndl, 0.0), 0.74);
    float ndv = max(dot(n, -rd), 0.0);
    float limbDark = pow(ndv, 0.34);

    // Точная многополосная тень колец на облаках Сатурна (включая светлую полоску щели Кассини!).
    float ringShadow = 1.0;
    if (abs(sunDir.y) > 0.005) {
        float ts = -hit.y / sunDir.y;
        if (ts > 0.0) {
            float rs = length((hit + sunDir * ts).xz);
            float env = ringEnvelope(rs);
            if (env > 0.005) {
                vec2 fb = ringFineBands(rs, 0.0035);
                float tau = clamp(env * (0.45 + 0.65 * fb.x), 0.0, 1.0);
                ringShadow = 1.0 - 0.88 * tau;
            }
        }
    }

    // Едва заметный тёплый отсвет от освещённых колец на ночной стороне планеты (ring-shine).
    float ringBounce = (1.0 - smoothstep(-0.15, 0.15, ndl))
                     * exp(-abs(lat) * 2.8)
                     * smoothstep(-0.2, 0.5, -hit.y * sign(sunDir.y)) * 0.018;

    vec3 sunCol = vec3(1.0, 0.95, 0.88);
    vec3 col = albedo * sunCol * (diff * ringShadow * limbDark * 1.06 + 0.0025)
             + albedo * vec3(0.88, 0.80, 0.68) * ringBounce;

    // Тончайший реалистичный кант рэлеевской атмосферы только на освещённом краю.
    float fres = pow(1.0 - ndv, 5.8);
    float sunEdge = smoothstep(-0.04, 0.42, ndl);
    col += vec3(0.74, 0.83, 0.96) * fres * sunEdge * 0.32;

    return col;
}

// ---------- Анизотропные зернистые кольца (выглядят собранными из миллионов камней!) ----------

// Одна бесшовная полярная мип-октава каменной крошки с заданным шагом (cellR, cellS).
// Возвращает vec3(маска_камня 0..1, микросветотень 0.16..1.45, ледяной_блик 0..1).
vec3 polarGrainCell(float r, float ang, float cellR, float cellS, vec2 sun2D, float seed) {
    float ri = floor(r / cellR);
    float rf = fract(r / cellR);
    float rBand = (ri + 0.5) * cellR;
    // Целое число ячеек по окружности -> НОЛЬ шва на +-PI!
    float nCirc = max(floor(TAU * rBand / max(cellS, 0.02)), 16.0);
    // Уникальный сид на каждый мип-уровень, чтобы октавы не совпадали сетками.
    float mipSeed = seed + log2(cellR) * 7.13 + log2(cellS) * 11.47;
    float aScaled = fract(ang / TAU + fract(mipSeed * 0.173)) * nCirc;
    float ai = floor(aScaled);
    float af = fract(aScaled);

    vec2 cid = vec2(ri, ai) + vec2(mipSeed * 19.3, -mipSeed * 13.7);
    float h0 = hash12(cid);
    float h1 = hash12(cid + 13.7);
    float h2 = hash12(cid + 29.1);
    float h3 = hash12(cid + 51.3);

    // Смещённый центр крупинки строго внутри ячейки (нет обрезания на краях -> 0 циклов!).
    vec2 ctr = vec2(0.26 + 0.48 * h1, 0.26 + 0.48 * h2);
    vec2 dv = vec2(rf, af) - ctr;

    // Угловатая форма скола камешка (ромб/грань + круг), не размытая капля.
    float dEuclid = length(dv);
    float dFacet  = mix((abs(dv.x) + abs(dv.y)) * 0.78, max(abs(dv.x), abs(dv.y)) * 1.12, step(0.5, h3));
    float d = mix(dEuclid, dFacet, 0.52);

    float rad = 0.16 + 0.15 * h0;
    float mask = 1.0 - smoothstep(rad * 0.34, rad, d);

    // Направление к Солнцу в локальном полярном базисе (радиальном, тангенциальном).
    float ca = cos(ang), sa = sin(ang);
    vec2 sunLocal = vec2(sun2D.x * ca + sun2D.y * sa, -sun2D.x * sa + sun2D.y * ca);
    float side = dot(normalize(dv + vec2(1e-4)), sunLocal);

    // Контрастная микро-светотень: яркий край к Солнцу, тень с обратной стороны + разброс породы.
    float microLit = clamp(0.40 + 0.84 * smoothstep(-0.45, 0.55, side), 0.15, 1.40);
    float albedoVar = 0.50 + 0.94 * h3;
    float shade = microLit * albedoVar;

    // Редкие ледяные искорки на острых гранях, поймавших Солнце.
    float glint = step(0.92, h0) * smoothstep(0.32, 0.86, side) * mask;

    return vec3(mask, shade, glint);
}

// Вычисляет один тонкий слой зернистого кольца в точке pos.
// Непрерывное анизотропное log2-мипмаппирование с сохранением дисперсии гарантирует
// чёткую ~2px каменную зернистость на ЛЮБОЙ дистанции (11..150+) — без «мыла» и без ряби!
vec4 evalGranularRingStratum(
    vec3 pos, vec3 sunDir, float distToCam, float orbitAng,
    float dr, float ds, float layerSeed, float layerWeight
) {
    float r = length(pos.xz);
    float env = ringEnvelope(r);
    if (env < 0.004) return vec4(0.0);

    // Вблизи камеры (dist < 18.0) колец как «полотна» нет совсем — только 3D-астероиды на чёрном космосе!
    float nearEmergence = smoothstep(18.0, 34.0, distToCam);
    if (nearEmergence < 0.002) return vec4(0.0);

    float x = (r - R_IN) / (R_OUT - R_IN);
    float dx = max(dr / (R_OUT - R_IN), 0.00004);

    vec2 fb = ringFineBands(r, dx);
    float bandDensity = fb.x;
    float iceMix = fb.y;

    // Вращающаяся система координат кольца (100% синхронно с 3D-астероидами!).
    vec2 pRot = rot(orbitAng) * pos.xz;
    vec2 sun2D = normalize(rot(orbitAng) * sunDir.xz);
    float ang = atan(pRot.y, pRot.x);

    // Целевой размер ячейки = ~4.2 пикселя -> сам камешек ~2.0 пикселя (чёткое зерно без муара!).
    // Нижний предел (0.055, 0.065) совпадает с реальным размером самых мелких 3D-камней вблизи.
    float targetR = clamp(dr * 4.2, 0.055, 1.40);
    float targetS = clamp(ds * 4.2, 0.065, 18.0);

    float lr = log2(targetR);
    float ls = log2(targetS);
    float lr0 = floor(lr);
    float ls0 = floor(ls);
    float fr = smoothstep(0.0, 1.0, fract(lr));
    float fs = smoothstep(0.0, 1.0, fract(ls));

    float cR0 = exp2(lr0), cR1 = cR0 * 2.0;
    float cS0 = exp2(ls0), cS1 = cS0 * 2.0;

    vec3 g00 = polarGrainCell(r, ang, cR0, cS0, sun2D, layerSeed);
    vec3 g10 = polarGrainCell(r, ang, cR1, cS0, sun2D, layerSeed);
    vec3 g01 = polarGrainCell(r, ang, cR0, cS1, sun2D, layerSeed);
    vec3 g11 = polarGrainCell(r, ang, cR1, cS1, sun2D, layerSeed);

    float w00 = (1.0 - fr) * (1.0 - fs);
    float w10 = fr * (1.0 - fs);
    float w01 = (1.0 - fr) * fs;
    float w11 = fr * fs;

    // Сохранение дисперсии при смешивании мип-уровней -> НОЛЬ «замыленных» зон между октавами!
    float varNorm = inversesqrt(max(w00 * w00 + w10 * w10 + w01 * w01 + w11 * w11, 0.25));
    vec3 gLin = g00 * w00 + g10 * w10 + g01 * w01 + g11 * w11;

    float grainMask  = clamp(0.18 + (gLin.x - 0.18) * varNorm, 0.0, 1.0);
    float grainShade = clamp(0.84 + (gLin.y - 0.84) * varNorm, 0.22, 1.55);
    float peakMask   = max(max(g00.x * w00, g10.x * w10), max(g01.x * w01, g11.x * w11)) * varNorm;
    float grainGlint = gLin.z * varNorm;

    // Тонкий орбитальный сгустковый рельеф (self-gravity wakes Сатурна) для живой каменной «сыпучести».
    float wake = noise(vec2(r * 4.2 + layerSeed * 3.1, sin(ang * 22.0) * 1.6 + cos(ang * 22.0) * 1.6));
    float wakeMod = 0.82 + 0.36 * wake;

    // ----- БЕСШОВНЫЙ ПЕРЕХОД ПОРИСТОСТИ (18.0 .. 56.0) -----
    // Вблизи (18..34) нет сплошной «дымки»: проявляются только резкие отдельные крупинки-камни
    // на чёрном космосе, которые к 40..56 смыкаются в плотное зернистое полотно колец!
    float solidify = smoothstep(28.0, 56.0, distToCam);
    float densBias = clamp(asteroids, 0.35, 1.8);

    float speckThresh = mix(0.62, 0.14, nearEmergence);
    float nearSpecks = smoothstep(speckThresh, speckThresh + 0.22, max(grainMask, peakMask * 1.15) * (0.80 + 0.30 * bandDensity));

    // Вдали (solidify -> 1) сохраняем выраженную каменную зернистость (светлые камни + микротени между ними):
    float farGrainDensity = clamp(0.52 + 0.72 * grainMask + 0.22 * peakMask, 0.26, 1.24);
    float farGrainShade   = clamp(0.54 + 0.76 * grainShade * (0.72 + 0.44 * grainMask), 0.26, 1.52) * wakeMod;

    float effectiveCoverage = mix(nearSpecks * nearEmergence, farGrainDensity, solidify);
    float effectiveShade    = mix(0.62 + 0.82 * grainShade, farGrainShade, solidify);

    float shadow = planetShadow(pos, sunDir);

    vec3 baseCol = ringAlbedoColor(iceMix, x);
    vec3 sunCol = vec3(1.0, 0.95, 0.87);

    vec3 col = baseCol * sunCol * (0.48 + 0.62 * bandDensity) * effectiveShade * (0.025 + 0.975 * shadow);
    // Крошечные солнечные искры на ледяных гранях освещённого кольца.
    col += vec3(1.0, 0.97, 0.91) * grainGlint * shadow * (0.35 + 0.55 * iceMix) * (0.35 + 0.65 * nearEmergence);

    float opticalDepth = env * (0.36 + 0.68 * bandDensity) * (0.72 + 0.28 * densBias);
    float alpha = clamp(opticalDepth * effectiveCoverage * layerWeight * 0.96, 0.0, 0.96);

    return vec4(col, alpha);
}

// ---------- Единая фотореалистичная модель освещения 3D-камня/льда в космосе ----------

vec3 shadeStone(vec3 wp, vec3 wn, vec3 rd, vec3 sunDir, float iceMask, float rough, float ao) {
    float pShadow = planetShadow(wp, sunDir);
    float r = length(wp.xz);
    float x = clamp((r - R_IN) / (R_OUT - R_IN), 0.0, 1.0);

    // Привязываем цвет 3D-камня к цвету той самой полосы кольца, в которой он летит!
    vec3 beltTone = ringAlbedoColor(iceMask, x);
    vec3 stoneCol = mix(vec3(0.24, 0.22, 0.21), beltTone * 0.94, 0.35 + 0.65 * iceMask) * rough * ao;

    float ndl = max(dot(wn, sunDir), 0.0);
    // Жёсткий космический солнечный свет (без рассеянного неба -> глубокие резкие тени!).
    float sunLit = smoothstep(0.0, 0.06, ndl) * pow(ndl, 0.84) * pShadow;

    // Сдержанный кристаллический блик на ледяных сколах.
    vec3 hVec = normalize(sunDir - rd);
    float spec = pow(max(dot(wn, hVec), 0.0), 34.0) * (0.05 + 0.26 * iceMask) * pShadow * ao;

    // Тёплый рассеянный отсвет от освещённого диска Сатурна на теневой стороне астероида.
    vec3 toPlanet = normalize(-wp);
    float planetBounce = max(dot(wn, toPlanet), 0.0) * 0.048 * smoothstep(-0.3, 0.6, dot(-toPlanet, sunDir) + 0.5);

    vec3 sunCol = vec3(1.0, 0.95, 0.87);
    return stoneCol * (sunCol * sunLit * 1.48 + vec3(0.80, 0.72, 0.58) * planetBounce + vec3(0.004))
         + sunCol * spec * 0.42;
}

// ---------- Слой 1 (ближний план): угловатые 3D-глыбы со сколами и вогнутыми кратерами ----------

// Быстрый Lipschitz-безопасный гранёный SDF астероида:
// 14 независимых плоскостей скола (всего 7 dot!) + 2 настоящих вогнутых кратера с валом!
float heroRockSDF(vec3 lp, float rad, float seed) {
    // Уникальные пропорции глыбы (клин, осколок, плита — никакой «картошки»).
    vec3 sc = vec3(
        0.92 + 0.26 * sin(seed * 1.13),
        1.08 + 0.28 * cos(seed * 1.71),
        0.90 + 0.24 * sin(seed * 2.37)
    );
    vec3 q = (lp / max(rad, 0.04)) * sc;

    // 7 направлений сколов (обе стороны с разными смещениями = 14 асимметричных граней).
    float h0 = 0.78 + 0.22 * hash11(seed + 1.1);
    float h1 = 0.74 + 0.24 * hash11(seed + 2.3);
    float h2 = 0.76 + 0.22 * hash11(seed + 3.7);
    float h3 = 0.72 + 0.26 * hash11(seed + 5.1);
    float h4 = 0.78 + 0.22 * hash11(seed + 6.9);
    float h5 = 0.74 + 0.24 * hash11(seed + 8.3);
    float h6 = 0.76 + 0.24 * hash11(seed + 9.7);

    float d0 = dot(q, vec3( 0.8507,  0.5257,  0.0000));
    float d1 = dot(q, vec3(-0.8507,  0.5257,  0.0000));
    float d2 = dot(q, vec3( 0.0000,  0.8507,  0.5257));
    float d3 = dot(q, vec3( 0.0000, -0.8507,  0.5257));
    float d4 = dot(q, vec3( 0.5257,  0.0000,  0.8507));
    float d5 = dot(q, vec3(-0.5257,  0.0000,  0.8507));
    float d6 = dot(q, vec3( 0.5774,  0.5774, -0.5774));

    float d = max(d0 - h0, -d0 - (0.76 + 0.22 * hash11(seed + 11.3)));
    d = smax(d, max(d1 - h1, -d1 - (0.74 + 0.24 * hash11(seed + 13.7))), 0.14);
    d = smax(d, max(d2 - h2, -d2 - (0.78 + 0.20 * hash11(seed + 15.1))), 0.14);
    d = smax(d, max(d3 - h3, -d3 - (0.75 + 0.24 * hash11(seed + 17.9))), 0.14);
    d = smax(d, max(d4 - h4, -d4 - (0.74 + 0.24 * hash11(seed + 19.3))), 0.14);
    d = smax(d, max(d5 - h5, -d5 - (0.76 + 0.22 * hash11(seed + 21.7))), 0.14);
    d = smax(d, max(d6 - h6, -d6 - (0.74 + 0.24 * hash11(seed + 23.9))), 0.14);

    // Лёгкий 3D каменный рельеф сколов и гребней (истинно 3D, без растяжения).
    vec3 w = sin(q * 3.1 + seed) * cos(q.yzx * 2.6 - seed * 0.7);
    float crag = (w.x + w.y + w.z) * 0.055;
    float ridge = (abs(sin(dot(q, vec3(3.8, -3.1, 2.7)) + seed * 1.3)) - 0.5) * 0.06;
    d += crag + ridge;

    // 2 реальных вогнутых ударных кратера с тонким приподнятым валом.
    vec3 c1 = normalize(vec3(sin(seed * 3.1), cos(seed * 2.3), sin(seed * 1.7 + 1.0))) * 0.94;
    vec3 c2 = normalize(vec3(cos(seed * 4.3), -sin(seed * 1.9), cos(seed * 2.9))) * 0.96;
    float dc1 = length(q - c1) - 0.34;
    float dc2 = length(q - c2) - 0.25;
    float rim = exp(-pow(dc1 / 0.10, 2.0)) * 0.032 + exp(-pow(dc2 / 0.08, 2.0)) * 0.024;
    d = smax(d - rim, -min(dc1, dc2), 0.065);

    // Делим на максимальный масштаб stretch для гарантированной безопасности шага.
    return (d * rad) / 1.42;
}

// Высокодетализированная нормаль + микрократеры + трещины (вызывается 1 раз после попадания!).
vec3 heroRockShadedNormal(vec3 lp, float rad, float seed, out float ao, out float rough) {
    float e = max(rad * 0.018, 0.0025);
    float d0 = heroRockSDF(lp, rad, seed);
    vec3 n = normalize(vec3(
        heroRockSDF(lp + vec3(e, 0.0, 0.0), rad, seed) - d0,
        heroRockSDF(lp + vec3(0.0, e, 0.0), rad, seed) - d0,
        heroRockSDF(lp + vec3(0.0, 0.0, e), rad, seed) - d0
    ));

    // Трипланарный микрорельеф камня, трещины и мелкие оспины кратеров.
    vec3 q = lp / max(rad, 0.04);
    float f1 = fbm(q.xy * 6.5 + vec2(seed, q.z * 3.1));
    float f2 = fbm(q.yz * 6.5 + vec2(-seed, q.x * 3.1));
    float f3 = fbm(q.zx * 6.5 + vec2(seed * 0.5, q.y * 3.1));

    // Резкие трещины и микро-воронки.
    float crack = abs(f1 - 0.5) * 2.0;
    float pits = smoothstep(0.24, 0.72, f1 * 0.45 + f2 * 0.35 + f3 * 0.20);
    vec3 micro = vec3(f1 - 0.5, f2 - 0.5, f3 - 0.5) * 0.58;
    n = normalize(n + micro);

    // Слегка затемняем дно крупных кратеров и микротрещины для выразительного рельефа.
    float cavity = smoothstep(-0.08, 0.08, d0 / max(rad, 0.04));
    ao = clamp(0.46 + 0.58 * pits * (0.75 + 0.25 * crack) * (0.82 + 0.18 * cavity), 0.34, 1.12);
    rough = 0.74 + 0.44 * f2;
    return n;
}

// 3D DDA для ближних детальных 3D-астероидов:
// вблизи пояс выше экрана камеры (+-4.4) для полного эффекта погружения при минимальной высоте,
// а на дистанции «ореол» мягко сходит на нет и остаётся ровная плоскость кольца!
vec4 traceHeroRocks(vec3 ro, vec3 rd, vec3 sunDir, float orbitAng, float t, float maxDist, out float hitT) {
    hitT = maxDist;
    mat2 rOrb = rot(orbitAng);
    mat2 rOrbInv = rot(-orbitAng);
    vec3 lro = ro; lro.xz = rOrb * lro.xz;
    vec3 lrd = rd; lrd.xz = rOrb * lrd.xz;

    // Асимметричная толщина пояса: верхняя кромка +2.45 (при подъёме камера выходит НАД поясом),
    // а вниз пояс уходит глубоко до -4.20, чтобы внизу экрана не было «дна» и сохранялось погружение!
    float yTop =  2.45;
    float yBot = -4.20;
    float tMin = 1.05;
    float tMax = min(maxDist, 36.0);
    if (abs(lrd.y) > 1e-4) {
        float t1 = (yBot - lro.y) / lrd.y;
        float t2 = (yTop - lro.y) / lrd.y;
        tMin = max(tMin, min(t1, t2));
        tMax = min(tMax, max(t1, t2));
    } else if (lro.y < yBot || lro.y > yTop) return vec4(0.0);
    if (tMin >= tMax) return vec4(0.0);

    const float C = 2.15;
    vec3 startPos = lro + lrd * tMin;
    vec3 cell = floor(startPos / C);
    vec3 stepDir = sign(lrd);
    vec3 safeRd = vec3(
        abs(lrd.x) < 1e-5 ? 1e-5 : lrd.x,
        abs(lrd.y) < 1e-5 ? 1e-5 : lrd.y,
        abs(lrd.z) < 1e-5 ? 1e-5 : lrd.z
    );
    vec3 tDelta = C / abs(safeRd);
    vec3 nextBound = (cell + step(vec3(0.0), lrd)) * C;
    vec3 tNext = tMin + (nextBound - startPos) / safeRd;

    bool found = false;
    vec3 bestLp = vec3(0.0);
    float bestRad = 0.0, bestSeed = 0.0, bestSp1 = 0.0, bestSp2 = 0.0, bestIce = 0.0;

    for (int i = 0; i < 34; i++) {
        vec3 approxCtr = (cell + 0.5) * C;
        float rCell = length(approxCtr.xz);
        float env = ringEnvelope(rCell);

        if (approxCtr.y > yBot - C * 0.5 && approxCtr.y < yTop + C * 0.5 && env > 0.06) {
            // Привязываем плотность 3D-глыб к полосам колец + асимметричный вертикальный профиль
            // (сверху чёткая кромка, вниз пояс остаётся плотным и глубоким).
            vec2 fb = ringFineBands(rCell, 0.008);
            float hApprox = approxCtr.y >= 0.0
                ? clamp(approxCtr.y / yTop, 0.0, 1.0)
                : clamp(-approxCtr.y / (-yBot), 0.0, 1.0);
            float falloffK = approxCtr.y >= 0.0 ? 1.45 : 1.12;
            float vertDens = exp(-pow(hApprox * falloffK, 2.0));
            float localDensity = env * (0.45 + 0.65 * fb.x) * vertDens;
            float rnd = hash13(cell + 17.3);
            float occThresh = clamp(1.0 - 0.68 * asteroids * localDensity, 0.12, 0.99);

            if (rnd > occThresh) {
                vec3 h3 = hash33(cell + 11.7);
                float sizeRnd = pow(hash13(cell + 43.1), 2.0);
                float baseRad = mix(0.12, 0.44, sizeRnd);
                float padBase = min(baseRad * 1.28 + 0.05, C * 0.44);
                vec3 center = cell * C + padBase + (C - 2.0 * padBase) * h3;

                if (center.y - baseRad * 1.28 > yBot && center.y + baseRad * 1.28 < yTop) {
                    float hFrac = center.y >= 0.0
                        ? clamp(center.y / yTop, 0.0, 1.0)
                        : clamp(-center.y / (-yBot), 0.0, 1.0);
                    float dCam = length(center - lro);
                    // Высокие/глубокие глыбы заполняют весь экран вблизи (1..16) и мягко тают дальше,
                    // а центральное ядро тянется до 36 -> вдали пояс естественно схлопывается в плоскость!
                    float farEnd = mix(36.0, 16.0, pow(hFrac, 0.85));
                    float fadeSpan = mix(12.0, 7.5, hFrac);
                    float distFade = smoothstep(farEnd, farEnd - fadeSpan, dCam);
                    float rad = baseRad * (0.35 + 0.65 * distFade);
                    float boundR = rad * 1.28;

                    if (distFade > 0.02 && dCam - boundR > tMin && dCam + boundR < tMax) {
                        vec3 oc = lro - center;
                        float b = dot(oc, lrd);
                        float disc = b * b - (dot(oc, oc) - boundR * boundR);
                        if (disc > 0.0) {
                            float sq = sqrt(disc);
                            float ta = max(tMin, -b - sq);
                            float tb = min(tMax, -b + sq);
                            if (ta < tb) {
                                float seed = rnd * 91.7 + hash13(cell + 5.1) * 17.0;
                                float sp1 = t * (0.06 + 0.14 * h3.x) + seed;
                                float sp2 = t * (0.05 + 0.12 * h3.y) - seed * 0.7;
                                mat2 rXY = rot(sp1), rYZ = rot(sp2);

                                float tm = ta;
                                for (int m = 0; m < 10; m++) {
                                    vec3 lp = lro + lrd * tm - center;
                                    lp.xy = rXY * lp.xy;
                                    lp.yz = rYZ * lp.yz;
                                    float d = heroRockSDF(lp, rad, seed);
                                    if (d < 0.0045) {
                                        found = true; hitT = tm; bestLp = lp;
                                        bestRad = rad; bestSeed = seed;
                                        bestSp1 = sp1; bestSp2 = sp2;
                                        bestIce = mix(fb.y, h3.z, 0.42);
                                        break;
                                    }
                                    tm += d * 0.90;
                                    if (tm > tb) break;
                                }
                                if (found) break;
                            }
                        }
                    }
                }
            }
        }

        if (tNext.x < tNext.y) {
            if (tNext.x < tNext.z) { if (tNext.x > tMax) break; cell.x += stepDir.x; tNext.x += tDelta.x; }
            else                   { if (tNext.z > tMax) break; cell.z += stepDir.z; tNext.z += tDelta.z; }
        } else {
            if (tNext.y < tNext.z) { if (tNext.y > tMax) break; cell.y += stepDir.y; tNext.y += tDelta.y; }
            else                   { if (tNext.z > tMax) break; cell.z += stepDir.z; tNext.z += tDelta.z; }
        }
    }

    if (!found) return vec4(0.0);

    float ao, rough;
    vec3 ln = heroRockShadedNormal(bestLp, bestRad, bestSeed, ao, rough);
    vec3 wn = ln;
    wn.yz = rot(-bestSp2) * wn.yz;
    wn.xy = rot(-bestSp1) * wn.xy;
    wn.xz = rOrbInv * wn.xz;
    vec3 wp = ro + rd * hitT;

    vec3 col = shadeStone(wp, wn, rd, sunDir, smoothstep(0.18, 0.88, bestIce), rough, ao);
    // Мягкий антиалиасинг, если глыба далеко и становится мелкой.
    float pxRad = (bestRad / max(hitT, 0.1)) * 1.24 * uResolution.y;
    float alpha = smoothstep(0.35, 1.4, pxRad);
    return vec4(col, alpha);
}

// ---------- Слой 2 (средний и мелкий 3D-план): плотный рой угловатых обломков до 45 ----------
// 2D XZ DDA с 2 камнями на ячейку (средний + мелкий): работает от 1.1 до 45,
// без «мёртвых зон» и с субпиксельным антиалиасингом при переходе в зернистое кольцо!

bool intersectMidRock(
    vec3 lro, vec3 lrd, vec3 center, vec3 sc, float sp,
    float tMin, float tMax, out float hitTm, out vec3 hitLocal
) {
    vec3 oc = lro - center;
    float boundR = max(sc.x, max(sc.y, sc.z));
    float bB = dot(oc, lrd);
    float dB = bB * bB - (dot(oc, oc) - boundR * boundR);
    if (dB < 0.0) return false;

    mat2 rXY = rot(sp);
    vec3 oR = oc; oR.xy = rXY * oR.xy;
    vec3 dR = lrd; dR.xy = rXY * dR.xy;

    vec3 oS = oR / sc;
    vec3 dS = dR / sc;
    float a = dot(dS, dS);
    float b = dot(oS, dS);
    float c = dot(oS, oS) - 1.0;
    float disc = b * b - a * c;
    if (disc <= 0.0) return false;

    float tm = (-b - sqrt(disc)) / a;
    if (tm <= tMin || tm >= tMax) return false;

    hitTm = tm;
    hitLocal = oR + dR * tm;
    return true;
}

vec4 traceMidRocks(vec3 ro, vec3 rd, vec3 sunDir, float orbitAng, float t, float maxDist, out float hitT) {
    hitT = maxDist;
    mat2 rOrb = rot(orbitAng);
    mat2 rOrbInv = rot(-orbitAng);
    vec3 lro = ro; lro.xz = rOrb * lro.xz;
    vec3 lrd = rd; lrd.xz = rOrb * lrd.xz;

    // Асимметричный объём средних и мелких обломков: сверху до +2.20, вниз глубоко до -3.80!
    // При минимальной высоте нет видимого «дна», а при подъёме весь поток красиво стелется под нами.
    float yTop =  2.20;
    float yBot = -3.80;
    float coreH = 0.95;
    float tMin = 1.05;
    float tMax = min(maxDist, 52.0);
    if (abs(lrd.y) > 1e-4) {
        float t1 = (yBot - lro.y) / lrd.y;
        float t2 = (yTop - lro.y) / lrd.y;
        tMin = max(tMin, min(t1, t2));
        tMax = min(tMax, max(t1, t2));
    } else if (lro.y < yBot || lro.y > yTop) return vec4(0.0);
    if (tMin >= tMax) return vec4(0.0);

    const float C = 0.88;
    const float YB = 0.72; // высота 3D-ячейки в ближнем вертикальном ореоле
    vec2 startXZ = lro.xz + lrd.xz * tMin;
    vec2 cell = floor(startXZ / C);
    vec2 stepDir = sign(lrd.xz);
    vec2 safeXZ = vec2(
        abs(lrd.x) < 1e-5 ? 1e-5 : lrd.x,
        abs(lrd.z) < 1e-5 ? 1e-5 : lrd.z
    );
    vec2 tDelta = C / abs(safeXZ);
    vec2 nextBound = (cell + step(vec2(0.0), lrd.xz)) * C;
    vec2 tNext = tMin + (nextBound - startXZ) / safeXZ;

    bool found = false;
    vec3 bestLocal = vec3(0.0), bestScale = vec3(1.0);
    float bestSeed = 0.0, bestSp = 0.0, bestIce = 0.0, bestRad = 0.0;

    float tCellStart = tMin;
    for (int i = 0; i < 68; i++) {
        float tCellEnd = min(min(tNext.x, tNext.y), tMax);
        vec2 approxXZ = (cell + 0.5) * C;
        float rCell = length(approxXZ);
        float env = ringEnvelope(rCell);

        if (env > 0.05) {
            float yA = lro.y + lrd.y * tCellStart;
            float yB = lro.y + lrd.y * tCellEnd;
            float yLo = min(yA, yB);
            float yHi = max(yA, yB);
            float yMinAbs = (yLo <= 0.0 && yHi >= 0.0) ? 0.0 : min(abs(yLo), abs(yHi));

            float dRough = length(vec3(approxXZ.x, 0.5 * (yA + yB), approxXZ.y) - lro);
            bool inCore = yMinAbs < coreH + 0.16;
            bool inHalo = (dRough < 24.0) && (yHi > 0.70 || yLo < -0.70) && (yHi > yBot && yLo < yTop);

            if (inCore || inHalo) {
                vec2 fb = ringFineBands(rCell, 0.008);
                float localDensity = env * (0.45 + 0.65 * fb.x);
                float localHitT = tMax;

                // --- 1. Ближний вертикальный 3D-ореол (-3.80..-0.72 и +0.72..+2.20) ---
                if (inHalo) {
                    float bin0 = floor(yLo / YB);
                    float bin1 = floor(yHi / YB);
                    for (int bStep = 0; bStep < 2; bStep++) {
                        float yBin = (bStep == 0) ? bin0 : bin1;
                        if (bStep == 1 && bin1 == bin0) break;
                        float binCtrY = (yBin + 0.5) * YB;
                        if (abs(binCtrY) < 0.70 || binCtrY < yBot || binCtrY > yTop) continue;

                        vec3 vCell = vec3(cell.x, yBin, cell.y);
                        float hFrac = binCtrY >= 0.0
                            ? clamp(binCtrY / yTop, 0.0, 1.0)
                            : clamp(-binCtrY / (-yBot), 0.0, 1.0);
                        float farH = mix(24.0, 15.5, hFrac);
                        float shrinkH = smoothstep(farH, farH - 8.5, dRough);
                        float falloffK = binCtrY >= 0.0 ? 1.45 : 1.08;
                        float vertDensH = exp(-pow(hFrac * falloffK, 2.0));
                        float rndH = hash13(vCell + 53.7);
                        float occH = clamp(1.0 - 0.76 * asteroids * localDensity * vertDensH, 0.14, 0.99);

                        if (shrinkH > 0.05 && rndH > occH) {
                            vec3 h3h = hash33(vCell + 19.3);
                            float radH = mix(0.032, 0.115, h3h.x * h3h.x) * (0.30 + 0.70 * shrinkH);
                            vec3 scH = radH * vec3(1.20 - 0.32 * h3h.y, 0.54 + 0.40 * h3h.z, 0.70 + 0.40 * h3h.x);
                            float boundRH = max(scH.x, max(scH.y, scH.z));
                            float padXZ = min(boundRH + 0.02, C * 0.44);
                            float padY  = min(boundRH + 0.02, YB * 0.44);
                            vec3 centerH = vec3(
                                cell.x * C + padXZ + (C - 2.0 * padXZ) * h3h.x,
                                yBin * YB + padY + (YB - 2.0 * padY) * h3h.y,
                                cell.y * C + padXZ + (C - 2.0 * padXZ) * h3h.z
                            );
                            float seedH = rndH * 83.1 + yBin * 13.7;
                            float spH = t * (0.10 + 0.22 * h3h.y) + seedH;
                            float tmH; vec3 locH;
                            if (intersectMidRock(lro, lrd, centerH, scH, spH, tMin, localHitT, tmH, locH)) {
                                found = true; localHitT = tmH; hitT = tmH;
                                bestLocal = locH; bestScale = scH; bestSeed = seedH; bestSp = spH;
                                bestIce = mix(fb.y, h3h.z, 0.45); bestRad = radH;
                            }
                        }
                    }
                }

                // --- 2. Основное плотное 3D-ядро кольца (+-1.15, тянется до 52) ---
                if (inCore) {
                    float rnd = hash12(cell + 71.3);
                    float occThresh = clamp(1.0 - 0.90 * asteroids * localDensity, 0.04, 0.99);
                    float distShrink = smoothstep(52.0, 26.0, dRough);

                    if (rnd > occThresh && distShrink > 0.04) {
                        // Обломок A (объёмный 3D-рой +-1.08, средние 0.040 .. 0.130)
                        {
                            vec3 h3 = hash33(vec3(cell, 29.1));
                            float sizeRnd = pow(hash12(cell + 83.7), 1.85);
                            float sy = h3.y * 2.0 - 1.0;
                            float cy = sy * (0.32 + 0.68 * abs(sy)) * (coreH - 0.14);
                            float hFrac = clamp(abs(cy) / coreH, 0.0, 1.0);
                            float farA = mix(52.0, 30.0, hFrac);
                            float shrinkA = smoothstep(farA, farA - 18.0, dRough);
                            if (shrinkA > 0.05) {
                                float rad = mix(0.040, 0.130, sizeRnd) * (0.28 + 0.72 * shrinkA);
                                vec3 sc = rad * vec3(1.22 - 0.34 * h3.x, 0.52 + 0.42 * h3.y, 0.70 + 0.42 * h3.z);
                                float boundR = max(sc.x, max(sc.y, sc.z));
                                float pad = min(boundR + 0.02, C * 0.44);
                                vec3 center = vec3(
                                    cell.x * C + pad + (C - 2.0 * pad) * h3.x,
                                    cy,
                                    cell.y * C + pad + (C - 2.0 * pad) * h3.z
                                );
                                float seed = rnd * 73.1;
                                float sp = t * (0.10 + 0.22 * h3.x) + seed;
                                float tm; vec3 loc;
                                if (intersectMidRock(lro, lrd, center, sc, sp, tMin, localHitT, tm, loc)) {
                                    found = true; localHitT = tm; hitT = tm;
                                    bestLocal = loc; bestScale = sc; bestSeed = seed; bestSp = sp;
                                    bestIce = mix(fb.y, h3.z, 0.45); bestRad = rad;
                                }
                            }
                        }

                        // Обломок B (плотный средний слой +-0.52, камни 0.028 .. 0.072)
                        if (hash12(cell + 131.9) > clamp(1.0 - 0.80 * asteroids * localDensity, 0.08, 0.99)) {
                            vec3 h3b = hash33(vec3(cell + 47.3, 61.7));
                            float syB = h3b.y * 2.0 - 1.0;
                            float cyB = syB * (0.40 + 0.60 * abs(syB)) * 0.50;
                            float farB = mix(52.0, 36.0, abs(cyB) / 0.52);
                            float shrinkB = smoothstep(farB, farB - 18.0, dRough);
                            if (shrinkB > 0.05) {
                                float radB = mix(0.028, 0.072, h3b.x * h3b.x) * (0.32 + 0.68 * shrinkB);
                                vec3 scB = radB * vec3(1.18 - 0.30 * h3b.y, 0.58 + 0.38 * h3b.z, 0.72 + 0.38 * h3b.x);
                                float boundRB = max(scB.x, max(scB.y, scB.z));
                                float padB = min(boundRB + 0.015, C * 0.44);
                                vec3 centerB = vec3(
                                    cell.x * C + padB + (C - 2.0 * padB) * h3b.z,
                                    cyB,
                                    cell.y * C + padB + (C - 2.0 * padB) * h3b.x
                                );
                                float seedB = h3b.x * 89.3 + 11.1;
                                float spB = t * (0.14 + 0.26 * h3b.y) - seedB;
                                float tmB; vec3 locB;
                                if (intersectMidRock(lro, lrd, centerB, scB, spB, tMin, localHitT, tmB, locB)) {
                                    found = true; localHitT = tmB; hitT = tmB;
                                    bestLocal = locB; bestScale = scB; bestSeed = seedB; bestSp = spB;
                                    bestIce = mix(fb.y, h3b.z, 0.45); bestRad = radB;
                                }
                            }
                        }

                        // Обломок C (мелкие камешки ядра +-0.26 — бесшовное связующее звено к зернистой крошке!)
                        if (hash12(cell + 211.7) > clamp(1.0 - 0.68 * asteroids * localDensity, 0.14, 0.99)) {
                            vec3 h3c = hash33(vec3(cell - 31.7, 97.3));
                            float radC = mix(0.020, 0.048, h3c.z * h3c.z) * (0.36 + 0.64 * distShrink);
                            vec3 scC = radC * vec3(1.15 - 0.28 * h3c.x, 0.62 + 0.34 * h3c.y, 0.76 + 0.34 * h3c.z);
                            float boundRC = max(scC.x, max(scC.y, scC.z));
                            float padC = min(boundRC + 0.012, C * 0.44);
                            vec3 centerC = vec3(
                                cell.x * C + padC + (C - 2.0 * padC) * h3c.y,
                                (h3c.x * 2.0 - 1.0) * 0.25,
                                cell.y * C + padC + (C - 2.0 * padC) * h3c.z
                            );
                            float seedC = h3c.y * 67.3 + 23.7;
                            float spC = t * (0.16 + 0.28 * h3c.z) + seedC;
                            float tmC; vec3 locC;
                            if (intersectMidRock(lro, lrd, centerC, scC, spC, tMin, localHitT, tmC, locC)) {
                                found = true; localHitT = tmC; hitT = tmC;
                                bestLocal = locC; bestScale = scC; bestSeed = seedC; bestSp = spC;
                                bestIce = mix(fb.y, h3c.x, 0.45); bestRad = radC;
                            }
                        }
                    }
                }

                if (found) break;
            }
        }

        if (tCellEnd >= tMax) break;
        tCellStart = tCellEnd;
        if (tNext.x < tNext.y) { cell.x += stepDir.x; tNext.x += tDelta.x; }
        else                   { cell.y += stepDir.y; tNext.y += tDelta.y; }
    }

    if (!found) return vec4(0.0);

    // Гранёная каменная нормаль (угловатые сколы, чтобы обломки выглядели как куски породы, а не овалы!).
    vec3 q = bestLocal / bestScale;
    vec3 ln = normalize(bestLocal / (bestScale * bestScale));
    float f1 = abs(noise(q.xy * 3.8 + bestSeed) - 0.5) * 2.0 - 0.5;
    float f2 = abs(noise(q.yz * 3.8 - bestSeed * 1.3) - 0.5) * 2.0 - 0.5;
    float f3 = abs(noise(q.zx * 3.8 + bestSeed * 0.7) - 0.5) * 2.0 - 0.5;
    // Лёгкая квантизация нормали в сторону «плоских граней» для чёткой светотени сколов.
    vec3 facet = normalize(ln + vec3(f1, f2, f3) * 0.68);
    ln = normalize(mix(facet, sign(facet) * pow(abs(facet), vec3(0.75)), 0.28));
    ln.xy = rot(-bestSp) * ln.xy;
    ln.xz = rOrbInv * ln.xz;

    vec3 wp = ro + rd * hitT;
    float rough = 0.70 + 0.48 * (0.5 + f1);
    float ao = clamp(0.62 + 0.52 * (f1 + f2), 0.42, 1.08);
    vec3 col = shadeStone(wp, ln, rd, sunDir, smoothstep(0.18, 0.86, bestIce), rough, ao);

    // Субпиксельный антиалиасинг: когда камень уменьшается < 1.2 px, он мягко растворяется
    // в зернистом кольце без мерцания одиночных пикселей!
    float pxRad = (bestRad / max(hitT, 0.1)) * 1.24 * uResolution.y;
    float alpha = smoothstep(0.14, 1.15, pxRad);
    return vec4(col, alpha);
}

// Вспомогательная выборка одного горизонтального слоя кольца с аналитическими (dr, ds).
vec4 sampleRingStratum(
    vec3 ro, vec3 rd, vec2 rayXZ, float pxAng, float yPlane,
    vec3 sunDir, float orbitAng, float layerSeed, float layerWeight, out float outT
) {
    outT = 1e6;
    if (layerWeight < 0.004 || abs(rd.y) <= 1e-4) return vec4(0.0);
    float ts = (yPlane - ro.y) / rd.y;
    if (ts <= 18.0) return vec4(0.0);
    vec3 sp = ro + rd * ts;
    float rS = length(sp.xz);
    if (rS < R_IN || rS > R_OUT) return vec4(0.0);

    vec2 radDir = sp.xz / rS;
    vec2 tanDir = vec2(-radDir.y, radDir.x);
    float cRad = abs(dot(rayXZ, radDir));
    float cTan = abs(dot(rayXZ, tanDir));
    float wCross = ts * pxAng;
    float wAlong = wCross / max(abs(rd.y), 0.018);
    float dr = length(vec2(wAlong * cRad, wCross * cTan));
    float ds = length(vec2(wAlong * cTan, wCross * cRad));

    vec4 sc = evalGranularRingStratum(sp, sunDir, ts, orbitAng, dr, ds, layerSeed, layerWeight);
    if (sc.a > 0.002) outT = ts;
    return sc;
}

// ---------- Главный рендер ----------

vec3 render(vec2 uv) {
    vec2 p = aspectPos(uv);
    // Ровное линейное время без ускорения от громкости музыки (ползунок speed работает напрямую).
    float t = uTime * speed;

    // Синхронное орбитальное движение колец и всех 3D-астероидов.
    float orbitAng = t * 0.036;

    // Общий ракурс сохранён; при подъёме выше ядра взгляд чуть наклоняется вниз,
    // чтобы астероидный пояс естественно стелился под нами.
    float camY = height + 0.14 * sin(t * 0.18);
    vec3 ro = vec3(-26.5, camY, -27.5);
    float targetY = 0.75 - 0.35 * max(height - 1.15, 0.0);
    vec3 lookTarget = vec3(-7.2, targetY, 8.5);
    vec3 fwd = normalize(lookTarget - ro);
    vec3 right = normalize(cross(vec3(0.0, 1.0, 0.0), fwd));
    vec3 up = cross(fwd, right);

    vec2 pr = rot(-tilt) * p;
    vec3 rd = normalize(fwd * 1.24 + right * pr.x + up * pr.y);

    // Резкое боковое Солнце: драматичный терминатор, полосы тени колец на облаках и объём на камнях.
    vec3 sunDir = normalize(vec3(-0.92, 0.22, 0.32));

    // 1. Чистый чёрный космос, звёзды и далёкий серп спутника.
    vec3 col = deepSpace(rd, sunDir);
    vec4 moon = evalMoon(ro, rd, sunDir);
    if (moon.a > 0.5) col = moon.rgb;

    // 2. Аналитический сплюснутый Сатурн и тонкая атмосфера.
    vec2 hitP = rayPlanet(ro, rd, R_PLANET);
    vec2 hitA = rayPlanet(ro, rd, R_ATMO);
    float tPlanet = hitP.x > 0.0 ? hitP.x : 1e6;

    // 3. Три тонких слоя зернистого кольца (дальний -> средний -> ближний по лучу),
    // с точными аналитическими анизотропными производными (dr, ds) без 2x2 артефактов dFdx!
    // В переходной зоне (11..46) слои y = +-0.30 дают заметный 3D-объём микрокамней под толстый пояс;
    // вдали (> 58) боковые слои передают плотность центру y = 0 -> бритвенно-чёткие плоские полосы Кассини!
    float pxAng = 1.0 / (1.24 * max(uResolution.y, 1.0));
    vec2 rayXZ = normalize(rd.xz + vec2(1e-6));
    float ySign = rd.y < 0.0 ? 1.0 : -1.0;

    float tPlane0 = abs(rd.y) > 1e-4 ? (-ro.y / rd.y) : -1.0;
    float outerFade = tPlane0 > 0.0 ? smoothstep(68.0, 28.0, tPlane0) : 0.0;
    float wOuter = 0.32 * outerFade;
    float wMid   = 1.00 - 0.46 * outerFade;

    float tFar, tMidS, tNear;
    vec4 cFar  = sampleRingStratum(ro, rd, rayXZ, pxAng, -0.30 * ySign, sunDir, orbitAng, 1.13, wOuter, tFar);
    vec4 cMidS = sampleRingStratum(ro, rd, rayXZ, pxAng,  0.00,         sunDir, orbitAng, 4.31, wMid,   tMidS);
    vec4 cNear = sampleRingStratum(ro, rd, rayXZ, pxAng,  0.30 * ySign, sunDir, orbitAng, 7.49, wOuter, tNear);

    // 4. Композиция ЗА Сатурном (дальняя дуга колец).
    if (tFar  > tPlanet && cFar.a  > 0.002) col = mix(col, cFar.rgb,  cFar.a);
    if (tMidS > tPlanet && cMidS.a > 0.002) col = mix(col, cMidS.rgb, cMidS.a);
    if (tNear > tPlanet && cNear.a > 0.002) col = mix(col, cNear.rgb, cNear.a);

    // 5. Сатурн и его тончайшая освещённая атмосфера.
    if (hitP.x > 0.0) {
        col = shadePlanet(ro + rd * hitP.x, rd, sunDir, t);
    } else if (hitA.x > 0.0) {
        vec3 midPt = ro + rd * (0.5 * (max(hitA.x, 0.0) + hitA.y));
        vec3 sMid = vec3(midPt.x, midPt.y * R_OBLATE, midPt.z);
        float rimDist = (length(sMid) - R_PLANET) / (R_ATMO - R_PLANET);
        float shell = exp(-max(rimDist, 0.0) * 7.2);
        float sunLit = smoothstep(-0.06, 0.44, dot(normalize(sMid), sunDir));
        col += vec3(0.74, 0.84, 0.96) * shell * sunLit * 0.26;
    }

    // 6. Трассируем 3D-астероиды (ближние детальные + средние/мелкие обломки).
    float tHero, tMid;
    vec4 hero = traceHeroRocks(ro, rd, sunDir, orbitAng, t, min(tPlanet, 36.0), tHero);
    float midMax = hero.a > 0.95 ? min(tPlanet, tHero) : min(tPlanet, 52.0);
    vec4 mid  = traceMidRocks(ro, rd, sunDir, orbitAng, t, midMax, tMid);

    // Определяем ближайший 3D-камень (и второй за ним, если ближний полупрозрачный из-за AA).
    float rockT = 1e6;
    vec4 rockC = vec4(0.0);
    if (mid.a > 0.01 && (hero.a < 0.01 || tMid < tHero)) {
        rockT = tMid;
        rockC = mid;
        if (hero.a > 0.01 && rockC.a < 0.98) {
            rockC.rgb = mix(hero.rgb, rockC.rgb, rockC.a);
            rockC.a = max(rockC.a, hero.a);
        }
    } else if (hero.a > 0.01) {
        rockT = tHero;
        rockC = hero;
    }

    // 7. Истинное 3D-перемешивание ПЕРЕД Сатурном: слои кольца за камнем -> 3D-камень -> слои перед камнем!
    if (tFar  < tPlanet && tFar  > rockT && cFar.a  > 0.002) col = mix(col, cFar.rgb,  cFar.a);
    if (tMidS < tPlanet && tMidS > rockT && cMidS.a > 0.002) col = mix(col, cMidS.rgb, cMidS.a);
    if (tNear < tPlanet && tNear > rockT && cNear.a > 0.002) col = mix(col, cNear.rgb, cNear.a);

    if (rockC.a > 0.01) {
        col = mix(col, rockC.rgb, rockC.a);
    }

    if (tFar  < tPlanet && tFar  <= rockT && cFar.a  > 0.002) col = mix(col, cFar.rgb,  cFar.a);
    if (tMidS < tPlanet && tMidS <= rockT && cMidS.a > 0.002) col = mix(col, cMidS.rgb, cMidS.a);
    if (tNear < tPlanet && tNear <= rockT && cNear.a > 0.002) col = mix(col, cNear.rgb, cNear.a);

    return col;
}
