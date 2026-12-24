# NoSynth

A windowless desktop GUI wrapper for `noai-watermark` (`v0.1.33`).

## Features
- **Remove Watermark** (default mode): SynthID / invisible watermark pixel regeneration + metadata cleanup
- **Check AI Metadata**
- **Remove Metadata**
- **Clone Metadata**
- **Output Control**

## Prerequisites & First-Run Setup
- On first launch, NoSynth automatically checks whether `noai-watermark` is installed; if not, it silently runs `pip install "git+https://github.com/mertizci/noai-watermark.git"` inside the GUI (requires Git and internet access).
- Beware you need to have a minimum of 5GB storage as NoAI would download a model to work.
- It works on CPU, and runs much faster if you have a dedicated GPU with a minimum of 4GB VRAM.

## Launching NoSynth

- Double-click **`NoSynth.lnk`** or **`nosynth_gui.pyw`** in Explorer.
- Or run via `pythonw.exe nosynth_gui.pyw`.