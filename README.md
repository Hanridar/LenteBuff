# Lente Buff

## ⬇️ [Download for Windows / Scarica per Windows](https://github.com/Hanridar/LenteBuff/releases/download/v0.9.0-beta/LenteBuff_0.9.0-beta_Windows.zip)

**v0.9.0-beta · Windows 10/11 · Portable · 24.3 MB**

[Release notes and SHA-256 checksum](https://github.com/Hanridar/LenteBuff/releases/tag/v0.9.0-beta)


A portable Windows screen magnifier and visual tracker for selected game HUD icons. Built to make short-lived buffs and small counters easier to read without changing the game's files or memory.

[Italian guide](LEGGIMI.txt) · [English guide](README_EN.md) · [Changelog](CHANGELOG.md)

## Screenshots / Schermate

**In-game overlay / Overlay in gioco**

![LenteBuff overlay showing enlarged buff counters in Diablo IV](lentebuff-overlay.webp)

**Configuration / Configurazione**

![LenteBuff configuration window with four tracked buff icons](lentebuff-configuration.webp)

*Diablo IV screenshots are shown for demonstration only. Game artwork belongs to its respective rights holders and is not included in the app.*

## Download and use
1. Download the Windows ZIP from the repository's Releases section.
2. Extract it to a writable folder and run `LenteBuff.exe`. No Python installation is needed for the portable build.
3. Choose English or Italiano in Language / Lingua and reopen the app if you change the language.
4. In windowed/borderless mode, learn a rectangle covering the buff bar and select the icons you want to track. Press Enter to save.
5. Show the lens, place it outside the source area, and lock it for click-through.

The exe is unsigned. Windows may show a SmartScreen warning. Verify the origin and SHA-256 checksum before running any downloaded executable. Do not ignore security warnings from an untrusted source.

## Features
- Up to 12 icons per profile; individual zoom, arrangement and visibility.
- Visual matching, including animated timers; fixed-area magnification.
- Profiles with local save, import and export.
- Pixel-precise crops, movable preview, and optional activation border.
- On-demand snapshots and short sequences for fleeting buffs.

| Shortcut | Action |
| --- | --- |
| Ctrl+Alt+L | Show/hide lens |
| Ctrl+Alt+A | Capture saved buff area |
| Ctrl+Alt+Shift+A | Capture a roughly two-second sequence |

The first setup requires learning the source area. Review captures afterward, select a frame and crop the icon. Up to five captures stay in memory and disappear when the app closes.

## Compatibility and privacy
Windows 10/11, tested by the project owner in Diablo IV. Other games and hardware are not fully tested. Exclusive fullscreen may prevent desktop capture. Lens uses visible desktop pixels, not game memory, injects no code and sends no gameplay input. It has no network telemetry; the source launcher and build script can download dependencies if you choose to install them.

This is an independent project. It is not endorsed by Blizzard or other publishers. We cannot guarantee compatibility with game rules or anti-cheat systems. Check your game's terms before using overlays. The tool does not include game artwork or distribute any learned icons. Profiles can contain captured icon images and screen coordinates; review before sharing.

## Build from source
On Windows, install Python with Tcl/Tk, extract the source ZIP or clone the repository, and run `Crea_Eseguibile.bat`. The script installs NumPy and PyInstaller in a separate build environment, runs tests, and builds the standalone executable. It also creates a release ZIP containing only the executable and documentation, not personal profiles.

For development: `python -m pip install numpy`, then `python -m unittest -v test_lente`.

## License
MIT for the project code and original assets. Bundled third-party packages retain their respective licenses; see the third-party notices shipped with the release.
