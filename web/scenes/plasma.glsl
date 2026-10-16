// title: Плазма
// palette: Радуга
// bloom: 0.45
// threshold: 0.6
// exposure: 0.9
// param: pulse = 1.0 [0, 1] Пульсация auto=punch:0.2..1
// param: flash = 1.0 [0, 1] Вспышки на бочку
// param: speed = 1.0 [0, 3] Скорость
//
// Жидкие разводы из вложенного шума (domain warping). Светятся только
// «жилы» — гребни шума, а между ними темно. Каждая жила окрашена своей
// частотной полосой и разгорается, когда эта полоса звучит; удар бочки
// подсвечивает самые яркие гребни. При pulse = 0 жилы горят ровно.

vec3 render(vec2 uv) {
    vec2 p = aspectPos(uv) * (1.7 - 0.3 * uBass * pulse);
    float t = uMusicTime * 0.2 * speed;

    vec2 w1 = vec2(fbm(p + vec2(0.0, t)), fbm(p + vec2(5.2, 1.3) - t));
    vec2 w2 = vec2(fbm(p + 3.0 * w1 + vec2(1.7, 9.2) + 0.15 * t),
                   fbm(p + 3.0 * w1 + vec2(8.3, 2.8) - 0.12 * t));
    float f = fbm(p + 3.5 * w2);

    float band = clamp((length(w2) - 0.3) * 1.4, 0.0, 1.0);  // какая полоса спектра управляет этой областью
    float energy = spectrum(band);
    vec3 hue = pal(band * 0.7 + uMusicTime * 0.03);

    float veins = smoothstep(0.45, 0.8, f);  // тёмные провалы между жилами
    float glow = mix(0.45, 0.04 + 1.2 * energy * energy * energy, pulse);
    vec3 col = hue * veins * glow;
    col += hue * pow(veins, 4.0) * 0.6 * mix(0.6, uLevel, pulse);

    float ridge = pow(clamp(f, 0.0, 1.0), 6.0);
    col += vec3(1.0, 0.9, 0.8) * ridge * uKick * 2.0 * flash;

    // Лёгкая инерция: смешиваем с прошлым кадром, чтобы пульсация была мягче.
    return mix(col, texture(uPrev, uv).rgb, perFrame(0.3));
}
