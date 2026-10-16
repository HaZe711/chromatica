// title: Аврора
// palette: Аврора
// bloom: 0.7
// threshold: 0.4
// exposure: 1.0
// param: glow = 0.4 [0.1, 1.5] Яркость
// param: sway = 1.0 [0, 2.5] Колыхание auto=energy:0.4..1.6
// param: lake = 1.0 [0, 1] Отражение в озере
//
// Северное сияние над озером: три слоя занавесей колышутся в разной глубине.
// Каждый участок занавеси слушает свою частотную полосу и поднимается вверх,
// когда она звучит; удар бочки вспыхивает по нижней кромке. Внизу — гладь
// воды, которая отражает прошлый кадр с лёгкой рябью.

const float HORIZON = -0.22;

// Свет занавеси в точке; above — высота над её нижней кромкой.
float curtain(vec2 p, float layer, float t, out float band, out float above) {
    // Нижняя кромка занавеси волнуется по горизонтали.
    float edge = 0.05 + 0.2 * fbm(vec2(p.x * 0.9 + layer * 3.1, t * 0.25 + layer));
    // Полоса спектра «пилой» туда-обратно: без скачка с верхов на бас.
    band = abs(fract(p.x * 0.12 + 0.5 + layer * 0.21) * 2.0 - 1.0);
    // Вся занавесь светится от общей громкости, а спектр лишь модулирует её по ширине.
    float s = mix(uLevel * 0.7, spectrum(band), 0.45);
    float height = 0.05 + 0.22 * s + 0.03 * layer;

    float y = p.y - edge;
    above = max(y, 0.0);
    float rays = 0.25 + pow(fbm(vec2(p.x * 7.0 + layer * 11.0 + t * 0.35, t * 0.15)), 2.5) * 2.2;  // вертикальные складки
    float body = smoothstep(-0.01, 0.015, y) * exp(-max(y, 0.0) / height);
    float rim = exp(-abs(y) * 70.0) * (0.3 + 1.5 * uKick);  // яркая кромка снизу
    return (body * rays + rim * rays) * (0.2 + 1.0 * s);
}

vec3 sky(vec2 p) {
    float h = p.y - HORIZON;
    vec3 col = mix(pal(0.55) * 0.05, vec3(0.005, 0.008, 0.02), smoothstep(0.0, 0.6, h));
    // Звёзды мерцают на верхних частотах.
    vec2 cell = floor(p * 180.0);
    float star = step(0.996, hash12(cell));
    float twinkle = 0.5 + 0.5 * sin(uTime * 3.0 + hash12(cell + 7.0) * 40.0);
    col += vec3(0.8, 0.85, 1.0) * star * (0.3 + 0.7 * twinkle * (0.4 + uHigh)) * smoothstep(0.05, 0.25, h);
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

    float t = uMusicTime * 0.35 * sway;
    vec3 col = sky(p);
    for (int i = 0; i < 3; i++) {
        float layer = float(i);
        vec2 q = vec2(p.x + 0.2 * sin(t * 0.13 + layer * 2.0) * sway, p.y - HORIZON - 0.03 * layer);
        float band, above;
        float light = curtain(q, layer, t + layer * 5.0, band, above);
        // Цвет по высоте над кромкой, как у настоящего сияния: у кромки — первый
        // цвет палитры, выше — следующие (у «Авроры»: зелёный → бирюза → синий → фиолет).
        vec3 tint = pal(above * 1.8 + band * 0.06 + layer * 0.04 + uMusicTime * 0.006);
        col += tint * light * glow * (1.0 - 0.25 * layer);
    }
    // Мягкая инерция, чтобы занавеси «текли», а не дёргались.
    return mix(col, texture(uPrev, uv).rgb, perFrame(0.25));
}
