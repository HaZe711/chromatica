// title: Спектр
// palette: Неон
// bloom: 1.2
// threshold: 0.6
// exposure: 1.0
// exact: 1
// param: bars = 64 [16, 64] Столбиков
// param: gap = 0.25 [0, 0.7] Зазор
// param: margin = 0 [0, 0.3] Отступ слева и справа
// param: tint = 0 [0, 1] Цвета палитры
// param: peaks = 1.0 [0, 1] Падающие пики
// param: fall = 0.6 [0.1, 2] Скорость падения пиков
// param: ease = 0.4 [0, 0.9] Плавность
// param: gloss = 0.5 [0, 1] Отражение
// param: center = 0 [0, 1] От центра
//
// Мгновенный спектр, как во вкладке «Анализ», на весь экран: 64 полосы
// мел-шкалы от баса слева до верхов справа, высота — громкость полосы сейчас.
// Цвет — радуга «Анализа» (красный бас → синий → зелёные верха) или общая
// палитра; цвета выводятся точно, без киношной обработки (exact: 1).
// Над столбиками — пики: держатся мгновение и медленно падают. Снизу —
// глянцевое отражение. «От центра» — столбики растут вверх и вниз
// от средней линии. «Столбиков» меньше 64 — соседние полосы объединяются.
// «Отступ» сжимает ряд столбиков к середине, оставляя поля по краям.
//
// Два прохода. render() хранит в нижней строке пикселей состояние столбиков:
// r — пик, g — сглаженный уровень, b — сколько ещё держать пик. present()
// рисует картинку.

int barCount() { return int(clamp(floor(bars + 0.5), 1.0, 64.0)); }

// Уровень столбика i из n: среднее входящих в него полос.
float barLevel(int i, int n) {
    float from = float(i) * 64.0 / float(n), to = float(i + 1) * 64.0 / float(n);
    float sum = 0.0, count = 0.0;
    for (int b = 0; b < 64; b++) {
        float fb = float(b);
        if (fb + 1.0 <= from || fb >= to) continue;
        sum += spectrum(fb / 63.0);
        count += 1.0;
    }
    return sum / max(count, 1.0);
}

// ---------- состояние ----------

vec3 render(vec2 uv) {
    // Состояние нужно только в нижней строке: present() читает его оттуда.
    if (gl_FragCoord.y > 1.0) return vec3(0.0);
    int n = barCount();
    int i = min(int(uv.x * float(n)), n - 1);
    vec3 old = texelFetch(uPrev, ivec2(gl_FragCoord.xy), 0).rgb;
    float v = barLevel(i, n);
    // Вверх — сразу, вниз — плавно.
    float level = max(v, mix(v, old.g, perFrame(ease)));
    float peak = old.r, hold = old.b - uDelta;
    if (level >= peak) { peak = level; hold = 0.35; }
    else if (hold <= 0.0) { peak = max(level, peak - fall * uDelta); hold = 0.0; }
    return vec3(peak, level, hold);
}

// ---------- подача ----------

vec3 hsl(float h, float s, float l) {
    vec3 k = clamp(abs(mod(h * 6.0 + vec3(0.0, 4.0, 2.0), 6.0) - 3.0) - 1.0, 0.0, 1.0);
    return l + s * (k - 0.5) * (1.0 - abs(2.0 * l - 1.0));
}

// Цвет столбика: позиция на шкале t (0 — бас), уровень v.
vec3 barColor(float t, float v) {
    vec3 rainbow = hsl(fract((350.0 - t * 260.0) / 360.0), 0.9, 0.35 + v * 0.3);
    vec3 palette = pal(t * 0.8) * (0.6 + 0.6 * v);
    return mix(rainbow, palette, tint);
}

vec3 present(vec2 uv) {
    int n = barCount();
    // Ряд столбиков между отступами.
    float span = 1.0 - 2.0 * margin;
    float x = (uv.x - margin) / span;
    float inside = step(0.0, x) * step(x, 1.0);
    float fx = clamp(x, 0.0, 0.99999) * float(n);
    int i = min(int(fx), n - 1);
    float t = (float(i) + 0.5) / float(n);
    // Состояние столбика — из пикселя в его середине.
    int cx = int(t * uResolution.x);
    vec3 st = texelFetch(uFrame, ivec2(cx, 0), 0).rgb;
    float peak = st.r, level = st.g;

    vec2 px = 1.0 / uResolution;
    float barW = span / float(n);  // ширина столбика на экране
    // Внутри столбика по ширине, с мягким краем в пиксель.
    float local = fract(fx) * barW;
    float half_ = barW * (1.0 - gap) * 0.5;
    float across = 1.0 - smoothstep(half_ - px.x, half_, abs(local - barW * 0.5));

    // Где «пол» и сколько места на высоту.
    bool mid = center > 0.5;
    float floorY = mid ? 0.5 : 0.03 + 0.22 * gloss;
    float room = mid ? 0.47 : 0.97 - floorY;
    float y = mid ? abs(uv.y - 0.5) : uv.y - floorY;  // высота над полом
    float mirrored = 0.0;
    if (!mid && y < 0.0) { mirrored = 1.0; y = -y; }  // отражение под полом

    float h = level * room;
    float body = (1.0 - smoothstep(h - px.y, h, y)) * step(px.y * 0.5, h);
    // Столбик чуть ярче к верхушке.
    vec3 col = barColor(t, level) * body * (0.75 + 0.35 * (h > 0.0 ? y / h : 0.0));
    // Пик: тонкая планка над столбиком.
    float ph = peak * room + 3.0 * px.y;
    float cap = (1.0 - smoothstep(1.5 * px.y, 2.5 * px.y, abs(y - ph))) * step(0.01, peak) * peaks;
    col = max(col, mix(barColor(t, 1.0), vec3(1.0), 0.5) * cap);
    col *= across;

    if (mirrored > 0.5) {
        // Глянцевый пол: отражение гаснет вниз.
        col *= 0.35 * gloss * exp(-y / max(0.02, floorY * 0.6));
    }
    // Тонкая линия пола.
    if (!mid) col += vec3(0.04, 0.045, 0.06) * (1.0 - smoothstep(0.0, 1.5 * px.y, abs(uv.y - floorY))) * step(0.01, gloss);
    return col * inside;
}
