---
name: ra-media-studio
description: Build repeatable code-driven graphics, SVG, audio, and FFmpeg video pipelines tuned for CPU or cloud hardware.
---

# ra-media-studio
1. Check hardware headroom with `python3 scripts/ra_doctor.py` and verify `video-ffmpeg` if rendering video.
2. Prefer deterministic scripts (SVG, FFmpeg filtergraphs, Python stdlib/PIL when approved) over manual edits.
3. Keep intermediate renders outside git (`tools/` or temp dirs) and verify output codec/duration before delivery.
