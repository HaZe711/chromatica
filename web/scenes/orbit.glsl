// title: Орбита
// palette: Янтарь
// palettes: Янтарь, Медь и чернила, Патина, Закат, Полночь, Океан, Перламутр, Аврора, Гранат
// bloom: 0.22
// threshold: 0.90
// exposure: 1.06
// param: speed = 1.0 [0, 2.5] Скорость полёта
// param: clouds = 1.0 [0, 3.0] Движение атмосферы
// param: asteroids = 1.0 [0.2, 1.8] Плотность камней
// param: height = 1.15 [0.35, 3.2] Высота над кольцом
// param: tilt = 0.08 [-0.35, 0.35] Наклон горизонта
// param: music = 1.0 [0, 1.8] Реакция на музыку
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

// Предотвращает агрессивную развёртку (unrolling) циклов компилятором ANGLE/FXC на Windows ->
// компиляция шейдера ускоряется с ~7 с до < 1 с без потери детализации!
#define ZERO (min(int(uResolution.x), 0))

const float R_PLANET  = 13.0;
const float R_OBLATE  = 1.075; // лёгкое полярное сжатие газового гиганта
const float R_ATMO    = 13.42;
const float R_AURORA  = 13.20; // тончайшая ионосфера сияния прямо у поверхности (~1.5% радиуса, как на фото Хаббла)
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

float sq(float x) { return x * x; }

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
    float maxwell = 1.0 - 0.85 * exp(-sq((x - 0.145) / 0.006));
    cRing *= maxwell;

    // Главное плотное и яркое B-кольцо с чёткими краями.
    float bRing = smoothstep(0.195, 0.225, x) * (1.0 - smoothstep(0.548, 0.566, x)) * 1.00;

    // Тончайшее кольцо Гюйгенса внутри щели Кассини.
    float huygens = 0.24 * exp(-sq((x - 0.578) / 0.0045))
                  + 0.10 * exp(-sq((x - 0.602) / 0.0055));

    // Внешнее A-кольцо с резкой щелью Энке и тонкой щелью Килера.
    float aRing = smoothstep(0.618, 0.638, x) * (1.0 - smoothstep(0.946, 0.964, x)) * 0.78;
    float encke  = 1.0 - 0.94 * exp(-sq((x - 0.855) / 0.0085));
    float keeler = 1.0 - 0.82 * exp(-sq((x - 0.935) / 0.0038));
    aRing *= encke * keeler;

    // Нитевидное внешнее F-кольцо.
    float fRing = 0.42 * exp(-sq((x - 0.985) / 0.0032));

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

// Естественный цвет породы/льда для данной полосы кольца, гармонично вписанный в выбранную палитру!
vec3 ringAlbedoColor(float iceMix, float x) {
    vec3 darkDust  = vec3(0.34, 0.31, 0.29);
    vec3 warmOchre = vec3(0.68, 0.59, 0.48);
    vec3 paleIce   = vec3(0.90, 0.86, 0.78);
    vec3 coolIce   = vec3(0.82, 0.84, 0.84);

    vec3 nat = mix(darkDust, warmOchre, smoothstep(0.05, 0.50, iceMix));
    nat = mix(nat, paleIce, smoothstep(0.45, 0.92, iceMix));
    nat = mix(nat, coolIce, smoothstep(0.62, 0.85, x) * 0.24);

    // Окрашиваем материал колец и камней выбранной палитрой Chromatica (~48%),
    // сохраняя природный контраст тёмной породы и светлого льда!
    vec3 pBand = pal(uChordHue * 0.35 + x * 0.42 + 0.12);
    vec3 pLight = mix(palBright(), vec3(1.0), 0.35);
    vec3 pDark  = mix(palDark(), vec3(0.18), 0.45);
    vec3 tinted = mix(pDark, mix(pBand, pLight, smoothstep(0.45, 0.95, iceMix)), 0.25 + 0.75 * iceMix);
    float lum = dot(nat, vec3(0.299, 0.587, 0.114));
    vec3 palCol = tinted * (lum / max(dot(tinted, vec3(0.299, 0.587, 0.114)), 0.18));
    return mix(nat, palCol, 0.52);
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

// Лёгкий 2-октавный микрошум (вместо тяжёлых 5-октавных fbm -> в разы быстрее компиляция!).
float rockMicro(vec2 p) {
    return noise(p) * 0.65 + noise(p * 2.35 + 11.7) * 0.35;
}

// Быстрая огибающая без exp() для DDA-циклов (C/B/Кассини/A/Энке — та же структура колец!).
float ringCoarseEnv(float r) {
    if (r < R_IN || r > R_OUT) return 0.0;
    float x = (r - R_IN) / (R_OUT - R_IN);
    float cRing = smoothstep(0.0, 0.05, x) * (1.0 - smoothstep(0.185, 0.215, x)) * 0.28;
    float bRing = smoothstep(0.195, 0.225, x) * (1.0 - smoothstep(0.548, 0.566, x));
    float aRing = smoothstep(0.618, 0.638, x) * (1.0 - smoothstep(0.946, 0.964, x)) * 0.78;
    aRing *= smoothstep(0.004, 0.014, abs(x - 0.855));
    return clamp(cRing + bRing + aRing, 0.0, 1.0);
}

// ---------- Фон: глубокий чёрный космос, резкие звёзды и далёкий спутник ----------

vec3 deepSpace(vec3 rd, vec3 sunDir) {
    vec2 sph = vec2(atan(rd.x, rd.z), asin(clamp(rd.y, -1.0, 1.0)));
    vec3 col = vec3(0.0012, 0.0014, 0.0018);

    // Едва уловимый далёкий Млечный Путь (чуть берёт оттенок выбранной палитры).
    vec3 gDir = rd;
    gDir.yz = rot(-0.48) * gDir.yz;
    float galBand = exp(-abs(gDir.y) * 5.8);
    float dust = rockMicro(sph * vec2(3.0, 4.5) + 2.1);
    vec3 galTint = mix(vec3(0.014, 0.013, 0.012), pal(uChordHue + 0.15) * 0.024, 0.55);
    col += galTint * smoothstep(0.45, 0.92, dust) * galBand;

    // 2 слоя чистых точечных звёзд.
    for (int j = ZERO; j < 2; j++) {
        float fl = float(j);
        float sc = 120.0 + 110.0 * fl;
        vec2 g = sph * sc;
        vec2 cid = floor(g);
        float rnd = hash12(cid + fl * 31.7);
        if (rnd < 0.987 - 0.010 * fl) continue;
        vec2 ctr = 0.2 + 0.6 * vec2(hash12(cid + 3.1 + fl), hash12(cid + 8.7 + fl));
        float d = length(fract(g) - ctr);
        float mag = pow(max(hash12(cid + 13.1 + fl), 1e-5), 6.0);
        float rad = (0.038 + 0.034 * mag) * (1.0 - 0.22 * fl);
        vec3 tint = mix(vec3(1.0, 0.92, 0.82), vec3(0.80, 0.89, 1.0), hash12(cid + 2.3));
        // Деликатное мерцание звёзд на высоких частотах и мелодии.
        float tw = 1.0 + music * (0.28 * uHigh + 0.20 * uMelody) * sin(uTime * 2.4 + rnd * 62.83);
        col += tint * (0.14 + 1.10 * mag) * tw * (1.0 - 0.35 * fl) * exp(-(d * d) / (rad * rad));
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
    vec3 col = vec3(0.84, 0.81, 0.76) * albedo * (smoothstep(0.0, 0.18, ndl) * pow(max(ndl, 1e-5), 0.85) * 1.18 + 0.006);
    return vec4(col, 1.0);
}

// ---------- Проход 1: несмешивающиеся слои Юпитера + рождения и перестроения вихрей (uPrev -> uFrame) ----------

// Бесшовный периодический шум по долготе (период строго px по оси X -> НОЛЬ шва на +-PI!).
float pnoiseX(vec2 p, float px) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    float x0 = mod(i.x, px);
    float x1 = mod(i.x + 1.0, px);
    return mix(mix(hash12(vec2(x0, i.y)),       hash12(vec2(x1, i.y)),       u.x),
               mix(hash12(vec2(x0, i.y + 1.0)), hash12(vec2(x1, i.y + 1.0)), u.x), u.y);
}

// Очень спокойная базовая рябь сдвига на границах поясов (не перемешивает слои в «кашу»,
// а лишь даёт лёгкую живую пластику между рождающимися вихрями).
float gasPot(vec2 uv, float t) {
    return pnoiseX(vec2(uv.x * 6.0 + t * 0.04, uv.y * 7.5 - t * 0.02), 6.0)
         + 0.40 * pnoiseX(vec2(uv.x * 13.0 - t * 0.05, uv.y * 15.0 + t * 0.03), 13.0);
}

vec2 gasCurl(vec2 uv, float t) {
    const float ex = 0.0045;
    const float ey = 0.0068;
    float dx = gasPot(vec2(uv.x + ex, uv.y), t) - gasPot(vec2(uv.x - ex, uv.y), t);
    float dy = gasPot(vec2(uv.x, uv.y + ey), t) - gasPot(vec2(uv.x, uv.y - ey), t);
    return vec2(dy / (2.0 * ey) * 0.65, -dx / (2.0 * ex) * 0.22);
}

// Тонкие линии сдвига между поясами и зонами Юпитера (именно вдоль них рождаются фестоны и вихри!).
float beltShearEdges(float lat) {
    float e1 = exp(-sq((lat - 0.11) / 0.055)); // граница EZ / NEB
    float e2 = exp(-sq((lat - 0.34) / 0.055)); // граница NEB / NTrZ
    float e3 = exp(-sq((lat + 0.12) / 0.055)); // граница EZ / SEB
    float e4 = exp(-sq((lat + 0.35) / 0.055)); // граница SEB / STrZ
    float e5 = exp(-sq((lat - 0.56) / 0.050)) + exp(-sq((lat + 0.52) / 0.050));
    return clamp(e1 + e2 + e3 + e4 + e5 * 0.7, 0.0, 1.0);
}

// Медленный вязкий вклад отдельного вихря (постоянного или только что родившегося) в поле скоростей:
// затягивает резкие границы поясов в тугие многослойные спирали, НЕ размывая краску!
void applyFluidCell(
    vec2 uv, vec2 ctr, vec2 rad, float spinSign, float strength, float cellVal,
    inout vec2 velUV, inout float targetCell, inout float cellWeight
) {
    float dx = mod(uv.x - ctr.x + 0.5, 1.0) - 0.5;
    float dy = uv.y - ctr.y;
    vec2 rel = vec2(dx / rad.x, dy / rad.y);
    float r2 = dot(rel, rel);
    if (r2 > 5.8) return;
    float r = sqrt(r2 + 1e-5);

    // Плавное тягучее закручивание внутри вихря + обтекание снаружи.
    vec2 tang = vec2(-rel.y * rad.x, rel.x * rad.y) / max(r, 0.14);
    float swirlEnv = exp(-r2 * 0.95) * smoothstep(0.0, 0.32, r);
    velUV += tang * spinSign * swirlEnv * 0.0115 * strength;

    float deflect = exp(-sq((r - 1.18) / 0.44)) * 0.00038 * strength;
    velUV.y += sign(rel.y) * exp(-rel.x * rel.x * 1.25) * deflect * (1.0 - smoothstep(0.0, 0.65, abs(rel.x)));

    // Подпитка контрастной «жемчужной клетки» (cellVal > 0.55) или ядра Большого Глаза (cellVal < 0.45).
    if (abs(cellVal - 0.50) > 0.02) {
        float w = smoothstep(1.06, 0.46, r) * 0.028 * clamp(strength, 0.2, 1.5);
        if (w > cellWeight) {
            targetCell = cellVal;
            cellWeight = w;
        }
    }
}

// Проход 1: переносим чёткие лагранжевы координаты слоёв (latAdv, foldPhase, cellField, vortexActivity).
// Пояса Юпитера текут спокойно и НЕ перемешиваются в «эфирную кашу», а вся драма строится на
// плавном рождении, дрейфе, скручивании и перестроении отдельных вихрей и фестонов на границах!
vec3 render(vec2 uv) {
    float dtStep = min(perFrameAmount(1.0), 2.5);
    float tFlow = uTime * (0.045 + 0.125 * clouds);
    float poleTaper = smoothstep(0.0, 0.12, min(uv.y, 1.0 - uv.y));
    float lat = (uv.y - 0.5) * 2.0;

    // 1. Чёткие встречные зональные потоки поясов (как на Юпитере: соседние пояса медленно скользят
    // навстречу друг другу, сохраняя параллельность вдали от вихрей).
    float jetProfile = sin(lat * 13.8 + 0.25) * 0.72 + sin(lat * 27.6 - 0.8) * 0.28;
    float zonalJet = (0.00004 + 0.00017 * jetProfile) * clouds * poleTaper;

    // Минимальный фоновый сдвиг строго по границам поясов (в ~4x тише прежнего -> НОЛЬ лишнего смешивания!).
    float edgeShear = beltShearEdges(lat);
    vec2 vCurl = gasCurl(uv, tFlow * 0.30) * 0.000048 * (0.20 + 0.80 * clouds) * (0.15 + 0.85 * edgeShear);

    vec2 velUV = vec2(zonalJet + vCurl.x * poleTaper, vCurl.y * poleTaper);

    // 2. Главные постоянные штормы Юпитера: Большой Глаз + «Жемчужное ожерелье» (String of Pearls)!
    float targetCell = 0.50;
    float cellWeight = 0.0;
    float vortexAct  = 0.0;
    float vStr = (0.28 + 0.72 * clouds) * (1.0 + 0.16 * music * uEnergy);

    // Большой Глаз на границе NEB / NTrZ (выше тени колец): медленно дышит и скручивает кромку пояса!
    float eyeDrift = sin(tFlow * 0.18) * 0.014;
    applyFluidCell(uv, vec2(0.470 + eyeDrift, 0.618), vec2(0.046, 0.046),  1.0, vStr * 1.30, 0.20, velUV, targetCell, cellWeight);
    // «Жемчужное ожерелье» вдоль северного пояса рядом с Большим Глазом.
    applyFluidCell(uv, vec2(0.535 - eyeDrift * 0.5, 0.590), vec2(0.014, 0.015), -1.0, vStr * 0.90, 0.90, velUV, targetCell, cellWeight);
    applyFluidCell(uv, vec2(0.584 + eyeDrift * 0.6, 0.578), vec2(0.011, 0.012),  1.0, vStr * 0.85, 0.84, velUV, targetCell, cellWeight);
    applyFluidCell(uv, vec2(0.402 - eyeDrift * 0.6, 0.588), vec2(0.016, 0.017), -1.0, vStr * 0.95, 0.82, velUV, targetCell, cellWeight);

    // Нижний пояс чередующихся циклонов и антициклонов (чистая вихревая дорожка Кармана вдоль SEB/STrZ,
    // без белых «наклеек» — скручивает резкие слои в плавные встречные спирали и S-завитки!).
    for (int c = ZERO; c < 6; c++) {
        float fc = float(c);
        float cSpin = (mod(fc, 2.0) < 0.5) ? 1.0 : -1.0;
        float cU = fract(0.24 + fc * 0.085 + tFlow * 0.010);
        float cV = ((cSpin > 0.0) ? 0.422 : 0.352) + 0.012 * sin(tFlow * 0.22 + fc * 1.7);
        float cR = 0.025 + 0.005 * sin(fc * 2.3 + 0.5);
        applyFluidCell(uv, vec2(cU, cV), vec2(cR * 1.25, cR), cSpin,
            vStr * 1.15, 0.50, velUV, targetCell, cellWeight);
    }

    // 3. Органические «рождения и перестроения» вихрей вдоль границ поясов (4 медленных жизненных цикла по ~18 с!):
    // вихрь плавно зарождается на стыке полос -> скручивает чёткий многослойный завиток/фестон -> дрейфует -> рассасывается!
    for (int k = ZERO; k < 4; k++) {
        float fk = float(k);
        float laneV = (k == 0) ? 0.562 : ((k == 1) ? 0.668 : ((k == 2) ? 0.438 : 0.332));
        float cycle = tFlow * (0.052 + 0.012 * fk) + fk * 0.273;
        float cid = floor(cycle);
        float age = fract(cycle);
        // Плавная огибающая жизни вихря: рождение (0..0.28) -> зрелый завиток -> плавное рассасывание (0.70..1.0).
        float lifeEnv = smoothstep(0.0, 0.28, age) * smoothstep(1.0, 0.68, age);
        float spin = hash11(cid * 17.3 + fk * 9.1) < 0.5 ? -1.0 : 1.0;
        float uBirth = 0.28 + 0.44 * hash11(cid * 31.7 + fk * 13.3);
        float uPos = fract(uBirth + (age - 0.5) * 0.045 * spin);
        float vPos = laneV + (hash11(cid * 23.1 + fk * 7.7) - 0.5) * 0.028;
        float rScale = 0.019 + 0.016 * hash11(cid * 41.9 + fk * 5.3);
        // Внизу (k >= 2) — только чистые циклоны/антициклоны (cellVal = 0.50), без белых точек!
        float isPearl = (k < 2 && hash11(cid * 53.3 + fk * 11.7) > 0.72) ? 0.84 : 0.50;
        applyFluidCell(uv, vec2(uPos, vPos), vec2(rScale * 1.15, rScale), spin,
            vStr * 1.15 * lifeEnv, isPearl, velUV, targetCell, cellWeight);

        float dxk = mod(uv.x - uPos + 0.5, 1.0) - 0.5;
        float dyk = uv.y - vPos;
        vortexAct += lifeEnv * exp(-(dxk * dxk + dyk * dyk) / (rScale * rScale * 2.4)) * 0.55;
    }

    // 4. Музыкальные рождения и перестроения вихрей (бочка и акценты рождают живые штормы на границах поясов!).
    float dropCellVal = 0.50;
    float dropCellAmt = 0.0;
    if (music > 0.02) {
        for (int i = ZERO; i < 6; i++) {
            vec4 d = uDrops[i];
            if (d.w < 0.5 || d.y > 4.2) continue;
            // Выбираем одну из 4 главных границ поясов -> вихрь всегда перестраивает чёткую кромку слоя!
            int laneIdx = int(floor(hash12(vec2(d.x, 9.1)) * 4.0)) & 3;
            float vBase = (laneIdx == 0) ? 0.560 : ((laneIdx == 1) ? 0.668 : ((laneIdx == 2) ? 0.438 : 0.335));
            float uPos = 0.30 + 0.40 * hash12(vec2(d.x, 4.7));
            float spin = hash12(vec2(d.x, 2.9)) < 0.5 ? -1.0 : 1.0;
            uPos = fract(uPos + d.y * 0.004 * spin * clouds);
            float vPos = vBase + (hash12(vec2(d.x, 15.3)) - 0.5) * 0.024;

            float dx = mod(uv.x - uPos + 0.5, 1.0) - 0.5;
            float dy = uv.y - vPos;
            vec2 rad = vec2(0.026 + 0.016 * d.z, 0.020 + 0.012 * d.z);
            vec2 rel = vec2(dx / rad.x, dy / rad.y);
            float r2 = dot(rel, rel);
            if (r2 > 5.5) continue;
            float r = sqrt(r2 + 1e-5);

            // Долгое плавное рождение (0..0.45 с) и тягучее перестроение завитка (~4 с), без резких рывков!
            float env = smoothstep(0.0, 0.45, d.y) * exp(-d.y * 0.72) * d.z * music;
            vec2 tang = vec2(-rel.y * rad.x, rel.x * rad.y) / max(r, 0.14);
            velUV += tang * spin * exp(-r2 * 1.0) * smoothstep(0.0, 0.30, r) * 0.012 * env;
            vortexAct += env * exp(-r2 * 0.85) * 0.60;

            // В верхних поясах сильные акценты могут «родить» временную жемчужную клетку; внизу — только чистые вихри.
            if (laneIdx < 2 && d.y < 1.2 && d.z > 0.55) {
                float cellEnv = exp(-r2 * 1.6) * smoothstep(0.0, 0.30, d.y) * (1.0 - d.y / 1.2) * d.z * music;
                float band = uDropBands[i];
                dropCellVal = mix(dropCellVal, band > 0.42 ? 0.86 : 0.24, clamp(cellEnv * 0.85, 0.0, 1.0));
                dropCellAmt += cellEnv;
            }
        }

        // Мелодия мягко ведёт волну-перестроение вдоль пояса, соответствующего высоте голоса.
        float melStrength = uMelody * (0.35 + 0.65 * uPitchConf) * clamp(music, 0.0, 1.3);
        if (melStrength > 0.03) {
            float jetU = fract(0.32 + fract(uTime * 0.008 * (0.35 + 0.65 * clouds)) * 0.40);
            float jetV = mix(0.35, 0.68, clamp(uPitch, 0.0, 1.0));
            float dx = mod(uv.x - jetU + 0.5, 1.0) - 0.5;
            float dy = uv.y - jetV;
            float wave = exp(-(dx * dx / (0.055 * 0.055) + dy * dy / (0.020 * 0.020))) * melStrength;
            velUV.x += 0.00045 * wave * poleTaper;
            velUV.y += 0.00032 * sin(dx * 55.0 - uTime * 0.8) * wave;
            vortexAct += wave * 0.28;
        }
    }

    // 5. Чистая одиночная билинейная адвекция лагранжевых координат (краска не смешивается в «мыло»!).
    vec2 backUV = vec2(fract(uv.x - velUV.x * dtStep), clamp(uv.y - velUV.y * dtStep, 0.003, 0.997));
    vec4 prev = texture(uPrev, backUV);

    // Базовые спокойные координаты слоёв (ровные пояса Юпитера с лёгкими естественными волнами).
    float baseLat  = 0.06 + 0.80 * uv.y;
    float initW    = pnoiseX(vec2(uv.x * 10.0, uv.y * 12.0), 10.0);
    float baseFold = clamp(0.46 + 0.22 * sin(lat * 18.0 + (initW - 0.5) * 2.8), 0.08, 0.86);
    float baseAct  = clamp(0.14 + 0.34 * edgeShear, 0.08, 0.82);

    float latAdv, foldAdv, cellAdv, actAdv;
    if (prev.a > 0.94 || abs(prev.r - baseLat) > 0.36) {
        latAdv  = clamp(baseLat + (initW - 0.5) * 0.028 * (0.25 + edgeShear), 0.04, 0.88);
        foldAdv = baseFold;
        cellAdv = cellWeight > 0.001 ? mix(0.50, targetCell, clamp(cellWeight * 40.0, 0.0, 0.96)) : 0.50;
        actAdv  = baseAct;
    } else {
        latAdv  = prev.r;
        foldAdv = prev.g;
        cellAdv = prev.b;
        actAdv  = prev.a / 0.88;

        // Долгая память (~7-10 с), чтобы родившийся вихрь успел красиво скрутить и перестроить слои,
        // а после его рассасывания пояса плавно возвращались к чистым линиям Юпитера!
        float relaxLat  = clamp((0.0028 + 0.0022 * (1.0 - poleTaper)) * dtStep, 0.0, 0.04);
        float relaxFold = clamp(0.0022 * dtStep, 0.0, 0.03);
        float relaxCell = clamp(0.0065 * dtStep, 0.0, 0.06);
        latAdv  = mix(latAdv,  baseLat,  relaxLat);
        foldAdv = mix(foldAdv, baseFold, relaxFold);
        cellAdv = mix(cellAdv, 0.50,     relaxCell);
        actAdv  = mix(actAdv,  baseAct,  clamp(0.007 * dtStep, 0.0, 0.06));

        if (cellWeight > 1e-4) {
            cellAdv = mix(cellAdv, targetCell, clamp(cellWeight * dtStep * 2.2, 0.0, 0.18));
        }
        if (dropCellAmt > 1e-4) {
            cellAdv = mix(cellAdv, dropCellVal, clamp(dropCellAmt * 0.09 * dtStep, 0.0, 0.18));
        }
        actAdv = clamp(actAdv + vortexAct * 0.04 * dtStep, 0.06, 0.95);
    }

    sceneState = clamp(actAdv * 0.88, 0.05, 0.90);
    return vec3(clamp(latAdv, 0.03, 0.90), clamp(foldAdv, 0.03, 0.90), clamp(cellAdv, 0.03, 0.90));
}

// ---------- Проход 2 (на планете): резкие несмешивающиеся пояса Юпитера + флюид-арт палитра ----------

struct FluidGasPalette {
    vec3 pearl;    // яркие прохладные жемчужно-серебристые зоны (аммиачные облака)
    vec3 slate;    // прохладные серо-голубые прожилки (как фестоны Юпитера)
    vec3 gold;     // яркое жидкое золото / светлая охра
    vec3 amber;    // насыщенный огненно-янтарный / терракотовый пояс
    vec3 sienna;   // глубокая жжёная сиена
    vec3 espresso; // резкие тёмные чернильные прожилки и кромки слоёв
};

FluidGasPalette makeFluidGasPalette() {
    vec3 p0 = pal(uChordHue * 0.25 + 0.10);
    vec3 p1 = pal(uChordHue * 0.25 + 0.36);
    vec3 p2 = pal(uChordHue * 0.25 + 0.64);
    vec3 pB = mix(palBright(), vec3(0.98, 0.97, 0.95), 0.52);
    vec3 pD = palDark();

    FluidGasPalette fp;
    fp.pearl    = mix(vec3(0.92, 0.93, 0.94), pB,                0.24);
    fp.slate    = mix(vec3(0.46, 0.55, 0.64), mix(p2, pB, 0.20), 0.46);
    fp.gold     = mix(vec3(0.98, 0.74, 0.28), mix(p0, pB, 0.36), 0.46);
    fp.amber    = mix(vec3(0.86, 0.40, 0.07), p0,                0.54);
    fp.sienna   = mix(vec3(0.46, 0.16, 0.04), mix(p1, p0, 0.34), 0.54);
    fp.espresso = mix(vec3(0.09, 0.04, 0.02), pD * 0.40,         0.48);
    return fp;
}

// Дискретный (несмешивающийся!) профиль 9 поясов и зон Юпитера с РЕЗКИМИ переходами (ширина ~0.025)!
// Возвращает vec3(beltMask 0=жемчужная зона / 1=янтарный пояс, edgeLine=кромка эспрессо, subStripe=внутренние ленты).
vec3 evalJupiterStrata(float y, float fold) {
    // 1. Чёткие ступенчатые маски поясов (NEB, SEB, NTB, STB) с узким переходом 0.024 -> НЕ смешиваются!
    float neb = smoothstep(0.095, 0.125, y) * (1.0 - smoothstep(0.325, 0.355, y));
    float seb = smoothstep(-0.365, -0.335, y) * (1.0 - smoothstep(-0.135, -0.105, y));
    float ntb = smoothstep(0.545, 0.572, y) * (1.0 - smoothstep(0.655, 0.682, y));
    float stb = smoothstep(-0.635, -0.608, y) * (1.0 - smoothstep(-0.515, -0.488, y));
    float beltMask = clamp(neb + seb + ntb * 0.92 + stb * 0.92, 0.0, 1.0);

    // 2. Бритвенно-чёткие тёмные кромки эспрессо ровно на стыках поясов и зон!
    float edgeLine = exp(-sq((y - 0.110) / 0.016))
                   + exp(-sq((y - 0.340) / 0.016))
                   + exp(-sq((y + 0.120) / 0.016))
                   + exp(-sq((y + 0.350) / 0.016))
                   + 0.75 * (exp(-sq((y - 0.558) / 0.014)) + exp(-sq((y - 0.668) / 0.014))
                           + exp(-sq((y + 0.502) / 0.014)) + exp(-sq((y + 0.622) / 0.014)));

    // 3. Резкие внутренние слои внутри каждого пояса (слоёное тесто из сиены, янтаря, золота и сланца).
    float subStripe = 0.5 + 0.5 * sin(y * 54.0 + fold * 9.5);
    return vec3(beltMask, clamp(edgeLine, 0.0, 1.0), subStripe);
}

vec3 shadePlanet(vec3 hit, vec3 rd, vec3 sunDir, float tAtmo) {
    // Нормаль эллипсоида с учётом полярного сжатия.
    vec3 n = normalize(vec3(hit.x, hit.y * R_OBLATE * R_OBLATE, hit.z));
    float lat = n.y;

    // Бесшовный базис долготы: lon = 0 смотрит прямо в центр видимого освещённого полушария.
    vec2 fwdLon  = normalize(vec2(-0.86, -0.51));
    vec2 sideLon = vec2(-fwdLon.y, fwdLon.x);
    float lon = atan(dot(n.xz, sideLon), dot(n.xz, fwdLon));

    // Карта равнопромежуточной проекции -> читаем лагранжевы поля краски из uFrame!
    vec2 pUv = vec2(fract(lon / TAU + 0.5), clamp(0.5 + asin(clamp(lat, -1.0, 1.0)) / PI, 0.003, 0.997));
    vec4 st = texture(uFrame, pUv);

    float advLat = ((st.r - 0.06) / 0.80) * 2.0 - 1.0;
    float fold   = st.g;
    float cell   = st.b;
    float act    = clamp(st.a / 0.88, 0.0, 1.0);

    // Градиент лагранжевых координат -> ловит тугие складки в вихрях и строит резкий рельеф слоёв!
    vec2 e = vec2(0.0016, 0.0028);
    vec4 sL = texture(uFrame, vec2(fract(pUv.x - e.x), pUv.y));
    vec4 sR = texture(uFrame, vec2(fract(pUv.x + e.x), pUv.y));
    vec4 sD = texture(uFrame, vec2(pUv.x, max(pUv.y - e.y, 0.002)));
    vec4 sU = texture(uFrame, vec2(pUv.x, min(pUv.y + e.y, 0.998)));
    vec2 gradLat  = vec2(sR.r - sL.r, sU.r - sD.r);
    vec2 gradFold = vec2(sR.g - sL.g, sU.g - sD.g);
    float compression = clamp(length(gradLat) * 26.0 + length(gradFold) * 5.0, 0.0, 2.0);

    FluidGasPalette fp = makeFluidGasPalette();

    // 1. Дискретные несмешивающиеся пояса Юпитера с РЕЗКИМИ границами (по перенесённой широте advLat!).
    vec3 strata = evalJupiterStrata(advLat, fold);
    float beltMask  = strata.x;
    float edgeLine  = strata.y;
    float subStripe = strata.z;
    float subSharp  = smoothstep(0.32, 0.68, subStripe);
    float ribbon2   = 0.5 + 0.5 * sin(advLat * 92.0 - fold * 14.0);
    float ribbon2S  = smoothstep(0.36, 0.66, ribbon2);

    // Слой А: Светлые жемчужно-серебристые зоны (EZ, NTrZ, STrZ) с чёткими сланцево-голубыми фестонами.
    float slateBand = smoothstep(0.56, 0.78, 0.5 + 0.5 * sin(advLat * 34.0 + fold * 8.0));
    vec3 zoneCol = mix(fp.pearl, fp.slate, slateBand * 0.54);
    // Тонкая золотистая прожилка на самых краях зон, без «грязного» смешивания.
    zoneCol = mix(zoneCol, fp.gold * 0.98, smoothstep(0.82, 0.94, ribbon2) * 0.22);

    // Слой Б: Резкие многослойные янтарно-терракотовые пояса (NEB, SEB, NTB, STB) — как слоёный акрил!
    vec3 beltCol = mix(fp.sienna, fp.amber, subSharp);
    beltCol = mix(beltCol, fp.gold, smoothstep(0.68, 0.86, ribbon2) * (0.78 + 0.18 * act));
    // Чёткие захваченные вихрем прохладные сланцево-жемчужные жилы внутри огненного пояса!
    float coolVein = smoothstep(0.78, 0.90, 0.5 + 0.5 * cos(advLat * 46.0 - fold * 11.0)) * subSharp;
    beltCol = mix(beltCol, mix(fp.slate, fp.pearl, 0.52), coolVein * 0.72);
    // Внутренние резкие тёмные прожилки эспрессо внутри пояса.
    float innerDark = smoothstep(0.80, 0.92, 1.0 - subStripe) * 0.72;
    beltCol = mix(beltCol, fp.espresso, innerDark);

    // Слой В: Холодные полярные шапки с чётким переходом и контрастной мраморностью (как у Юноны).
    float poleMask = smoothstep(0.69, 0.77, abs(advLat));
    vec3 poleCol = mix(fp.slate * 0.86, fp.pearl * 0.92, subSharp * 0.55);
    poleCol = mix(poleCol, fp.amber * 0.90, smoothstep(0.70, 0.86, ribbon2S) * 0.42);
    poleCol = mix(poleCol, fp.espresso, smoothstep(0.84, 0.95, 1.0 - ribbon2) * 0.55);

    // Резкая сборка слоёв (НЕ смешиваются в пастель!).
    vec3 albedo = mix(zoneCol, beltCol, beltMask);
    albedo = mix(albedo, poleCol, poleMask);

    // Резкая тёмная «чернильная» окантовка по стыкам слоёв и в тугих завитках вихрей!
    float darkInk = clamp(
        edgeLine * (0.62 + 0.34 * ribbon2S)
      + smoothstep(0.42, 1.15, compression) * (0.35 + 0.55 * beltMask),
      0.0, 0.94
    );
    albedo = mix(albedo, fp.espresso, darkInk * 0.88);

    // Слой Г: Большой Глаз (резкие концентрические свитки) и «Жемчужное ожерелье» (яркие белые клетки в тёмной оправе)!
    if (cell > 0.54) {
        float rimMask  = smoothstep(0.54, 0.62, cell) * (1.0 - smoothstep(0.67, 0.74, cell));
        float coreMask = smoothstep(0.66, 0.78, cell);
        albedo = mix(albedo, fp.espresso, rimMask * 0.94);
        vec3 cellCore = mix(fp.gold * 1.06, fp.pearl * 1.14, smoothstep(0.73, 0.84, cell));
        albedo = mix(albedo, cellCore, coreMask * 0.97);
    } else if (cell < 0.46) {
        // Резкие многослойные концентрические кольца внутри Большого Глаза (жемчуг / янтарь / эспрессо).
        float eyeMask = smoothstep(0.46, 0.28, cell);
        float eyePhase = 0.5 + 0.5 * sin(cell * 52.0 + fold * 11.0);
        vec3 eyeMarble = mix(fp.amber, fp.gold * 1.04, smoothstep(0.35, 0.62, eyePhase));
        eyeMarble = mix(eyeMarble, fp.pearl * 1.06, smoothstep(0.66, 0.82, eyePhase));
        eyeMarble = mix(eyeMarble, fp.espresso, smoothstep(0.80, 0.92, 1.0 - eyePhase) * 0.86);
        albedo = mix(albedo, eyeMarble, eyeMask * 0.92);
    }

    // Объёмный рельеф несмешивающихся слоёв на солнце: светлые зоны физически выше, тёмные пояса глубже!
    float layerHeight = mix(0.84, 1.09, 1.0 - beltMask * 0.65) - darkInk * 0.16;
    float ridgeLight = clamp(1.0 + dot(gradLat * 9.0 + gradFold * 2.5, normalize(vec2(-0.84, 0.54))) * 1.15, 0.80, 1.24);
    albedo *= layerHeight * ridgeLight;

    // Резкое солнечное освещение + потемнение к краю диска (limb darkening), как у настоящего Сатурна/Юпитера.
    float ndl = dot(n, sunDir);
    float diff = smoothstep(-0.04, 0.14, ndl) * pow(max(ndl, 1e-5), 0.74);
    float ndv = max(dot(n, -rd), 0.0);
    float limbDark = pow(max(ndv, 1e-5), 0.34);

    // Точная многополосная тень колец на облаках (включая светлую полоску щели Кассини!).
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

    // Реалистичный отсвет колец на ночной стороне.
    vec3 p0 = pal(uChordHue * 0.25 + 0.08);
    vec3 p2 = pal(uChordHue * 0.25 + 0.62);
    float ringBounce = (1.0 - smoothstep(-0.15, 0.15, ndl))
                     * exp(-abs(lat) * 2.8)
                     * smoothstep(-0.2, 0.5, -hit.y * sign(sunDir.y))
                     * (0.024 + 0.022 * music * uBass);
    vec3 bounceCol = mix(vec3(0.88, 0.80, 0.68), p0, 0.52);

    vec3 sunCol = vec3(1.0, 0.96, 0.90);
    vec3 col = albedo * sunCol * (diff * ringShadow * limbDark * 1.12 + 0.0028)
             + albedo * bounceCol * ringBounce;

    // Далёкие грозовые вспышки в глубине облаков на видимой ночной половине.
    float nightMask = smoothstep(0.14, -0.22, ndl);
    if (nightMask > 0.01 && music > 0.02) {
        vec3 flashCol = mix(vec3(0.78, 0.88, 1.0), palBright(), 0.50);
        for (int i = ZERO; i < 4; i++) {
            vec4 d = uDrops[i];
            if (d.w < 0.5 || d.y > 0.85) continue;
            float envD = smoothstep(0.0, 0.04, d.y) * exp(-d.y * 5.0) * d.z;
            float fLon = 1.12 + (hash11(d.x * 13.7 + 1.1) - 0.5) * 0.95;
            float fLat = (hash11(d.x * 29.3 + 4.7) - 0.5) * 0.68;
            float dLon = mod(lon - fLon + PI, TAU) - PI;
            float dLat = lat - fLat;
            float spot = exp(-(dLon * dLon * 24.0 + dLat * dLat * 68.0));
            col += flashCol * spot * envD * nightMask * 0.50 * music;
        }
    }

    // Реалистичный кант рэлеевской атмосферы в цветах палитры, мягко дышит на басу.
    float fres = pow(max(1.0 - ndv, 1e-5), 5.4);
    float sunEdge = smoothstep(-0.04, 0.42, ndl);
    vec3 atmoTint = mix(vec3(0.74, 0.83, 0.96), mix(p2, palBright(), 0.45), 0.60);
    col += atmoTint * fres * sunEdge * (0.35 + 0.18 * music * uBass);

    return col;
}

// ---------- Полярное сияние прямо у поверхности полюса (как на снимках Хаббла) ----------

// Овал сияния, внутренние завихрения и светящийся «след спутника» прямо в верхнем слое атмосферы.
vec3 evalPolarAuroraSurface(vec3 n, vec3 sunDir, float tAtmo, float ndv) {
    if (music < 0.02) return vec3(0.0);
    // Лёгкий наклон магнитного полюса (~14°, как у Юпитера), чтобы овал красиво ложился на видимую шапку.
    vec3 magAxis = normalize(vec3(-0.19, 0.954, -0.23));
    float cosMag = dot(n, magAxis);
    if (cosMag < 0.72) return vec3(0.0);

    vec3 magU = normalize(cross(vec3(0.0, 0.0, 1.0), magAxis));
    vec3 magV = cross(magAxis, magU);
    vec2 mp = vec2(dot(n, magU), dot(n, magV));
    vec2 ell = mp * vec2(1.0, 1.12);
    float er = length(ell);
    float ang = atan(ell.y, ell.x);

    float tAur = 0.45 * uTime + 0.55 * tAtmo;
    float aurDrive = clamp(0.24 + uMelody * (0.58 + 0.42 * uPitchConf) + uEnergy * 0.34 + uHigh * 0.22, 0.0, 1.45);
    float kickRim = uKick * 0.55;

    // Живые плавные складки главного аврорального овала.
    float w1 = (noise(ell * 5.2 + vec2(tAur * 0.05, -tAur * 0.04)) - 0.5) * 0.036;
    float w2 = (noise(ell * 11.5 - vec2(tAur * 0.07, tAur * 0.05)) - 0.5) * 0.016;
    float ovalR = mix(0.245, 0.205, uPitch * 0.55 + 0.15) + w1 + w2;
    float dMain = er - ovalR;

    // Чёткая светящаяся кромка главного овала + мягкий атмосферный ореол вокруг неё.
    float mainCore = exp(-sq(dMain / 0.012));
    float mainHalo = exp(-sq(dMain / 0.046)) * 0.26;
    float arcKnots = 0.42 + 0.58 * sq(noise(vec2(ang * 4.5 - tAur * 0.16, er * 8.0)));
    float bandSpec = spectrum(clamp(abs(sin(ang * 1.5)) * 0.8 + 0.08, 0.02, 0.96));

    // Внутренние дуги и мраморные облачка свечения внутри полярной шапки.
    float insideCap = smoothstep(ovalR + 0.012, ovalR - 0.042, er);
    vec2 swirlP = rot(tAur * 0.07 + er * 3.6) * (ell * 13.0);
    float swirlN = noise(swirlP + vec2(w1 * 18.0, w2 * 18.0));
    float innerArc = exp(-sq((er - ovalR * 0.56 - (swirlN - 0.5) * 0.065) / 0.022)) * insideCap;
    float innerGlow = insideCap * smoothstep(0.30, 0.82, swirlN) * 0.32;

    // Яркая точка-«след спутника» (в духе следа Ио на краю овала Юпитера).
    float footAng = -2.35 + sin(tAur * 0.04) * 0.16;
    vec2 footPos = vec2(cos(footAng), sin(footAng)) * (ovalR + 0.048);
    float dFoot = length(ell - footPos);
    float footprint = exp(-sq(dFoot / 0.014)) * (0.75 + 0.65 * uHigh + 0.45 * uMelody);

    // Оптическая толща тонкого слоя ионосферы слегка усиливается у самого горизонта диска.
    float limbOpt = 1.0 + 0.72 * pow(max(1.0 - ndv, 1e-5), 2.5);
    float darkBoost = mix(1.0, 0.46, smoothstep(-0.14, 0.55, dot(n, sunDir)));

    float coreEnergy = mainCore * arcKnots * (0.65 + 0.60 * bandSpec + kickRim)
                     + innerArc * (0.48 + 0.42 * bandSpec)
                     + footprint * 1.15;
    float softEnergy = mainHalo * (0.60 + 0.45 * arcKnots) + innerGlow;

    vec3 aurBase = pal(uChordHue + 0.36 + er * 0.85 + ang * 0.03);
    vec3 aurHot  = mix(palBright(), vec3(0.88, 0.96, 1.0), 0.32);
    vec3 aurCol  = aurBase * softEnergy * 0.72
                 + mix(aurBase, aurHot, clamp(coreEnergy * 0.55, 0.0, 0.85)) * coreEnergy * 0.95;

    return aurCol * aurDrive * limbOpt * darkBoost * 0.68 * music;
}

// Едва заметное атмосферное свечение сияния на высоте ~1.5% радиуса над самым краем северного горизонта.
vec3 evalPolarAuroraLimb(vec3 ro, vec3 rd, vec3 sunDir, float tAtmo) {
    if (music < 0.02) return vec3(0.0);
    vec2 hitAur = rayPlanet(ro, rd, R_AURORA);
    if (hitAur.y <= 0.0) return vec3(0.0);
    vec3 midPt = ro + rd * (0.5 * (max(hitAur.x, 0.0) + hitAur.y));
    vec3 sMid = vec3(midPt.x, midPt.y * R_OBLATE, midPt.z);
    float rS = length(sMid);
    vec3 nMid = sMid / max(rS, 1e-4);
    float rimDist = (rS - R_PLANET) / (R_AURORA - R_PLANET);
    float shell = exp(-max(rimDist, 0.0) * 5.2);
    return evalPolarAuroraSurface(nMid, sunDir, tAtmo, 0.08) * shell * 0.55;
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

    // Редкие яркие ледяные искорки на острых гранях, поймавших Солнце.
    float glint = step(0.86, h0) * smoothstep(0.05, 0.65, side) * mask;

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

    // 4 угловых мип-сэмпла через цикл с ZERO (компилируется 1 копия polarGrainCell вместо 12!).
    vec3 gLin = vec3(0.0);
    float peakMax = 0.0;
    float glintMax = 0.0;
    float wSqSum = 0.0;
    for (int k = ZERO; k < 4; k++) {
        float cR = (k == 1 || k == 3) ? cR1 : cR0;
        float cS = (k >= 2) ? cS1 : cS0;
        float w  = ((k == 1 || k == 3) ? fr : (1.0 - fr)) * ((k >= 2) ? fs : (1.0 - fs));
        vec3 g = polarGrainCell(r, ang, cR, cS, sun2D, layerSeed);
        gLin += g * w;
        peakMax = max(peakMax, g.x * w);
        glintMax = max(glintMax, g.z * smoothstep(0.15, 0.55, w));
        wSqSum += w * w;
    }

    // Сохранение дисперсии при смешивании мип-уровней -> НОЛЬ «замыленных» зон между октавами!
    float varNorm = inversesqrt(max(wSqSum, 0.25));
    float grainMask  = clamp(0.18 + (gLin.x - 0.18) * varNorm, 0.0, 1.0);
    float grainShade = clamp(0.84 + (gLin.y - 0.84) * varNorm, 0.22, 1.55);
    float peakMask   = peakMax * varNorm;
    float grainGlint = glintMax;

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

    // 4. Медленные музыкальные «волны плотности» по радиусу колец (из истории спектра за ~2.4 с).
    float specBand = clamp(x * 0.84 + 0.05, 0.02, 0.96);
    float waveAge = x * 2.4;
    float specSmooth = 0.60 * spectrumAt(specBand, waveAge) + 0.40 * spectrumAt(specBand, waveAge + 0.20);
    float waveGlow = smoothstep(0.06, 0.82, specSmooth) * (0.42 + 0.58 * uEnergy) * music;

    vec3 baseCol = ringAlbedoColor(iceMix, x);
    // Проходящие по кольцам музыкальные волны дополнительно подсвечивают полосу ярким акцентом палитры.
    vec3 ringPal = mix(pal(uChordHue + x * 0.35), palBright(), 0.35);
    baseCol = mix(baseCol, ringPal, clamp(0.28 * waveGlow, 0.0, 0.42));
    vec3 sunCol = vec3(1.0, 0.95, 0.87);

    float waveLift = 1.0 + 0.48 * waveGlow;
    float eclipseGlow = 0.025 + 0.038 * waveGlow;
    vec3 col = baseCol * sunCol * (0.48 + 0.62 * bandDensity) * effectiveShade * waveLift * (eclipseGlow + (1.0 - eclipseGlow) * shadow);

    // 5. Кристаллические ледяные искорки на верхах и мелодии (выходят выше порога bloom -> живые алмазные блики!).
    float glintPhase = 0.5 + 0.5 * sin(uTime * 4.5 + r * 23.0 + ang * 37.0);
    float glintFlash = smoothstep(0.45, 0.98, glintPhase) * grainGlint;
    float sparkleDrive = 0.25 + music * (1.85 * uHigh + 1.15 * uMelody + 0.85 * uOnset);
    vec3 glintCol = mix(vec3(1.0, 0.98, 0.94), palBright(), 0.40);
    col += glintCol * glintFlash * sparkleDrive * shadow * (0.45 + 0.55 * iceMix) * (0.40 + 0.60 * nearEmergence);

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
    float sunLit = smoothstep(0.0, 0.06, ndl) * pow(max(ndl, 1e-5), 0.84) * pShadow;

    // Кристаллические блики и ледяные микро-искорки на острых сколах ближних астероидов (оживают на верхах!).
    vec3 hVec = normalize(sunDir - rd);
    float specBase = pow(max(dot(wn, hVec), 1e-5), 22.0) * (0.08 + 0.34 * iceMask);
    // Тонкие кристаллические искорки на освещённой грани камня (реагируют на uHigh / uMelody / uOnset).
    float flake = noise(wp.xy * 18.0 + wp.z * 11.0 + wn.xy * 6.0);
    float iceFlake = smoothstep(0.76, 0.96, flake) * smoothstep(0.12, 0.65, ndl)
                   * (0.12 + music * (1.35 * uHigh + 0.80 * uMelody + 0.55 * uOnset)) * (0.35 + 0.65 * iceMask);
    float spec = (specBase * (1.0 + music * (1.25 * uHigh + 0.60 * uMelody)) + iceFlake * 1.45) * pShadow * ao;

    // Отсвет от диска Сатурна на теневой стороне астероида (в цветах палитры и баса).
    vec3 toPlanet = normalize(-wp);
    float planetBounce = max(dot(wn, toPlanet), 0.0) * (0.055 + 0.045 * music * uBass)
                       * smoothstep(-0.3, 0.6, dot(-toPlanet, sunDir) + 0.5);
    vec3 bounceTint = mix(vec3(0.80, 0.72, 0.58), pal(uChordHue), 0.55);

    vec3 sunCol = vec3(1.0, 0.95, 0.87);
    vec3 specCol = mix(sunCol, palBright(), 0.38);
    return stoneCol * (sunCol * sunLit * 1.48 + bounceTint * planetBounce + vec3(0.004))
         + specCol * spec * 0.58;
}

// ---------- Слой 1 (ближний план): угловатые 3D-глыбы со сколами и вогнутыми кратерами ----------

// Параметры формы глыбы предвычисляются 1 раз на камень (вне цикла реймарчинга -> быстрее компиляция и FPS!).
struct RockShape {
    vec3 sc;
    vec4 ha;
    vec4 hb;
    vec3 c1;
    vec3 c2;
};

RockShape makeRockShape(float seed) {
    RockShape s;
    s.sc = vec3(1.02, 1.08, 1.00) + 0.16 * sin(seed * vec3(1.13, 1.71, 2.37) + vec3(0.0, 1.57, 0.0));
    s.ha = 0.77 + 0.07 * sin(seed * vec4(1.7, 2.9, 4.1, 5.3) + vec4(0.3, 1.7, 3.1, 4.9));
    s.hb = 0.77 + 0.07 * cos(seed * vec4(2.3, 3.7, 4.7, 6.1) + vec4(1.1, 2.5, 3.9, 5.5));
    s.c1 = normalize(sin(seed * vec3(3.1, 2.3, 1.7) + vec3(0.0, 1.57, 1.0)) + 1e-5) * 1.03;
    s.c2 = normalize(cos(seed * vec3(4.3, 1.9, 2.9) + vec3(0.0, 1.57, 0.0)) + 1e-5) * 1.05;
    return s;
}

// Быстрый компактный гранёный SDF астероида (14 граней скола + 2 кратера с валом, строго внутри boundR = 1.54 * rad).
float heroRockSDF(vec3 lp, float rad, float seed, RockShape s) {
    vec3 q = (lp / max(rad, 0.04)) * s.sc;

    float d0 = dot(q, vec3( 0.8507,  0.5257,  0.0000));
    float d1 = dot(q, vec3(-0.8507,  0.5257,  0.0000));
    float d2 = dot(q, vec3( 0.0000,  0.8507,  0.5257));
    float d3 = dot(q, vec3( 0.0000, -0.8507,  0.5257));
    float d4 = dot(q, vec3( 0.5257,  0.0000,  0.8507));
    float d5 = dot(q, vec3(-0.5257,  0.0000,  0.8507));
    float d6 = dot(q, vec3( 0.5774,  0.5774, -0.5774));

    float d = max(d0 - s.ha.x, -d0 - s.hb.x);
    d = smax(d, max(d1 - s.ha.y, -d1 - s.hb.y), 0.12);
    d = smax(d, max(d2 - s.ha.z, -d2 - s.hb.z), 0.12);
    d = smax(d, max(d3 - s.ha.w, -d3 - s.hb.w), 0.12);
    d = smax(d, max(d4 - s.hb.x, -d4 - s.ha.z), 0.12);
    d = smax(d, max(d5 - s.hb.y, -d5 - s.ha.w), 0.12);
    d = smax(d, max(d6 - s.hb.z, -d6 - s.ha.x), 0.12);

    vec3 w = sin(q * 3.1 + seed) * cos(q.yzx * 2.6 - seed * 0.7);
    d += (w.x + w.y + w.z) * 0.036 + (abs(sin(dot(q, vec3(3.2, -2.7, 2.3)) + seed * 1.3)) - 0.5) * 0.040;

    float dc1 = length(q - s.c1) - 0.28;
    float dc2 = length(q - s.c2) - 0.22;
    float rim = exp(-sq(dc1 / 0.12)) * 0.020 + exp(-sq(dc2 / 0.10)) * 0.016;
    d = smax(d - rim, -min(dc1, dc2), 0.06);

    return (d * rad) / 1.45;
}

// Быстрая модуляция плотности полос для DDA-циклов (без полного инлайна 5-октавного ringFineBands).
vec2 ringCoarseBand(float r) {
    float x = clamp((r - R_IN) / (R_OUT - R_IN), 0.0, 1.0);
    float b0 = noise1D(x * 19.0 + 1.7);
    float b1 = smoothstep(0.18, 0.82, noise1D(x * 58.0 + 9.3)) - 0.5;
    float dens = clamp(0.78 + (b0 - 0.5) * 0.44 + b1 * 0.36, 0.20, 1.35);
    float ice  = clamp(0.52 + 0.26 * (b0 - 0.5) + 0.20 * b1 - 0.34 * (1.0 - smoothstep(0.16, 0.23, x)), 0.08, 0.95);
    return vec2(dens, ice);
}

// Высокодетализированная нормаль (тетраэдр через ZERO-цикл -> 1 копия heroRockSDF вместо 4!).
vec3 heroRockShadedNormal(vec3 lp, float rad, float seed, RockShape s, out float ao, out float rough) {
    float e = max(rad * 0.016, 0.0022);
    vec3 n = vec3(0.0);
    for (int k = ZERO; k < 4; k++) {
        vec3 ek = 0.5773 * (2.0 * vec3(float(((k + 3) >> 1) & 1), float((k >> 1) & 1), float(k & 1)) - 1.0);
        n += ek * heroRockSDF(lp + ek * e, rad, seed, s);
    }
    n = normalize(n);

    vec3 q = lp / max(rad, 0.04);
    float f1 = rockMicro(q.xy * 6.5 + vec2(seed, q.z * 3.1));
    float f2 = rockMicro(q.yz * 6.5 + vec2(-seed, q.x * 3.1));
    float f3 = rockMicro(q.zx * 6.5 + vec2(seed * 0.5, q.y * 3.1));

    float crack = abs(f1 - 0.5) * 2.0;
    float pits = smoothstep(0.24, 0.72, f1 * 0.45 + f2 * 0.35 + f3 * 0.20);
    n = normalize(n + vec3(f1 - 0.5, f2 - 0.5, f3 - 0.5) * 0.56);

    ao = clamp(0.46 + 0.58 * pits * (0.75 + 0.25 * crack), 0.34, 1.12);
    rough = 0.74 + 0.44 * f2;
    return n;
}

// 3D DDA для ближних детальных 3D-астероидов (возвращает геометрию, shadeStone вызывается 1 раз в render!).
bool traceHeroRocks(
    vec3 ro, vec3 rd, float orbitAng, float t, float maxDist,
    out float hitT, out vec3 outWn, out float outIce, out float outRough, out float outAo, out float outAlpha
) {
    hitT = maxDist;
    outAlpha = 0.0;
    mat2 rOrb = rot(orbitAng);
    mat2 rOrbInv = rot(-orbitAng);
    vec3 lro = ro; lro.xz = rOrb * lro.xz;
    vec3 lrd = rd; lrd.xz = rOrb * lrd.xz;

    float yTop =  2.45;
    float yBot = -4.20;
    float tMin = 0.35;
    float tMax = min(maxDist, 36.0);
    if (abs(lrd.y) > 1e-4) {
        float t1 = (yBot - lro.y) / lrd.y;
        float t2 = (yTop - lro.y) / lrd.y;
        tMin = max(tMin, min(t1, t2));
        tMax = min(tMax, max(t1, t2));
    } else if (lro.y < yBot || lro.y > yTop) return false;
    if (tMin >= tMax) return false;

    const float C = 2.15;
    vec3 startPos = lro + lrd * tMin;
    vec3 cell = floor(startPos / C);
    vec3 stepDir = sign(lrd);
    vec3 safeRd = vec3(
        abs(lrd.x) < 1e-5 ? (lrd.x < 0.0 ? -1e-5 : 1e-5) : lrd.x,
        abs(lrd.y) < 1e-5 ? (lrd.y < 0.0 ? -1e-5 : 1e-5) : lrd.y,
        abs(lrd.z) < 1e-5 ? (lrd.z < 0.0 ? -1e-5 : 1e-5) : lrd.z
    );
    vec3 tDelta = C / abs(safeRd);
    vec3 nextBound = (cell + step(vec3(0.0), lrd)) * C;
    vec3 tNext = tMin + (nextBound - startPos) / safeRd;

    bool found = false;
    vec3 bestCenter = vec3(0.0);
    float bestLo = 0.0, bestHi = 0.0;
    float bestRad = 0.0, bestSeed = 0.0, bestSp1 = 0.0, bestSp2 = 0.0, bestIce = 0.0;

    for (int i = ZERO; i < 34; i++) {
        vec3 approxCtr = (cell + 0.5) * C;
        float rCell = length(approxCtr.xz);
        float env = ringCoarseEnv(rCell);

        if (approxCtr.y > yBot - C * 0.5 && approxCtr.y < yTop + C * 0.5 && env > 0.06) {
            vec2 fb = ringCoarseBand(rCell);
            float hApprox = approxCtr.y >= 0.0
                ? clamp(approxCtr.y / yTop, 0.0, 1.0)
                : clamp(-approxCtr.y / (-yBot), 0.0, 1.0);
            float falloffK = approxCtr.y >= 0.0 ? 1.45 : 1.12;
            float vertDens = exp(-sq(hApprox * falloffK));
            float localDensity = env * (0.45 + 0.65 * fb.x) * vertDens;
            float rnd = hash13(cell + 17.3);
            float occThresh = clamp(1.0 - 0.68 * asteroids * localDensity, 0.12, 0.99);

            if (rnd > occThresh) {
                vec3 h3 = hash33(cell + 11.7);
                float baseRad = mix(0.12, 0.44, sq(hash13(cell + 43.1)));
                float padBase = min(baseRad * 1.56 + 0.04, C * 0.46);
                vec3 center = cell * C + padBase + (C - 2.0 * padBase) * h3;

                float hFrac = center.y >= 0.0
                    ? clamp(center.y / yTop, 0.0, 1.0)
                    : clamp(-center.y / (-yBot), 0.0, 1.0);
                float dCam = length(center - lro);
                float farEnd = mix(36.0, 16.0, pow(max(hFrac, 1e-5), 0.85));
                float distFade = smoothstep(farEnd, farEnd - mix(12.0, 7.5, hFrac), dCam);
                float rad = baseRad * (0.35 + 0.65 * distFade);
                float boundR = rad * 1.54;

                vec3 oc = lro - center;
                float b = dot(oc, lrd);
                float disc = b * b - (dot(oc, oc) - boundR * boundR);

                bool validHit = (disc > 0.0)
                             && (center.y - baseRad * 1.56 > yBot)
                             && (center.y + baseRad * 1.56 < yTop)
                             && (distFade > 0.02) && (dCam - boundR > 0.35) && (dCam + boundR < 36.0);
                if (validHit) {
                    float sqD = sqrt(disc);
                    float ta = max(0.35, -b - sqD);
                    float tb = min(min(maxDist, 36.0), -b + sqD);
                    if (ta < tb) {
                        float seed = rnd * 91.7 + hash13(cell + 5.1) * 17.0;
                        float sp1 = t * (0.06 + 0.14 * h3.x) + seed;
                        float sp2 = t * (0.05 + 0.12 * h3.y) - seed * 0.7;
                        mat2 rXY = rot(sp1), rYZ = rot(sp2);
                        RockShape shape = makeRockShape(seed);

                        float minStep = max((tb - ta) / 36.0, rad * 0.012);
                        float tm = ta;
                        float prevTm = ta;
                        for (int m = ZERO; m < 28; m++) {
                            vec3 lp = lro + lrd * tm - center;
                            lp.xy = rXY * lp.xy;
                            lp.yz = rYZ * lp.yz;
                            float d = heroRockSDF(lp, rad, seed, shape);
                            if (d <= 0.0) {
                                found = true;
                                bestLo = prevTm; bestHi = tm; bestCenter = center;
                                bestRad = rad; bestSeed = seed;
                                bestSp1 = sp1; bestSp2 = sp2;
                                bestIce = mix(fb.y, h3.z, 0.42);
                                break;
                            }
                            prevTm = tm;
                            tm += max(d, minStep);
                            if (tm > tb) break;
                        }
                        if (found) break;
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

    if (!found) return false;

    RockShape bestShape = makeRockShape(bestSeed);
    mat2 bXY = rot(bestSp1), bYZ = rot(bestSp2);
    float lo = bestLo, hi = bestHi;
    for (int bi = ZERO; bi < 5; bi++) {
        float midT = 0.5 * (lo + hi);
        vec3 mp = lro + lrd * midT - bestCenter;
        mp.xy = bXY * mp.xy;
        mp.yz = bYZ * mp.yz;
        if (heroRockSDF(mp, bestRad, bestSeed, bestShape) <= 0.0) hi = midT;
        else lo = midT;
    }
    hitT = hi;
    vec3 bestLp = lro + lrd * hitT - bestCenter;
    bestLp.xy = bXY * bestLp.xy;
    bestLp.yz = bYZ * bestLp.yz;

    vec3 ln = heroRockShadedNormal(bestLp, bestRad, bestSeed, bestShape, outAo, outRough);
    ln.yz = rot(-bestSp2) * ln.yz;
    ln.xy = rot(-bestSp1) * ln.xy;
    ln.xz = rOrbInv * ln.xz;

    outWn = ln;
    outIce = smoothstep(0.18, 0.88, bestIce);
    float pxRad = (bestRad / max(hitT, 0.1)) * 1.24 * uResolution.y;
    outAlpha = smoothstep(0.35, 1.4, pxRad);
    return outAlpha > 0.01;
}

// ---------- Слой 2 (средний и мелкий 3D-план): ОДИН внутренний цикл (1 копия intersectMidRock!) ----------

bool intersectMidRock(
    vec3 lro, vec3 lrd, vec3 center, vec3 sc, float sp,
    float tMin, float tMax, out float hitTm, out vec3 hitLocal
) {
    vec3 oc = lro - center;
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

bool traceMidRocks(
    vec3 ro, vec3 rd, float orbitAng, float t, float maxDist,
    out float hitT, out vec3 outWn, out float outIce, out float outRough, out float outAo, out float outAlpha
) {
    hitT = maxDist;
    outAlpha = 0.0;
    mat2 rOrb = rot(orbitAng);
    mat2 rOrbInv = rot(-orbitAng);
    vec3 lro = ro; lro.xz = rOrb * lro.xz;
    vec3 lrd = rd; lrd.xz = rOrb * lrd.xz;

    float yTop =  2.20;
    float yBot = -3.80;
    float coreH = 0.95;
    float tMin = 0.35;
    float tMax = min(maxDist, 52.0);
    if (abs(lrd.y) > 1e-4) {
        float t1 = (yBot - lro.y) / lrd.y;
        float t2 = (yTop - lro.y) / lrd.y;
        tMin = max(tMin, min(t1, t2));
        tMax = min(tMax, max(t1, t2));
    } else if (lro.y < yBot || lro.y > yTop) return false;
    if (tMin >= tMax) return false;

    const float C = 0.88;
    const float YB = 0.72;
    vec2 startXZ = lro.xz + lrd.xz * tMin;
    vec2 cell = floor(startXZ / C);
    vec2 stepDir = sign(lrd.xz);
    vec2 safeXZ = vec2(
        abs(lrd.x) < 1e-5 ? (lrd.x < 0.0 ? -1e-5 : 1e-5) : lrd.x,
        abs(lrd.z) < 1e-5 ? (lrd.z < 0.0 ? -1e-5 : 1e-5) : lrd.z
    );
    vec2 tDelta = C / abs(safeXZ);
    vec2 nextBound = (cell + step(vec2(0.0), lrd.xz)) * C;
    vec2 tNext = tMin + (nextBound - startXZ) / safeXZ;

    bool found = false;
    vec3 bestLocal = vec3(0.0), bestScale = vec3(1.0);
    float bestSeed = 0.0, bestSp = 0.0, bestIce = 0.0, bestRad = 0.0;

    float rockTMax = min(maxDist, 52.0);
    float tCellStart = tMin;
    for (int i = ZERO; i < 68; i++) {
        float tCellEnd = min(min(tNext.x, tNext.y), tMax);
        vec2 approxXZ = (cell + 0.5) * C;
        float rCell = length(approxXZ);
        float env = ringCoarseEnv(rCell);

        if (env > 0.05) {
            float yA = lro.y + lrd.y * tCellStart;
            float yB = lro.y + lrd.y * tCellEnd;
            float yLo = min(yA, yB);
            float yHi = max(yA, yB);
            float yMinAbs = (yLo <= 0.0 && yHi >= 0.0) ? 0.0 : min(abs(yLo), abs(yHi));

            float dCellXZ = length(approxXZ - lro.xz);
            float dCore = length(vec3(approxXZ.x, 0.0, approxXZ.y) - lro);
            bool inCore = (yMinAbs < coreH + 0.22) && (dCore < 52.0);
            bool inHalo = (dCellXZ < 25.0) && (yHi > 0.68 || yLo < -0.68) && (yHi > yBot - 0.15 && yLo < yTop + 0.15);

            if (inCore || inHalo) {
                vec2 fb = ringCoarseBand(rCell);
                float localDensity = env * (0.45 + 0.65 * fb.x);
                float localHitT = rockTMax;

                float bin0 = floor(yLo / YB);
                float bin1 = floor(yHi / YB);
                int nHalo = inHalo ? min(int(bin1 - bin0) + 1, 4) : 0;
                float baseRnd = inCore ? hash12(cell + 71.3) : 0.0;
                int nCore = (inCore && baseRnd > clamp(1.0 - 0.90 * asteroids * localDensity, 0.04, 0.99)) ? 3 : 0;
                int totalSlots = nHalo + nCore;

                // Единый цикл по всем кандидатам ячейки (ореол + ядро A/B/C) -> ровно 1 копия intersectMidRock!
                for (int slot = ZERO; slot < 7; slot++) {
                    if (slot >= totalSlots) break;

                    bool hasRock = false;
                    vec3 center = vec3(0.0), sc = vec3(1.0);
                    float rad = 0.0, seed = 0.0, sp = 0.0, iceZ = 0.5;

                    if (slot < nHalo) {
                        float yBin = bin0 + float(slot);
                        float binCtrY = (yBin + 0.5) * YB;
                        if (abs(binCtrY) >= 0.70 && binCtrY >= yBot && binCtrY <= yTop) {
                            vec3 vCell = vec3(cell.x, yBin, cell.y);
                            float hFrac = binCtrY >= 0.0 ? clamp(binCtrY / yTop, 0.0, 1.0) : clamp(-binCtrY / (-yBot), 0.0, 1.0);
                            float dBin = length(vec3(approxXZ.x, binCtrY, approxXZ.y) - lro);
                            float farH = mix(24.0, 15.5, hFrac);
                            float shrinkH = smoothstep(farH, farH - 8.5, dBin);
                            float vertDensH = exp(-sq(hFrac * (binCtrY >= 0.0 ? 1.45 : 1.08)));
                            float rndH = hash13(vCell + 53.7);
                            if (shrinkH > 0.05 && rndH > clamp(1.0 - 0.76 * asteroids * localDensity * vertDensH, 0.14, 0.99)) {
                                vec3 h3h = hash33(vCell + 19.3);
                                rad = mix(0.032, 0.115, h3h.x * h3h.x) * (0.30 + 0.70 * shrinkH);
                                sc = rad * vec3(1.20 - 0.32 * h3h.y, 0.54 + 0.40 * h3h.z, 0.70 + 0.40 * h3h.x);
                                float boundR = max(sc.x, max(sc.y, sc.z));
                                float padXZ = min(boundR + 0.02, C * 0.44);
                                float padY  = min(boundR + 0.02, YB * 0.44);
                                center = vec3(
                                    cell.x * C + padXZ + (C - 2.0 * padXZ) * h3h.x,
                                    yBin * YB + padY + (YB - 2.0 * padY) * h3h.y,
                                    cell.y * C + padXZ + (C - 2.0 * padXZ) * h3h.z
                                );
                                seed = rndH * 83.1 + yBin * 13.7;
                                sp = t * (0.10 + 0.22 * h3h.y) + seed;
                                iceZ = h3h.z;
                                hasRock = true;
                            }
                        }
                    } else {
                        int sub = slot - nHalo;
                        float fs = float(sub);
                        bool passOcc = (sub == 0) || (hash12(cell + 131.9 + fs * 79.8) > clamp(1.0 - ((sub == 1) ? 0.80 : 0.68) * asteroids * localDensity, 0.08, 0.99));
                        if (passOcc) {
                            vec3 h3 = hash33(vec3(cell + fs * 39.1, 29.1 + fs * 33.7));
                            float sy = h3.y * 2.0 - 1.0;
                            float maxY = (sub == 0) ? (coreH - 0.14) : ((sub == 1) ? 0.50 : 0.25);
                            float cy = (sub == 2) ? (sy * maxY) : (sy * (0.36 + 0.64 * abs(sy)) * maxY);
                            float farSub = (sub == 2) ? 52.0 : mix(52.0, (sub == 0) ? 30.0 : 36.0, clamp(abs(cy) / maxY, 0.0, 1.0));
                            float shrink = smoothstep(farSub, farSub - 18.0, dCore);
                            if (shrink > 0.05) {
                                float rMin = (sub == 0) ? 0.040 : ((sub == 1) ? 0.028 : 0.020);
                                float rMax = (sub == 0) ? 0.130 : ((sub == 1) ? 0.072 : 0.048);
                                rad = mix(rMin, rMax, sq(hash12(cell + 83.7 + fs * 29.3))) * (0.32 + 0.68 * shrink);
                                sc = rad * vec3(1.20 - 0.32 * h3.x, 0.55 + 0.40 * h3.y, 0.72 + 0.38 * h3.z);
                                float boundR = max(sc.x, max(sc.y, sc.z));
                                float pad = min(boundR + 0.016, C * 0.44);
                                center = vec3(
                                    cell.x * C + pad + (C - 2.0 * pad) * h3.x,
                                    cy,
                                    cell.y * C + pad + (C - 2.0 * pad) * h3.z
                                );
                                seed = (baseRnd + fs * 0.37) * 73.1;
                                sp = t * (0.11 + 0.24 * h3.x) + seed * (sub == 1 ? -1.0 : 1.0);
                                iceZ = h3.z;
                                hasRock = true;
                            }
                        }
                    }

                    if (hasRock) {
                        float tm; vec3 loc;
                        if (intersectMidRock(lro, lrd, center, sc, sp, 0.35, localHitT, tm, loc)) {
                            found = true; localHitT = tm; hitT = tm;
                            bestLocal = loc; bestScale = sc; bestSeed = seed; bestSp = sp;
                            bestIce = mix(fb.y, iceZ, 0.45); bestRad = rad;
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

    if (!found) return false;

    vec3 q = bestLocal / bestScale;
    vec3 ln = normalize(bestLocal / (bestScale * bestScale));
    float f1 = abs(noise(q.xy * 3.8 + bestSeed) - 0.5) * 2.0 - 0.5;
    float f2 = abs(noise(q.yz * 3.8 - bestSeed * 1.3) - 0.5) * 2.0 - 0.5;
    float f3 = abs(noise(q.zx * 3.8 + bestSeed * 0.7) - 0.5) * 2.0 - 0.5;
    vec3 facet = normalize(ln + vec3(f1, f2, f3) * 0.68);
    ln = normalize(mix(facet, sign(facet) * pow(max(abs(facet), vec3(1e-5)), vec3(0.75)), 0.28));
    ln.xy = rot(-bestSp) * ln.xy;
    ln.xz = rOrbInv * ln.xz;

    outWn = ln;
    outIce = smoothstep(0.18, 0.86, bestIce);
    outRough = 0.70 + 0.48 * (0.5 + f1);
    outAo = clamp(0.62 + 0.52 * (f1 + f2), 0.42, 1.08);
    float pxRad = (bestRad / max(hitT, 0.1)) * 1.24 * uResolution.y;
    outAlpha = smoothstep(0.14, 1.15, pxRad);
    return outAlpha > 0.01;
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

// ---------- Проход 2: 3D-сцена Орбиты (натягивает живой «Эфир» из uFrame на планету!) ----------

vec3 present(vec2 uv) {
    vec2 p = aspectPos(uv);
    // Ровное линейное время полёта (speed) и отдельная скорость течения облаков/вихрей (clouds).
    float t = uTime * speed;
    float tAtmo = uTime * clouds;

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

    float tFar = 1e6, tMidS = 1e6, tNear = 1e6;
    vec4  cFar = vec4(0.0), cMidS = vec4(0.0), cNear = vec4(0.0);
    // Цикл с ZERO -> sampleRingStratum / evalGranularRingStratum компилируются 1 раз вместо 3 копий!
    for (int s = ZERO; s < 3; s++) {
        float yP = (s == 0) ? (-0.30 * ySign) : ((s == 1) ? 0.00 : (0.30 * ySign));
        float lS = (s == 0) ? 1.13 : ((s == 1) ? 4.31 : 7.49);
        float lW = (s == 1) ? wMid : wOuter;
        float outT;
        vec4 sc = sampleRingStratum(ro, rd, rayXZ, pxAng, yP, sunDir, orbitAng, lS, lW, outT);
        if (s == 0) { tFar = outT; cFar = sc; }
        else if (s == 1) { tMidS = outT; cMidS = sc; }
        else { tNear = outT; cNear = sc; }
    }

    // 4. Композиция ЗА Сатурном (дальняя дуга колец).
    if (tFar  > tPlanet && cFar.a  > 0.002) col = mix(col, cFar.rgb,  cFar.a);
    if (tMidS > tPlanet && cMidS.a > 0.002) col = mix(col, cMidS.rgb, cMidS.a);
    if (tNear > tPlanet && cNear.a > 0.002) col = mix(col, cNear.rgb, cNear.a);

    // 5. Сатурн, тончайшая атмосфера и полярное сияние прямо в верхнем слое полюса.
    if (hitP.x > 0.0) {
        vec3 hitPos = ro + rd * hitP.x;
        vec3 nP = normalize(vec3(hitPos.x, hitPos.y * R_OBLATE * R_OBLATE, hitPos.z));
        float ndvP = max(dot(nP, -rd), 0.0);
        col = shadePlanet(hitPos, rd, sunDir, tAtmo)
            + evalPolarAuroraSurface(nP, sunDir, tAtmo, ndvP);
    } else if (hitA.x > 0.0) {
        vec3 midPt = ro + rd * (0.5 * (max(hitA.x, 0.0) + hitA.y));
        vec3 sMid = vec3(midPt.x, midPt.y * R_OBLATE, midPt.z);
        vec3 nMid = normalize(sMid);
        float rimDist = (length(sMid) - R_PLANET) / (R_ATMO - R_PLANET);
        float shell = exp(-max(rimDist, 0.0) * 7.2);
        float sunLit = smoothstep(-0.06, 0.44, dot(nMid, sunDir));
        vec3 atmoHaloCol = mix(vec3(0.74, 0.84, 0.96), mix(pal(uChordHue + 0.26), palBright(), 0.45), 0.64);
        col += atmoHaloCol * shell * sunLit * (0.28 + 0.16 * music * (uBass * 0.7 + uEnergy * 0.3));
        col += evalPolarAuroraLimb(ro, rd, sunDir, tAtmo);
    }

    // 6. Трассируем 3D-астероиды; shadeStone вызывается РОВНО ОДИН РАЗ для ближайшего камня!
    float tHero, hIce, hRough, hAo, hAlpha;
    vec3 hWn;
    bool hitHero = traceHeroRocks(ro, rd, orbitAng, t, min(tPlanet, 36.0), tHero, hWn, hIce, hRough, hAo, hAlpha);

    float tMid, mIce, mRough, mAo, mAlpha;
    vec3 mWn;
    float midMax = (hitHero && hAlpha > 0.95) ? min(tPlanet, tHero) : min(tPlanet, 52.0);
    bool hitMid = traceMidRocks(ro, rd, orbitAng, t, midMax, tMid, mWn, mIce, mRough, mAo, mAlpha);

    float rockT = 1e6;
    vec4 rockC = vec4(0.0);
    if (hitMid || hitHero) {
        bool useMid = hitMid && (!hitHero || tMid < tHero);
        rockT = useMid ? tMid : tHero;
        vec3  rWn    = useMid ? mWn    : hWn;
        float rIce   = useMid ? mIce   : hIce;
        float rRough = useMid ? mRough : hRough;
        float rAo    = useMid ? mAo    : hAo;
        float rAlpha = useMid ? mAlpha : hAlpha;
        rockC = vec4(shadeStone(ro + rd * rockT, rWn, rd, sunDir, rIce, rRough, rAo), rAlpha);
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
