// title: Туманность
// palette: Радуга
// bloom: 0.8
// threshold: 0.4
// param: glow = 0.15 [0.03, 0.5] Яркость
// param: swirl = 1.0 [0, 3] Завихрение auto=energy:0.4..2.2
// param: fade = 0.965 [0.85, 0.98] Длина шлейфа
//
// Кольцо спектра (басы справа, верха слева, зеркально сверху и снизу)
// оставляет шлейф: прошлый кадр чуть увеличивается, поворачивается и
// закручивается шумом, поэтому всё нарисованное уплывает наружу вихрем.
// Удар бочки ускоряет разлёт и вспыхивает в центре.

vec3 render(vec2 uv) {
    vec2 p = aspectPos(uv);
    float r = length(p);
    float a = atan(p.y, p.x);

    // Обратная связь: берём прошлый кадр ближе к центру — картинка растёт наружу.
    // Все коэффициенты заданы на кадр при 60 fps и пересчитываются на реальный dt.
    float zoom = perFrame(0.986 - 0.03 * uKick - 0.008 * uBass);
    vec2 q = rot(perFrameAmount(0.002 + 0.008 * uMid)) * p * zoom;
    vec2 flow = vec2(fbm(p * 2.5 + uMusicTime * 0.15), fbm(p * 2.5 - uMusicTime * 0.15 + 7.3)) - 0.5;
    q += flow * perFrameAmount((0.006 + 0.012 * uHigh) * swirl);
    vec3 trail = texture(uPrev, posToUv(q)).rgb;
    trail *= perFrame(fade - 0.03 * (1.0 - uLevel));  // в тишине шлейф гаснет быстрее

    // Кольцо спектра.
    float x = abs(a) / PI;
    float s = spectrum(x);
    float radius = 0.15 + 0.05 * uBass + 0.12 * s;
    float ring = exp(-abs(r - radius) * (110.0 - 60.0 * s)) * (0.2 + 1.3 * s);
    vec3 hue = pal(x * 0.6 + uMusicTime * 0.04);
    vec3 col = hue * ring * 1.5;

    // Бочка: вспышка ядра.
    col += pal(uMusicTime * 0.04 + 0.5) * uKick * exp(-r * 9.0) * 0.8;

    // Онсеты: искры на кольце.
    float spark = hash12(floor(vec2(a * 48.0, uTime * 24.0)));
    col += hue * step(0.97, spark) * exp(-abs(r - radius) * 50.0) * uOnset * 3.0;

    // Новый свет добавляется пропорционально dt: иначе при 144 Гц шлейф
    // накапливал бы в 2.4 раза больше света, чем при 60 Гц, и белел.
    return trail + col * perFrameAmount(glow);
}
