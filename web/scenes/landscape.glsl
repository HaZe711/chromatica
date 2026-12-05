// title: Ландшафт
// palette: Синтвейв
// bloom: 0.7
// threshold: 0.55
// exposure: 1.0
// param: lines = 56 [16, 96] Число линий
// param: height = 1.0 [0.2, 2.5] Высота гор auto=energy:0.7..1.7
// param: sun = 1.0 [0, 1.5] Солнце
// param: grid = 0.6 [0, 1] Сетка на земле
// param: outline = 0.0 [0, 1] Обводка
//
// Каждый срез каньона хранит момент из последних 3.5 секунд музыки.
// Изгиб русла и следы ударов движутся вместе со срезами к зрителю.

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
    float disc = (1.0 - smoothstep(radius - 0.002, radius + 0.002, d)) * slit;
    col += sunColor * disc * sun * (0.7 + 0.4 * uLevel);
    col += pal(0.0) * exp(-max(d - radius, 0.0) * 12.0) * 0.15 * sun * (0.5 + uBass);
    return col;
}

float strikeLight(float age, float sliceDuration) {
    float light = 0.0;
    for (int i = 0; i < DROPS; i++) {
        vec4 hit = uDrops[i];
        float distance = abs(hit.y - age);
        float band = 1.0 - smoothstep(0.02, max(0.13, sliceDuration), distance);
        light = max(light, band * hit.z * hit.w);
    }
    return light * smoothstep(0.0, 0.08, age);
}

vec3 render(vec2 uv) {
    vec2 p = aspectPos(uv);
    float px = 1.0 / uResolution.y;
    float pixelStyle = smoothstep(0.55, 1.0, outline);
    float pixelSize = max(px, 1.0 / 200.0);
    vec2 pixelCenter = (floor(p / pixelSize) + 0.5) * pixelSize;
    p = mix(p, pixelCenter, pixelStyle);
    float strokeWidth = mix(1.35 * px, 0.6 * pixelSize, pixelStyle);
    float strokeFeather = mix(0.5 * px, 0.05 * pixelSize, pixelStyle);
    int count = int(lines);
    float sliceDuration = DEPTH / float(count);
    float phase = fract(uTime / sliceDuration);
    float mist = clamp(0.46 + 0.31 * uBreakdown - 0.26 * uBuild - 0.32 * uDrop, 0.08, 0.8);
    vec3 haze = pal(0.0) * 0.055;
    vec3 stone = palDark();
    vec3 river = pal(0.62);
    vec3 accent = pal(0.04);
    vec3 glow = vec3(0.0);
    vec3 contours = vec3(0.0);

    for (int i = 0; i < 96; i++) {
        if (i >= count) break;
        float z = (float(i) + 1.0 - phase) / float(count); // 0 — передний край
        float scale = 1.0 / (1.0 + z * PERSPECTIVE);
        float base = HORIZON - NEAR * scale;
        float age = DEPTH * (1.0 - z);
        float recent = 1.0 - smoothstep(0.22, 2.45, age);
        float birth = uTime - age;
        float center = 0.23 * sin(birth * 0.68) + 0.09 * sin(birth * 1.31);
        float offset = p.x / scale - center;
        float side = step(0.0, offset);
        float bankX = abs(offset) / mix(1.0, 1.25, side);
        float wall = smoothstep(0.22, 0.54, bankX);
        float ridge = wall * (1.0 - 0.65 * smoothstep(0.78, 2.4, bankX));
        float bands = clamp((bankX - 0.28) * mix(0.47, 0.37, side), 0.0, 1.0);
        float bass = spectrumAt(0.06, age);
        float detail = spectrumAt(bands, age);
        float strata = sin(bankX * mix(8.5, 6.5, side) + birth * mix(0.85, -1.15, side));
        float terrain = ridge * (mix(0.085, 0.13, side) + 0.045 * strata);
        float audioRelief = ridge * 0.21 * bass * bass + wall * 0.13 * detail * detail;
        float elevation = terrain + audioRelief * mix(0.38, 1.0, recent);
        float y = base + height * scale * elevation;

        float d = p.y - y;
        float fog = smoothstep(0.15, 1.0, z) * mist;
        float width = px * mix(0.85, 1.65, recent);
        float edge = exp(-abs(d) / width);
        vec3 tint = pal(mix(0.34, 0.78, side) + 0.16 * bands);
        glow += tint * edge * (1.0 - fog) * (1.0 - 0.84 * outline)
             * (0.025 + recent * (0.07 + 0.40 * detail))
             * (0.25 + 0.75 * wall);
        if (outline > 0.0) {
            float stroke = 1.0 - smoothstep(strokeWidth - strokeFeather, strokeWidth + strokeFeather, abs(d));
            float brightness = mix(0.14, 0.46 + 0.30 * detail, recent);
            vec3 strokeColor = mix(river, tint, wall);
            contours = max(contours, strokeColor * stroke * brightness * (1.0 - 0.48 * fog));
        }

        if (d < 0.0) {
            float bed = 1.0 - wall;
            float bankEdge = exp(-abs(bankX - 0.21) * 36.0);
            float cell = abs(fract(bankX * 2.0 + 0.5) - 0.5) * scale / (2.0 * px);
            float gridLine = exp(-cell) * grid;
            vec3 ground = stone * (0.13 + 0.23 * ridge + 0.08 * strata * wall);
            ground += tint * wall * (0.035 + 0.15 * detail + 0.07 * gridLine);
            ground += river * (bed * (0.025 + 0.11 * bankEdge) + 0.09 * bankEdge);

            ground = mix(stone * 0.12, ground, mix(0.21, 1.0, recent));
            float strike = recent * strikeLight(age, sliceDuration);
            vec3 pulse = accent * strike * (0.15 + 0.30 * bed + 0.35 * edge);
            return mix(ground, haze, fog) + glow + contours * outline + pulse * (1.0 - 0.55 * fog);
        }
    }
    return skyAndSun(p) + glow + contours * outline;
}
