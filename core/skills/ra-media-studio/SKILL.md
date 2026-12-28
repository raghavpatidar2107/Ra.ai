---
name: ra-media-studio
description: Repeatable, code-driven SVG, graphics, audio, and FFmpeg video pipelines tuned for CPU or cloud.
---

# ra-media-studio
1. Check machine headroom with `python3 scripts/ra_doctor.py` and confirm `video-ffmpeg` is ready before rendering.
2. Prefer repeatable scripts (SVG, FFmpeg filtergraphs, Python stdlib/PIL when approved) over manual tweaking.
3. Keep scratch renders outside git (`tools/` or temp dirs) and double-check output codec and duration before handing back.
