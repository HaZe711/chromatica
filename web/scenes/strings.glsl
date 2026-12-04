// title: Струны
// palette: Синтвейв
// palettes: Синтвейв, Неон, Полночь, Океан, Закат, Аврора, Гранат, Перламутр, Радуга
// bloom: 0.72
// threshold: 0.55
// exposure: 1.0
// param: count = 12 [6, 18] Число струн
// param: amp = 1.0 [0.3, 2.0] Амплитуда auto=energy:0.6..1.5
// param: trail = 0.88 [0.6, 0.96] Шлейф колебаний
// param: glow = 1.0 [0.3, 2.0] Яркость
// param: tilt = 0.15 [0, 0.5] Наклон арфы
//
// Светящаяся арфа-резонатор: натянутые струны, каждая слушает свою полосу
// мел-спектра — нижние басовые дрожат широко и глубоко, верхние искрятся
// быстрыми обертонами. Удары щиплют ближайшие к их диапазону струны, мелодия
// ведёт светящийся смычок-узел по высоте тона, а мягкий шлейф оставляет
// призрачный след колебаний в воздухе.

vec3 render(vec2 uv) {
    vec2 p = aspectPos(uv);
    float t = uTime;
    float mt = uSceneTime;

    // Лёгкий наклон всей арфы + мягкое дыхание камеры.
    vec2 q = rot(tilt * 0.55) * p;
    float spanX = aspect() * 0.48;
    float xn = clamp(q.x / spanX, -1.0, 1.0);  // -1..1 от левого края до правого
    float x01 = xn * 0.5 + 0.5;                 // 0..1 вдоль струны
    // На концах струна закреплена (амплитуда плавно падает в 0 у краёв).
    float pin = sin(x01 * PI);
    float pin2 = pin * pin;

    int nStrings = clamp(int(floor(count + 0.5)), 6, 18);
    vec3 col = vec3(0.0);

    // Тёплый атмосферный фон деки (еле дышит в цвете аккорда).
    vec3 bg = palDark() * (0.035 + 0.025 * exp(-abs(q.y) * 2.5));
    bg += pal(uChordHue + 0.1) * exp(-length(p) * 2.4) * (0.03 + 0.08 * uBass + 0.12 * uDrop);

    for (int i = 0; i < 18; i++) {
        if (i >= nStrings) break;
        float fi = float(i);
        float band = (fi + 0.5) / float(nStrings);  // 0 = бас (внизу), 1 = верха (наверху)
        float yBase = mix(-0.38, 0.38, band);

        // Сглаженная энергия своей полосы спектра.
        float s = 0.25 * spectrum(band - 0.03) + 0.5 * spectrum(band) + 0.25 * spectrum(band + 0.03);

        // Резонанс от ударов, попавших в диапазон этой струны.
        float pluck = 0.0;
        for (int k = 0; k < DROPS; k++) {
            vec4 d = uDrops[k];
            if (d.w < 0.5 || d.y > 1.3) continue;
            float targetBand = d.z > 0.85 ? 0.12 : uDropBands[k];
            float match = exp(-pow((band - targetBand) * 5.2, 2.0));
            pluck = max(pluck, match * exp(-d.y * 3.4) * d.z);
        }
        // Бочка дополнительно щиплет нижние басовые струны.
        float bassPluck = uKick * exp(-band * 4.5) * 0.85;
        // Мелодия мягко возбуждает струну на высоте вокала.
        float melMatch = uMelody * smoothstep(0.1, 0.45, uPitchConf) * exp(-pow((band - uPitch) * 6.5, 2.0));

        float energy = clamp(s * 1.15 + pluck * 0.9 + bassPluck + melMatch * 0.75 + uDrop * 0.5, 0.0, 2.0);

        // Настоящая стоячая волна струны: основная гармоника + 2-я и 3-я (верхние струны колеблются быстрее!).
        float freq = 14.0 + band * 34.0;
        float phase = fi * 1.7;
        float wave = sin(x01 * PI) * sin(t * freq + phase)
                   + 0.45 * sin(x01 * 2.0 * PI) * sin(t * freq * 1.52 + phase * 1.3)
                   + 0.22 * sin(x01 * 3.0 * PI) * sin(t * freq * 2.05 - phase);
        // Более тонкий прогиб от энергии + живая амплитуда, затухающая к креплениям.
        float disp = wave * pin * (0.008 + 0.052 * energy * energy * (1.15 - 0.45 * band)) * amp;
        float dy = abs(q.y - (yBase + disp));

        // Тонкая резкая струна + деликатный ореол (без засвета экрана).
        float thick = (0.0014 + 0.0012 * (1.0 - band)) * (1.0 + 0.45 * energy);
        float core = exp(-(dy * dy) / (thick * thick));
        float halo = exp(-dy * 68.0) * (0.07 + 0.16 * energy);

        vec3 strCol = pal(uChordHue + band * 0.78 + mt * 0.015);
        vec3 hotCol = mix(strCol, vec3(1.0, 0.97, 0.92), clamp(0.18 + 0.30 * energy, 0.0, 0.55));

        float maskX = smoothstep(1.04, 0.92, abs(xn));
        float bright = (0.20 + 0.72 * energy + 0.35 * melMatch) * glow * maskX;
        col += (hotCol * core * 0.95 + strCol * halo) * bright;
    }

    // Призрачный шлейф колебаний без пересвета: живая струна поверх, шлейф мягко тает.
    vec3 prev = texture(uPrev, uv).rgb * perFrame(trail);
    return max(bg, max(prev * 0.92, col));
}
