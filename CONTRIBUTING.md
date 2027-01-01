# Contributing / 参与贡献

Thanks for helping improve clip-stitch. The core is standard-library-only
Python (3.10+); ffmpeg/ffprobe are external tools. Keeping the core
dependency-free is a design goal: please do not add runtime dependencies
without discussing it in an issue first.

谢谢你帮忙改进 clip-stitch。核心只用 Python 标准库（3.10+），
ffmpeg/ffprobe 是外部工具。核心零依赖是有意保持的设计目标：
新增运行时依赖前请先开 Issue 讨论。

## Development / 开发

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
PYTHONPATH=src python -m clip_stitch stitch a.mp4 b.mp4 -o out.mp4 --durations 5,4 --dry-run
```

Pure logic (command building, timing maths, probe parsing) must stay
testable without ffmpeg installed; integration tests skip automatically
when ffmpeg/ffprobe are absent.
纯逻辑（命令构建、时长计算、probe 解析）必须保持不依赖 ffmpeg 可测；
集成测试在没有 ffmpeg 时自动跳过。

## Guidelines / 约定

- Add or update a unit test for every behaviour change.
  每次行为变更都要新增或更新单元测试。
- Never drop the original audio silently: interpolation and subtitle
  burn-in preserve it by default, and stitching fills silent segments
  with generated silence instead of failing or losing sound.
  不要静默丢掉原声音：补帧和烧字幕默认保留原音轨，拼接时没声音的
  段落补静音，而不是报错或丢声。
- Example material must be invented or self-made. Do not commit
  copyrighted footage or anyone's personal information.
  示例素材必须是自创或自制的，不要提交受版权保护的片段或个人信息。
- Keep the bilingual README and CHANGELOG in sync with user-facing changes.
  面向用户的变更请同步更新中英双语 README 和 CHANGELOG。
