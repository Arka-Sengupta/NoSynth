# NoSynth

A windowless desktop GUI wrapper for `noai-watermark` (`v0.1.33`).

## Features
- **Remove Watermark** (default mode): SynthID / invisible watermark pixel regeneration + metadata cleanup
- **Check AI Metadata**
- **Remove Metadata**
- **Clone Metadata**
- **Output Control**

## Prerequisites
- Download the noai-watermark tool through `pip install "git+https://github.com/mertizci/noai-watermark.git"` by pasting it in the terminal
- Beware you need to have a minimum of 5GB storage as NoAI would download a model to work
- It would work on your CPU but if you have a dedicated GPU with a min of 4GB VRAM then it would work better
-after doing this launch NoSynth it would automatically work with noai-watermark

## Launching NoSynth

- Double-click **`NoSynth.lnk`** or **`nosynth_gui.pyw`** in Explorer.
- Or run via `pythonw.exe nosynth_gui.pyw`.