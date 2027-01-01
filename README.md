# clip-stitch

面向分段生成视频的尾帧衔接与拼接工具：抽尾帧作下一段首帧参考、多段溶解拼接、本地补帧、双语字幕烧录、交付前探测验收。
A segmented-video workflow tool: tail-frame extraction for the next
segment's first-frame reference, dissolve stitching, local frame
interpolation, subtitle burn-in, and delivery probing.

核心只用 Python 标准库，零依赖；ffmpeg/ffprobe 是外部依赖，需要单独安装。
The core uses only the Python standard library — zero dependencies.
ffmpeg/ffprobe are external tools you install separately.

## 为什么做这个 / Why

分段生成视频时，每段都要上一段的尾帧作首帧参考，段间靠约 0.7 秒溶解
衔接，成片还要本地补帧到高帧率、烧上双语字幕。这些步骤用裸 ffmpeg
命令拼起来又长又容易错：xfade 的 offset 要逐段累算，分辨率/帧率不一致
要先统一，有一段没声音时 acrossfade 还会直接失败。这个工具把这套实际
流程封装成几个命令，并让每一步都能先 `--dry-run` 看清将要执行的命令。

When generating video in segments, each segment needs the previous
segment's tail frame as its first-frame reference, segments join with a
~0.7s dissolve, and the result often needs local interpolation to a high
frame rate plus bilingual subtitle burn-in. Raw ffmpeg commands for this
are long and error-prone: xfade offsets accumulate per segment, sizes and
frame rates must be unified first, and one silent segment breaks
acrossfade. clip-stitch wraps that real workflow into a few commands,
each previewable with `--dry-run`.

- **tail-frame**：抽尾帧（或指定时间帧）为图片，供下一段生成作首帧参考。
  Extract the tail frame (or a frame at `--at`) as an image.
- **stitch**：多段按顺序溶解拼接（xfade，默认 0.7 秒，可调；0 为硬切），
  音频 acrossfade 同步溶解；分辨率/帧率不一致先统一（缩放补边 + fps），
  没声音的段落自动补静音不丢声；打印每段时长与总时长。
  Dissolve-stitch clips in order with matching audio crossfades;
  size/fps are unified first and silent segments get generated silence.
- **interp**：minterpolate 补帧到目标帧率（如 120fps，参数可调），保留
  原声音；提前提示本地补帧很慢（720p 10 秒约 6 分半量级）。
  Interpolate to a target fps, preserving the original audio, with an
  honest up-front speed warning.
- **burn-subs**：把 ASS/SRT 字幕烧进视频，可配合
  [anisub-sync](https://github.com/zzzggglll338-lang/anisub-sync) 的双语输出。
  Burn ASS/SRT subtitles in, pairing with anisub-sync bilingual output.
- **probe**：输出时长、分辨率、帧率、音轨信息，交付前验收用。
  Duration, resolution, fps and audio streams for delivery checks.

所有子命令都支持 `--dry-run`：只打印将执行的 ffmpeg 命令，不真跑，
没装 ffmpeg 也能预览。长任务会打印命令、时长报告和预计说明，
ffmpeg 自己的进度照常输出，不静默卡住。
Every subcommand supports `--dry-run`: print the ffmpeg command without
running it, even without ffmpeg installed.

## 安装 / Install

需要 Python 3.10+ 和 ffmpeg（提供 ffmpeg 与 ffprobe，见
https://ffmpeg.org/download.html）。
Requires Python 3.10+ and ffmpeg (providing ffmpeg and ffprobe).

```bash
git clone <this-repo>
cd clip-stitch
pip install .
# 或者不安装直接跑 / or run without installing:
PYTHONPATH=src python -m clip_stitch --help
```

找不到 ffmpeg 时会给出友好报错，也可以用 `--ffmpeg /path/to/ffmpeg`
和 `--ffprobe /path/to/ffprobe` 指定路径。
If ffmpeg is missing you get a friendly error; `--ffmpeg` / `--ffprobe`
point at explicit paths.

## 用法 / Usage

```bash
# 1. 抽尾帧，作下一段生成的首帧参考
clip-stitch tail-frame seg1.mp4 -o tail.png
clip-stitch tail-frame seg1.mp4 -o frame.png --at 3.5

# 2. 多段溶解拼接（默认 0.7 秒）
clip-stitch stitch seg1.mp4 seg2.mp4 seg3.mp4 -o joined.mp4
clip-stitch stitch seg1.mp4 seg2.mp4 -o joined.mp4 --transition 0.5 --width 1920 --height 1080 --fps 30

# 先看命令不真跑（dry-run 需要给出各段时长）
clip-stitch stitch seg1.mp4 seg2.mp4 -o joined.mp4 --durations 5,4 --dry-run

# 3. 补帧到 120fps（慢，先 dry-run 看命令和预计）
clip-stitch interp joined.mp4 -o joined-120.mp4 --fps 120 --dry-run
clip-stitch interp joined.mp4 -o joined-120.mp4 --fps 120

# 4. 烧双语字幕（anisub-sync 生成的 ASS 直接可用）
clip-stitch burn-subs joined-120.mp4 bilingual.ass -o final.mp4

# 5. 交付前验收
clip-stitch probe final.mp4
clip-stitch probe final.mp4 --json
```

## 示例 / Examples

`examples/` 里有一份完整的分段流程示例命令（素材自备，不含任何片段）。
`examples/` contains a full segmented-workflow walkthrough; bring your
own clips, no footage is included.

## 路线图 / Roadmap

- [ ] 拼接时逐段响度统一（loudnorm）
- [ ] 尾帧批量抽取与段间衔接检查（尾帧/首帧相似度）
- [ ] 补帧分段并行与断点续跑
- [ ] WebVTT 字幕烧录

- [ ] Per-segment loudness normalisation when stitching
- [ ] Batch tail frames and seam checks (tail/head similarity)
- [ ] Segmented parallel interpolation with resume
- [ ] WebVTT subtitle burn-in

## 开发 / Development

命令构建、参数解析、时长计算等纯逻辑可测，不依赖真 ffmpeg；
集成测试在有 ffmpeg 时自动运行、没有时自动跳过。
Command building, parsing and timing maths are pure and tested without
ffmpeg; integration tests run when ffmpeg is present and skip otherwise.

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

## 许可证 / License

MIT，见 [LICENSE](LICENSE)。/ MIT, see [LICENSE](LICENSE).
