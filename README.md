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
**[Design notes](#design-notes)** ·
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
- **Visuals that feel the music.** A beat clock runs in the browser, so scenes
  wind up before the beat instead of reacting after it; they hold back on
  build-ups, open up on drops and exhale in breakdowns. The design is grounded
  in [research](docs/research/00-index.md) on music, motion, color and emotion.
- **10 GLSL scenes**, from a classic spectrum to wet paint, northern lights and
  marbled smoke. Parameter sliders with an "auto" mode
  that lets a value follow the character of the music.
- **OKLab palettes** that follow the mood: palettes of each scene, a color
  script by track sections, a free mode that composes palettes from the music
  itself, and ♡ / 👎 buttons that teach it your taste.
- **TV and phone.** The visuals open in a TV browser over Wi-Fi, and your phone
  becomes a remote.
- **Live editing.** Save a `.glsl` file and the scene updates within a second,
  without reloading the page.

> [!NOTE]
> **Project status.** Chromatica is an early personal project.
>
> - Tested on Windows only. Audio capture relies on WASAPI, so other systems are not supported yet.
> - TV mode has not been tested on real TVs yet.
> - The interface is in Russian. Scene names below are given in English with the on-screen Russian name alongside.

## Gallery

<table>
  <tr>
    <td><img src="docs/screenshots/paint.jpg" alt=""><br><sub><b>Paint</b>: thick wet paint with relief</sub></td>
    <td><img src="docs/screenshots/aurora.jpg" alt=""><br><sub><b>Aurora</b>: northern lights over a stone cape</sub></td>
    <td><img src="docs/screenshots/ether.jpg" alt=""><br><sub><b>Ether</b>: silky marbled smoke</sub></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/ripples.jpg" alt=""><br><sub><b>Ripples</b>: beats drop stones into water</sub></td>
    <td><img src="docs/screenshots/harp.jpg" alt=""><br><sub><b>Harp</b>: strings and a comet of the voice</sub></td>
    <td><img src="docs/screenshots/spectrum.jpg" alt=""><br><sub><b>Spectrum</b>: bars with falling peaks and a reflection</sub></td>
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
| `Space` | open the scene list; `Esc` closes panels |
| `S` · `C` · `T` · `I` · `V` | scenes · palette · scene parameters · images · TV and screens |
| `L` · `X` | ♡ like / 👎 dislike the current colors |
| `H` | hide the hint |

Settings are saved to `settings.json` next to the program.

## Scenes

| Scene | What it is |
| --- | --- |
| Nebula (Туманность) | a spectrum ring pulled into a vortex of trails |
| Paint (Краски) | thick wet paint with relief; hits send waves through it, six palettes of its own |
| Swarm (Рой) | 65 thousand particles in a vortex field, bursting on kicks |
| Aurora (Аврора) | volumetric northern lights over a low stone cape and open water, a calm scene |
| Ink (Чернила) | smoky ink veils from beats and a melody quill drawing arcs; has a "light water" mode |
| Ether (Эфир) | silky marbled smoke (suminagashi) around a breathing spectrum outline |
| Harp (Арфа) | glowing strings vibrate with the music while a comet of the voice flies along them |
| Ripples (Рябь) | water seen from above: beats drop stones, rings and glints |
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

- **Per scene**: a scene can bring its own palettes (Paint has six), which
  are listed only there. Every scene remembers its own choice.
- **Scene default, presets, auto, free**: the native palette of the scene, one
  of 15 built-in presets, auto selection of the closest preset by the
  character of the music, or a free mode that composes a palette from the
  music (energy, mood, timbre, melody, key).
- **Manual editing**: change any of the 6 colors on screen and save the result
  as your own palette (★), for the current scene or for all of them.
- **Adaptation** (on by default): follows the mood: major is lighter and
  warmer, minor darker and cooler, energetic music more saturated, breakdowns
  softer. Each scene sets how strong it is: Aurora keeps its greens, Image
  keeps the artist's colors.
- **Color script**: leads color through the sections of a track, like a film
  color script: new sections bring contrast, returning sections bring back
  their colors.
- **Taste**: ♡ remembers the current colors for this kind of music, 👎 changes
  the palette and avoids similar ones later; both can be undone.

## Design notes

Why the scenes behave the way they do — in Russian for now:

- [docs/music-feel.md](docs/music-feel.md) — working principles: animation,
  choreography, music videos, concert lighting;
- [docs/research/](docs/research/00-index.md) — evidence for every pair of
  music, motion, color and emotion, ideas from film, games and broadcasting,
  and an audit of the scenes;
- [docs/roadmap.md](docs/roadmap.md) — what comes next.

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
| `chromatica/palette.py` | presets, scene palettes, OKLab gradient, auto selection, adaptation, color script, taste |
| `chromatica/palette_gen.py` | free mode: palettes composed from the music |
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
