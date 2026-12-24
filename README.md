# NoSynth

A windowless desktop GUI wrapper for `noai-watermark` (`v0.1.33`).

## Features
- **Remove Watermark** (default mode): SynthID / invisible watermark pixel regeneration + metadata cleanup
  - Strength (`--strength`) with presets (`Low 0.04`, `SynthID 0.15`, `Medium 0.35`, `High 0.70`)
  - Model profile (`--model-profile`: `default` or `ctrlregen`)
  - Denoising steps (`--steps`), device (`--device`: `auto`, `cuda`, `cpu`, `mps`)
  - Custom HuggingFace model ID (`--model`), HuggingFace token (`--hf-token`)
  - WebP lossy quality (`--webp-quality`) or lossless WebP
  - GUI download confirmation (or `-y` / `--yes` auto-confirm)
- **Check AI Metadata** (`--metadata --check-ai`)
- **Remove Metadata** (`--metadata --remove-ai`, plus `--remove-all-metadata`)
- **Clone Metadata** (`--metadata`, plus `-a` / `--ai-only`)
- **Output Control**: Safe auto-named output (`-o`) or explicit **Overwrite original file**, plus `-v` verbose log drawer

## Launching Without Any Terminal Window

- Double-click **`NoSynth.lnk`** or **`nosynth_gui.pyw`** in Explorer.
- Or run via `pythonw.exe nosynth_gui.pyw`.