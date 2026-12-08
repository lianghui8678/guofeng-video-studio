# 音频无损处理与单行十字字幕手册

---

## 一、音轨优先级与无损边界

1. **用户已提供本期成品录音（最高优先）**
   - 即使文件扩展名是 `.mp4`、`.mov`、`.m4a`，也只原封不动提取其中的音频流。
   - **严禁**：更改音色、加混响、均衡器调整、变速、重新压缩或强行拉响度。
   - 若输入音频本身编码为 `aac`，`ingest` 命令使用 `ffmpeg -c:a copy` 无损拷贝进 `original-audio.m4a`，并在 `verify` 时逐字节比对 ADTS 流完全一致；同时解码出 `narration.wav` 供给剪映草稿时间轴编辑与 ASR 识别。
   - 若输入为 MP3/WAV 等非 AAC 格式，须显式传 `--allow-aac-encode` 完成一次记录在案的成片交付转码，并在验收报告中如实标注。

2. **默认零音乐、零音效**
   - `style.json` 默认 `"music_generator": "none"`、`"music_gain": 0`。
   - 仅当用户当次明确要求添加背景轻音乐或音效时，才在独立版本分支中添加，不擅自沿用旧系列配乐。

3. **仅提供纯文案（无原音）时的本地配音路线**
   - 先运行 ритм 规划预览：`python scripts/voicebox.py script.txt out.wav --plan-only`（根据标点、并列项、设问、转折设置语速与句间停顿）。
   - 确认节奏自然顺口后，通过用户本机授权的 `--config voicebox.json`（含本地已建立的音色档案 ID）调用本地 Voicebox 合成。若同一篇中出现个别多音字读错，在合成输入中仅对该字用同音同调字引导重录该分段，**原稿、字幕与专名保留原正确汉字**。

---

## 二、GPU/CPU ASR 实测对齐与差异复核

绝不允许用“整段总时长 ÷ 字数”假算逐字时间轴！必须对最终音轨实测词级时间戳：

```powershell
& $PY "$SKILL\scripts\video_workflow.py" transcribe "$RUN" --model "<ASR_MODEL_DIR>" --device cuda
& $PY "$SKILL\scripts\video_workflow.py" review "$RUN"
```

查看 `<RUN>/recognition-review.json`：
- 若 `issues` 为空，`all_reviewed` 自动为 `true`。
- 若出现同音错别字（例如录音读对了“踮脚”，识别器写成“垫脚”）或少量助词差异（“啊/呢”）：
  1. 核对时间段原音，确认朗读无误、确属识别同音误差；
  2. 新建 `<RUN>/asr-corrections.json`：
     ```json
     [
       {
         "index": 1,
         "kind": "replace",
         "source": "踮",
         "recognized": "垫",
         "decision": "transcription",
         "note": "核听原音确读作diàn，系ASR同音误写"
       }
     ]
     ```
  3. 再次执行 `review --corrections "$RUN\asr-corrections.json"` 生成可靠的词级时间表 `asr-words.json`。
- 若识别结果显示某句话完全漏读，必须重录该句或确认原稿，不可捏造时间戳。

---

## 三、单行 ≤10 字语义断句铁律

编辑 `<RUN>/caption-source.txt` 时遵循以下四项标准：

1. **每行最多 10 个可见字符**：所有汉字、数字、英文字符均计入 10 字上限，**绝不含换行符**，不出现标点占满导致折行。
2. **按自然语意拆句，禁止删改原稿**：
   - 错误示例（硬砍）：`其实能帮身体合成维生 / 素D的那部分紫外线`
   - 正确示例（语义拆）：
     ```text
     其实能帮身体合成
     维生素D的
     那部分紫外线
     ```
3. **100% 文本覆盖检验**：`captions` 与 `align` 命令会校对拼接后的规范化文本与 `script.txt` 是否一字不差。
4. **章标题与辅助标识同受 ≤10 字约束**：例如 `一 喝水去火`、`二 泡脚大补`、`九 开怀大笑`、`骨骼示意`，全部单独一行不超过 10 字。
