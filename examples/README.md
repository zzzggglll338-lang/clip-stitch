# Examples / 示例

A full segmented-video workflow. Bring your own clips — no footage is
included in this repository.
一份完整的分段视频流程示例。素材自备，本仓库不含任何片段。

```bash
# Segment 1 is generated; take its tail frame as segment 2's reference.
# 第一段生成完，抽尾帧作第二段的首帧参考。
clip-stitch tail-frame seg1.mp4 -o seg1-tail.png

# ... generate seg2.mp4 using seg1-tail.png as the first-frame reference,
# then repeat for seg3.mp4. / 用尾帧生成第二段，再同样生成第三段。
clip-stitch tail-frame seg2.mp4 -o seg2-tail.png

# Dissolve-stitch the segments (0.7s transitions by default).
# 溶解拼接各段（默认 0.7 秒转场）。
clip-stitch stitch seg1.mp4 seg2.mp4 seg3.mp4 -o joined.mp4

# Preview any step without running it. / 任何一步都可先预览命令。
clip-stitch stitch seg1.mp4 seg2.mp4 seg3.mp4 -o joined.mp4 --durations 5,4,6 --dry-run

# Interpolate to 120fps locally (slow — check the estimate first).
# 本地补帧到 120fps（很慢，先看预计）。
clip-stitch interp joined.mp4 -o joined-120.mp4 --fps 120 --dry-run
clip-stitch interp joined.mp4 -o joined-120.mp4 --fps 120

# Burn bilingual subtitles (e.g. produced by anisub-sync).
# 烧双语字幕（如 anisub-sync 生成的 ASS）。
clip-stitch burn-subs joined-120.mp4 bilingual.ass -o final.mp4

# Delivery check: duration, resolution, fps, audio.
# 交付前验收：时长、分辨率、帧率、音轨。
clip-stitch probe final.mp4
```
