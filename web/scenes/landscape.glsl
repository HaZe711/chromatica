// title: Ландшафт
// palette: Синтвейв
// bloom: 0.7
// threshold: 0.55
// exposure: 1.0
// param: lines = 56 [16, 96] Число линий
// param: height = 1.0 [0.2, 2.5] Высота гор auto=energy:0.7..1.7
// param: sun = 1.0 [0, 1.5] Солнце
// param: grid = 0.6 [0, 1] Сетка на земле
//
// Полёт над спектром: каждая линия — спектр в какой-то момент последних
// ~3.5 секунд. Свежий спектр рождается у горизонта и едет на зрителя, бас
// посередине, верха по краям. Ближние линии закрывают дальние, как горы.

const float HORIZON = 0.08;
const float DEPTH = 3.5;     // секунд истории от горизонта до переднего края
const float NEAR = 0.58;     // насколько ниже горизонта передний край
const float PERSPECTIVE = 10.0;

vec3 skyAndSun(vec2 p) {
    float h = p.y - HORIZON;
    vec3 col = mix(pal(0.0) * 0.12, pal(0.4) * 0.015, smoothstep(0.0, 0.4, h));

    // Солнце: градиент, горизонтальные прорези снизу, ореол; дышит на бочку.
    vec2 c = vec2(0.0, HORIZON + 0.14);
    float radius = 0.17 * (1.0 + 0.04 * uKick);
    float d = length(p - c);
    float vertical = clamp((p.y - (c.y - radius)) / (2.0 * radius), 0.0, 1.0);
    vec3 sunColor = mix(pal(0.0), pal(5.0 / 6.0), vertical) * 0.55;
    float slit = 1.0;
    if (vertical < 0.55) {
        float stripes = fract((p.y - c.y) * 26.0 + uTime * 0.4);
        slit = step(mix(0.55, 0.0, vertical / 0.55), stripes);
    }
    float disc = smoothstep(radius + 0.002, radius - 0.002, d) * slit;
    col += sunColor * disc * sun * (0.7 + 0.4 * uLevel);
    col += pal(0.0) * exp(-max(d - radius, 0.0) * 12.0) * 0.15 * sun * (0.5 + uBass);
    return col;
}

vec3 render(vec2 uv) {
    vec2 p = aspectPos(uv);
    int count = int(lines);
    float phase = fract(uTime * float(count) / DEPTH);  // линии плывут на зрителя
    float px = 1.0 / uResolution.y;

    vec3 glow = vec3(0.0);
    bool covered = false;
    vec3 ground = vec3(0.0);
    for (int i = 0; i < 96; i++) {
        if (i >= count) break;
        float z = (float(i) + 1.0 - phase) / float(count);   // 0 — передний край, 1 — горизонт
        float scale = 1.0 / (1.0 + z * PERSPECTIVE);
        float base = HORIZON - NEAR * scale;
        float worldX = p.x / scale;                          // положение на «земле»
        float x = clamp(abs(worldX) * 0.75, 0.0, 1.0);        // бас по центру, верха по краям
        float age = DEPTH * (1.0 - z);                       // у горизонта — самый свежий спектр
        float s = spectrumAt(x, age);
        float y = base + height * 0.35 * scale * s * s * (1.0 - 0.6 * x);

        float d = p.y - y;
        float width = px * (1.0 + 1.5 * (1.0 - z));
        float fade = smoothstep(0.95, 0.4, z) * (1.0 - z * 0.5);  // дальние линии тают в дымке
        vec3 tint = pal(0.5 + z * 0.3 + s * 0.35 + uMusicTime * 0.01);
        glow += tint * exp(-abs(d) / width) * fade * (0.35 + 1.2 * s);

        if (d < 0.0) {  // пиксель ниже линии: его закрывает «гора» этой линии
            covered = true;
            // Продольные линии сетки на земле (в пикселях от ближайшей линии).
            float cell = abs(fract(worldX * 2.0 + 0.5) - 0.5) / (px / scale * 2.0);
            ground = pal(0.3) * 0.02 + pal(0.2) * grid * 0.35 * exp(-cell) * fade;
            break;
        }
    }
    vec3 col = covered ? ground : skyAndSun(p);
    return col + glow * (0.8 + 0.5 * uKick);
}
