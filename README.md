<div align="center">

<sub><b>English</b> · <a href="README.ru.md">Русский</a></sub>

<img src="web/icon.png" width="96" alt="">

# Chromatica

**Real-time music visualization in WebGL2**

Listens to whatever your computer is playing, follows the rhythm, melody,
harmony and structure of the track, and turns it into living visuals on your
monitor, in a browser, or on a TV.

![Python 3.12+](https://img.shields.io/badge/Python-3.12+-3776AB?logo=python&logoColor=white)
![WebGL2](https://img.shields.io/badge/WebGL2-GLSL-990000?logo=webgl&logoColor=white)
![Windows](https://img.shields.io/badge/Windows-WASAPI-0078D4?logo=windows&logoColor=white)
![uv](https://img.shields.io/badge/uv-ready-DE5FE9?logo=uv&logoColor=white)
[![License: MIT](https://img.shields.io/badge/License-MIT-green)](LICENSE)

**[Features](#features)** ·
**[Gallery](#gallery)** ·
**[Quick start](#quick-start)** ·
**[On a TV](#on-a-tv)** ·
**[Scenes](#scenes)** ·
**[Palette](#palette)** ·
**[How it works](#how-it-works)** ·
**[Development](#development)**

<img src="docs/screenshots/nebula.jpg" alt="Nebula scene: a spectrum ring in a vortex of trails">

</div>

## Features

- **No audio routing.** Captures system sound via WASAPI loopback: Spotify,
  YouTube, a game or a player — anything you hear in your speakers.
- **Music analysis, not just loudness.** Mel spectrum, kicks and onsets,
  melody (vocal) pitch, chords and major/minor mood, tempo, beats and bars,
  section changes, build-ups and drops.
- **14 GLSL scenes**, from a classic spectrum to a ray-traced black hole and a
  flight along the rings of a gas giant. Parameter sliders with an "auto" mode
  that lets a value follow the character of the music.
- **OKLab palettes**: 14 presets, manual editing, automatic selection by sound
  and gentle hue adaptation.
- **TV and phone.** The visuals open in a TV browser over Wi-Fi, and your phone
  becomes a remote.
- **Live editing.** Save a `.glsl` file and the scene updates within a second,
  without reloading the page.

> [!NOTE]
> **Project status.** Chromatica is an early personal project.
>
> - Tested on Windows only. Audio capture relies on WASAPI, so other systems are not supported yet.
> - TV mode has not been tested on real TVs yet.
> - The Orbit scene still needs optimization and may run slowly on weaker GPUs.
> - The interface is in Russian. Scene names below are given in English with the on-screen Russian name alongside.

## Gallery

<table>
  <tr>
    <td><img src="docs/screenshots/paint.jpg" alt=""><br><sub><b>Paint</b>: thick wet paint with relief</sub></td>
    <td><img src="docs/screenshots/orbit.jpg" alt=""><br><sub><b>Orbit</b>: flying along the rings of a gas giant</sub></td>
    <td><img src="docs/screenshots/space.jpg" alt=""><br><sub><b>Space</b>: a ray-traced black hole</sub></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/glass.jpg" alt=""><br><sub><b>Stained glass</b>: the pattern flows on section changes</sub></td>
    <td><img src="docs/screenshots/landscape.jpg" alt=""><br><sub><b>Landscape</b>: flying over the spectrum, synthwave</sub></td>
    <td><img src="docs/screenshots/aurora.jpg" alt=""><br><sub><b>Aurora</b>: northern lights over a forest lake</sub></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/ether.jpg" alt=""><br><sub><b>Ether</b>: silky marbled smoke</sub></td>
    <td><img src="docs/screenshots/ripples.jpg" alt=""><br><sub><b>Ripples</b>: beats drop stones into water</sub></td>
    <td><img src="docs/screenshots/harp.jpg" alt=""><br><sub><b>Harp</b>: strings and a comet of the voice</sub></td>
  </tr>
</table>

## Quick start

You need Windows, [uv](https://docs.astral.sh/uv/) and a modern browser with
WebGL2.

```powershell
git clone https://github.com/HaZe711/chromatica.git
cd chromatica
uv sync
uv run chromatica
```

Or just double-click **`start.bat`**: the visuals open in your browser at
`http://127.0.0.1:8762/`.

| File | What it does |
| --- | --- |
| `start.bat` | regular launch on this computer |
| `start-tv.bat` | launch with Wi-Fi access for a TV and a phone |
| `make-shortcuts.bat` | creates "Chromatica" and "Chromatica TV" desktop shortcuts |

### On a TV

Run `start-tv.bat` (or `uv run chromatica --lan`). The window prints two
addresses:

- **TV screen**: `http://<computer-address>:8762/?tv=1` — open it in the TV
  browser;
- **remote**: `http://<computer-address>:8762/remote` — open it on your phone.

On first launch Windows Firewall asks for permission — allow it for private
networks.

TV mode has not been tested on real TVs yet; reports are welcome.

### Command-line options

| Option | What it does |
| --- | --- |
| `--lan` | local network access for a TV and a phone |
| `--port N` | web interface port (8762) |
| `--fps N` | analysis frame rate sent to the browser (60) |
| `--no-browser` | do not open the browser on launch |
| `--demo` | built-in synthetic track instead of system sound |
| `--silent` | no audio capture, for testing the interface |

### Controls

| Key | Action |
| --- | --- |
| `←` `→` | switch scene |
| `F` or double-click | full screen |
| `H` | hide the hint |

Settings are saved to `settings.json` next to the program.

## Scenes

| Scene | What it is |
| --- | --- |
| Nebula (Туманность) | a spectrum ring pulled into a vortex of trails |
| Paint (Краски) | thick wet paint with relief and highlights |
| Swarm (Рой) | 65 thousand particles in a vortex field, bursting on kicks |
| Landscape (Ландшафт) | flying over the spectrum of the last few seconds, synthwave |
| Aurora (Аврора) | volumetric northern lights over a forest lake, a calm scene |
| Ink (Чернила) | smoky ink veils from beats and a melody quill; has a "light water" mode |
| Ether (Эфир) | silky marbled smoke (suminagashi) around a breathing spectrum outline |
| Stained glass (Витраж) | a full-screen glass kaleidoscope; the pattern flows on section changes |
| Harp (Арфа) | glowing strings vibrate with the music while a comet of the voice flies along them |
| Ripples (Рябь) | water seen from above: beats drop stones, rings and glints |
| Space (Космос) | a ray-traced black hole: a disk made of spectrum history, a nebula, jets on drops |
| Orbit (Орбита) | flying along the rings of a gas giant through an asteroid field; heavy, still being optimized |
| Image (Изображение) | your picture as a living poster: accent colors flash on beats, waves along contours |
| Spectrum (Спектр) | spectrum bars with falling peaks, a glossy reflection and a center mode |

A scene is a single file `web/scenes/<name>.glsl` with a
`vec3 render(vec2 uv)` function. A new file shows up in the list on its own.
Everything available to a shader (sound, melody, harmony, beat, hits, palette,
particles) is described in **[docs/writing-scenes.md](docs/writing-scenes.md)**;
custom images and palettes are covered in
[docs/visual-scenes.md](docs/visual-scenes.md). Both guides are in Russian for
now.

## Palette

A palette is 6 key colors around a circle, joined by a smooth gradient in the
perceptual OKLab color space.

- **Scene default**: each scene has its own native palette.
- **Presets**: 14 built-in palettes, from Rainbow and Neon to Synthwave, Amber
  and Copper & Ink.
- **Manual editing**: change any of the 6 colors on screen, save the result as
  your own preset (★) or reset it.
- **Auto selection**: picks the closest preset along four dimensions of the
  music (energy, punch, density, timbre brightness). The "Fits this music"
  button remembers the character of the last ~15 seconds as an example for the
  current palette.
- **Adaptation**: gently shifts hue and saturation to match the current sound.

## How it works

```
LoopbackSource ─▶ Engine ─▶ Analyzer ─▶ Features ─▶ FrameLoop ─▶ WebSocket ─▶ WebGL2 (browser)
  (WASAPI)        (hops)   (mel, onsets,             (60 fps +
                            melody, clock)            palette)
```

| Module | Purpose |
| --- | --- |
| `chromatica/analysis/features.py` | mel spectrum (64 bands), bass / mid / high, auto gain, onsets and kicks, music character |
| `chromatica/analysis/pitch.py` | main melody (vocal) pitch from harmonic summation |
| `chromatica/analysis/dynamics.py`, `harmony.py`, `events.py` | build-ups and drops, chords and key, event stream |
| `chromatica/analysis/clock.py`, `parts.py` | music clock: tempo, beats, bars and section boundaries |
| `chromatica/palette.py` | presets, OKLab gradient, auto selection, adaptation |
| `chromatica/images.py` | image collection for the Image scene |
| `chromatica/server.py` | HTTP/WebSocket server, frame broadcast, automatic scene changes |
| `web/` | build-free frontend: `visual.js` is the WebGL2 engine, `scenes/` the scenes, `remote.html` the remote |

## Development

```powershell
uv run pytest                # analysis and server tests
node tools/check_scenes.mjs  # renders every scene in Edge/Chrome and saves screenshots
```

The screenshots in this README were taken by the same `check_scenes.mjs` on
synthetic audio.

## License

[MIT](LICENSE) — free to use, modify and distribute, keeping the copyright
notice.
