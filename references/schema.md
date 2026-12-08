# 数据契约与 JSON 配置文件格式

---

## 一、`storyboard.json`（语义分镜输入）

```json
{
  "title": "本期标题",
  "require_bone_visuals": true,
  "bone_keywords": ["脊柱", "骨骼", "督脉", "腰椎"],
  "scenes": [
    {
      "start": 0,
      "file": "assets/L01.png",
      "meaning": "开篇全景：竹院药案与双主角互动",
      "shot_size": "全"
    },
    {
      "anchor": "去火的法子是喝水",
      "after_char": 0,
      "file": "assets/L02.png",
      "meaning": "手持陶壶倒温水特写",
      "shot_size": "近",
      "focus_x": 0.5,
      "focus_y": 0.45
    }
  ],
  "bone_library": [
    {
      "file": "assets/L16.png",
      "meaning": "象牙白人体脊柱模型示意",
      "shot_size": "特"
    }
  ],
  "titles": [
    {
      "anchor": "去火的法子是喝水",
      "duration": 2.4,
      "text": "一 喝水去火",
      "size": 76,
      "center": [540, 220],
      "native_pop": true
    }
  ],
  "annotations": []
}
```

- `shot_size` 仅允许：`远`、`全`、`中`、`近`、`特`。
- `anchor` 必须是 `script.txt` 中的唯一连续短语；遇到多次出现的短句时配合 `after_char`（字符偏移）或改用 `start`（秒）。
- `titles` 与 `annotations` 的 `text` 严格单行、最多 10 个可见字符。

---

## 二、`shots_h3.json` 与 `covers_h3.json`（ComfyUI 批量出图清单）

供 `scripts/batch_gen_h3.py` 读取（完整示例见 `templates/shots-h3.example.json` 和 `templates/covers-h3.example.json`）：

```json
{
  "width": 1536,
  "height": 2720,
  "unet": "minimax_h3_image_pruned_w4a8.safetensors",
  "clip": "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
  "vae": "minimax_h3_image_vae_fp16.safetensors",
  "timeout": 420,
  "refs": {
    "MAIDEN": "refs/REF_MAIDEN_PORTRAIT.jpg",
    "PHYSICIAN": "refs/REF_PHYSICIAN_SCENE.jpg"
  },
  "items": [
    {
      "id": "L01",
      "filename": "L01.png",
      "prefix": "h3_shot/L01",
      "seed": 20261201,
      "refs": ["PHYSICIAN", "MAIDEN"],
      "prompt": "..."
    }
  ]
}
```

- 视频分镜默认 `1536×2720`（9:16），视频号原生封面默认 `1536×2048`（3:4）。
- `refs` 列表中的别名会先在顶层 `refs` 映射表中解析，路径支持相对 manifest 文件所在目录或绝对路径，并按数组顺序绑定为 `<Picture 1>`、`<Picture 2>`、`<Picture 3>`。

---

## 三、`asr-corrections.json`（ASR 差异复核证据表）

当 `review` 报出 `recognition-review.json` 存在同音误写或语气词差异时使用：

```json
[
  {
    "index": 1,
    "kind": "replace",
    "source": "实原文汉字",
    "recognized": "识别器误写字",
    "decision": "transcription",
    "note": "试听对应时间点原音无误，属ASR同音误识"
  }
]
```

`decision` 仅允许 `"transcription"`（同音错别字）或 `"particle-variant"`（语气助词微小差异），且必须附带证据 `note`。

---

## 四、`style.json` 关键字段

- `width: 1080`, `height: 1920`, `fps: 24`, `max_duration_seconds: 900`
- `caption_color: "#FFF1D1"`, `caption_size_px: 70`, `caption_center: [540, 1390]`, `caption_max_chars: 10`
- `keyword_font: "Ma Shan Zheng"`, `keyword_color: "#FFF0C0"`, `keyword_center: [540, 220]`
- `music_generator: "none"`, `music_gain: 0`（默认纯旁白）
- `transition_seconds: 0.16666666666666666`（4 帧叠化）
- `draft_native_stills: true`（剪映草稿内每镜独立底片与缩放关键帧，而非整段压平的视频）
