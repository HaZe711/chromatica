// title: Витраж
// palette: Радуга
// bloom: 0.7
// threshold: 0.45
// exposure: 1.0
// param: speed = 1.0 [0, 3] Вращение auto=energy:0.3..2
// param: cells = 12.0 [4, 24] Мелкость стёкол
// param: folds = 8.0 [3, 16] Лучи симметрии
// param: lead = 1.0 [0, 2] Свинцовые линии
// param: beams = 0.6 [0, 1.5] Лучи в воздухе
//
// Витраж-калейдоскоп во весь экран: стёкла (ячейки Вороного) сложены
// зеркальной симметрией. Каждое стекло слушает свою полосу спектра и
// разгорается, когда она звучит. Цвета, как в розе собора, идут кольцами:
// у кольца свой оттенок (от текущего аккорда по кругу палитры), стёкла в
// нём чуть разнятся, а редкие стёкла-акценты берут дополнительный цвет.
// Стекло неоднородное — тянутые разводы, пузырьки, толще и темнее к краю, у
// свинца налёт; за окном медленно ходит солнце, и ближние к нему стёкла
// светятся сильнее. Перед витражом в пыльном воздухе стоят лучи света.
// На смене части трека узор не перескакивает, а перетекает за пару секунд:
// точки ячеек плывут из старых мест в новые.

const float MORPH = 2.5;  // секунд на перетекание узора

vec2 hash22(vec2 p) {
    return vec2(hash12(p), hash12(p + 19.19));
}

// Точка ячейки: плывёт между узорами старой и новой части.
vec2 cellPoint(vec2 cell, float t, float seedOld, float seedNew, float m) {
    vec2 o = mix(hash22(cell + seedOld), hash22(cell + seedNew), m);
    return 0.5 + 0.4 * sin(t + TAU * o);
}

// Ячейки Вороного: x — до ближайшей точки, y — расстояние до границы, zw — id ячейки.
vec4 voronoi(vec2 x, float t, float seedOld, float seedNew, float m) {
    vec2 n = floor(x), f = fract(x);
    vec2 best = vec2(0.0), bestCell = vec2(0.0);
    float d1 = 8.0;
    for (int j = -1; j <= 1; j++)
    for (int i = -1; i <= 1; i++) {
        vec2 g = vec2(float(i), float(j));
        vec2 r = g + cellPoint(n + g, t, seedOld, seedNew, m) - f;
        float d = dot(r, r);
        if (d < d1) { d1 = d; best = r; bestCell = n + g; }
    }
    // Расстояние до границы — по проекции на серединные перпендикуляры.
    float edge = 8.0;
    for (int j = -2; j <= 2; j++)
    for (int i = -2; i <= 2; i++) {
        vec2 g = vec2(float(i), float(j));
        vec2 cell = n + g;
        if (cell == bestCell) continue;
        vec2 r = g + cellPoint(cell, t, seedOld, seedNew, m) - f;
        edge = min(edge, dot(0.5 * (best + r), normalize(r - best)));
    }
    return vec4(sqrt(d1), edge, bestCell);
}

vec3 render(vec2 uv) {
    vec2 p = aspectPos(uv);
    float t = uSceneTime;
    float m = smoothstep(0.0, MORPH, uPartAge);
    float seedNew = floor(uPartCount) * 7.31;
    float seedOld = floor(uPartCount - 1.0) * 7.31;

    // Зеркальная симметрия: угол сворачивается в один клин.
    float n = floor(folds + 0.5);
    float r = length(p);
    float a = atan(p.y, p.x) + t * 0.03;
    float wedge = TAU / n;
    a = mod(a, wedge);
    a = abs(a - wedge * 0.5);
    vec2 q = r * vec2(cos(a), sin(a));

    vec4 v = voronoi(q * cells + vec2(t * 0.02, 0.0), t * 0.15, seedOld, seedNew, m);
    vec2 id = v.zw;
    float h = mix(hash12(id + seedOld), hash12(id + seedNew), m);
    float band = hash12(id * 1.7 + 3.3);
    float s = spectrum(band);

    // Стекло: цвет от аккорда; тянутые разводы вдоль своего направления у
    // каждого стекла, пузырьки, к краю чуть темнее (толще).
    float ring = floor(length(id / cells) * cells * 0.45 + 0.5);
    float hue = uChordHue + ring * 0.137 + (h - 0.5) * 0.08 + 0.05 * uChordMinor;
    if (h > 0.9) hue += 0.5;  // редкие стёкла-акценты
    vec3 glassCol = pal(hue);
    glassCol = pow(glassCol, vec3(1.35)) * 1.15;  // цвет глубже, как у толстого стекла
    glassCol *= 0.8 + 0.4 * hash12(id + 2.7);
    vec2 sq = rot(hash12(id + 5.0) * PI) * q * cells;
    float streaks = fbm(sq * vec2(9.0, 1.2) + id);
    float mottle = 0.6 + 0.6 * streaks + 0.2 * fbm(q * 30.0 + id);
    vec2 bc = floor(q * 140.0);
    float bubble = step(0.985, hash12(bc + id)) * (1.0 - smoothstep(0.15, 0.35, length(fract(q * 140.0) - 0.5)));
    float light = (0.1 + 1.5 * s * s) * mottle;
    light *= 0.65 + 0.35 * smoothstep(0.0, 0.3, v.y);   // к краю стекло толще
    light *= 1.0 - 0.25 * smoothstep(0.2, 0.6, v.x);
    light *= 0.7 + 0.5 * exp(-r * 1.2);  // свет из центра розетки
    vec2 sunPos = vec2(sin(t * 0.03) * 0.5 * aspect(), 0.25 + 0.2 * cos(t * 0.023));
    light *= 0.75 + 0.6 * exp(-length(p - sunPos) * 2.2);  // солнце за окном
    vec3 col = glassCol * light * (1.0 - 0.5 * bubble) + glassCol * bubble * 0.4 * (0.3 + s);

    // Свинец: тёмная перемычка с бликом по гребню, на бочке блик ярче.
    float w = 0.035 * lead;
    float aa = fwidth(v.y) * 1.5 + 0.004;
    float leadMask = (1.0 - smoothstep(w, w + aa, v.y)) * min(lead, 1.0);
    float crest = exp(-pow(v.y / (w * 0.4 + 1e-4), 2.0));  // гребень — по середине перемычки
    vec3 leadCol = vec3(0.012, 0.011, 0.01) + vec3(0.09, 0.085, 0.08) * crest * (0.4 + 0.8 * uKick);
    col *= 1.0 - 0.35 * (1.0 - smoothstep(w, w * 2.5, v.y));  // налёт у свинца
    col = mix(col, leadCol, leadMask);

    // Лучи света в пыльном воздухе: от окна вниз наискосок, дрожат пылинками.
    if (beams > 0.0) {
        vec2 src = vec2(-0.4 * aspect(), 0.9);
        vec2 dd = p - src;
        float ang = atan(dd.x, -dd.y);
        float shafts = pow(noise(vec2(ang * 18.0, t * 0.05)), 3.0) * 1.6;
        float fade = exp(-length(dd) * 0.9);
        float dust = step(0.995, hash12(floor(p * 260.0 + vec2(0.0, t * 3.0)))) * 2.0;
        vec3 sun = mix(vec3(1.0, 0.92, 0.8), pal(uChordHue), 0.25);
        col += sun * (shafts * 0.06 + dust * shafts * 0.15) * fade * beams * (0.5 + uLevel);
    }

    // Узор и так меняется плавно; лёгкая инерция гасит мерцание стёкол.
    return mix(col, texture(uPrev, uv).rgb, perFrame(0.4));
}
