---
name: ra-media-studio
description: Build repeatable code-driven graphics, SVG, audio, and FFmpeg video pipelines tuned for CPU or cloud hardware.
---

# ra-media-studio

- Check hardware first (`ra_doctor.py`); skip heavy local GPU diffusion models on 0-GPU machines.
- Prefer deterministic SVG, HTML/CSS renders, and FFmpeg command graphs (`video-ffmpeg` pack) for reproducible output.
- Verify generated media resolution, duration, and codec metadata before delivery.
