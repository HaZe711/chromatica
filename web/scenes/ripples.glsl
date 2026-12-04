// title: Рябь
// palette: Океан
// bloom: 0.6
// threshold: 0.6
// exposure: 1.0
// param: speed = 1.0 [0, 2.5] Течение auto=energy:0.4..1.6
// param: waves = 1.0 [0.3, 2] Сила волн auto=punch:0.5..1.6
// param: caustics = 0.6 [0, 2] Блики на дне
//
// Вид сверху на мелкую воду. Удары бросают в неё камни: бочка — крупный,
// прочие атаки — капли поменьше. Круги расходятся, пересекаются и гаснут;
// поверхность преломляет дно с бегущими солнечными бликами (каустикой), а
// гребни волн ловят два цветных источника света.

vec2 dropPos(float seed) {
    return (vec2(hash12(vec2(seed, 1.7)), hash12(vec2(seed, 8.3))) - 0.5) * vec2(aspect() * 0.85, 0.8);
}

// Высота поверхности: лёгкая зыбь плюс кольца от ударов.
float height(vec2 p, float t) {
    float h = 0.02 * (noise(p * 6.0 + vec2(t, t * 0.7)) + 0.5 * noise(p * 13.0 - vec2(t * 1.3, 0.0)));
    for (int i = 0; i < DROPS; i++) {
        vec4 d = uDrops[i];
        if (d.w < 0.5 || d.y > 4.0) continue;
        float r = length(p - dropPos(d.x));
        float front = d.y * 0.32;             // радиус гребня растёт со временем
        float x = r - front;
        float k = 60.0 - 25.0 * d.z;           // крупный камень — длиннее волна
        float packet = exp(-x * x * (180.0 + 300.0 * (1.0 - d.z)));
        float decay = exp(-d.y * 0.9) / (1.0 + r * 6.0);
        h += sin(x * k) * packet * decay * d.z * 0.12 * waves * step(-0.02, x + 0.02);
    }
    return h;
}

// Каустика: блики на дне — «ячейки» от преломления на зыби.
float caustic(vec2 p, float t) {
    vec2 q = p * 7.0;
    float c = 0.0;
    for (int i = 0; i < 3; i++) {
        float fi = float(i);
        vec2 s = q * (1.0 + fi * 0.6) + vec2(t * (0.4 + 0.2 * fi), -t * 0.3);
        float n = noise(s) + noise(s * 1.9 + 4.0) * 0.5;
        c += pow(max(1.0 - abs(n - 0.75) * 2.2, 0.0), 8.0) / (1.0 + fi);
    }
    return c;
}

vec3 render(vec2 uv) {
    vec2 p = aspectPos(uv);
    float t = uSceneTime * 0.3;
    const float e = 0.0025;
    float h = height(p, t);
    vec2 grad = vec2(height(p + vec2(e, 0.0), t) - h, height(p + vec2(0.0, e), t) - h) / e;
    vec3 n = normalize(vec3(-grad, 1.0));

    // Дно, смещённое преломлением: камешки и блики.
    vec2 floorP = p - grad * 0.06;
    float stones = fbm(floorP * 9.0);
    vec3 floorCol = mix(pal(0.1) * 0.06, pal(0.2) * 0.14, smoothstep(0.35, 0.7, stones));
    float c = caustic(floorP, t) * caustics;
    floorCol += pal(0.6) * c * (0.05 + 0.1 * uLevel);
    // Волна преломляет свет: склоны колец светлее и темнее дна.
    floorCol *= 1.0 + clamp(grad.x * 1.5 - grad.y, -0.6, 1.2);

    // Толща воды и свет сверху.
    vec3 water = pal(0.15) * 0.04;
    vec3 col = mix(floorCol, water, 0.35);
    vec3 view = vec3(0.0, 0.0, 1.0);
    vec3 l1 = normalize(vec3(-0.6, 0.4, 0.7));
    vec3 l2 = normalize(vec3(0.7, -0.3, 0.65));
    float s1 = pow(max(dot(reflect(-l1, n), view), 0.0), 80.0);
    float s2 = pow(max(dot(reflect(-l2, n), view), 0.0), 80.0);
    col += pal(uChordHue) * s1 * 1.2 + pal(uChordHue + 0.5) * s2 * 0.9;
    // Френель: на наклонах вода отражает небо.
    float fres = pow(1.0 - n.z, 2.0);
    col += pal(0.3) * fres * 1.2;
    return col;
}
