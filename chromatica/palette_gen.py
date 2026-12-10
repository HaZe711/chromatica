"""Генеративный синтез 6-цветных палитр в OKLab, слоты предпочтений сцен и вкусовой калибратор.

Свободный режим (`__free__`) строит цельные 6-цветные палитры из музыкального портрета
(энергия, панч, плотность, яркость тембра, лад/валентность, высота мелодии, тональный центр)
поверх колорскрипта глав, обходя типовые эстетические ловушки:
- слот предпочтений сцены (`// free-palette:` или автовывод из родных палитр) разделяет
  сцены-материалы (`pigment`, с тёмными якорями) и сцены-свечения (`glow`);
- мягкий обход болотно-оливковых и грязно-бурых зон (экологическая валентность);
- честный gamut-mapping в sRGB при неизменных светлоте L и оттенке H (без кривого clip);
- локальное притяжение к сохранённым примерам вкуса «Подходит к этой музыке».
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

N_COLORS = 6

# ---------- OKLab ----------

_M1 = np.array(
    [
        [0.4122214708, 0.5363325363, 0.0514459929],
        [0.2119034982, 0.6806995451, 0.1073969566],
        [0.0883024619, 0.2817188376, 0.6299787005],
    ]
)
_M2 = np.array(
    [
        [0.2104542553, 0.7936177850, -0.0040720468],
        [1.9779984951, -2.4285922050, 0.4505937099],
        [0.0259040371, 0.7827717662, -0.8086757660],
    ]
)
_M1_INV = np.linalg.inv(_M1)
_M2_INV = np.linalg.inv(_M2)


def _to_linear(c: np.ndarray) -> np.ndarray:
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _to_srgb(c: np.ndarray) -> np.ndarray:
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def to_oklab(rgb: np.ndarray) -> np.ndarray:
    return np.cbrt(_to_linear(np.asarray(rgb, np.float64)) @ _M1.T) @ _M2.T


def from_oklab(lab: np.ndarray) -> np.ndarray:
    lms = (np.asarray(lab, np.float64) @ _M2_INV.T) ** 3
    return _to_srgb(lms @ _M1_INV.T)


def _oklab_to_linear_rgb(lightness: float, a: float, b: float) -> np.ndarray:
    lms = (np.array([lightness, a, b], np.float64) @ _M2_INV.T) ** 3
    return lms @ _M1_INV.T


def fit_srgb_oklab(lightness: float, chroma: float, hue_deg: float) -> np.ndarray:
    """Переводит (L, C, H°) в sRGB, сжимая хрому до границы гамута при неизменных L и H."""
    lightness = float(np.clip(lightness, 0.02, 0.98))
    chroma = max(float(chroma), 0.0)
    rad = np.deg2rad(hue_deg)
    ca, cb = float(np.cos(rad)), float(np.sin(rad))

    rgb_lin = _oklab_to_linear_rgb(lightness, chroma * ca, chroma * cb)
    if np.all((rgb_lin >= -1e-5) & (rgb_lin <= 1.0 + 1e-5)):
        return _to_srgb(rgb_lin).astype(np.float32)

    lo, hi = 0.0, chroma
    for _ in range(10):
        mid = 0.5 * (lo + hi)
        test = _oklab_to_linear_rgb(lightness, mid * ca, mid * cb)
        if np.all((test >= 0.0) & (test <= 1.0)):
            lo = mid
        else:
            hi = mid
    rgb_lin = _oklab_to_linear_rgb(lightness, lo * ca, lo * cb)
    return _to_srgb(rgb_lin).astype(np.float32)


# ---------- слот предпочтений сцены ----------


@dataclass(slots=True, frozen=True)
class FreePaletteSpec:
    """Ограничения и характер генерации палитр для конкретной сцены."""

    style: str = "pigment"  # "pigment" (тёмные якоря 0/5) | "glow" (все 6 светящиеся)
    light: tuple[float, float] = (0.16, 0.91)
    chroma: tuple[float, float] = (0.05, 0.18)
    hues: tuple[float, float] | None = None  # разрешённый сектор оттенков (start°, end°) против часовой


def _parse_range(text: str, lo_lim: float, hi_lim: float, wrap_360: bool = False) -> tuple[float, float] | None:
    if ".." not in text:
        return None
    left, _, right = text.partition("..")
    try:
        a, b = float(left.strip()), float(right.strip())
    except ValueError:
        return None
    if not (np.isfinite(a) and np.isfinite(b)):
        return None
    if wrap_360:
        a, b = a % 360.0, b % 360.0
        if (b - a) % 360.0 < 15.0:
            return None
        return (a, b)
    a = float(np.clip(a, lo_lim, hi_lim))
    b = float(np.clip(b, lo_lim, hi_lim))
    if b <= a + 0.02:
        return None
    return (a, b)


def parse_free_palette(text: str) -> dict:
    """Разбирает `// free-palette: style=pigment, light=0.14..0.92, chroma=0.05..0.17, hues=120..330`."""
    result: dict = {}
    for part in text.split(","):
        key, _, raw = part.partition("=")
        key = key.strip().lower()
        val = raw.strip()
        if not val:
            continue
        if key == "style" and val.lower() in ("pigment", "glow"):
            result["style"] = val.lower()
        elif key == "light":
            r = _parse_range(val, 0.06, 0.98)
            if r is not None:
                result["light"] = list(r)
        elif key == "chroma":
            r = _parse_range(val, 0.02, 0.30)
            if r is not None:
                result["chroma"] = list(r)
        elif key == "hues":
            r = _parse_range(val, 0.0, 360.0, wrap_360=True)
            if r is not None:
                result["hues"] = list(r)
    return result


def _minimal_hue_arc(hues_deg: np.ndarray, pad: float = 22.0) -> tuple[float, float] | None:
    """Кратчайшая дуга (start°, end°), покрывающая все оттенки + запас pad°; None, если > 260°."""
    if hues_deg.size == 0:
        return None
    ang = np.sort(hues_deg % 360.0)
    gaps = np.diff(np.concatenate([ang, [ang[0] + 360.0]]))
    idx = int(np.argmax(gaps))
    largest_gap = float(gaps[idx])
    span = 360.0 - largest_gap
    if span + 2.0 * pad >= 270.0:
        return None
    start = (float(ang[(idx + 1) % ang.size]) - pad) % 360.0
    end = (float(ang[idx]) + pad) % 360.0
    return (start, end)


def infer_scene_spec(
    native_colors,
    extra_palettes: list | None = None,
    explicit: dict | None = None,
    adapt_weights: dict | None = None,
) -> FreePaletteSpec:
    """Строит профиль генерации для сцены: сначала автовывод из её палитр, поверх — `// free-palette:`."""
    explicit = explicit or {}
    native = np.asarray(native_colors, np.float64)
    lab_native = to_oklab(native)
    l_nat = lab_native[:, 0]
    c_nat = np.hypot(lab_native[:, 1], lab_native[:, 2])

    # Если у сцены есть собственные палитры (как 6 палитр у «Красок»), берём общий конверт с родной.
    all_labs = [lab_native]
    for pal in (extra_palettes or []):
        arr = np.asarray(pal, np.float64)
        if arr.shape == (N_COLORS, 3):
            all_labs.append(to_oklab(arr))
    stacked = np.concatenate(all_labs, axis=0)
    l_all = stacked[:, 0]
    c_all = np.hypot(stacked[:, 1], stacked[:, 2])

    l_min_nat = float(l_nat.min())
    style = "pigment" if l_min_nat <= 0.30 else "glow"

    if style == "pigment":
        l_lo = float(np.clip(np.percentile(l_all, 5), 0.12, 0.28))
        l_hi = float(np.clip(np.percentile(l_all, 95), 0.80, 0.94))
        c_lo = float(np.clip(np.percentile(c_all, 15), 0.04, 0.10))
        c_hi = float(np.clip(np.percentile(c_all, 90) + 0.025, 0.13, 0.21))
    else:
        l_lo = float(np.clip(np.percentile(l_all, 10), 0.36, 0.56))
        l_hi = float(np.clip(np.percentile(l_all, 90), 0.76, 0.86))
        c_lo = float(np.clip(np.percentile(c_all, 15), 0.09, 0.17))
        c_hi = float(np.clip(np.percentile(c_all, 90) + 0.02, 0.18, 0.29))

    # Если у сцены явно отключён сдвиг теплоты (`// adapt: warmth=0`, как у «Авроры»),
    # автоматически удерживаем генератор в её родном секторе оттенков.
    hues: tuple[float, float] | None = None
    if adapt_weights and float(adapt_weights.get("warmth", 1.0)) <= 0.05:
        strong = c_nat > 0.04
        if np.any(strong):
            h_deg = np.degrees(np.arctan2(lab_native[strong, 2], lab_native[strong, 1])) % 360.0
            hues = _minimal_hue_arc(h_deg, pad=24.0)

    if "style" in explicit and explicit["style"] in ("pigment", "glow"):
        style = explicit["style"]
    if "light" in explicit and len(explicit["light"]) == 2:
        l_lo, l_hi = float(explicit["light"][0]), float(explicit["light"][1])
    if "chroma" in explicit and len(explicit["chroma"]) == 2:
        c_lo, c_hi = float(explicit["chroma"][0]), float(explicit["chroma"][1])
    if "hues" in explicit and len(explicit["hues"]) == 2:
        hues = (float(explicit["hues"][0]) % 360.0, float(explicit["hues"][1]) % 360.0)

    return FreePaletteSpec(style=style, light=(l_lo, l_hi), chroma=(c_lo, c_hi), hues=hues)


# ---------- охранники эстетики ----------


def project_hue_to_sector(hue_deg: float, sector: tuple[float, float] | None) -> float:
    """Мягко переносит оттенок в разрешённый сектор сцены (start°, end°) без «слипания» на краях."""
    hue_deg = hue_deg % 360.0
    if sector is None:
        return hue_deg
    start, end = sector[0] % 360.0, sector[1] % 360.0
    span = (end - start) % 360.0
    if span < 15.0 or span >= 359.0:
        return hue_deg
    rel = (hue_deg - start) % 360.0
    if rel <= span:
        return hue_deg
    # Внешнюю дугу плавно складываем внутрь сектора (с отступом 8% от краёв).
    outside = (rel - span) / (360.0 - span)  # 0..1
    folded = 1.0 - abs(2.0 * outside - 1.0)  # треугольная волна 0 → 1 → 0
    return (start + (0.08 + 0.84 * folded) * span) % 360.0


def guard_color(
    lightness: float, chroma: float, hue_deg: float, sector: tuple[float, float] | None = None,
) -> tuple[float, float, float]:
    """Обход эстетических ловушек: болотно-оливковая и грязно-бурая зоны, агрессивный красный."""
    h = project_hue_to_sector(hue_deg, sector)
    l_val, c_val = lightness, chroma

    # 1. Болотно-оливковый сектор (OKLab 92°..136° на низкой и средней светлоте).
    if 92.0 <= h <= 136.0 and l_val < 0.78 and c_val > 0.035:
        depth = 1.0 - abs(h - 114.0) / 22.0  # 1 в центре ловушки
        if h < 114.0:
            # Сдвигаем к благородному золоту/охре или (в тенях) к глубокой бронзе.
            if l_val >= 0.42:
                h = 84.0 - 4.0 * (1.0 - depth)
                l_val = min(0.88, l_val + 0.06 * depth)
            else:
                h = 52.0
                l_val = max(0.14, l_val - 0.04 * depth)
        else:
            # Сдвигаем к насыщенному изумруду/малахиту.
            h = 148.0 + 6.0 * (1.0 - depth)
        h = project_hue_to_sector(h, sector)

    # 2. Плоский буро-картонный сектор (OKLab 48°..84° на средней светлоте и низкой хроме).
    if 48.0 <= h <= 84.0 and 0.34 < l_val < 0.62 and 0.03 < c_val < 0.115:
        if h < 66.0:
            # Уводим в живую терракоту/медь.
            h = 42.0 + (h - 48.0) * 0.4
            c_val = min(0.16, c_val + 0.028)
        else:
            # Уводим в светлое тёплое золото.
            l_val = min(0.74, l_val + 0.09)
            c_val = min(0.15, c_val + 0.02)
        h = project_hue_to_sector(h, sector)

    # 3. Умеренность яркого красного (безопасность вспышек и отсутствие кислотности).
    if 18.0 <= h <= 42.0 and l_val > 0.62:
        c_val = min(c_val, 0.22)

    return l_val, c_val, h


# ---------- вкусовой калибратор ----------

TASTE_WEIGHTS = np.array([1.0, 0.9, 0.75, 0.9, 0.85, 0.55], np.float64)
TASTE_SIGMA = 0.34  # радиус влияния примера по схожести отрывка
MAX_TASTE_EXAMPLES = 90


def oklab_palette_distance(colors_a, colors_b) -> float:
    """Перцептивное расстояние между двумя 6-цветными палитрами в OKLab (0..1, без привязки к порядку)."""
    la = to_oklab(np.asarray(colors_a, np.float64))
    lb = to_oklab(np.asarray(colors_b, np.float64))
    d = np.linalg.norm(la[:, None, :] - lb[None, :, :], axis=-1)
    chamfer = 0.5 * (float(d.min(axis=1).mean()) + float(d.min(axis=0).mean()))
    return float(np.clip(chamfer / 0.45, 0.0, 1.0))


@dataclass(slots=True)
class TasteTarget:
    pull_hue: float = 0.0  # 0..0.85 — сила притяжения оттенка и ширины гармонии
    hue_deg: float = 0.0
    accent_delta: float = 0.0
    spread_deg: float = 60.0
    pull_lc: float = 0.0  # 0..0.75 — сила притяжения светлоты/насыщенности (только своя сцена)
    mean_l: float = 0.55
    mean_c: float = 0.12
    dislikes: tuple[tuple[float, float], ...] = ()  # ((hue_deg, weight), ...) — локальные зоны отталкивания


def _circ_mean_deg(angles_deg: list[float], weights: list[float]) -> float:
    rad = np.deg2rad(angles_deg)
    w = np.asarray(weights, np.float64)
    sx = float((np.cos(rad) * w).sum())
    sy = float((np.sin(rad) * w).sum())
    if sx * sx + sy * sy < 1e-12:
        return angles_deg[0] % 360.0 if angles_deg else 0.0
    return float(np.degrees(np.arctan2(sy, sx)) % 360.0)


def _ang_diff_deg(target: float, source: float) -> float:
    """Кратчайшая знаковая разность углов (target - source) в [-180, 180]."""
    return float(((target - source + 180.0) % 360.0) - 180.0)


def summarize_palette_oklab(colors) -> tuple[float, float, float, float, float]:
    """Снимает с 6 RGB-цветов (primary_hue°, accent_delta°, spread°, mean_L, mean_C)."""
    lab = to_oklab(np.asarray(colors, np.float64))
    l_arr = lab[:, 0]
    c_arr = np.hypot(lab[:, 1], lab[:, 2])
    h_deg = np.degrees(np.arctan2(lab[:, 2], lab[:, 1])) % 360.0

    # Основной тон — круговое среднее богатых средних тонов (игнорируя почти чёрные и белые).
    mid_w = c_arr * (0.25 + 0.75 * np.sin(np.pi * np.clip(l_arr, 0.0, 1.0)))
    if float(mid_w.sum()) < 1e-5:
        primary = 210.0
    else:
        primary = _circ_mean_deg(h_deg.tolist(), mid_w.tolist())

    # Акцент — самый светлый и живой цвет дуги.
    accent_score = l_arr * (0.35 + 3.0 * c_arr)
    accent_idx = int(np.argmax(accent_score))
    accent_delta = _ang_diff_deg(float(h_deg[accent_idx]), primary)

    # Размах оттенков внутри палитры (аналоговая ≈ 25°, контрастная ≈ 90°+).
    diffs = [abs(_ang_diff_deg(float(h), primary)) for h in h_deg]
    spread = float(np.average(diffs, weights=np.maximum(c_arr, 0.01)))
    return primary, accent_delta, spread, float(l_arr.mean()), float(c_arr.mean())


def taste_pull(fingerprint: np.ndarray, scene_name: str, examples: list[dict]) -> TasteTarget:
    """Вычисляет поле вкуса для отрывка и сцены: притяжение лайков и зоны отталкивания дизлайков."""
    if not examples:
        return TasteTarget()
    fp = np.asarray(fingerprint, np.float64)
    hues, hue_w = [], []
    accents, spreads = [], []
    lc_w, l_vals, c_vals = [], [], []
    dislikes: list[tuple[float, float]] = []
    two_s2 = 2.0 * TASTE_SIGMA * TASTE_SIGMA
    n = max(1, len(examples) - 1)

    for idx, ex in enumerate(examples):
        ex_fp = ex.get("features")
        ex_cols = ex.get("colors")
        if not isinstance(ex_fp, list) or len(ex_fp) != len(TASTE_WEIGHTS):
            continue
        if not isinstance(ex_cols, list) or len(ex_cols) != N_COLORS:
            continue
        diff = fp - np.asarray(ex_fp, np.float64)
        dist2 = float((TASTE_WEIGHTS * diff * diff).sum())
        w_music = float(np.exp(-dist2 / two_s2))
        if w_music < 0.05:
            continue
        recency = 0.78 + 0.22 * (idx / n)
        w_eff = w_music * recency
        same_scene = bool(scene_name) and ex.get("scene") == scene_name
        sign = -1 if int(ex.get("sign", 1)) < 0 else 1
        primary, accent_d, spread, mean_l, mean_c = summarize_palette_oklab(ex_cols)

        if sign < 0:
            w_dis = w_eff * (1.0 if same_scene else 0.30)
            dislikes.append((primary, w_dis))
            continue

        w_h = w_eff * (1.0 if same_scene else 0.25)
        hues.append(primary)
        hue_w.append(w_h)
        accents.append(accent_d)
        spreads.append(spread)
        if same_scene:
            lc_w.append(w_eff)
            l_vals.append(mean_l)
            c_vals.append(mean_c)

    if hue_w:
        total_h = float(sum(hue_w))
        pull_h = float(0.85 * (1.0 - np.exp(-total_h * 0.9)))
        target_hue = _circ_mean_deg(hues, hue_w)
        target_accent = float(np.average(accents, weights=hue_w))
        target_spread = float(np.average(spreads, weights=hue_w))
    else:
        pull_h, target_hue, target_accent, target_spread = 0.0, 0.0, 0.0, 60.0

    if lc_w:
        total_lc = float(sum(lc_w))
        pull_lc = float(0.75 * (1.0 - np.exp(-total_lc * 0.9)))
        target_l = float(np.average(l_vals, weights=lc_w))
        target_c = float(np.average(c_vals, weights=lc_w))
    else:
        pull_lc, target_l, target_c = 0.0, 0.55, 0.12

    return TasteTarget(
        pull_hue=pull_h,
        hue_deg=target_hue,
        accent_delta=target_accent,
        spread_deg=target_spread,
        pull_lc=pull_lc,
        mean_l=target_l,
        mean_c=target_c,
        dislikes=tuple(dislikes),
    )


def taste_preset_delta(
    preset_name: str, preset_colors, fingerprint: np.ndarray, scene_name: str, examples: list[dict],
) -> float:
    """Поправка к дистанции пресета в AUTO: отрицательная — бонус лайков, положительная — штраф дизлайков."""
    if not examples:
        return 0.0
    fp = np.asarray(fingerprint, np.float64)
    two_s2 = 2.0 * TASTE_SIGMA * TASTE_SIGMA
    n = max(1, len(examples) - 1)
    like_s = 0.0
    dislike_s = 0.0

    for idx, ex in enumerate(examples):
        ex_fp = ex.get("features")
        ex_cols = ex.get("colors")
        if not isinstance(ex_fp, list) or len(ex_fp) != len(TASTE_WEIGHTS):
            continue
        if not isinstance(ex_cols, list) or len(ex_cols) != N_COLORS:
            continue
        diff = fp - np.asarray(ex_fp, np.float64)
        dist2 = float((TASTE_WEIGHTS * diff * diff).sum())
        w_music = float(np.exp(-dist2 / two_s2))
        if w_music < 0.06:
            continue
        recency = 0.78 + 0.22 * (idx / n)
        same_scene = bool(scene_name) and ex.get("scene") == scene_name
        sign = -1 if int(ex.get("sign", 1)) < 0 else 1
        exact = bool(ex.get("preset")) and ex.get("preset") == preset_name
        if exact:
            match = 1.0
        else:
            pal_d = oklab_palette_distance(preset_colors, ex_cols)
            match = max(0.0, 1.0 - pal_d / 0.45) * 0.72
        if match <= 0.01:
            continue
        if sign > 0:
            like_s += w_music * recency * (1.0 if same_scene else 0.35) * match
        else:
            dislike_s += w_music * recency * (1.0 if same_scene else 0.45) * match

    bonus = 0.18 * (1.0 - float(np.exp(-like_s * 0.9))) if like_s > 0.0 else 0.0
    penalty = 0.42 * (1.0 - float(np.exp(-dislike_s * 1.15))) if dislike_s > 0.0 else 0.0
    return float(penalty - bonus)


def scene_taste_score(scene_name: str, fingerprint: np.ndarray, examples: list[dict]) -> float:
    """Вкусовой рейтинг сцены для отрывка (-1..+1): полный вес при автосмене, слабый при ручных кликах."""
    if not examples or not scene_name:
        return 0.0
    fp = np.asarray(fingerprint, np.float64)
    two_s2 = 2.0 * TASTE_SIGMA * TASTE_SIGMA
    n = max(1, len(examples) - 1)
    score = 0.0
    for idx, ex in enumerate(examples):
        if ex.get("scene") != scene_name:
            continue
        ex_fp = ex.get("features")
        if not isinstance(ex_fp, list) or len(ex_fp) != len(TASTE_WEIGHTS):
            continue
        diff = fp - np.asarray(ex_fp, np.float64)
        dist2 = float((TASTE_WEIGHTS * diff * diff).sum())
        w_music = float(np.exp(-dist2 / two_s2))
        if w_music < 0.06:
            continue
        recency = 0.78 + 0.22 * (idx / n)
        sign = -1 if int(ex.get("sign", 1)) < 0 else 1
        auto_ctx = bool(ex.get("scene_auto", False))
        # Без автосмены клик — про палитру, а не про сцену: дизлайк не штрафует сцену, лайк даёт лишь слабый намёк.
        ctx_w = 1.0 if auto_ctx else (0.10 if sign > 0 else 0.0)
        score += sign * w_music * recency * ctx_w
    return float(np.tanh(score * 0.85))


def prune_conflicting_taste(
    examples: list[dict], *, sign: int, scene: str, features: list[float], colors,
) -> list[dict]:
    """Гасит старые примеры противоположного знака на похожей музыке и цветах (когда вкус изменился)."""
    if not examples:
        return []
    fp = np.asarray(features, np.float64)
    kept: list[dict] = []
    for ex in examples:
        ex_sign = -1 if int(ex.get("sign", 1)) < 0 else 1
        if ex_sign == sign:
            kept.append(ex)
            continue
        ex_fp = ex.get("features")
        ex_cols = ex.get("colors")
        if not isinstance(ex_fp, list) or len(ex_fp) != len(TASTE_WEIGHTS) or not isinstance(ex_cols, list):
            kept.append(ex)
            continue
        same_scene = (not scene) or (ex.get("scene") == scene)
        diff = fp - np.asarray(ex_fp, np.float64)
        dist2 = float((TASTE_WEIGHTS * diff * diff).sum())
        if same_scene and dist2 < 0.20 and oklab_palette_distance(colors, ex_cols) < 0.28:
            continue
        kept.append(ex)
    return kept


# ---------- синтез 6-цветной палитры ----------

# 4 схемы гармонии по кольцу 0..5 (база 0, средние 1-2, пик 3, ответный тон 4, возврат 5).
_SCHEMES: tuple[tuple[float, ...], ...] = (
    (-22.0, -8.0, 8.0, 28.0, 16.0, -16.0),       # 0: аналоговая (спокойная, цельная)
    (-14.0, 0.0, 18.0, 152.0, 174.0, -20.0),     # 1: киношная тепло/холод (комплементарный акцент)
    (-18.0, 0.0, 24.0, 138.0, -142.0, -24.0),    # 2: сплит-комплементарная (выразительная)
    (-16.0, 14.0, 118.0, 142.0, 242.0, -26.0),   # 3: ювелирная триада (насыщенная, плотная)
)

# Дуги светлоты (нормированные 0..1 внутри [L_min, L_max]) и множители хромы по позициям 0..5.
_PIGMENT_L = np.array([0.00, 0.22, 0.48, 0.91, 0.70, 0.12], np.float64)
_PIGMENT_C = np.array([0.45, 0.88, 1.00, 0.62, 0.92, 0.50], np.float64)
_GLOW_L = np.array([0.12, 0.42, 0.72, 0.94, 0.60, 0.22], np.float64)
_GLOW_C = np.array([0.90, 1.00, 1.00, 0.88, 0.98, 0.92], np.float64)


def _fit_glow_oklab(lightness: float, chroma: float, hue_deg: float, l_lo: float, l_hi: float) -> np.ndarray:
    """Подбирает светлоту свечения в [l_lo, l_hi], чтобы синий/фиолет/красный не выбеливались у границы sRGB."""
    best_rgb = fit_srgb_oklab(lightness, chroma, hue_deg)
    best_lab = to_oklab(best_rgb[None, :])[0]
    best_c = float(np.hypot(best_lab[1], best_lab[2]))
    if best_c >= 0.78 * chroma:
        return best_rgb
    # Если sRGB-конус у высокой светлоты срезал хрому (как у синего/пурпурного при L>0.75),
    # мягко спускаемся к каспу оттенка, сохраняя живое свечение вместо белого ореола.
    for step in range(1, 7):
        cand_l = max(l_lo, lightness - 0.055 * step)
        cand_rgb = fit_srgb_oklab(cand_l, chroma, hue_deg)
        cand_lab = to_oklab(cand_rgb[None, :])[0]
        cand_c = float(np.hypot(cand_lab[1], cand_lab[2]))
        if cand_c > best_c + 0.008:
            best_rgb, best_c = cand_rgb, cand_c
            if best_c >= 0.82 * chroma:
                break
        if cand_l <= l_lo + 1e-4:
            break
    return best_rgb


def generate_palette(
    *,
    energy: float,
    punch: float,
    density: float,
    brightness: float,
    valence: float,
    pitch_h: float,
    pitch_w: float,
    chord_hue: float,
    spec: FreePaletteSpec,
    chapter: int = 0,
    home_hue: float | None = None,
    delta_warm: float = 0.0,
    contrast_strength: float = 0.65,
    taste_examples: list[dict] | None = None,
    scene_name: str = "",
    variation: int = 0,
) -> tuple[np.ndarray, float]:
    """Синтезирует 6 гармоничных RGB-цветов в OKLab под текущий отрывок, сцену и вкус.

    Возвращает `(colors[6, 3] float32, base_hue_deg)`.
    """
    energy = float(np.clip(energy, 0.0, 1.0))
    punch = float(np.clip(punch, 0.0, 1.0))
    density = float(np.clip(density, 0.0, 1.0))
    brightness = float(np.clip(brightness, 0.0, 1.0))
    valence = float(np.clip(valence, -0.5, 0.5))
    pitch_h = float(np.clip(pitch_h, 0.0, 1.0))
    pitch_w = float(np.clip(pitch_w, 0.0, 1.0))
    contrast_strength = float(np.clip(contrast_strength, 0.0, 1.0))

    # 1. Базовый тон из эмоции музыки (валентность + тембр + энергия) + индивидуальность от тонального центра.
    # Непрерывная «благородная дуга» [162°..440°] (изумруд → океан → кобальт → аметист → гранат → терракота → янтарь → золото)
    # охватывает весь выразительный спектр и не переходит через болотный сектор 92°..136°.
    arousal = 0.65 * energy + 0.35 * punch
    raw_warm = 3.6 * valence + 0.45 * (brightness - 0.5) + 0.20 * (energy - 0.5)
    w_pos = 0.5 * (1.0 + float(np.tanh(raw_warm)))  # 0 — холодный минор, 1 — тёплый мажор
    h_cool = float(np.clip(225.0 - 60.0 * (brightness - 0.45) + 165.0 * max(arousal - 0.35, 0.0), 162.0, 348.0))
    h_warm = float(np.clip(408.0 + 36.0 * brightness - 26.0 * max(arousal - 0.50, 0.0), 392.0, 444.0))
    center_hue = (h_cool * (1.0 - w_pos) + h_warm * w_pos) % 360.0
    # Тональный центр даёт трекам свою индивидуальность (±28°), не ломая эмоциональный сектор.
    tonal_offset = (float(chord_hue % 1.0) - 0.5) * 56.0
    if variation > 0:
        # Золотое сечение по кругу: каждый клик 🎲 даёт заметно свежую, не повторяющуюся гамму.
        var_shift = ((variation * 137.508) % 360.0)
        h0 = (center_hue + tonal_offset + var_shift) % 360.0
    elif chapter > 0 and home_hue is not None:
        # Гармонический поворот главы B/C/D относительно домашней A: цельность вместо лотереи.
        turn = 70.0 + 100.0 * contrast_strength + (20.0 if abs(delta_warm) > 0.25 else 0.0)
        direction = 1.0 if delta_warm > 0.06 else (-1.0 if delta_warm < -0.06 else (1.0 if chapter % 2 == 1 else -1.0))
        extra = 28.0 * ((chapter - 1) // 2) * direction
        h0 = (home_hue + direction * turn + extra) % 360.0
    else:
        h0 = (center_hue + tonal_offset) % 360.0

    # 2. Вкусовой профиль: притяжение к лайкам и обход зон отталкивания дизлайков.
    fp = np.array([energy, punch, density, brightness, 0.5 + valence, pitch_h if pitch_w > 0.1 else 0.5], np.float64)
    taste = taste_pull(fp, scene_name, taste_examples or [])
    eff_pull = taste.pull_hue * (0.35 if variation > 0 else 1.0)
    if chapter > 0 and home_hue is not None:
        # На новых главах оставляем половину свободы ради контраста между куплетом и припевом.
        eff_pull *= 0.45

    if taste.dislikes:
        # Оценка кандидатов по кругу в OKLab: близко к музыке + тянется к лайкам − избегает дизлайков и болота.
        h_base = project_hue_to_sector(h0, spec.hues)
        candidates = [h_base] + [(h_base + k * 20.0) % 360.0 for k in range(1, 18)]
        if eff_pull > 0.05:
            candidates.append(taste.hue_deg)
        music_w = 1.05 if (chapter > 0 and home_hue is not None) else (0.95 if variation > 0 else 0.85)
        best_h, best_score = h_base, -1e9
        for raw_h in candidates:
            hc = project_hue_to_sector(raw_h, spec.hues)
            m_fit = float(np.cos(np.deg2rad(_ang_diff_deg(hc, h_base))))
            like_b = 0.0
            if eff_pull > 0.0:
                like_b = eff_pull * 1.15 * float(np.exp(-(_ang_diff_deg(hc, taste.hue_deg) / 48.0) ** 2))
            dis_sum = sum(
                dw * float(np.exp(-(_ang_diff_deg(hc, dh) / 42.0) ** 2))
                for dh, dw in taste.dislikes
            )
            dis_pen = 1.85 * (1.0 - float(np.exp(-dis_sum * 1.15))) if dis_sum > 0.0 else 0.0
            swamp_pen = 0.35 if 94.0 <= hc <= 134.0 else 0.0
            sc = music_w * m_fit + like_b - dis_pen - swamp_pen
            if sc > best_score:
                best_score, best_h = sc, hc
        h0 = best_h
    else:
        if eff_pull > 0.0:
            h0 = (h0 + _ang_diff_deg(taste.hue_deg, h0) * eff_pull) % 360.0
        h0 = project_hue_to_sector(h0, spec.hues)

    # 3. Выбор схемы гармонии по плотности/панчу (и ширине гармонии из вкуса).
    drama = 0.55 * punch + 0.45 * density
    if taste.pull_hue > 0.25 and variation == 0:
        # Если пользователь предпочитает узкие аналоговые или широкие контрастные палитры — учитываем.
        taste_drama = float(np.clip((taste.spread_deg - 20.0) / 85.0, 0.0, 1.0))
        drama = drama * (1.0 - 0.5 * taste.pull_hue) + taste_drama * (0.5 * taste.pull_hue)
    if variation > 0:
        scheme_idx = (int(drama * 3.0) + variation) % len(_SCHEMES)
    elif drama < 0.30:
        scheme_idx = 0
    elif drama < 0.58:
        scheme_idx = 1
    elif drama < 0.80 or spec.style == "pigment":
        scheme_idx = 2
    else:
        scheme_idx = 3
    offsets = list(_SCHEMES[scheme_idx])

    # Если у вкуса есть выраженный угол акцента — подтягиваем акцентные позиции 3–4 к нему.
    if taste.pull_hue > 0.25 and variation == 0:
        offsets[3] = offsets[3] + _ang_diff_deg(taste.accent_delta, offsets[3]) * (0.55 * taste.pull_hue)
        offsets[4] = offsets[4] + _ang_diff_deg(taste.accent_delta + 14.0, offsets[4]) * (0.40 * taste.pull_hue)

    # 4. Кривая светлоты и насыщенности по слоту сцены (pigment vs glow).
    l_lo, l_hi = spec.light
    c_lo, c_hi = spec.chroma
    l_curve = _PIGMENT_L.copy() if spec.style == "pigment" else _GLOW_L.copy()
    c_curve = _PIGMENT_C.copy() if spec.style == "pigment" else _GLOW_C.copy()

    # Музыкальный сдвиг светлоты (валентность + высота мелодии + яркость) и хромы (энергия + панч).
    pitch_delta = (pitch_h - 0.5) * pitch_w
    l_shift = float(np.clip(0.14 * valence + 0.10 * pitch_delta + 0.07 * (brightness - 0.5), -0.10, 0.12))
    base_c = 0.56 if spec.style == "glow" else 0.32
    c_drive = float(np.clip(base_c + 0.38 * energy + 0.22 * punch, 0.25, 1.0))
    target_c = c_lo + (c_hi - c_lo) * c_drive

    # Притяжение светлоты и хромы к вкусовым примерам ЭТОЙ сцены (внутри допустимого слота).
    if taste.pull_lc > 0.0:
        eff_lc = taste.pull_lc * (0.35 if variation > 0 else 1.0)
        cur_mean_l = l_lo + (l_hi - l_lo) * float(l_curve.mean())
        l_shift += float(np.clip((taste.mean_l - cur_mean_l) * eff_lc, -0.10, 0.10))
        target_c = float(np.clip(target_c + (taste.mean_c * 1.25 - target_c) * eff_lc, c_lo, c_hi))

    # 5. Синтез 6 цветов через охранников эстетики и точный gamut-mapping.
    colors = np.zeros((N_COLORS, 3), np.float32)
    for i in range(N_COLORS):
        # В режиме pigment якорь 0 и пик 3 держим у краёв коридора, чтобы не терялся контраст объёма.
        mid_mask = 0.25 if (spec.style == "pigment" and i in (0, 3, 5)) else 1.0
        l_i = float(np.clip(l_lo + (l_hi - l_lo) * l_curve[i] + l_shift * mid_mask, l_lo, l_hi))
        c_i = float(np.clip(target_c * c_curve[i], c_lo * 0.65, c_hi))
        h_i = (h0 + offsets[i]) % 360.0
        l_g, c_g, h_g = guard_color(l_i, c_i, h_i, spec.hues)
        l_g = float(np.clip(l_g, l_lo, l_hi))
        c_g = float(np.clip(c_g, c_lo * 0.55, c_hi))
        if spec.style == "glow":
            colors[i] = _fit_glow_oklab(l_g, c_g, h_g, l_lo, l_hi)
        else:
            colors[i] = fit_srgb_oklab(l_g, c_g, h_g)

    return colors, float(h0)
