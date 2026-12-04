// title: Изображение
// palette: Перламутр
// bloom: 0.35
// threshold: 0.92
// exposure: 1.0
// exact: 1
// param: accents = 0.8 [0, 1.5] Живые акценты auto=punch:0.4..1.2
// param: rays = 0.75 [0, 1.5] Лучи света auto=energy:0.4..1.2
// param: atmosphere = 0.75 [0, 1.5] Пылинки и боке auto=density:0.3..1.1
// param: contours = 0.35 [0, 1.0] Отсвет контуров
// param: motion = 0.45 [0, 1.0] Дыхание кадра auto=energy:0.2..0.7
// param: mood = 0.25 [0, 1.0] Приглушение фона
//
// Кинематографичный живой постер: цвета художника сохраняются (exact: 1),
// а музыка оживляет свет и воздух вокруг картинки.
// - Живые акценты: найденные цвета картинки мягко загораются с подсветкой
//   изнутри, откликаясь на удары и свои полосы спектра.
// - Лучи света: объёмные лучи (god-rays) и плёночное гало вытекают прямо из
//   светлых участков самой картинки (огней, неба, бликов) и дышат под бочку.
// - Пылинки и боке: три слоя мягких световых частиц в воздухе в цветах постера
//   и деликатный анаморфный засвет (light leak) у края кадра на сильные удары.
// - В режиме «Показать целиком» поля заполняются мягким размытым свечением
//   самой картинки, а не пустым чёрным.

uniform sampler2D uImage, uOldImage;
uniform float uImageAspect, uOldImageAspect, uImageMix, uImageReady;
#define SPOTS 5
uniform vec3 uSpotColors[SPOTS], uOldSpotColors[SPOTS];
uniform float uSpotHues[SPOTS], uOldSpotHues[SPOTS];
uniform float uSpotStrengths[SPOTS], uOldSpotStrengths[SPOTS];
uniform float uSpotBands[SPOTS], uOldSpotBands[SPOTS];
uniform float imageFit;
uniform vec2 imageFocus;

const vec3 EMPTY = vec3(0.012, 0.014, 0.020);

float lumaOf(vec3 c) { return dot(c, vec3(0.2126, 0.7152, 0.0722)); }

// Сложение света «экраном»: мягко высветляет, не пережигая цвета в кислоту.
vec3 screenBlend(vec3 base, vec3 light) {
    return 1.0 - (1.0 - clamp(base, 0.0, 1.0)) * (1.0 - clamp(light, 0.0, 1.0));
}

// Координаты на картинке; z = 1 внутри кадра, 0 — на полях (в режиме «целиком»).
vec3 imageCoord(vec2 uv, float ratio) {
    vec2 scale = imageFit < 0.5
        ? vec2(min(1.0, aspect() / ratio), min(1.0, ratio / aspect()))
        : vec2(max(1.0, aspect() / ratio), max(1.0, ratio / aspect()));
    vec2 q = uv * scale + (1.0 - scale) * (imageFit < 0.5 ? imageFocus : vec2(0.5));
    float inside = step(0.0, q.x) * step(q.x, 1.0) * step(0.0, q.y) * step(q.y, 1.0);
    return vec3(q, inside);
}

// Заполнение полей в режиме «Показать целиком»: глубокий размытый свет самой картинки.
vec3 ambientBackdrop(sampler2D tex, vec2 uv, float ratio) {
    vec2 coverScale = vec2(min(1.0, aspect() / ratio), min(1.0, ratio / aspect()));
    vec2 q = clamp(uv * coverScale + (1.0 - coverScale) * 0.5, vec2(0.02), vec2(0.98));
    vec3 blur = textureLod(tex, q, 6.2).rgb * 0.55 + textureLod(tex, q, 7.5).rgb * 0.45;
    float edgeFade = 1.0 - 0.35 * length((uv - 0.5) * 1.4);
    return blur * (0.28 + 0.14 * uLevel + 0.12 * uKick) * clamp(edgeFade, 0.4, 1.0);
}

vec3 rgb2hsv(vec3 c) {
    float mx = max(c.r, max(c.g, c.b)), mn = min(c.r, min(c.g, c.b)), d = mx - mn;
    float h = 0.0;
    if (d > 1e-5) {
        h = mx == c.r ? (c.g - c.b) / d : mx == c.g ? 2.0 + (c.b - c.r) / d : 4.0 + (c.r - c.g) / d;
        h = fract(h / 6.0);
    }
    return vec3(h, mx > 0.0 ? d / mx : 0.0, mx);
}

vec3 spotFeature(vec3 c) {
    vec3 x = rgb2hsv(c);
    return vec3(cos(x.x * TAU) * x.y, sin(x.x * TAU) * x.y, x.z * 0.8);
}

float spotMask(vec3 c, vec3 spot, float soft) {
    float d = length(spotFeature(c) - spotFeature(spot));
    vec3 x = rgb2hsv(c);
    return (1.0 - smoothstep(0.10 - 0.04 * soft, 0.44 + 0.16 * soft, d))
         * smoothstep(0.14, 0.36, x.y) * smoothstep(0.08, 0.24, x.z);
}

float bandAt(float band, float age) {
    return (spectrumAt(band - 0.04, age) + spectrumAt(band, age) + spectrumAt(band + 0.04, age)) / 3.0;
}

float spotEnergy(int k, float band, float found) {
    // Сочетание отклика на свою полосу спектра и ритмического перебора на ударах.
    float now = bandAt(band, 0.0);
    float usual = (bandAt(band, 0.5) + bandAt(band, 1.0) + bandAt(band, 1.5)) / 3.0;
    float rise = max(now - bandAt(band, 0.22), 0.0);
    float spec = clamp(smoothstep(0.03, 0.24, now - usual) + 2.2 * rise, 0.0, 1.3);

    float hit = 0.0;
    if (found > 0.5) {
        for (int i = 0; i < DROPS; i++) {
            vec4 d = uDrops[i];
            if (d.w < 0.5 || d.y > 2.2) continue;
            float cycle = floor(d.x / found);
            float shift = floor(hash12(vec2(cycle, 5.3)) * found);
            int pick = int(mod(mod(d.x, found) + shift, found));
            if (pick == k) hit = max(hit, exp(-d.y * 2.0) * (0.45 + 0.85 * d.z));
        }
    }
    return max(spec * 0.75, hit);
}

// Объёмные световые лучи (crepuscular rays), вытекающие из ярких точек самой картинки.
vec3 godRays(sampler2D tex, vec2 q, float t) {
    vec2 lightSrc = vec2(0.5 + 0.16 * sin(t * 0.23), 0.62 + 0.12 * cos(t * 0.19));
    vec2 delta = (q - lightSrc) * (1.0 / 14.0) * 0.48;
    float jitter = hash12(gl_FragCoord.xy + fract(uTime) * 41.0);
    vec2 cur = q - delta * jitter;
    vec3 sum = vec3(0.0);
    float weight = 1.0;
    for (int i = 0; i < 14; i++) {
        cur -= delta;
        if (cur.x < 0.0 || cur.x > 1.0 || cur.y < 0.0 || cur.y > 1.0) break;
        vec3 s = textureLod(tex, cur, 2.0).rgb;
        float l = lumaOf(s);
        float hi = smoothstep(0.62, 0.96, l);
        sum += s * hi * weight;
        weight *= 0.87;
    }
    return sum * 0.11;
}

// Плавающие пылинки и мягкое киношное боке в воздухе перед постером.
vec3 atmosphericDust(vec2 uv, vec3 colors[SPOTS], float strengths[SPOTS], float t) {
    vec2 p = aspectPos(uv);
    vec3 outCol = vec3(0.0);
    for (int layer = 0; layer < 3; layer++) {
        float fl = float(layer);
        float scale = mix(4.6, 12.0, fl / 2.0);
        vec2 drift = vec2(t * (0.04 + 0.022 * fl), -t * (0.068 + 0.036 * fl));
        vec2 g = p * scale + drift;
        vec2 id = floor(g);
        vec2 f = fract(g) - 0.5;
        float seed = hash12(id + fl * 37.1);
        if (seed < 0.76 + fl * 0.04) continue;

        float size = mix(0.18, 0.06, fl / 2.0) * (0.65 + 0.55 * hash12(id + 14.3));
        float maxOff = max(0.05, 0.44 - size * 1.25);
        vec2 pos = (vec2(hash12(id + 3.1 + fl), hash12(id + 9.7 + fl)) - 0.5) * 2.0 * maxOff * 0.75;
        pos += maxOff * 0.25 * vec2(sin(t * 0.8 + seed * 19.0), cos(t * 0.65 + seed * 13.0));
        float d = length(f - pos);

        // Ближний слой — мягкие расфокусированные кружки боке, дальний — тонкие искорки.
        float bokeh = fl < 0.5
            ? (1.0 - smoothstep(size * 0.5, size * 1.2, d)) * (0.55 + 0.45 * smoothstep(size * 0.3, size * 0.85, d))
            : exp(-(d * d) / (size * size));

        int pick = int(mod(floor(seed * 23.0), float(SPOTS)));
        vec3 tint = strengths[pick] > 0.01 ? mix(colors[pick], vec3(1.0, 0.96, 0.90), 0.42) : vec3(1.0, 0.95, 0.88);
        float pulse = 0.4 + 0.6 * (0.5 + 0.5 * sin(t * (1.3 + fl) + seed * 31.0));
        float react = 0.4 + 0.75 * (fl < 1.0 ? uBass : fl < 2.0 ? uMid : uHigh) + 0.35 * uKick;
        outCol += tint * bokeh * pulse * react * mix(0.10, 0.18, fl / 2.0);
    }
    return outCol;
}

vec3 processImage(sampler2D tex, float ratio, vec3 colors[SPOTS], float strengths[SPOTS], float bands[SPOTS], vec2 uv, float t) {
    vec3 q = imageCoord(uv, ratio);
    if (q.z < 0.5) {
        // Режим «Показать целиком»: мягкая атмосферная подложка и деликатная тень рамки.
        vec3 bg = ambientBackdrop(tex, uv, ratio);
        vec2 distOut = max(max(-q.xy, q.xy - 1.0), vec2(0.0));
        float shadow = smoothstep(0.0, 0.045, length(distOut));
        return bg * (0.55 + 0.45 * shadow);
    }

    // Микро-дисперсия объектива у краёв кадра на сильную бочку/дроп (центр всегда резкий!).
    vec2 fromCenter = q.xy - 0.5;
    float edgeDist = dot(fromCenter, fromCenter);
    float chroma = (uKick * 0.55 + uDrop * 0.9) * motion * 0.0055 * edgeDist;
    vec4 orig = texture(tex, q.xy);
    vec3 c = chroma > 0.0001
        ? vec3(texture(tex, q.xy + fromCenter * chroma).r, orig.g, texture(tex, q.xy - fromCenter * chroma).b)
        : orig.rgb;
    float luma = lumaOf(c);
    vec3 blurred = textureLod(tex, q.xy, 3.0).rgb * 0.5 + textureLod(tex, q.xy, 4.2).rgb * 0.5;

    // 1. Живые акцентные цвета: мягкая подсветка изнутри без агрессивной перекраски.
    float env = 0.0;
    vec3 haloGlow = vec3(0.0);
    float found = 0.0;
    for (int k = 0; k < SPOTS; k++) found += step(1e-4, strengths[k]);
    for (int k = 0; k < SPOTS; k++) {
        if (strengths[k] <= 0.0) continue;
        float e = spotEnergy(k, bands[k], found);
        float m = spotMask(c, colors[k], 0.0) * strengths[k];
        env = max(env, m * e);
        haloGlow += colors[k] * spotMask(blurred, colors[k], 1.0) * strengths[k] * e;
    }

    // Деликатное кино-приглушение спокойных участков, чтобы акценты и свет «пели».
    float lit = clamp(env * 1.35, 0.0, 1.0);
    float calmFade = mood * (1.0 - 0.85 * lit);
    vec3 col = mix(c, mix(vec3(luma), c, 0.55) * 0.84, calmFade);

    vec3 vivid = clamp(mix(vec3(luma), c, 1.0 + 0.42 * env), 0.0, 1.0);
    float peak = max(vivid.r, max(vivid.g, vivid.b));
    vivid *= min(1.0 + 0.36 * env, 1.0 / max(peak, 1e-3));
    col = mix(col, vivid, min(env * accents * 0.95, 1.0));
    col = screenBlend(col, haloGlow * accents * 0.28);

    // 2. Объёмные лучи света и плёночное гало из светлых мест самой картинки.
    if (rays > 0.01) {
        vec3 rayLight = godRays(tex, q.xy, t);
        vec3 soft = textureLod(tex, q.xy, 3.2).rgb;
        float bloomMask = smoothstep(0.62, 0.96, lumaOf(soft));
        float rayPulse = 0.30 + 0.55 * uEnergy + 0.60 * uKick + 0.50 * uDrop;
        col = screenBlend(col, rayLight * rays * rayPulse * 0.65);
        col = screenBlend(col, soft * bloomMask * rays * (0.18 + 0.55 * max(uKick, 0.5 * uOnset)) * 0.45);
    }

    // 3. Деликатный скользящий отсвет по контурам (без жёстких «радарных» кругов).
    if (contours > 0.01 && orig.a > 0.02) {
        float sweep = 0.0;
        for (int i = 0; i < DROPS; i++) {
            vec4 d = uDrops[i];
            if (d.w < 0.5 || d.y > 2.2) continue;
            float ang = hash12(vec2(d.x, 3.7)) * TAU;
            vec2 dir = vec2(cos(ang), sin(ang));
            float proj = dot(q.xy - 0.5, dir);
            float front = -0.75 + d.y * 0.95;
            sweep += exp(-pow((proj - front) / 0.14, 2.0)) * exp(-d.y * 1.4) * d.z;
        }
        vec3 edgeTint = mix(c / max(max(c.r, max(c.g, c.b)), 0.18), vec3(1.0, 0.97, 0.92), 0.28);
        col = screenBlend(col, edgeTint * orig.a * (0.08 * uHigh + sweep * 0.85) * contours);
    }

    return col;
}

vec3 render(vec2 uv) {
    if (uImageReady < 0.5) return EMPTY;
    float t = uSceneTime * 0.35;

    // Плавный кинематографичный проплыв (Ken Burns) + мягкое дыхание на бас и бочку.
    float zoom = motion * (0.035 + 0.02 * sin(t * 0.45) + 0.014 * uBass + 0.012 * uKick);
    vec2 pan = motion * 0.014 * vec2(sin(t * 0.32), cos(t * 0.27));
    vec2 iuv = 0.5 + (uv - 0.5) / (1.0 + zoom) + pan;

    vec3 col = processImage(uImage, uImageAspect, uSpotColors, uSpotStrengths, uSpotBands, iuv, t);
    if (uImageMix < 0.999) {
        vec3 oldCol = processImage(uOldImage, uOldImageAspect, uOldSpotColors, uOldSpotStrengths, uOldSpotBands, iuv, t);
        col = mix(oldCol, col, uImageMix);
    }

    // 4. Атмосфера перед кадром: пылинки/боке и мягкий анаморфный light leak на удары.
    if (atmosphere > 0.01) {
        vec3 dust = atmosphericDust(uv, uSpotColors, uSpotStrengths, t);
        col = screenBlend(col, dust * atmosphere);

        // Тёплый световой засвет с угла кадра в основном цвете картинки на бочку/дроп.
        vec3 leakTint = uSpotStrengths[0] > 0.01 ? mix(uSpotColors[0], vec3(1.0, 0.92, 0.82), 0.35) : vec3(1.0, 0.85, 0.72);
        vec2 corner = vec2(0.5 + 0.5 * sin(t * 0.18), 0.5 + 0.5 * cos(t * 0.14));
        float leak = exp(-length(uv - corner) * 2.3) * (0.14 * uBuild + 0.35 * uKick + 0.55 * uDrop);
        col = screenBlend(col, leakTint * leak * atmosphere * 0.55);
    }

    // Незаметная тёплая кинематографичная виньетка и микро-зерно плёнки.
    float vig = 1.0 - 0.18 * dot(uv - 0.5, uv - 0.5);
    float grain = (hash12(gl_FragCoord.xy + fract(uTime) * 73.0) - 0.5) * 0.014;
    return clamp(col * vig + grain, 0.0, 1.0);
}
