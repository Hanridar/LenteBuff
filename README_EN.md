# Lente Buff 0.9.0 (beta)

A Windows desktop magnifier for selected screen regions and visually tracked buff icons. It captures visible pixels only, does not read or modify game memory, inject code into a game, automate gameplay, or transmit screenshots. It is not endorsed by Blizzard or other game publishers; compatibility with their rules and anti-cheat is not guaranteed.

## Run
Extract the archive. Run `Avvia_Lente.bat` on Windows 10/11 with Python and Tcl/Tk installed. If NumPy is missing, the launcher offers to install it in a local virtual environment. For an upgrade, close the previous version, back up `impostazioni.json`, extract over the old files, keeping that JSON and the virtual environment.

## New in 0.8.2
The capture review has a separate 4× cursor magnifier and an enlarged editable crop. Drag the yellow border/corners or interior in the crop preview. Arrow keys move the crop by one pixel, Shift+arrows by five; click either canvas first. Draw on the captured bar to start a new crop. M or the checkbox toggles the cursor magnifier. Exact pixel fields remain available. Recognition and profile storage are unchanged.

## Fix in 0.8.1
Fixed the captured frame being obscured by its containing widget. The review dialog now displays the original capture dimensions and coordinates. Capture and recognition are unchanged.

## New in 0.8
- Dark control panel with learned icon thumbnails, names, recognition modes and individual zoom. Select a row and click **Modifica** (Edit), or double-click it.
- **Ctrl+Alt+A** captures the saved buff area instantly; **Ctrl+Alt+Shift+A** captures about two seconds (up to 20 frames), without switching focus or opening a selector during gameplay.
- Back in the application, select **Rivedi catture** (Review captures), choose a frame, drag the crop and optionally enter exact pixel values. X/Y are relative to the captured area. **+ Nuovo buff** adds a new icon without replacing previous ones. To add a variant, choose an existing buff, use its original dimensions and click **Aggiungi variante al buff scelto**.
- Up to five recent captures are retained in RAM (96 MiB total limit), not saved to disk. Closing the app discards them. Learned icon crops are stored in the profile. Alternative samples are used in Standard mode only; Animated modes still use the original reference. Choose a useful animation frame as the original.
- Keep the lens and control panel outside the capture area; overlapping lens windows block quick capture. Review snapshots in their original profile and search area. Manual acquisition remains available. The recognition engine is unchanged.

## Use
- **Seleziona / cambia icone**: choose static screen regions. Useful if recognition is not needed.
- **Impara icone e cerca automaticamente**: after the 3-second delay, draw a rectangle around the entire buff bar (leave room for additional icons), then draw each desired icon, including its border. Press Enter to save; Esc cancels.
- **Aggiungi buff / Rimuovi buff**: add or remove individual icons; up to 12 per profile. No need to reselect learned icons.
- **Modifica area buff (mantieni icone)**: adjust the search region without relearning icons. If UI scaling changes, relearn at the new size.
- In the selection screen, click a previously drawn rectangle to select it, drag its interior to move, its edges or corners to resize, use arrow keys for 1px or Shift+arrows for 5px corrections. N forces a new rectangle, A selects the search area, M toggles the 4x cursor preview. Right-click/Backspace undoes the last selection. The selected icon has a persistent enlarged preview (up to 6x), with a yellow outline, X/Y coordinates and pixel dimensions. Drag within the preview or use arrows. P opens exact pixel dimensions; optionally reuse the width/height for subsequent crops within the same selection session.
- **Modifica** (Edit selected buff): set a name, individual zoom, recognition mode, hide while absent (when locked), and an optional yellow border on detection. The border is NOT a numeric stack alert.
- **Rifila** (in per-buff settings): trim the saved image directly with a zoomed preview and four pixel margins or drag the yellow edges. Alternative samples are trimmed identically; name, zoom, mode and placement are retained. The removed pixels cannot be restored from the trimmed image; back up the profile before committing.
- **Ri-acquisisci** (in the per-buff settings, Ritaglio column): re-capture just one previously learned icon. Keep it visible in the game and confirm the proposed crop or draw it again. Other buff settings are retained; old alternative images for that icon must be relearned if needed.
- **Apprendi altre immagini di un buff**: record additional visual samples for recognition; Standard supports the original and two additional variants. Animated modes are designed for clock-like fills and changing stack numbers.
- **Disposizione**: horizontal, vertical, or independently movable icons (Libere). Drag while unlocked; check **Blocca lente e lascia passare i clic** to enable click-through. Keep overlays outside the captured area.
- Ctrl+Alt+L shows/hides the lens, even while the game is focused, if Windows registers the shortcut.
- **Esporta profilo / Importa profilo**: share a single profile as JSON, including icon image crops and screen coordinates. Import always creates a separate copy. Review screenshots before sharing. Check your UI scale and screen resolution.
- Use windowed/borderless mode if exclusive fullscreen prevents desktop capture. Adjust FPS and monitor the displayed update time.

## Create a standalone executable
Run `Crea_Eseguibile.bat` on Windows with Python and internet access. This installs the build dependencies into a separate local virtual environment and creates `dist/LenteBuff.exe`. The exe can be distributed without requiring Python on the target machine. The source archive contains code and a build script, not a precompiled exe. The build script packages the executable, documentation and available third-party notices into a separate Windows ZIP and creates its SHA-256 checksum. Personal profiles are excluded. A portable user profile can be placed alongside the executable.

## Tests
Run `python -m unittest -v test_lente` after installing NumPy. 59 automated tests cover image matching, configuration migration, rectangle adjustment, profile import/export, and simulated quick-capture sequences and buffer limits. Windows capture, global shortcut and desktop GUI still need a Windows smoke test.

Full Italian instructions: LEGGIMI.txt. The interface supports Italian and English; change Language / Lingua and reopen the application.
