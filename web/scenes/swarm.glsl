// title: Рой
// palette: Неон
// particles: 65536
// particle_size: 2.5
// bloom: 1.0
// threshold: 0.25
// exposure: 1.0
// param: glow = 0.5 [0.1, 1.5] Яркость частиц
// param: trail = 0.85 [0, 0.97] Шлейф
// param: chaos = 1.0 [0, 2.5] Хаос auto=energy:0.5..1.8
// param: burst = 1.0 [0, 2.5] Разлёт на бочку auto=punch:0.4..1.6
//
// 65 тысяч частиц текут по вихревому полю (curl noise) и держатся облаком
// вокруг кольца. Удар бочки расталкивает их от центра — чем дальше
// частица в своём «характере», тем сильнее; в тишине рой успокаивается и
// стягивается. Каждая частица слушает свою полосу спектра и вспыхивает,
// когда та звучит.

// Вихревое поле: ротор шума — течёт, но не сходится в точки.
vec2 curl(vec2 p) {
    const float e = 0.02;
    float dx = fbm(p + vec2(e, 0.0)) - fbm(p - vec2(e, 0.0));
    float dy = fbm(p + vec2(0.0, e)) - fbm(p - vec2(0.0, e));
    return vec2(dy, -dx) / (2.0 * e);
}

void updateParticle(inout vec2 pos, inout vec2 vel, float id) {
    float dt = uDelta;
    float r = length(pos);
    vec2 dir = pos / max(r, 1e-4);
    vec2 tangent = vec2(-dir.y, dir.x);

    // Частица стремится к целевой скорости: течение + притяжение к своему кольцу
    // + вращение, которое раскручивает середина спектра.
    float ring = 0.16 + 0.14 * id + 0.06 * uBass;
    vec2 flow = curl(pos * 1.8 + vec2(0.0, uMusicTime * 0.12)) * 0.05 * chaos;
    vec2 target = flow - dir * (r - ring) * 1.8 + tangent * (0.05 + 0.25 * uMid);
    vel += (target - vel) * (1.0 - exp(-dt * 4.0));
    vel += dir * uKick * burst * dt * 10.0 * (0.3 + id);  // разлёт на бочку

    pos += vel * dt;

    // Улетевшие далеко возвращаются на своё кольцо.
    if (r > 0.85) {
        float a = hash12(vec2(id * 97.0, uTime)) * TAU;
        pos = vec2(cos(a), sin(a)) * ring;
        vel = vec2(0.0);
    }
}

vec4 particleColor(vec2 pos, vec2 vel, float id) {
    float speed = length(vel);
    vec3 color = pal(id * 0.5 + speed * 0.6 + uMusicTime * 0.02);
    float band = spectrum(id);
    return vec4(color, glow * (0.15 + 1.2 * band * band) * (0.5 + speed * 1.5));
}

vec3 render(vec2 uv) {
    // Слой частиц смешивается с прошлым кадром: шлейф одинаковой длины при
    // любой частоте кадров, а яркость не накапливается.
    float keep = perFrame(trail);
    return texture(uPrev, uv).rgb * keep + texture(uParticles, uv).rgb * (1.0 - keep) * 4.0;
}
