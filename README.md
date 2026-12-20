# video-dub-export

一条命令，把剪好的中文视频翻成多语种配音版，字幕直接烧进画面。

不做数字人换嘴，画面一帧不动，只换声音和字幕，所以永远不会口型错乱。

```
python dub.py run 成片.mp4 --to en,es,ar
```

跑完得到 `out/成片.en.mp4`、`out/成片.es.mp4`、`out/成片.ar.mp4`，直接发。

## 安装

在豆包工作模式里说一句：

```
帮我把 GitHub 上的 video-dub-export 装进技能库
```

或者手动：

```bash
git clone https://github.com/huangshengkai601-creator/video-dub-export.git
cd video-dub-export
pip install -r requirements.txt
python dub.py --help
```

不需要单独装 ffmpeg，`imageio-ffmpeg` 自带一份可执行文件。

## 它做了什么

1. **听**：faster-whisper 把台词转成带时间码的逐字稿，中文准确率在 `small` 模型下够用
2. **翻**：整句翻成目标语言，保留原时间轴。接大模型时译文是口语化的，不是机翻腔
3. **配**：edge-tts 逐句合成，真人感强，免费、不要显卡
4. **贴**：每句配音塞回它原来的时间槽，超长就轻微加速，绝不挤占下一句
5. **烧**：生成 ASS 字幕，按画幅自动算字号和边距，硬压进画面后重新封装

## 支持的语言

`en` 英、`es` 西、`ar` 阿、`ja` 日、`ko` 韩、`pt` 葡、`ru` 俄、`fr` 法、`de` 德、`th` 泰、`vi` 越、`id` 印尼

阿拉伯语是右到左排版，已验证正常渲染。

## 常用命令

```bash
# 三种语言一起出
python dub.py run 成片.mp4 --to en,es,ar

# 先出稿子改错字，再配音
python dub.py transcribe 成片.mp4 --model small
python dub.py run 成片.mp4 --to en --script script.json

# 保留原片环境音
python dub.py run 成片.mp4 --to en --keep-sfx 0.10

# 双语字幕
python dub.py run 成片.mp4 --to en --bilingual

# 换一个音色
python dub.py run 成片.mp4 --to es --voice-index 1
```

## 翻译接大模型

免费接口能跑，但要地道就接 LLM。任何 OpenAI 兼容接口都可以：

```bash
set DUB_LLM_BASE=https://ark.cn-beijing.volces.com/api/v3
set DUB_LLM_KEY=your-key
set DUB_LLM_MODEL=doubao-seed-1-6
```

不设就走 MyMemory 免费兜底。

## 参数

| 参数 | 默认 | 说明 |
|---|---|---|
| `--to` | 必填 | 目标语言，逗号分隔 |
| `--src` | 自动 | 源语言 |
| `--model` | small | tiny/base/small/medium/large-v3 |
| `--translator` | auto | auto/llm/mymemory/google |
| `--max-speed` | 1.55 | 配音过长时的最大加速倍数 |
| `--keep-sfx` | 0 | 混入原片音量的比例 |
| `--bilingual` | 关 | 原文 + 译文双语字幕 |
| `--no-burn` | 关 | 只换音轨不烧字幕 |
| `--crf` | 20 | 视频质量，越小越清晰 |
| `--force` | 关 | 忽略缓存重新识别 |

## 常见问题

**第一次跑卡在下载模型**
识别模型约 460MB，默认走 `hf-mirror.com` 国内镜像。网络差就用 `--model tiny` 先跑通。

**译文太长，配音被压得很快**
说明这几句译文比中文长太多。把 `--max-speed` 提到 1.7，或接 LLM 让译文更短。

**想保留打斗音效**
加 `--keep-sfx`，但原片人声也会一起进来，谨慎调小。

**字幕字体不对**
改 `pipeline/render.py` 顶部的 `FONTS`，中文默认微软雅黑。

## 已验证

Windows 11 + Python 3.13 + CPU（无显卡），10 秒竖屏样片，中→英/西/阿，三条成品全部可播、字幕正确、音轨确实换成对应语言。

## License

MIT
