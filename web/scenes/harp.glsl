// title: Арфа
// palette: Синтвейв
// palettes: Синтвейв, Неон, Полночь, Океан, Закат, Аврора, Гранат, Перламутр, Медь и чернила, Радуга
// bloom: 0.78
// threshold: 0.48
// exposure: 1.02
// param: count = 12 [6, 16] Число струн
// param: amp = 1.0 [0.3, 2.0] Амплитуда струн auto=energy:0.6..1.5
// param: voice = 1.0 [0.2, 2.0] Лента голоса
// param: scroll = 1.0 [0.4, 2.2] Скорость ленты
// param: trail = 0.992 [0.97, 0.998] Длина ленты
// param: sparks = 0.85 [0, 1.8] Искры и импульсы
//
// Живая световая арфа-партитура: натянутые резонансные струны играют
// аккомпанемент (каждая физически вибрирует стоячей волной от своей полосы
// спектра и щипков на удары), а поверх них перо мелодии (голоса) пишет
// шёлковую светящуюся ленту с обертонами — прямо на высоте нот. Проходя
// рядом со струной, голос вводит её в резонанс и зажигает искры; бочка
// пускает световой импульс по нижним струнам.
// Два прохода: render() ведёт чистую бегущую ленту голоса без мыла от струн,
// present() рисует живые струны, импульсы и саму ленту поверх.

const float PEN_X = 0.76;  // положение пера голоса по ширине (0..1)
const float LOW = 0.13;    // нижняя струна (E2 / бас)
const float HIGH = 0.87;   // верхняя струна (C6 / верха)
const float SEMITONES = 44.0;

float pitchY(float pitch) { return mix(LOW, HIGH, clamp(pitch, 0.0, 1.0)); }

float sdSeg(vec2 p, vec2 a, vec2 b) {
    vec2 pa = p - a, ba = b - a;
    float h = clamp(dot(pa, ba) / max(dot(ba, ba), 1e-8), 0.0, 1.0);
    return length(pa - ba * h);
}

// ---------- проход 1: чистая каллиграфическая лента голоса + обертоны ----------

vec3 render(vec2 uv) {
    float shift = scroll * 0.085 * uDelta;
    // Лёгкое «дыхание» ленты вверх-вниз (как шёлковый дымок) по мере ухода влево.
    float driftY = (noise(vec2(uv.x * 5.0 + uSceneTime * 0.35, uv.y * 5.0)) - 0.5) * 0.0005 * (1.0 - uv.x);
    vec3 prev = texture(uPrev, clamp(uv + vec2(shift, driftY), vec2(0.001), vec2(0.999))).rgb;
    vec3 col = prev * perFrame(trail);
    // Справа от пера лента ещё не написана.
    col *= smoothstep(PEN_X + 0.004, PEN_X - 0.002, uv.x);

    vec2 asp = vec2(aspect(), 1.0);
    vec2 p = uv * asp;
    float strength = uMelody * smoothstep(0.06, 0.38, uPitchConf) * voice;

    if (strength > 0.01) {
        vec2 a = vec2(PEN_X - shift, pitchY(uPitchPrev)) * asp;
        vec2 b = vec2(PEN_X, pitchY(uPitch)) * asp;
        float d = sdSeg(p, a, b);

        // Каллиграфическая толщина: шире на громком голосе, тоньше на тихом.
        float w = (0.0022 + 0.0095 * uLevel) * (0.55 + 0.55 * clamp(strength, 0.0, 1.4));
        vec3 ink = mix(pal(uChordHue + uPitch * 0.45), vec3(1.0, 0.96, 0.90), 0.32);
        float core = exp(-(d * d) / (w * w));
        float aura = exp(-d * 38.0) * 0.22;
        col += ink * (core * 0.85 + aura) * clamp(strength, 0.0, 1.5);

        // Тонкая золотая нить обертона на октаву выше (+12 полутонов).
        float up = (12.0 / SEMITONES) * (HIGH - LOW);
        if (pitchY(uPitch) + up < 0.97) {
            float do1 = sdSeg(p, a + vec2(0.0, up), b + vec2(0.0, up));
            float wo = w * 0.52;
            vec3 ovCol = pal(uChordHue + uPitch * 0.45 + 0.22);
            col += ovCol * exp(-(do1 * do1) / (wo * wo)) * clamp(strength, 0.0, 1.5) * 0.28;
        }
    }

    // Призрачные искорки, срывающиеся с пера на атаках во время мелодии.
    if (sparks > 0.01 && strength > 0.15) {
        for (int i = 0; i < 4; i++) {
            float fi = float(i);
            float rnd = hash12(vec2(floor(uTime * 18.0) + fi * 7.3, uPitch * 13.0));
            if (rnd > 0.65) {
                vec2 off = (vec2(hash12(vec2(rnd, 1.7)), hash12(vec2(rnd, 8.3))) - 0.5) * 0.045;
                float ds = length(p - (vec2(PEN_X, pitchY(uPitch)) * asp + off));
                col += palBright() * exp(-(ds * ds) / (0.003 * 0.003)) * strength * sparks * 0.35;
            }
        }
    }

    return min(col, vec3(2.2));
}

// ---------- проход 2: живые резонансные струны + импульсы + лента поверх ----------

vec3 present(vec2 uv) {
    vec2 p = aspectPos(uv);
    float t = uTime;
    float mt = uSceneTime;

    // Глубокий бархатный фон концертной деки с мягким отсветом гармонии.
    vec3 bg = palDark() * (0.032 + 0.025 * exp(-abs(p.y) * 2.6));
    bg += pal(uChordHue + 0.10) * exp(-length(p) * 2.5) * (0.03 + 0.075 * uBass + 0.12 * uDrop);

    int nStrings = clamp(int(floor(count + 0.5)), 6, 16);
    float pin = sin(clamp(uv.x, 0.0, 1.0) * PI);  // закрепление струн у краёв экрана
    float melActive = uMelody * smoothstep(0.08, 0.40, uPitchConf);

    vec3 stringsCol = vec3(0.0);

    for (int i = 0; i < 16; i++) {
        if (i >= nStrings) break;
        float fi = float(i);
        float band = (fi + 0.5) / float(nStrings);  // 0 = бас внизу, 1 = верха наверху
        float yBase = mix(LOW, HIGH, band);

        // Сглаженная полоса спектра этой струны.
        float s = 0.25 * spectrum(band - 0.03) + 0.5 * spectrum(band) + 0.25 * spectrum(band + 0.03);

        // Щипки от ударов, попавших в диапазон струны + волна-импульс вдоль струны на бочку!
        float pluck = 0.0;
        float wavePulse = 0.0;
        for (int k = 0; k < DROPS; k++) {
            vec4 d = uDrops[k];
            if (d.w < 0.5 || d.y > 1.35) continue;
            float isKick = step(0.85, d.z);
            float targetBand = isKick > 0.5 ? 0.12 : uDropBands[k];
            float match = exp(-pow((band - targetBand) * 4.8, 2.0));
            float env = exp(-d.y * 3.1) * d.z;
            pluck = max(pluck, match * env);

            // Световой импульс бежит от точки пера (или центра) вдоль струны в обе стороны!
            float originX = isKick > 0.5 ? 0.5 : PEN_X;
            float travel = d.y * (0.95 + 0.35 * isKick);
            float pulseX = exp(-pow((abs(uv.x - originX) - travel) / 0.055, 2.0));
            wavePulse += pulseX * match * env * sparks;
        }

        float bassKick = uKick * exp(-band * 4.2) * 0.78;
        // Резонанс струны с голосом: ближайшая к ноте струна поёт и светится!
        float melRes = melActive * exp(-pow((band - uPitch) * 7.5, 2.0));
        float energy = clamp(s * 1.05 + pluck * 0.85 + bassKick + melRes * 1.05 + uDrop * 0.55, 0.0, 2.0);

        // Физическая стоячая волна струны (быстрее на высоких нотах, шире на басах).
        float freq = 13.0 + band * 34.0;
        float ph = fi * 1.618;
        float wave = sin(uv.x * PI) * sin(t * freq + ph)
                   + 0.42 * sin(uv.x * 2.0 * PI) * sin(t * freq * 1.51 + ph * 1.3)
                   + 0.20 * sin(uv.x * 3.0 * PI) * sin(t * freq * 2.04 - ph);
        // Дополнительная локальная рябь рядом с пером голоса, когда мелодия касается струны.
        float penProximity = exp(-pow((uv.x - PEN_X) / 0.14, 2.0));
        float disp = wave * pin * (0.004 + 0.036 * energy * energy * (1.15 - 0.45 * band)) * amp;
        disp += sin((uv.x - PEN_X) * 42.0 - t * 24.0) * penProximity * melRes * 0.008 * amp;

        float dy = abs(uv.y - (yBase + disp));

        // Тонкая резкая светящаяся струна + деликатный ореол (и более тонкая нить в тишине).
        float thick = (0.0012 + 0.0010 * (1.0 - band)) * (1.0 + 0.55 * energy);
        float core = exp(-(dy * dy) / (thick * thick));
        float halo = exp(-dy * 64.0) * (0.06 + 0.18 * energy);

        vec3 strCol = pal(uChordHue + band * 0.72 + mt * 0.012);
        vec3 hotCol = mix(strCol, vec3(1.0, 0.97, 0.92), clamp(0.18 + 0.34 * energy + 0.25 * melRes, 0.0, 0.72));

        // Усиливаем свечение там, где проходит импульс или касается перо голоса.
        float localBoost = 1.0 + wavePulse * 1.45 + melRes * penProximity * 1.35;
        float bright = (0.14 + 0.62 * energy) * localBoost;
        stringsCol += (hotCol * core * 0.92 + strCol * halo) * bright;

        // Мелкие искры-обертоны на верхах, срывающиеся со струны на острых атаках.
        if (sparks > 0.01 && pluck > 0.12) {
            float cell = floor(uv.x * 48.0);
            float rSpark = hash12(vec2(cell + fi * 19.0, floor(t * 14.0)));
            if (rSpark > 0.92) {
                float sx = (cell + 0.5) / 48.0;
                float ds = length((uv - vec2(sx, yBase + disp)) * vec2(aspect(), 1.0));
                stringsCol += mix(palBright(), vec3(1.0), 0.55) * exp(-(ds * ds) / (0.0045 * 0.0045)) * pluck * sparks * 0.95;
            }
        }
    }

    // Чистая бегущая лента голоса из первого прохода (плавно гаснет у левого края).
    vec3 ribbon = texture(uFrame, uv).rgb * smoothstep(0.0, 0.14, uv.x);

    // Светящаяся головка пера мелодии прямо на активной струне.
    vec2 asp = vec2(aspect(), 1.0);
    vec2 penPos = vec2(PEN_X, pitchY(uPitch));
    float dPen = length((uv - penPos) * asp);
    vec3 penCol = mix(pal(uChordHue + uPitch * 0.45), vec3(1.0, 0.98, 0.94), 0.55);
    float penGlow = exp(-(dPen * dPen) / (0.0085 * 0.0085)) * 0.90 + exp(-dPen * 36.0) * 0.24;
    vec3 head = penCol * penGlow * melActive * voice;
    // Едва заметная точка ожидания, когда голос молчит.
    head += pal(uChordHue + 0.3) * exp(-(dPen * dPen) / (0.005 * 0.005)) * 0.18 * (1.0 - melActive);

    return bg + stringsCol + ribbon + head;
}
