// title: Изображение
// palette: Перламутр
// bloom: 0.25
// threshold: 0.97
// exposure: 1.0
// exact: 1
// param: spot = 0.9 [0, 1.5] Акцентные цвета auto=punch:0.5..1.3
// param: random = 1 [0, 1] Случайный акцент
// param: range = 0.4 [0, 1] Диапазон акцентного цвета
// param: mute = 0 [0, 1] Общее приглушение
// param: calm = 0.3 [0, 1] Приглушение остального
// param: halo = 0.4 [0, 1.5] Сияние светлого auto=punch:0.2..0.9
// param: contours = 0.25 [0, 1] Волны по контурам
// param: breathe = 0.3 [0, 1] Дыхание кадра auto=energy:0.1..0.6
//
// Картинка из коллекции (вкладка «Экран») как живой постер: её не
// перекрашивают, а добавляют к ней свет — так замысел художника остаётся.
// Цвета выводятся точно, без киношной обработки экрана (exact: 1).
// - Акцентные цвета: при загрузке находятся до пяти заметных цветов
//   картинки (красный фон, жёлтый пояс, синие глаза), и у каждого
//   своя полоса спектра — тёмный слушает бас, светлый верха. Акцент
//   вспыхивает, когда звучит его полоса (особенно на резком её росте), и
//   светится за своими границами; в тишине гаснет почти до оригинала.
//   «Случайный акцент» = 1 (по умолчанию) — спектр не важен: каждый удар
//   зажигает другой акцентный цвет — то фон, то одежду, то глаза; вспышка
//   гаснет за секунду-полторы. Акценты идут в перемешанном порядке без
//   повторов, пока не переберутся все (промежуточные значения ползунка
//   смешивают с режимом по спектру).
// - Диапазон акцентного цвета: насколько далёкие оттенки считаются тем же
//   акцентом — от «только точный цвет» до «и все соседние оттенки».
// - Общее приглушение обесцвечивает и чуть затемняет всю картинку;
//   приглушение остального — всё, что не горит прямо сейчас (в том числе
//   другие акценты). Вспыхнувший акцент возвращает себе цвет: при обоих на
//   максимуме картинка серая, и цветом загорается только звучащее.
// - Сияние светлого: на ударах блики и огни мягко засвечиваются, как на
//   плёнке, и гаснут; в ровном звуке сияния нет.
// - Волны по контурам от ударов и медленное дыхание кадра.
// Весь добавочный свет ложится «экраном» и не выше белого, а яркость акцента
// растёт до предела без перекоса каналов — поэтому цвет не уезжает
// (оранжевый не превращается в лимонный).
// Коллекция, кадрирование и смена картинок — на вкладке «Экран» в пульте.

uniform sampler2D uImage, uOldImage;
uniform float uImageAspect, uOldImageAspect, uImageMix, uImageReady;
#define SPOTS 5
uniform vec3 uSpotColors[SPOTS], uOldSpotColors[SPOTS];
uniform float uSpotHues[SPOTS], uOldSpotHues[SPOTS];
uniform float uSpotStrengths[SPOTS], uOldSpotStrengths[SPOTS];
uniform float uSpotBands[SPOTS], uOldSpotBands[SPOTS];
uniform float imageFit;
uniform vec2 imageFocus;

const vec3 EMPTY = vec3(0.008, 0.01, 0.016);

// Где на картинке точка экрана; z = 0 — за краем кадра.
vec3 imageCoord(vec2 uv, float ratio) {
    vec2 scale = imageFit < 0.5
        ? vec2(min(1.0, aspect() / ratio), min(1.0, ratio / aspect()))
        : vec2(max(1.0, aspect() / ratio), max(1.0, ratio / aspect()));
    vec2 q = uv * scale + (1.0 - scale) * (imageFit < 0.5 ? imageFocus : vec2(0.5));
    float inside = step(0.0, q.x) * step(q.x, 1.0) * step(0.0, q.y) * step(q.y, 1.0);
    return vec3(q, inside);
}

vec3 hsv(vec3 c) {
    float mx = max(c.r, max(c.g, c.b)), mn = min(c.r, min(c.g, c.b)), d = mx - mn;
    float h = 0.0;
    if (d > 1e-5) {
        h = mx == c.r ? (c.g - c.b) / d : mx == c.g ? 2.0 + (c.b - c.r) / d : 4.0 + (c.r - c.g) / d;
        h = fract(h / 6.0);
    }
    return vec3(h, mx > 0.0 ? d / mx : 0.0, mx);
}

// Цвет в пространстве «оттенок × насыщенность × яркость» — то же, что
// spotFeature в image-scene.js: по нему акценты и находились.
vec3 spotFeature(vec3 c) {
    vec3 x = hsv(c);
    return vec3(cos(x.x * TAU) * x.y, sin(x.x * TAU) * x.y, x.z * 0.8);
}

// Насколько цвет принадлежит акценту (0..1): близок к нему по оттенку,
// насыщенности и яркости — насколько близок, задаёт «Диапазон». Тусклое и
// серое не принадлежит никому.
float spotMask(vec3 c, vec3 spot) {
    float d = length(spotFeature(c) - spotFeature(spot));
    vec3 x = hsv(c);
    float reach = 0.04 + 0.3 * range;
    return (1.0 - smoothstep(reach, reach * 1.8, d)) * smoothstep(0.2, 0.35, x.y) * smoothstep(0.1, 0.25, x.z);
}

// Сложение света «экраном»: ярче, но не выше белого.
vec3 screen(vec3 base, vec3 light) {
    return 1.0 - (1.0 - clamp(base, 0.0, 1.0)) * (1.0 - clamp(light, 0.0, 1.0));
}

vec2 waveOrigin(float seed) {
    return (vec2(hash12(vec2(seed, 1.7)), hash12(vec2(seed, 8.3))) - 0.5) * vec2(aspect() * 0.9, 0.9);
}

// Пульс акцента — относительный: спектр приходит уже выровненным по
// громкости, и почти любая полоса почти всегда «звучит», поэтому акцент горел
// бы постоянно. Он откликается на то, что полоса сейчас сильнее своего
// обычного уровня за последние две секунды, и на её резкий рост за четверть
// секунды. Ровный фон — акцент гаснет.
float bandAt(float band, float age) {
    return (spectrumAt(band - 0.04, age) + spectrumAt(band, age) + spectrumAt(band + 0.04, age)) / 3.0;
}

float pulse(float band) {
    float now = bandAt(band, 0.0);
    float usual = (bandAt(band, 0.5) + bandAt(band, 1.0) + bandAt(band, 1.5) + bandAt(band, 2.0)) * 0.25;
    float rise = max(now - bandAt(band, 0.25), 0.0);
    return clamp(smoothstep(0.03, 0.25, now - usual) + 2.5 * rise, 0.0, 1.5);
}

// Случайный режим: каждый удар выбирает акцент наугад; вспышка гаснет за
// секунду-полторы (бочка ярче прочих атак).
float randomPulse(int k, float found) {
    float e = 0.0;
    for (int i = 0; i < DROPS; i++) {
        vec4 d = uDrops[i];
        if (d.w < 0.5 || d.y > 2.0) continue;
        // Перемешанный обход: в каждом круге из found ударов — все акценты по разу.
        float cycle = floor(d.x / found);
        float shift = floor(hash12(vec2(cycle, 5.3)) * found);
        float stride = found > 2.5 && hash12(vec2(cycle, 8.1)) < 0.5 ? found - 1.0 : 1.0;
        int pick = int(mod(mod(d.x, found) * stride + shift, found));
        if (pick == k) e = max(e, exp(-d.y * 2.2) * (0.5 + 0.9 * d.z));
    }
    return e;
}

vec3 processImage(sampler2D tex, float ratio, vec3 colors[SPOTS], float hues[SPOTS], float strengths[SPOTS],
                  float bands[SPOTS], vec2 uv) {
    vec3 q = imageCoord(uv, ratio);
    if (q.z < 0.5) return EMPTY;
    vec4 original = texture(tex, q.xy);
    vec3 c = original.rgb;
    float luma = dot(c, vec3(0.2126, 0.7152, 0.0722));
    vec3 blurred = textureLod(tex, q.xy, 4.5).rgb;

    // Акценты: каждый насыщеннее и ярче, когда горит, и светится за своими
    // границами (по размытой копии картинки).
    float env = 0.0;
    vec3 glow = vec3(0.0);
    float found = 0.0;  // сколько акцентов нашлось (они идут с начала списка)
    for (int k = 0; k < SPOTS; k++) found += step(1e-4, strengths[k]);
    for (int k = 0; k < SPOTS; k++) {
        if (strengths[k] <= 0.0) continue;
        float e = mix(pulse(bands[k]), randomPulse(k, found), random);
        float m = spotMask(c, colors[k]) * strengths[k];
        env = max(env, m * e);
        glow += colors[k] * spotMask(blurred, colors[k]) * strengths[k] * e;
    }
    // Приглушение: общее — всей картинке, «остального» — всему, что сейчас не
    // горит; горящий акцент возвращает цвет.
    float lit = clamp(env * 1.5, 0.0, 1.0);
    float muted = max(mute, calm * (1.0 - lit));
    vec3 col = mix(c, vec3(luma) * 0.85, muted);
    vec3 vivid = clamp(mix(vec3(luma), c, 1.0 + 0.5 * env), 0.0, 1.0);
    float peak = max(vivid.r, max(vivid.g, vivid.b));
    vivid *= min(1.0 + 0.45 * env, 1.0 / max(peak, 1e-3));  // ярче, но без перекоса каналов
    col = mix(col, vivid, min(env * spot, 1.0));
    col = mix(col, c, lit * (1.0 - min(spot, 1.0)) * muted);  // при слабом «Акценте» цвет хотя бы возвращается
    col = screen(col, glow * spot * 0.35);

    // Сияние светлого: засветка с размытой копии, вспыхивает на ударах. Светится
    // только то, что светлее своего окружения (блики, огни), а не светлый фон.
    vec3 soft = textureLod(tex, q.xy, 3.5).rgb;
    float softLuma = dot(soft, vec3(0.2126, 0.7152, 0.0722));
    float around = dot(textureLod(tex, q.xy, 6.5).rgb, vec3(0.2126, 0.7152, 0.0722));
    float bright = smoothstep(0.5, 0.9, softLuma) * smoothstep(0.04, 0.2, softLuma - around);
    col = screen(col, soft * bright * halo * max(uKick, 0.6 * uOnset) * 0.6);

    // Волны по контурам от ударов.
    if (contours > 0.0) {
        float waves = 0.0;
        for (int i = 0; i < DROPS; i++) {
            vec4 d = uDrops[i];
            if (d.w < 0.5 || d.y > 2.5) continue;
            float r = length(aspectPos(uv) - waveOrigin(d.x));
            waves += exp(-pow((r - d.y * 0.55) / (0.02 + 0.03 * d.z), 2.0)) * exp(-d.y * 1.3) * d.z;
        }
        vec3 shine = c / max(max(c.r, max(c.g, c.b)), 0.15);
        col += shine * original.a * waves * contours * 2.0;
    }
    return col;
}

vec3 render(vec2 uv) {
    if (uImageReady < 0.5) return EMPTY;
    // Дыхание кадра: медленный проплыв (как у Кена Бёрнса) и лёгкий отклик на бас.
    float t = uSceneTime * 0.05;
    float zoom = breathe * (0.04 + 0.02 * sin(t * 1.3) + 0.012 * uBass);
    vec2 iuv = 0.5 + (uv - 0.5) / (1.0 + zoom) + breathe * 0.015 * vec2(sin(t), cos(t * 0.8));
    vec3 col = processImage(uImage, uImageAspect, uSpotColors, uSpotHues, uSpotStrengths, uSpotBands, iuv);
    if (uImageMix < 0.999) {
        col = mix(processImage(uOldImage, uOldImageAspect, uOldSpotColors, uOldSpotHues, uOldSpotStrengths, uOldSpotBands, iuv),
                  col, uImageMix);
    }
    return col;
}
