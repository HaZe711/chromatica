// title: Краски
// palette: Краски
// adapt: 0.6
// bloom: 0.2
// threshold: 0.85
// exposure: 1.0
// param: pulse = 0.5 [0, 1] Пульсация auto=punch:0.15..0.9
// param: speed = 1.0 [0, 3] Скорость auto=energy:0.4..1.8
// param: relief = 1.0 [0, 2] Рельеф
// param: gloss = 1.0 [0, 2] Блеск
// param: exact = 0 [0, 1] Точные цвета палитры
//
// Густая мокрая краска: несколько слоёв цвета перетекают друг в друга, как
// при заливке акрилом. Поверхность — рельеф из вложенного шума с бликами от
// света сверху слева. Музыка разгоняет течение, бас сдвигает слои, удар
// бочки на миг поднимает рельеф, а с pulse > 0 слои густеют и светятся
// изнутри по своим частотным полосам.

// Слои краски — шесть опорных цветов общей палитры (родная палитра сцены —
// «Краски»: ультрамарин, бирюза, белила, охра, кадмий, почти чёрный).
const int LAYERS = 6;

vec3 paintColor(float x) {
    float i = floor(x);
    float k = fract(x);
    vec3 a = uColors[int(mod(i, float(LAYERS)))];
    vec3 b = uColors[int(mod(i + 1.0, float(LAYERS)))];
    // Резкая граница слоя и тонкая светлая прожилка на ней — как ячейки при заливке.
    vec3 c = mix(a, b, smoothstep(0.82, 0.9, k));
    c = mix(c, vec3(0.97, 0.95, 0.9), smoothstep(0.83, 0.86, k) * (1.0 - smoothstep(0.86, 0.89, k)) * 0.5);
    return c;
}

// Высота краски: крупные наплывы плюс мелкая фактура мазков, вытянутая по течению.
float surface(vec2 p, vec2 warp) {
    float body = fbm(p + warp);
    vec2 stroke = rot(atan(warp.y - 1.75, warp.x - 1.75)) * (p + warp) * vec2(20.0, 4.0);
    return body + 0.008 * noise(stroke);
}

vec3 render(vec2 uv) {
    vec2 p = aspectPos(uv) * 1.3;
    float t = uSceneTime * 0.08;

    vec2 w1 = vec2(fbm(p + vec2(0.0, t)), fbm(p + vec2(5.2, 1.3) - t));
    vec2 w2 = vec2(fbm(p + 3.0 * w1 + vec2(1.7, 9.2) + 0.5 * t),
                   fbm(p + 3.0 * w1 + vec2(8.3, 2.8) - 0.4 * t));
    // Высота поверхности; для нормали сдвигаем точку, но берём то же искажение.
    float h = surface(p, 3.5 * w2);

    // Слои краски: номер слоя растёт с высотой и медленно сдвигается басом.
    float layer = h * 14.0 + length(w1) * 3.0 + uMusicTime * 0.05 + uBass * 0.4 * pulse;
    vec3 base = paintColor(layer);

    // Рельеф: наплывы плюс ступенька на краю каждого слоя — слой лежит поверх
    // предыдущего. Наклон берём производной по экрану, она учитывает и искажение.
    float height = h + 0.03 * (floor(layer) + smoothstep(0.8, 0.9, fract(layer)));
    float bump = relief * (1.0 + 1.5 * uKick * pulse) * 0.08 * uResolution.y;
    vec3 n = normalize(vec3(-dFdx(height) * bump, -dFdy(height) * bump, 1.0));

    // Пульсация: когда звучит «его» полоса спектра, слой густеет (насыщенность
    // растёт) и светится изнутри своим оттенком — так откликается и тёмный слой.
    // В режиме точных цветов цвет слоя не меняется — пульсирует только рельеф.
    float band = fract(floor(layer) / float(LAYERS) + 0.07);
    float e = pulse * spectrum(band) * (1.0 - exact);
    float luma = dot(base, vec3(0.299, 0.587, 0.114));
    base = max(mix(vec3(luma), base, 1.0 + 0.9 * e), 0.0);
    // Оттенок слоя на полной яркости; свечение — в толще слоя, не на кромке.
    vec3 hue = base / max(max(base.r, max(base.g, base.b)), 0.05);
    float k = fract(layer);
    float inside = smoothstep(0.0, 0.25, k) * (1.0 - smoothstep(0.65, 0.82, k));
    vec3 glow = hue * e * 0.45 * inside;

    vec3 light = normalize(vec3(-0.5, 0.6, 0.65));
    vec3 view = vec3(0.0, 0.0, 1.0);
    // В точном режиме свет почти не затемняет краску: рельеф читается, цвет остаётся.
    float lit = max(dot(n, light), 0.0);
    float diffuse = mix(0.35 + 0.65 * lit, 0.85 + 0.2 * lit, exact);
    float spec = pow(max(dot(reflect(-light, n), view), 0.0), 60.0) * 0.9 * gloss * mix(1.0, 0.6, exact);
    float sheen = pow(max(dot(reflect(-light, n), view), 0.0), 8.0) * 0.12 * gloss * (1.0 - exact);

    // Свечение не зависит от освещения: краска светится сама, рельеф его не гасит.
    return base * diffuse + glow + vec3(1.0, 0.97, 0.92) * (spec + sheen);
}
