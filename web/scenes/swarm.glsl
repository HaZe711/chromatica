// title: Рой
// palette: Патина
// particles: 65536
// particle_size: 2.5
// bloom: 0.55
// threshold: 0.62
// exposure: 1.0
// param: glow = 0.5 [0.1, 1.5] Яркость частиц
// param: trail = 0.85 [0, 0.97] Шлейф
// param: chaos = 1.0 [0, 2.5] Хаос auto=energy:0.5..1.15
// param: burst = 1.0 [0, 2.5] Разлёт на бочку auto=punch:0.4..1.05
// param: shape = 1.0 [0, 1] Перестроение формы
// param: drift = 1.0 [0, 1] Свободный ход
// param: eddies = 1.0 [0, 1] Малые вихри
// param: mist = 0.55 [0, 1] Фоновая дымка
//
// Два встречных вихря на сближении перетягивают частицы друг у друга.
// Между вихрями возникает поток, и быстрые частицы могут покинуть его по инерции.
// Часть перехваченных частиц остаётся в новой стае и постепенно меняет цвет.
// Между встречами замкнутая циркуляция раскрывается в движение вдоль дуги.
// Резкий акцент ненадолго закручивает часть частиц в отдельный вихрь.

// Состояние частицы хранится в RGBA32F. В vel.x знак хранит принадлежность,
// целая часть — оттенок, дробная — физическую скорость по X.
// Незапакованное состояние движка или старого шейдера остаётся допустимым.
const float FLOCK_STATE_BASE = 8.0;
const float TINT_STEPS = 511.0;
const float EDDY_MARK = 2.0;
const float EDDY_LIFETIME = 0.86;
const float EDDY_INTERVAL = 1.65;

// Альфа углового пикселя держит один возраст вихря со знаком исходной стаи.
// Благодаря этому следующий удар не перехватывает уже начатое движение.
float eddyClock() {
    return texelFetch(uPrev, ivec2(0), 0).a;
}

float nextEddy() {
    if (eddies <= 0.0) return 0.0;
    float clock = eddyClock();
    float age = abs(clock) - EDDY_MARK;
    if (age >= 0.0 && age < EDDY_INTERVAL) return clock + sign(clock) * uDelta;

    for (int i = DROPS - 1; i >= 0; i--) {
        vec4 hit = uDrops[i];
        if (hit.w > 0.5 && hit.y >= 0.0 && hit.y < 0.10 && uDropAccents[i] >= 0.66 &&
            (uDropBands[i] >= 0.24 || hit.z >= 0.75)) {
            return (1.0 - 2.0 * mod(hit.x, 2.0)) * (EDDY_MARK + hit.y);
        }
    }
    return 0.0;
}

void unpackFlock(float stored, float id, out float side, out float tint, out float velocity) {
    float payload = abs(stored) - FLOCK_STATE_BASE;
    if (payload < 0.0) {
        tint = step(0.5, id);
        side = 2.0 * tint - 1.0;
        velocity = stored;
        return;
    }
    side = sign(stored);
    tint = floor(payload) / TINT_STEPS;
    velocity = (fract(payload) - 0.5) * 16.0;
}

float packFlock(float side, float tint, float velocity) {
    float tintCode = floor(tint * TINT_STEPS + 0.5);
    return side * (FLOCK_STATE_BASE + tintCode + 0.5 + clamp(velocity, -4.0, 4.0) / 16.0);
}

// Вихревое поле: ротор шума — течёт, но не сходится в точки.
vec2 curl(vec2 p) {
    const float e = 0.02;
    float dx = fbm(p + vec2(e, 0.0)) - fbm(p - vec2(e, 0.0));
    float dy = fbm(p + vec2(0.0, e)) - fbm(p - vec2(0.0, e));
    return vec2(dy, -dx) / (2.0 * e);
}

float kickWave(float x, float span) {
    float wave = 0.0;
    for (int i = 0; i < DROPS; i++) {
        vec4 hit = uDrops[i];
        if (hit.w < 0.5 || hit.z < 0.75 || hit.y > 0.51) continue;
        // Направление закреплено за ударом, а задержка зависит от места частицы.
        float side = mod(hit.x, 2.0) * 2.0 - 1.0;
        float travel = clamp(0.5 + side * x / (2.0 * span), 0.0, 1.0);
        float age = hit.y - travel * 0.36;
        float crest = smoothstep(0.0, 0.035, age) * (1.0 - smoothstep(0.045, 0.15, age));
        wave = max(wave, crest * hit.z);
    }
    return wave;
}

void moveParticle(inout vec2 pos, inout vec2 vel, inout float side, float id) {
    float t = uMusicTime;
    float fit = min(1.0, aspect() / 1.4);
    float phase = t * 0.94 - 1.1;
    float cycle = 0.5 + 0.5 * sin(phase);
    float approach = smoothstep(0.22, 0.91, cycle);
    // Направление общего потока меняется между сближениями, когда стаи разошлись.
    float spin = 2.0 * smoothstep(-0.3, 0.3, sin(phase * 0.5 + TAU / 8.0)) - 1.0;
    float separation = max(0.14, 0.35 - 0.155 * approach + 0.085 * uDrop - 0.072 * uBuild);
    float angle = 0.55 * sin(t * 0.66) + 0.30 * sin(t * 0.27);
    vec2 axis = vec2(cos(angle), sin(angle));
    vec2 axisOffset = axis * vec2(fit, 1.0) * separation;
    vec2 midpoint = vec2(0.0, 0.048 * cos(t * 0.73));
    vec2 center = midpoint + side * axisOffset;
    vec2 otherCenter = midpoint - side * axisOffset;
    float seed = hash12(vec2(id * 193.0, 2.7));

    // Возвращаем частицы только за пределами кадра. До этого выброшенная частица
    // летит в направлении, которое набрала в общем потоке.
    if (abs(pos.x) > aspect() * 0.5 + 0.12 || abs(pos.y) > 0.62) {
        float spawn = seed * 29.0 * TAU;
        vec2 ring = vec2(cos(spawn) * fit, sin(spawn) * 0.64);
        pos = center + ring * (0.045 + 0.15 * sqrt(seed));
        vel = vec2(-ring.y, ring.x) * side * 0.20;
        return;
    }

    vec2 screenScale = vec2(fit, 1.0);
    vec2 relative = (pos - center) / screenScale;
    vec2 foreign = (pos - otherCenter) / screenScale;
    float foreignRadius = length(foreign);
    vec2 fromMiddle = pos - midpoint;
    float outwardSpeed = dot(fromMiddle, vel) / max(length(fromMiddle), 1e-4);
    float reach = mix(0.35, 0.27, smoothstep(0.6, 0.98, seed));
    if (min(length(relative), foreignRadius) > reach && outwardSpeed > 0.30) {
        vel *= exp(-uDelta * 0.34);
        pos += vel * uDelta;
        return;
    }

    // Вытянутые стаи вращаются в разные стороны и изгибаются по мере движения.
    float tilt = -angle + side * shape * (0.46 + 0.36 * sin(t * 0.83));
    mat2 orientation = rot(tilt);
    vec2 axes = vec2(fit, mix(0.82, 0.53, shape) + 0.20 * uDrop);
    vec2 local = transpose(orientation) * (pos - center);
    float bend = side * shape * 0.075 * smoothstep(0.025, 0.21, abs(local.x) / fit);
    vec2 offset = (local - vec2(0.0, bend)) / axes;
    float radius = length(offset);
    vec2 dir = offset / max(radius, 1e-4);
    vec2 tangent = vec2(-dir.y, dir.x);

    float shell = 0.035 + 0.185 * sqrt(seed) + 0.030 * uBass;
    float curlSpeed = 0.095 + 0.27 * uMid + 0.18 * uDrop;
    vec2 circulation = tangent * (side * spin * curlSpeed * smoothstep(0.0, 0.10, radius));
    vec2 target = orientation * (axes * (circulation - dir * (radius - shell) * 3.5));
    target += curl(pos * 1.9 + vec2(0.0, t * 0.14)) * 0.027 * chaos;

    // Соседний вихрь захватывает обращённый к нему край. В зазоре их скорости
    // складываются, вытягивая частицы обеих стай в один поток.
    float encounter = 1.0 - smoothstep(0.16, 0.34, separation);
    float donor = 0.5 - 0.5 * side * spin;
    bool canTransfer = hash12(vec2(id * 193.0, 8.4)) < 0.27;
    float facing = smoothstep(mix(0.055, 0.015, donor), mix(0.20, 0.145, donor), -side * dot(relative, axis));
    float capture = encounter * facing * (1.0 - smoothstep(0.16, 0.39, foreignRadius));
    capture *= mix(0.34, 1.0, smoothstep(0.35, 0.83, seed));
    capture *= canTransfer ? mix(0.34, 1.0, donor) : 0.34;
    vec2 foreignDir = foreign / max(foreignRadius, 1e-4);
    vec2 foreignTangent = side * spin * vec2(foreignDir.y, -foreignDir.x);
    vec2 borrowed = foreignTangent * (0.31 + 0.47 * uMid) - foreignDir * (foreignRadius - 0.13) * 4.6;
    vec2 jet = spin * vec2(axis.y, -axis.x);
    float crossing = dot(fromMiddle / screenScale, axis);
    float bridge = 1.0 - smoothstep(0.025, separation * 0.9, abs(crossing));
    float handoff = donor * smoothstep(-0.09, 0.04, side * crossing);
    float wave = kickWave(pos.x, 0.60 * fit);
    float jetSpeed = 0.46 + 0.44 * uMid + 0.46 * uDrop + 0.30 * wave * burst;
    target = mix(target, borrowed * screenScale, capture * 0.90);
    target -= side * axis * screenScale * (capture * handoff * 1.25);
    target += jet * screenScale * (capture * bridge * jetSpeed * (1.0 - 0.72 * handoff));

    float freedom = drift * (1.0 - smoothstep(0.02, 0.32, cycle)) * (1.0 - 0.65 * uBuild);
    float clock = eddyClock();
    float eddyAge = abs(clock) - EDDY_MARK;
    bool swirling = eddyAge >= 0.0 && eddyAge < EDDY_LIFETIME && sign(clock) == side &&
                    hash12(vec2(id * 193.0, 17.4)) < 0.19;
    vec2 forward = side * axis;
    if (freedom > 0.0 || swirling) {
        float heading = angle + 0.48 * sin(t * 0.59 + side * 0.85) + 0.25 * side;
        forward = side * vec2(cos(heading), sin(heading));
    }
    if (freedom > 0.0) {
        vec2 normal = vec2(-forward.y, forward.x);
        float along = dot(relative, forward);
        float across = dot(relative, normal);
        float curve = 1.24 + 0.52 * sin(t * 0.68 + side * 1.24);
        float distance = clamp(along, -0.55, 0.64);
        float lane = (seed - 0.5) * 0.15;
        float lateral = clamp((curve * distance * distance + lane - across) * 3.6, -0.65, 0.65);
        vec2 tangent = normalize(forward + normal * (2.0 * curve * distance));
        float pace = (0.28 + 0.33 * uMid) * mix(0.72, 1.18, seed);
        pace *= 1.0 - 0.68 * smoothstep(0.29, 0.62, along);
        vec2 stream = screenScale * (tangent * pace + normal * lateral);
        target = mix(target, stream, freedom * mix(0.70, 0.99, smoothstep(0.05, 0.72, seed)));
    }

    float vortex = 0.0;
    if (swirling) {
        float meeting = smoothstep(0.15, 0.78, encounter);
        vec2 origin = mix(forward * 0.055, -side * axis * 0.095 + jet * 0.055, meeting);
        vec2 travel = mix(forward, jet, meeting);
        vec2 curlCenter = origin + travel * (0.36 * max(0.0, eddyAge - 0.13));
        vec2 away = relative - curlCenter;
        float distance = length(away);
        float envelope = smoothstep(0.0, 0.14, eddyAge) * (1.0 - smoothstep(0.54, EDDY_LIFETIME, eddyAge));
        float reach = mix(0.24, 0.17, smoothstep(0.20, 0.52, eddyAge));
        vortex = eddies * envelope * (1.0 - smoothstep(0.095, reach, distance));
        vec2 radial = away / max(distance, 1e-4);
        vec2 turn = side * vec2(-radial.y, radial.x);
        float radius = 0.029 + 0.032 * seed;
        vec2 eddyFlow = travel * 0.32 + turn * 0.64 - radial * ((distance - radius) * 13.0);
        target = mix(target, eddyFlow * screenScale, vortex);
    }

    vel += (target - vel) * (1.0 - exp(-uDelta * (5.2 + 8.0 * vortex)));

    vec2 scatter = orientation * dir * 0.75 + vec2(side * 0.26 * fit, 0.0);
    vel += scatter * (wave * burst * uDelta * (4.5 + 4.0 * seed) * (1.0 - capture * 0.65) * (1.0 - 0.55 * vortex));
    pos += vel * uDelta;

    // Постоянная доля частиц может менять стаю. Остальные сохраняют её ядро
    // при многочисленных сближениях, даже если потоки получаются несимметричными.
    vec2 destination = (pos - otherCenter) / screenScale;
    if (canTransfer && donor > 0.9 && encounter > 0.55 &&
        dot(destination, destination) < 0.205 * 0.205 &&
        -side * dot((pos - midpoint) / screenScale, axis) > 0.045) {
        side = -side;
    }
}

void updateParticle(inout vec2 pos, inout vec2 vel, float id) {
    float side, tint, vx;
    unpackFlock(vel.x, id, side, tint, vx);
    vel.x = vx;
    moveParticle(pos, vel, side, id);

    float group = 0.5 + 0.5 * side;
    float tintStep = uDelta / 1.65;
    tint += clamp(group - tint, -tintStep, tintStep);
    vel.x = packFlock(side, tint, vel.x);
}

vec4 particleColor(vec2 pos, vec2 vel, float id) {
    float side, tint, vx;
    unpackFlock(vel.x, id, side, tint, vx);
    float speed = length(vec2(vx, vel.y));
    float band = fract(id * 2.0);
    float level = spectrum(band);
    float fast = smoothstep(0.20, 0.87, speed);
    float hue = 0.12 + band * 0.18 + uChordHue * 0.16;
    float group = 0.5 + 0.5 * side;
    float received = 1.0 - abs(group - tint);
    // На чужой орбите сначала виден исходный цвет. Затем небольшая группа
    // светящихся точек меняет цвет, пока её след ещё различим.
    float newColor = smoothstep(0.42, 0.76, received);
    float visibleTint = mix(1.0 - group, group, newColor);
    float marked = smoothstep(0.015, 0.13, received) * (1.0 - smoothstep(0.83, 1.0, received));
    vec3 color = mix(pal(hue), pal(hue + 0.42), visibleTint);
    color = mix(color, palBright(), fast * 0.15 * (1.0 - marked));
    float brightness = (0.07 + 0.65 * level * level) * (0.62 + 0.90 * fast);
    float spark = step(0.83, fract(id * 371.9));
    brightness = mix(brightness, max(brightness, 0.34 + 0.70 * spark), marked);
    return vec4(color, glow * brightness);
}

vec3 render(vec2 uv) {
    if (gl_FragCoord.x < 1.0 && gl_FragCoord.y < 1.0) sceneState = nextEddy();
    // Слой частиц смешивается с прошлым кадром: шлейф одинаковой длины при
    // любой частоте кадров, а яркость не накапливается.
    float keep = perFrame(trail);
    return texture(uPrev, uv).rgb * keep + texture(uParticles, uv).rgb * (1.0 - keep) * 4.0;
}

vec3 present(vec2 uv) {
    vec3 particles = texture(uFrame, uv).rgb;
    vec2 p = (uv - 0.5) * 2.0;
    float edge = smoothstep(0.39, 0.94, abs(p.x) + 0.14 * abs(p.y));
    if (mist <= 0.0 || edge <= 0.0) return particles;

    // Дымка движется по своему времени и не накапливается в шлейфах частиц.
    float t = uTime * 0.045;
    vec2 cloudPos = p * vec2(1.7, 1.95);
    float broad = noise(cloudPos + vec2(t, -0.37 * t));
    float fine = noise(cloudPos * 2.12 + vec2(-0.49 * t, 0.64 * t));
    float cloud = smoothstep(0.22, 0.80, 0.72 * broad + 0.28 * fine);
    float cornerFade = 1.0 - 0.32 * smoothstep(0.58, 1.0, abs(p.y));
    float density = mist * edge * cornerFade * (0.032 + 0.16 * cloud);
    float side = smoothstep(-0.8, 0.8, p.x + 0.24 * p.y);
    vec3 tint = mix(pal(0.17), pal(0.60), side);
    return particles + mix(palDark(), tint, 0.52) * density;
}
