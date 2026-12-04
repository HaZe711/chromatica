"""Скачанные треки: библиотека файлов, офлайн-анализ и воспроизведение.

Файл можно разобрать заранее и целиком, поэтому здесь известно то, что вживую
приходится угадывать: доли, сильные доли, части трека (A/B/A/B…) и кривая
громкости. Анализ кэшируется в `cache/analysis`. Пока трек играет в
плеере интерфейса, музыкальные часы берутся из этой разметки (`TrackPlayback`).
"""

from __future__ import annotations

import hashlib
import json
import logging
import queue
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np

from chromatica.analysis.clock import BASS_WEIGHT, BEATS_PER_BAR, PHRASE_BARS, ClockState

AUDIO_EXTENSIONS = {".mp3", ".flac", ".wav", ".ogg", ".opus"}
CACHE_DIR = Path(__file__).resolve().parent.parent / "cache" / "analysis"
ANALYSIS_VERSION = 1
HITS_VERSION = 1
SR = 22050
HOP = 512
HITS_SR = 44100  # удары ищутся живым анализатором: ему нужны верха до 20 кГц
HIT_LAG = 0.03  # секунд: детектор замечает удар чуть позже его начала

log = logging.getLogger(__name__)


def parse_name(stem: str) -> tuple[str, str]:
    """«Artist_-_Title_12345678» → ("Artist", "Title")."""
    name = re.sub(r"[_ ]\d{6,}$", "", stem).replace("_", " ").strip()
    artist, sep, title = name.partition(" - ")
    return (artist.strip(), title.strip()) if sep else ("", name)


def _unit_columns(x: np.ndarray) -> np.ndarray:
    return x / np.maximum(np.linalg.norm(x, axis=0, keepdims=True), 1e-9)


def _downbeat_phase(chroma_beats: np.ndarray, bass_beats: np.ndarray) -> tuple[int, float]:
    """Какая из 4 долей — сильная: на ней чаще меняется гармония и бьёт бас."""
    c = _unit_columns(chroma_beats)
    change = np.zeros(c.shape[1])
    change[1:] = 1.0 - np.sum(c[:, 1:] * c[:, :-1], axis=0)
    change /= change.mean() + 1e-9
    bass = bass_beats / (bass_beats.mean() + 1e-9)
    evidence = change + 0.5 * bass
    scores = np.array([evidence[p::BEATS_PER_BAR].mean() for p in range(BEATS_PER_BAR)])
    best = int(np.argmax(scores))
    confidence = float((scores[best] - np.sort(scores)[-2]) / (scores[best] + 1e-9))
    return best, confidence


def _checkerboard_novelty(ssm: np.ndarray, half: int) -> np.ndarray:
    """Новизна по диагонали матрицы сходства: где «до» не похоже на «после»."""
    n = ssm.shape[0]
    idx = np.arange(-half, half)
    sign = np.sign(idx + 0.5)
    gauss = np.exp(-0.5 * ((idx + 0.5) / (half * 0.6)) ** 2)
    kernel = np.outer(sign * gauss, sign * gauss)
    padded = np.pad(ssm, half, mode="edge")
    novelty = np.array([np.sum(padded[i : i + 2 * half, i : i + 2 * half] * kernel) for i in range(n)])
    return np.maximum(novelty, 0.0)


def _segments(features: np.ndarray, min_len: int = 4) -> list[tuple[int, int]]:
    """Границы частей по тактам: пики новизны не ближе min_len тактов."""
    n = features.shape[1]
    if n < 2 * min_len:
        return [(0, n)]
    ssm = features.T @ features
    novelty = _checkerboard_novelty(ssm, half=4)
    threshold = novelty.mean() + 0.5 * novelty.std()
    peaks = []
    for i in range(1, n):
        lo, hi = max(0, i - min_len), min(n, i + min_len + 1)
        if novelty[i] >= threshold and novelty[i] == novelty[lo:hi].max():
            if not peaks or i - peaks[-1] >= min_len:
                peaks.append(i)
    peaks = [p for p in peaks if min_len <= p <= n - min_len]
    bounds = [0, *peaks, n]
    return list(zip(bounds[:-1], bounds[1:]))


def _label_segments(features: np.ndarray, segments: list[tuple[int, int]], threshold: float = 0.8) -> list[int]:
    """Одинаковые части — одна метка. Сравниваем такт к такту вдоль диагонали:
    повтор узнаётся по совпадению последовательности, а не только по среднему."""
    labels: list[int] = []
    representatives: list[tuple[int, int]] = []
    for start, end in segments:
        best, best_sim = -1, threshold
        for label, (r_start, r_end) in enumerate(representatives):
            length = min(end - start, r_end - r_start)
            sim = float(np.mean(np.sum(features[:, start : start + length] * features[:, r_start : r_start + length], axis=0)))
            mean_sim = float(_unit_columns(features[:, start:end].mean(axis=1, keepdims=True))[:, 0] @ _unit_columns(features[:, r_start:r_end].mean(axis=1, keepdims=True))[:, 0])
            sim = max(sim, mean_sim - 0.05)
            if sim > best_sim:
                best, best_sim = label, sim
        if best < 0:
            best = len(representatives)
            representatives.append((start, end))
        labels.append(best)
    return labels


def analyze_file(path: Path, progress: Callable[[float], None] | None = None) -> dict:
    """Полный разбор трека. Секунды везде — от начала файла."""
    import librosa  # тяжёлый импорт: только при анализе

    report = progress or (lambda value: None)
    y, sr = librosa.load(str(path), sr=SR, mono=True)
    duration = len(y) / sr
    report(0.2)

    mel = librosa.feature.melspectrogram(y=y, sr=sr, hop_length=HOP, n_mels=64)
    log_mel = librosa.power_to_db(mel, ref=np.max)
    # Как и в живых часах: темп — по всем полосам, положение долей — с усиленным басом.
    bass_env = librosa.onset.onset_strength(S=log_mel[:8], sr=sr, hop_length=HOP)
    onset_env = librosa.onset.onset_strength(S=log_mel, sr=sr, hop_length=HOP)
    tempo = float(np.atleast_1d(librosa.feature.tempo(onset_envelope=onset_env, sr=sr, hop_length=HOP))[0])
    _, beat_frames = librosa.beat.beat_track(onset_envelope=onset_env + BASS_WEIGHT * bass_env, sr=sr, hop_length=HOP, bpm=tempo)
    beats = librosa.frames_to_time(beat_frames, sr=sr, hop_length=HOP)
    report(0.5)

    chroma = librosa.feature.chroma_cqt(y=y, sr=sr, hop_length=HOP)
    mfcc = librosa.feature.mfcc(S=log_mel, n_mfcc=13)[1:]
    rms = librosa.feature.rms(y=y, hop_length=HOP)[0]
    report(0.75)

    if len(beat_frames) < 2 * BEATS_PER_BAR:
        downbeats = beats[:1]
        offset, downbeat_confidence = 0, 0.0
    else:
        chroma_beats = librosa.util.sync(chroma, beat_frames, aggregate=np.median)[:, 1:]
        bass_beats = librosa.util.sync(bass_env[None, :], beat_frames, aggregate=np.max)[0, 1:]
        offset, downbeat_confidence = _downbeat_phase(chroma_beats, bass_beats)
        downbeats = beats[offset::BEATS_PER_BAR]

    # Признаки тактов: хрома по каждой доле (ход гармонии) + тембр.
    bar_frames = librosa.time_to_frames(downbeats, sr=sr, hop_length=HOP)
    sections = []
    if len(bar_frames) >= 2:
        chroma_sync = librosa.util.sync(chroma, beat_frames, aggregate=np.mean)[:, 1:]
        timbre = librosa.util.sync(mfcc, bar_frames, aggregate=np.mean)[:, 1:-1]
        n_bars = timbre.shape[1]
        per_beat = np.zeros((12 * BEATS_PER_BAR, n_bars))
        for b in range(n_bars):
            first = offset + b * BEATS_PER_BAR
            block = chroma_sync[:, first : first + BEATS_PER_BAR]
            if block.shape[1] == BEATS_PER_BAR:
                per_beat[:, b] = _unit_columns(block).T.reshape(-1) / 2.0
        timbre = timbre - timbre.mean(axis=1, keepdims=True)
        timbre = _unit_columns(timbre / (timbre.std(axis=1, keepdims=True) + 1e-9))
        features = _unit_columns(np.vstack((per_beat, timbre * 0.8)))
        segments = _segments(features)
        labels = _label_segments(features, segments)
        bar_rms = librosa.util.sync(rms[None, :], bar_frames, aggregate=np.mean)[0, 1:-1]
        bar_db = 20.0 * np.log10(bar_rms + 1e-6)
        lo, hi = float(np.percentile(bar_db, 5)), float(bar_db.max())
        for (start, end), label in zip(segments, labels):
            sections.append(
                {
                    "start": float(downbeats[start]),
                    "end": float(downbeats[end]) if end < len(downbeats) else duration,
                    "bars": end - start,
                    "label": label,
                    "energy": round(float(np.clip((bar_db[start:end].mean() - lo) / (hi - lo + 1e-9), 0, 1)), 3),
                }
            )
    if not sections:
        sections = [{"start": 0.0, "end": duration, "bars": 0, "label": 0, "energy": 1.0}]

    # Для отрисовки: громкость каждые 0.1 с и огибающая волны.
    step = int(sr * 0.1)
    frames = len(y) // step
    blocks = y[: frames * step].reshape(frames, step)
    loudness = 20.0 * np.log10(np.sqrt((blocks**2).mean(axis=1)) + 1e-6)
    loudness = np.clip((loudness - loudness.max() + 48.0) / 48.0, 0.0, 1.0)
    peaks = np.abs(blocks).max(axis=1)
    report(1.0)

    return {
        "version": ANALYSIS_VERSION,
        "duration": round(duration, 3),
        "tempo": round(tempo, 2),
        "beats": np.round(beats, 3).tolist(),
        "downbeats": np.round(downbeats, 3).tolist(),
        "downbeat_offset": offset,
        "downbeat_confidence": round(downbeat_confidence, 3),
        "sections": sections,
        "loudness": np.round(loudness, 3).tolist(),
        "peaks": np.round(peaks / (peaks.max() + 1e-9), 3).tolist(),
        "step": 0.1,
    }


def analyze_hits(path: Path, progress: Callable[[float], None] | None = None) -> dict:
    """Удары бочки, в середине и в верхах — тем же анализатором, что и вживую,
    только по файлу целиком: для паттернов Мастерской «на каждую бочку»."""
    import librosa

    from chromatica.analysis.features import Analyzer

    report = progress or (lambda value: None)
    y, sr = librosa.load(str(path), sr=HITS_SR, mono=True)
    y = y.astype(np.float32)
    analyzer = Analyzer(sr)
    counts = {"kick": 0, "snare": 0, "hat": 0}
    hits: dict[str, list[float]] = {kind: [] for kind in counts}
    total = max(len(y) - analyzer.hop, 1)
    for i in range(0, len(y) - analyzer.hop, analyzer.hop):
        f = analyzer.process(y[i : i + analyzer.hop])
        for kind in counts:
            count = getattr(f, kind + "_count")
            if count != counts[kind]:
                counts[kind] = count
                hits[kind].append(round(max(f.time - HIT_LAG, 0.0), 3))
        if i % (analyzer.hop * 2000) == 0:
            report(i / total)
    report(1.0)
    return {"version": HITS_VERSION, **hits}


class TrackPlayback:
    """Позиция трека, который играет в плеере интерфейса, и часы по его разметке.

    Браузер присылает позицию при старте, паузе, перемотке и пару раз в
    секунду; между сообщениями позиция продолжается по часам ПК.
    """

    def __init__(self, track_id: str, analysis: dict):
        self.track_id = track_id
        self.beats = np.array(analysis["beats"], np.float64)
        self.downbeats = np.array(analysis["downbeats"], np.float64)
        self.offset = int(analysis.get("downbeat_offset", 0))
        self.tempo = float(analysis["tempo"])
        self.sections = analysis["sections"]
        self._starts = np.array([s["start"] for s in self.sections])
        # Доля, с которой начинается каждая часть: для границ на спектрограмме.
        self._start_beats = np.maximum(np.searchsorted(self.beats, self._starts - 0.05), 0)
        self.position = 0.0
        self.playing = False
        self._at = time.perf_counter()
        self.latency = 0.0  # секунд: насколько звук в колонках отстаёт от currentTime плеера

    def update(self, position: float, playing: bool) -> None:
        self.position = position
        self.playing = playing
        self._at = time.perf_counter()

    def now(self) -> float:
        elapsed = time.perf_counter() - self._at if self.playing else 0.0
        return self.position + elapsed - self.latency

    def clock_state(self) -> ClockState | None:
        if not self.playing or self.beats.size < 2:
            return None
        t = self.now()
        i = int(np.searchsorted(self.beats, t, side="right")) - 1
        if i < 0 or i >= self.beats.size - 1:
            return None
        period = self.beats[i + 1] - self.beats[i]
        phase = (t - self.beats[i]) / period
        bar = int(np.searchsorted(self.downbeats, t, side="right")) - 1
        section = int(np.searchsorted(self._starts, t, side="right")) - 1
        bar_in_section = max(0, bar - int(np.searchsorted(self.downbeats, self._starts[section] - 0.05)))
        return ClockState(
            bpm=60.0 / period,
            confidence=1.0,
            beat=i,
            phase=float(min(max(phase, 0.0), 0.999)),
            bar=max(bar, 0),
            bar_beat=(i - self.offset) % BEATS_PER_BAR,
            downbeat_confidence=1.0,
            phrase_bar=bar_in_section % PHRASE_BARS,
            section=int(self.sections[section]["label"]),
            source="track",
            part_start=int(self._start_beats[section]),
        )


def audio_count(folder: Path) -> int:
    """Сколько аудиофайлов прямо в папке (без подпапок) — для обзора папок."""
    try:
        return sum(1 for p in folder.iterdir() if p.suffix.lower() in AUDIO_EXTENSIONS and p.is_file())
    except OSError:
        return 0


class TrackLibrary:
    """Файлы из папок с музыкой (основная и дополнительные, с подпапками) и
    очередь их анализа в фоновом потоке.

    id трека — хэш пути внутри своей папки (у дополнительных — вместе с самой
    папкой), поэтому сцены и разметка не теряются при перечитывании.
    """

    def __init__(self, folder: Path, cache_dir: Path = CACHE_DIR, on_change: Callable[[], None] | None = None,
                 extra: list[Path] = ()):
        self.folder = folder
        self.extra = list(extra)
        self.cache_dir = cache_dir
        self.on_change = on_change
        self.latency = 0.0  # сдвиг сетки при воспроизведении, секунд
        self.tracks: dict[str, dict] = {}
        self._paths: dict[str, Path] = {}
        self._status: dict[str, dict] = {}  # id -> {"state": queued|analyzing|error, "progress", "message"}
        self._queue: queue.Queue[str] = queue.Queue()
        self._lock = threading.Lock()
        threading.Thread(target=self._worker, name="track-analysis", daemon=True).start()

    def _changed(self) -> None:
        if self.on_change is not None:
            self.on_change()

    @property
    def folders(self) -> list[Path]:
        return [self.folder, *self.extra]

    def set_folder(self, folder: Path) -> None:
        self.folder = folder
        self.extra = [f for f in self.extra if f != folder]
        self.scan()

    def add_folder(self, folder: Path) -> bool:
        if folder in self.folders:
            return False
        self.extra.append(folder)
        self.scan()
        return True

    def remove_folder(self, folder: Path) -> None:
        if folder in self.extra:
            self.extra.remove(folder)
            self.scan()

    def scan(self) -> None:
        tracks, paths = {}, {}
        for index, root in enumerate(self.folders):
            if not root.is_dir():
                continue
            try:
                files = sorted(p for p in root.rglob("*") if p.suffix.lower() in AUDIO_EXTENSIONS and p.is_file())
            except OSError as error:
                log.warning("Не удалось прочитать папку %s: %s", root, error)
                continue
            for path in files:
                rel = path.relative_to(root).as_posix()
                key = rel if index == 0 else f"{root.resolve()}|{rel}"  # у основной папки — как раньше
                track_id = hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]
                if track_id in tracks:
                    continue
                artist, title = parse_name(path.stem)
                tracks[track_id] = {
                    "id": track_id,
                    "path": rel,
                    "artist": artist,
                    "title": title,
                    "root": root.name or str(root),
                    "folder": path.parent.relative_to(root).as_posix() if path.parent != root else "",
                }
                paths[track_id] = path
        with self._lock:
            self.tracks, self._paths = tracks, paths
        self._changed()

    def path(self, track_id: str) -> Path | None:
        return self._paths.get(track_id)

    def _cache_path(self, path: Path) -> Path:
        stat = path.stat()
        key = hashlib.sha1(f"{path.resolve()}|{stat.st_size}|{stat.st_mtime_ns}|{ANALYSIS_VERSION}".encode("utf-8")).hexdigest()[:16]
        return self.cache_dir / f"{key}.json"

    def analysis(self, track_id: str) -> dict | None:
        path = self.path(track_id)
        if path is None:
            return None
        try:
            return json.loads(self._cache_path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def hits(self, track_id: str, progress: Callable[[float], None] | None = None) -> dict | None:
        """Удары трека; считаются при первом запросе (секунды) и кэшируются."""
        path = self.path(track_id)
        if path is None:
            return None
        cache = self._cache_path(path).with_suffix(f".hits{HITS_VERSION}.json")
        try:
            return json.loads(cache.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        result = analyze_hits(path, progress)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(result), encoding="utf-8")
        return result

    def listing(self) -> list[dict]:
        with self._lock:
            tracks = list(self.tracks.values())
        result = []
        for track in tracks:
            path = self._paths[track["id"]]
            status = self._status.get(track["id"])
            try:
                analyzed = self._cache_path(path).exists()
            except OSError:
                analyzed = False
            result.append({**track, "analyzed": analyzed, "status": status})
        return result

    def request(self, track_id: str) -> None:
        if track_id not in self._paths or self._status.get(track_id, {}).get("state") in ("queued", "analyzing"):
            return
        self._status[track_id] = {"state": "queued", "progress": 0.0}
        self._queue.put(track_id)
        self._changed()

    def _worker(self) -> None:
        while True:
            track_id = self._queue.get()
            path = self._paths.get(track_id)
            if path is None:
                self._status.pop(track_id, None)
                continue
            status = self._status[track_id] = {"state": "analyzing", "progress": 0.0}
            self._changed()

            def progress(value: float) -> None:
                status["progress"] = round(value, 2)
                self._changed()

            try:
                started = time.perf_counter()
                result = analyze_file(path, progress)
                self.cache_dir.mkdir(parents=True, exist_ok=True)
                self._cache_path(path).write_text(json.dumps(result), encoding="utf-8")
                log.info("Трек разобран за %.1f с: %s", time.perf_counter() - started, path.name)
                self._status.pop(track_id, None)
            except Exception as error:  # битый файл не должен ронять очередь
                log.warning("Не удалось разобрать %s: %s", path, error)
                self._status[track_id] = {"state": "error", "message": str(error)}
            self._changed()
