---
name: video-dub-export
description: 把一条已经剪好的视频自动翻成多语种配音版并烧上字幕，一条命令出英/西/阿/日/韩等版本。当用户说"这条视频/短剧要出海""翻成英文版""加西班牙语、阿拉伯语配音""批量做多语言版本""视频换外语声音"时使用。输入一个视频文件，输出每种语言一个可直接发布的 mp4。
---

# video-dub-export 多语种配音出海

一条命令把成片变成多个语种的可发布版本。不做数字人换嘴，只换声音 + 烧字幕，画面一帧不动，所以永远不会口型错乱。

## 什么时候用

- 用户丢来一个 mp4，说"出海""翻成外语""多语言版本"
- 已经剪好、不想重剪，只想换语言再发一遍
- 要给同一集剧同时上英、西、阿三个市场

## 怎么跑

先确认三件事：视频路径、目标语言、源语言（不知道就让它自动检测）。

```bash
python dub.py run 成片.mp4 --to en,es,ar
```

跑完在 `成片.mp4` 同级的 `out/` 里得到 `成片.en.mp4`、`成片.es.mp4`、`成片.ar.mp4`。

如果要中文画面配双语字幕（原文在上、译文在下）：

```bash
python dub.py run 成片.mp4 --to en --bilingual
```

## 常用参数

| 参数 | 说明 |
|---|---|
| `--to` | 目标语言，逗号分隔：`en,es,ar,ja,ko,pt,ru,fr,de,th,vi,id` |
| `--src` | 源语言，不填自动检测 |
| `--model` | 识别模型，默认 `small`；赶时间用 `tiny`，要准用 `medium` |
| `--translator` | `auto`（默认，有 LLM key 用 LLM，否则免费接口）/ `llm` / `mymemory` |
| `--keep-sfx` | 把原片环境音按这个音量混进来，如 `0.10`；纯人声片不要加 |
| `--bilingual` | 字幕显示原文 + 译文 |
| `--voice-index` | `0` 主音色，`1` 备选音色（换性别/口音） |
| `--max-speed` | 一行太长时最多加速到多少倍，默认 1.55 |
| `--no-burn` | 不烧字幕，只换音轨 |
| `--force` | 忽略缓存的逐字稿，重新识别 |

## 三个分步命令

需要人工校对时用，别一次跑完：

```bash
python dub.py probe 成片.mp4                       # 看时长、分辨率、有没有音轨
python dub.py transcribe 成片.mp4 --model small    # 出 script.json，可以手动改错字
python dub.py run 成片.mp4 --to en --script script.json   # 用改好的稿子配音
```

`script.json` 长这样，`text` 可以随便改，时间轴别动：

```json
{"language": "zh", "segments": [
  {"start": 0.0, "end": 2.38, "text": "你只看见他站在云上。"},
  {"start": 2.93, "end": 6.24, "text": "可你见过他从泥里爬出来的样子吗。"}
]}
```

## 提高翻译质量（强烈建议）

免费的 MyMemory 接口能跑通，但短剧台词要地道得接大模型。设三个环境变量就自动走 LLM：

```bash
set DUB_LLM_BASE=https://ark.cn-beijing.volces.com/api/v3
set DUB_LLM_KEY=你的key
set DUB_LLM_MODEL=doubao-seed-1-6
```

任何 OpenAI 兼容接口都行（豆包、DeepSeek、通义、本地 vLLM）。不设就走免费兜底。

## 跑完要报告什么

1. 每种语言的输出绝对路径和文件大小
2. 逐字稿行数、源语言检测结果
3. 如果日志里出现 `line(s) still slightly over their slot`，说明有句子配音偏长，建议加 `--max-speed 1.7` 重跑

## 已知限制

- 换掉的是整条音轨，原片音效会一起消失；需要保留就加 `--keep-sfx 0.08`
- 阿拉伯语、希伯来语字幕由 libass 排版，个别字体可能断字，换字体改 `pipeline/render.py` 顶部的 `FONTS`
- 背景音乐里有人声混在一起时，识别会把 BGM 也转成文字，建议先出纯人声版
- 首次运行会下载识别模型（约 460MB），已默认走国内镜像

## 目录

```
dub.py              命令入口
pipeline/asr.py     语音识别
pipeline/translate.py 翻译（LLM / MyMemory / Google）
pipeline/dub_tts.py  配音合成与时长适配
pipeline/render.py   字幕生成与最终合成
pipeline/common.py   ffmpeg 封装
```
