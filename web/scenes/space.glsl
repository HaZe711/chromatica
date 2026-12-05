// title: Космос
// palette: Закат
// palettes: Закат, Лава, Полночь, Океан, Медь и чернила, Гранат, Синтвейв, Янтарь, Собор
// bloom: 0.58
// threshold: 0.60
// exposure: 1.0
// param: speed = 1.0 [0, 2.5] Вращение диска auto=energy:0.45..1.7
// param: drift = 1.0 [0, 2.0] Облёт камеры
// param: tilt = 0.08 [-0.5, 0.55] Базовая высота
// param: glow = 1.0 [0.3, 1.8] Яркость
// param: saturation = 1.0 [0, 1.8] Насыщенность диска auto=brightness:0.72..1.24
// param: haze = 1.0 [0, 2.0] Туманность диска
//
// Чёрная дыра «Гаргантюа» с реальной гравитационной трассировкой лучей
// (приближение Шварцшильда). Камера невесомо облетает горизонт, так что далёкие
// звёзды и галактическая туманность в фоне проплывают позади тени и вытягиваются
// в гравитационные дуги (линзирование Эйнштейна).
// - Спиральные волокна диска: сглаженный спектр по радиусу и цвета аккорда;
//   удары рождают вытянутые по орбите горячие дуги плазмы.
// - Фотонное кольцо у края тени: поёт на вокале/мелодии и вспыхивает на бочку.
// - Слоистая туманность над и под диском + полярные джеты на разгонах и дропах.

const float RIN = 2.85;      // внутренний край диска (ISCO), в радиусах горизонта
const float ROUT = 11.8;
const float DIST_BASE = 22.5; // ближе к горизонту + более широкий объектив -> мощная орбитальная 3D-перспектива
const float FOCAL = 1.18;
const int STEPS = 76;

vec3 diskSaturation(vec3 color) {
    if (saturation == 1.0) return color;

    // Сохраняем яркость диска и ограничиваем усиление до неотрицательных RGB.
    float luminance = dot(color, vec3(0.2126, 0.7152, 0.0722));
    float darkest = min(color.r, min(color.g, color.b));
    float maxSaturation = luminance / max(luminance - darkest, 1e-6);
    return mix(vec3(luminance), color, min(saturation, maxSaturation));
}

float smoothSpec(float band, float age) {
    float b = clamp(band, 0.02, 0.96);
    return 0.50 * spectrumAt(b, age)
         + 0.32 * spectrumAt(b, age + 0.08)
         + 0.18 * spectrumAt(b, age + 0.18);
}

// Спиральные волокна аккреционного диска (вызывается ВНЕ цикла трассировки — до 2 раз на пиксель).
vec3 diskLight(vec3 hit, vec3 vel, float t) {
    vec2 xz = hit.xz;
    float rd = length(xz);
    float x = clamp((rd - RIN) / (ROUT - RIN), 0.0, 1.0);  // 0 — у горизонта, 1 — внешний край
    float omega = 0.52 * pow(RIN / rd, 1.35);
    vec2 q = rot(-t * omega) * xz;
    float ang = atan(q.y, q.x);

    // Скрученные логарифмические спирали плазмы (настоящие волокна, а не изотропные пятна).
    float logR = log(max(rd / RIN, 1.0));
    float sp1 = ang * 2.0 + logR * 5.2 - t * 0.18;
    float sp2 = ang * 3.0 - logR * 7.8 + t * 0.12;
    float filA = fbm(vec2(rd * 1.45, sin(sp1) * 1.15) + vec2(cos(sp1) * 0.85, -t * 0.08));
    float filB = noise(vec2(rd * 3.4 + filA * 1.2, sin(sp2) * 1.4 + cos(sp2) * 1.4));
    float rings = 0.55 + 0.45 * sin(logR * 18.0 + filA * 4.5 - t * 0.6);
    float filaments = clamp(filA * 0.72 + filB * 0.35, 0.0, 1.2) * (0.65 + 0.45 * rings);

    // Тёмные пылевые прослойки ближе к внешнему краю диска для объёма и контраста.
    float dustLane = smoothstep(0.25, 0.78, fbm(vec2(rd * 0.9 - t * 0.05, ang * 1.5 + logR * 3.2)));
    float density = mix(filaments, filaments * (0.35 + 0.75 * dustLane), smoothstep(0.22, 0.85, x));

    // Музыкальность диска: от центра наружу — бас -> середина -> верха,
    // с более медленным проходом спектра по радиусу (до 3.8 с истории).
    float specBand = clamp(x * 0.85 + 0.08 * abs(sin(ang)), 0.02, 0.96);
    float s = smoothSpec(specBand, x * 3.6);
    float innerPulse = exp(-x * 4.8) * (0.28 * uBass + 0.42 * uKick);
    float melRibbon = uMelody * smoothstep(0.18, 0.50, uPitchConf)
                    * exp(-pow((x - mix(0.13, 0.49, uPitch)) * 6.5, 2.0)) * 0.55;

    float edges = smoothstep(0.0, 0.08, x) * (1.0 - smoothstep(0.62, 1.0, x));
    float bright = (0.14 + 0.88 * pow(s, 1.25) + innerPulse + melRibbon) * (0.36 + 1.05 * density) * edges;

    // Богатая цветовая палитра от горячего внутреннего кольца к прохладному внешнему краю.
    vec3 innerCol = mix(pal(uChordHue + 0.04), vec3(1.0, 0.95, 0.86), 0.55);
    vec3 midCol   = pal(uChordHue + 0.18 + x * 0.34);
    vec3 outerCol = mix(pal(uChordHue + 0.54), palDark(), 0.32);
    vec3 tint = mix(innerCol, midCol, smoothstep(0.0, 0.38, x));
    tint = mix(tint, outerCol, smoothstep(0.42, 0.95, x));
    vec3 col = tint * bright;

    // Удары (uDrops): вытянутые по орбите горячие плазменные дуги, падающие по спирали.
    for (int i = 0; i < DROPS; i++) {
        vec4 d = uDrops[i];
        if (d.w < 0.5 || d.y > 2.6) continue;
        float k = clamp(d.y / 2.6, 0.0, 1.0);
        float travel = k * 0.56;
        float rb = mix(ROUT * 0.86, RIN * 1.06, travel * travel);
        float ab = hash12(vec2(d.x, 6.1)) * TAU + d.y * 0.68 * RIN / rb + t * 0.52 * pow(RIN / rb, 1.35);
        float dr = (rd - rb) / (0.26 + 0.22 * d.z);
        float da = mod(atan(xz.y, xz.x) - ab + PI, TAU) - PI;
        float arc = (da * rb) / (1.15 + 1.4 * d.z);
        float envelope = smoothstep(0.0, 0.08, d.y) * (1.0 - smoothstep(0.55, 1.0, k));
        float flare = exp(-(dr * dr + arc * arc)) * d.z * (1.0 - k * 0.55) * envelope;
        col += mix(pal(uChordHue + uDropBands[i] * 0.45), vec3(1.0, 0.96, 0.9), 0.48) * flare * 0.95;
    }

    // Сдержанный релятивистский Доплер: налетающая сторона ярче и холоднее, без выжигания в белый.
    vec3 orbit = normalize(vec3(-xz.y, 0.0, xz.x));
    float beta = sqrt(0.45 / rd);
    float g = clamp(1.0 + beta * dot(orbit, -normalize(vel)), 0.52, 1.48);
    float doppler = pow(g, 1.85) * sqrt(max(1.0 - 1.0 / rd, 0.05));
    col *= doppler;
    vec3 shiftTint = g > 1.0
        ? mix(vec3(1.0), vec3(0.84, 0.94, 1.18), clamp((g - 1.0) * 1.4, 0.0, 0.75))
        : mix(vec3(1.0), vec3(1.16, 0.82, 0.68), clamp((1.0 - g) * 1.4, 0.0, 0.65));
    return col * shiftTint;
}

// Перерисованная объёмная туманность диска: слоистые спиральные облака газа и пыли.
vec3 diskNebulaSample(vec3 pos, float rd, float t, out float alpha) {
    float x = clamp((rd - RIN * 0.85) / (ROUT * 1.15 - RIN * 0.85), 0.0, 1.0);
    // Корона чуть пухлее на средних и внешних орбитах, мягко тает по вертикали.
    float thickness = 0.24 + 0.14 * rd * (0.45 + 0.55 * x);
    float vert = exp(-pow(pos.y / thickness, 2.0));
    float radial = smoothstep(0.0, 0.18, x) * (1.0 - smoothstep(0.58, 1.0, x));
    if (vert * radial < 0.015) {
        alpha = 0.0;
        return vec3(0.0);
    }

    float twist = -t * 0.34 * pow(RIN / max(rd, RIN), 1.15) + log(max(rd / RIN, 1.0)) * 2.2;
    vec2 q = rot(twist) * pos.xz;
    float wisp1 = noise(q * 0.42 + vec2(pos.y * 0.9, -t * 0.08));
    float wisp2 = noise(q * 1.05 - vec2(pos.y * 1.7, t * 0.12));
    float clouds = smoothstep(0.24, 0.88, wisp1 * 0.65 + wisp2 * 0.35);

    // Плотность дымки: тонкая шёлковая вуаль, мягко тающая до нуля до границ пояса.
    float softEdge = smoothstep(2.55, 1.75, abs(pos.y)) * (1.0 - smoothstep(0.48, 0.96, x));
    float dens = vert * radial * softEdge * (0.14 + 0.92 * clouds * clouds);
    alpha = dens;

    // Тёплая плазма ближе к центру и плоскости, более глубокая цветная туманность выше и снаружи.
    float s = smoothSpec(clamp(x * 0.9, 0.05, 0.95), x * 3.0);
    vec3 coreCol = mix(pal(uChordHue + 0.08), vec3(1.0, 0.92, 0.84), 0.38);
    vec3 rimCol  = mix(pal(uChordHue + 0.44), palBright(), 0.30);
    float rimMix = clamp(x * 0.75 + abs(pos.y) / (thickness * 2.2), 0.0, 1.0);
    vec3 col = mix(coreCol, rimCol, rimMix) * (0.28 + 0.75 * s + 0.25 * uEnergy);
    return col * dens;
}

// Живой глубокий космос: 3D-лента галактической туманности + пылевые провалы + 3 слоя звёзд.
// При облёте камеры искажается вокруг чёрной дыры, образуя гравитационные дуги и кольца Эйнштейна.
vec3 cosmicSky(vec3 dir, float t) {
    // Наклонная галактическая плоскость (диагональная полоса Млечного Пути за чёрной дырой).
    vec3 gDir = dir;
    gDir.yz = rot(0.52) * gDir.yz;
    gDir.xz = rot(0.35) * gDir.xz;
    float band = exp(-abs(gDir.y) * 4.4);

    vec2 sph = vec2(atan(gDir.x, gDir.z), asin(clamp(gDir.y, -1.0, 1.0)));

    // Объёмная галактическая туманность с тёмными пылевыми прожилками.
    float n1 = fbm(sph * vec2(2.0, 3.2) + vec2(t * 0.008, 1.4));
    float n2 = fbm(sph * vec2(4.2, 6.0) + vec2(n1 * 1.4, -t * 0.010));
    float dustRift = smoothstep(0.36, 0.72, fbm(sph * vec2(3.6, 7.5) + vec2(5.1, -2.3)));

    vec3 deepBg = palDark() * 0.032;
    vec3 nebA = mix(palDark(), pal(uChordHue + 0.14), 0.62);
    vec3 nebB = mix(palDark(), pal(uChordHue + 0.56), 0.58);
    vec3 nebula = (nebA * smoothstep(0.28, 0.85, n1) * 0.72 + nebB * smoothstep(0.35, 0.88, n2) * 0.65)
                * band * (1.0 - 0.58 * dustRift) * (0.12 + 0.08 * uEnergy + 0.06 * uBass);
    // Мягкие далёкие газовые облака вне главной полосы.
    nebula += nebB * smoothstep(0.50, 0.90, n2) * 0.045 * (0.7 + 0.4 * uLevel);

    // 3 слоя звёзд разной глубины и яркости с тонким мерцанием от верхов.
    vec3 starCol = vec3(0.0);
    for (int j = 0; j < 3; j++) {
        float fl = float(j);
        float scale = 75.0 + 70.0 * fl;
        vec2 scUv = sph * scale;
        vec2 cid = floor(scUv);
        vec2 f = fract(scUv);
        float rnd = hash12(cid + fl * 29.7);
        float thresh = 0.986 - 0.016 * fl - 0.010 * band;
        if (rnd < thresh) continue;

        vec2 center = 0.18 + 0.64 * vec2(hash12(cid + 3.1 + fl), hash12(cid + 8.7 + fl));
        float d = length(f - center);
        float mag = pow(hash12(cid + 13.3 + fl), 5.0);
        float size = (0.055 + 0.065 * mag) * (1.0 - 0.18 * fl);
        float tw = 0.68 + 0.32 * sin(t * (1.6 + 2.8 * hash12(cid + 6.4)) + rnd * TAU);
        float bright = (0.18 + 1.35 * mag) * (1.0 - 0.30 * fl) * tw * (0.85 + 0.25 * uHigh);
        vec3 tint = mix(vec3(1.0, 0.88, 0.74), vec3(0.76, 0.88, 1.0), hash12(cid + 1.9));
        tint = mix(tint, pal(uChordHue + hash12(cid + 4.4) * 0.5), 0.22);
        starCol += tint * bright * exp(-(d * d) / (size * size));
    }

    return deepBg + nebula + starCol;
}

vec3 render(vec2 uv) {
    vec2 p = aspectPos(uv);
    float t = uSceneTime;
    float diskTime = t * 0.32;
    float dAmt = clamp(drift, 0.0, 2.0);
    // Камера идёт по орбите в реальном времени, независимо от музыки и скорости диска.
    float orbitT = uTime * 0.038 * dAmt;

    // Плавный наклонный 3D-облёт: очень медленное движение по азимуту (yaw),
    // плавнейший цикл смены высоты (сверху через плоскость диска вниз и обратно)
    // и еле заметный орбитальный наклон горизонта.
    float yaw = orbitT * 0.85;
    float elevWave = sin(orbitT * 0.58 + 0.45) * 0.42 + sin(orbitT * 0.24 - 0.9) * 0.10;
    float elev = clamp(tilt + elevWave * min(dAmt, 1.25), -0.64, 0.72);
    float roll = (0.11 * cos(orbitT * 0.58 + 0.45) + 0.04 * sin(orbitT * 0.31)) * min(dAmt, 1.25);

    // Дистанция меняется только по плавной эллиптической орбите.
    float dist = DIST_BASE + 2.6 * cos(orbitT * 0.46 - 0.4) * min(dAmt, 1.2);

    vec3 ro = dist * vec3(sin(yaw) * cos(elev), sin(elev), -cos(yaw) * cos(elev));
    // Оптическая ось камеры всегда проходит через центр чёрной дыры.
    vec3 fwd = normalize(-ro);
    vec3 worldUp = vec3(0.0, 1.0, 0.0);
    vec3 right = normalize(cross(worldUp, fwd));
    vec3 up = cross(fwd, right);

    // Плавный невесомый крен камеры.
    vec2 pr = rot(roll) * p;
    vec3 dir = normalize(fwd * FOCAL + right * pr.x + up * pr.y);

    vec3 pos = ro, vel = dir;
    float h2 = dot(cross(pos, vel), cross(pos, vel));
    vec3 col = vec3(0.0);
    vec3 diskCol = vec3(0.0);
    float transmit = 1.0;
    float jitter = hash12(gl_FragCoord.xy + fract(uTime) * 37.0);
    bool escaped = false;
    float minR = 1e5;

    // Сохраняем до 2 пересечений диска — красим их ПОСЛЕ цикла трассировки!
    int hitCount = 0;
    vec3 hit1 = vec3(0.0), vel1 = vec3(0.0);
    float tr1 = 0.0;
    vec3 hit2 = vec3(0.0), vel2 = vec3(0.0);
    float tr2 = 0.0;

    float jetStr = clamp(uDrop * 1.15 + uBuild * 0.38 + uEnergy * 0.14, 0.0, 1.5);

    for (int i = 0; i < STEPS; i++) {
        float r2 = dot(pos, pos);
        float r = sqrt(r2);
        minR = min(minR, r);

        // Плавный адаптивный шаг: точный у горизонта и диска, быстрый в пустом космосе.
        float farMix = smoothstep(ROUT - 0.5, ROUT + 4.5, r);
        float dt = mix(clamp(0.085 * r, 0.038, 1.1), clamp(0.24 * r, 0.45, 3.0), farMix);
        if (i == 0) dt *= 0.5 + jitter;

        // Ускорение Шварцшильда без дорогого pow(r, 5.0).
        float invR5 = 1.0 / (r2 * r2 * r);
        vel += (-1.5 * h2 * invR5 * dt) * pos;
        vec3 next = pos + vel * dt;

        // Фиксируем пересечение плоскости аккреционного диска (y = 0).
        if (pos.y * next.y < 0.0 && hitCount < 2) {
            vec3 hit = mix(pos, next, pos.y / (pos.y - next.y));
            float rd = length(hit.xz);
            if (rd > RIN && rd < ROUT) {
                if (hitCount == 0) {
                    hit1 = hit; vel1 = vel; tr1 = transmit;
                    hitCount = 1;
                } else {
                    hit2 = hit; vel2 = vel; tr2 = transmit;
                    hitCount = 2;
                }
                // Плавная оптическая плотность диска: к краям растворяется в дымке без жёсткой кромки.
                float hx = (rd - RIN) / (ROUT - RIN);
                float diskOpacity = 0.72 * smoothstep(0.0, 0.14, hx) * (1.0 - smoothstep(0.45, 1.0, hx));
                transmit *= (1.0 - diskOpacity);
            }
        }

        // Объёмная туманность диска — проверяем только внутри пояса около диска!
        if (haze > 0.01 && abs(next.y) < 2.6 && r < ROUT * 1.18) {
            float rd = length(next.xz);
            if (rd > RIN * 0.82 && rd < ROUT * 1.15) {
                float dens;
                vec3 nebCol = diskNebulaSample(next, rd, diskTime, dens);
                if (dens > 0.001) {
                    diskCol += transmit * nebCol * (dt * 0.11 * haze * glow);
                    transmit *= exp(-dens * dt * 0.075 * haze);
                }
            }
        }

        // Релятивистские полярные джеты — проверяем только в узком цилиндре вокруг оси Y!
        if (jetStr > 0.02 && abs(next.y) > 1.3 && abs(next.y) < 18.0) {
            float axis = length(next.xz);
            float width = 0.22 + 0.075 * abs(next.y);
            if (axis < width * 3.5) {
                float spiral = 0.72 + 0.28 * sin(atan(next.z, next.x) * 2.0 + abs(next.y) * 1.8 - t * 3.2);
                float beam = exp(-pow(axis / width, 2.0))
                           * smoothstep(1.3, 2.8, abs(next.y))
                           * exp(-abs(next.y) / 13.0) * spiral;
                vec3 jetCol = mix(pal(uChordHue + 0.56), vec3(0.84, 0.93, 1.0), 0.52);
                col += transmit * jetCol * beam * dt * jetStr * 0.48 * glow;
            }
        }

        pos = next;
        float nr2 = dot(pos, pos);
        if (nr2 < 1.0) break;  // за горизонтом событий
        if (nr2 > dist * dist * 2.2 && dot(pos, vel) > 0.0) {
            escaped = true;
            break;
        }
    }

    // Окрашиваем пересечения аккреционного диска вне цикла трассировки!
    if (hitCount >= 1) diskCol += tr1 * diskLight(hit1, vel1, diskTime) * glow;
    if (hitCount >= 2) diskCol += tr2 * diskLight(hit2, vel2, diskTime) * glow;
    col += diskSaturation(diskCol);

    // Звёзды и галактическая туманность (уже искривлённые гравитацией чёрной дыры!).
    if (escaped) {
        col += transmit * cosmicSky(normalize(vel), t);
    }

    // Тонкое фотонное кольцо прямо на краю тени (сфера фотонов r ≈ 1.50):
    // перекрывается передним диском через transmit, поёт на вокале и вспыхивает на бочку.
    if (escaped) {
        float photon = exp(-pow((minR - 1.48) / 0.09, 2.0));
        float melSing = uMelody * smoothstep(0.16, 0.48, uPitchConf);
        vec3 ringCol = mix(pal(uChordHue + 0.08 + uPitch * 0.25), vec3(1.0, 0.96, 0.88), 0.55);
        float ringPower = 0.26 + 0.58 * melSing + 0.65 * uKick + 0.40 * uDrop;
        col += ringCol * photon * ringPower * glow * transmit;
    }

    // Редкие медленные пылинки на ближних орбитах (два слоя глубины с мягким параллаксом):
    // дают спокойное ощущение присутствия на орбите без суеты.
    if (dAmt > 0.02) {
        for (int pl = 0; pl < 2; pl++) {
            float fl = float(pl);
            float parSpeed = mix(0.85, 0.42, fl);
            vec2 parUv = pr + vec2(-yaw * parSpeed, elev * parSpeed * 1.15);
            float sc = mix(8.0, 15.0, fl);
            vec2 g = parUv * sc + vec2(fl * 7.3, -fl * 4.1);
            vec2 cid = floor(g);
            float rnd = hash12(cid + fl * 53.1);
            if (rnd > mix(0.962, 0.976, fl)) {
                vec2 ctr = 0.22 + 0.56 * vec2(hash12(cid + 2.7), hash12(cid + 9.1));
                float d = length(fract(g) - ctr);
                float rad = mix(0.052, 0.028, fl) * (0.7 + 0.6 * hash12(cid + 5.9));
                float mote = exp(-(d * d) / (rad * rad));
                float tw = 0.70 + 0.30 * sin(t * 1.5 + rnd * TAU);
                vec3 mCol = mix(pal(uChordHue + 0.15 + rnd * 0.4), vec3(1.0, 0.94, 0.86), 0.55);
                col += mCol * mote * tw * mix(0.11, 0.18, fl) * min(dAmt, 1.2) * (0.78 + 0.30 * uHigh);
            }
        }
    }

    return col;
}
