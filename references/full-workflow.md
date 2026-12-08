# 完整操作手册（v2.0.0）

本手册描述从接稿、锁脸、音轨对齐、分镜生图、渲染成片、剪映实体草稿部署到三张原生封面交付的完整工作流。命令里的 `<...>` 表示由当前宿主环境与用户工作区确定的实际路径。

---

## 阶段一：接稿与建档

1. **判定范围**：明确用户需要的是全流程视频+草稿+封面、仅重新制作画面、只换音轨，还是只做三张封面。
2. **创建独立版本目录**：在工作区输出根目录新建版本目录（例如 `<OUTPUT_ROOT>/<YYYY-MM-DD>_<主题>_v1`）。若做重制或换音，必须新建 `-v2` 目录，严禁覆盖已交付版本。
3. **保存原稿**：将用户最终确认文案以 UTF-8 保存至 `<RUN>/script.txt`，同时运行初始化命令：

```powershell
& $PY "$SKILL\scripts\video_workflow.py" init "$RUN" --script "$RUN\script.txt" --title "本期标题"
```

`init` 会复制 `source/original-script.txt`、打包随包开源毛笔字体 `MaShanZheng-Regular.ttf` 及其 `OFL.txt`、生成 `style.json` 与 `project.json`，并初步切分 `caption-source.txt` 候选句。

---

## 阶段二：洁净角色锚点准备（锁脸前哨）

当用户上传角色三视图、表情九宫格或带角落水印的截图时：

1. **先读原图**，标出干净、正面清晰、无重叠白框、无文字水印的目标半身/全身区域归一化坐标 `(x0, y0, x1, y1)`（范围 `0..1`）。
2. **运行裁剪工具**：

```powershell
& $PY "$SKILL\scripts\crop_clean_refs.py" --source user_sheet.jpg --out "$RUN\refs\REF_ROLE_PORTRAIT.jpg" --box 0.50,0.02,0.82,0.52 --max-side 1600
```

3. **裁剪后立即用图像查看工具全图复核**，确认无残余水印（如 `LibTV`、平台角标）和白边。需要多人锁脸时，分别为每个主要角色准备独立锚点。

---

## 阶段三：音轨导入、ASR 实测与自然断字幕

1. **导入原音（优先）**：

```powershell
& $PY "$SKILL\scripts\video_workflow.py" ingest "$RUN" --audio "<USER_AUDIO_OR_MP4>"
```

- 输入为 AAC 时直接无损拷贝为 `original-audio.m4a`（并通过 ADTS 比特流一致性断言），同时生成 `narration.wav` 供剪映和 ASR 使用。
- 若无原音而需要纯本地合成，请参考 [音频与字幕手册](audio-captions.md)。

2. **词级时间戳实测与复核**：

```powershell
& $PY "$SKILL\scripts\video_workflow.py" transcribe "$RUN" --model "<ASR_MODEL_DIR>" --device cuda
& $PY "$SKILL\scripts\video_workflow.py" review "$RUN"
```

查看 `<RUN>/recognition-review.json`。对于同音误识或语气词差异，核听对应时间窗原音后写入 `<RUN>/asr-corrections.json`，再重跑 `review --corrections ...` 直至 `all_reviewed: true`。**严禁批量盲目覆盖真实漏读**。

3. **Agent 语义断行与对齐**：

编辑 `<RUN>/caption-source.txt`，按自然呼吸与语意拆成每行 **≤10 个可见字符**（保留原稿全部文字，不增删改），然后执行：

```powershell
& $PY "$SKILL\scripts\video_workflow.py" captions "$RUN"
& $PY "$SKILL\scripts\video_workflow.py" align "$RUN"
```

---

## 阶段四：语义分镜与时间轴锁定

1. 阅读 [分镜与视觉手册](visuals-storyboard.md)，编写 `<RUN>/storyboard.json`（参考 `templates/storyboard.example.json`）。
2. 每镜指定唯一 `anchor`（来自原稿连续短语，重复句加 `after_char` 或直接写 `start` 秒数）、`file`、`meaning` 和 `shot_size`（`远`/`全`/`中`/`近`/`特`）。
3. 生成精确时间轴：

```powershell
& $PY "$SKILL\scripts\video_workflow.py" plan "$RUN" --storyboard "$RUN\storyboard.json"
```

核查 `<RUN>/plan.json` 与 `<RUN>/bone-cue-coverage.json`：确保开头前 15 秒内容丰富、无 1.8s 以下短碎闪镜、解剖/骨骼关键词覆盖充足。

---

## 阶段五：ComfyUI 锁脸批量生图与视觉质检

1. 按 [ComfyUI + H3 生图管线手册](comfyui-h3-pipeline.md) 启动后台服务并编写 `<RUN>/shots_h3.json`（参考 `templates/shots-h3.example.json`）。
2. 批量出图（`9:16` `1536×2720`）：

```powershell
& $PY "$SKILL\scripts\batch_gen_h3.py" --manifest "$RUN\shots_h3.json" --out-dir "$RUN\raw_shots"
```

3. 逐镜核查关键图并入库：

```powershell
& $PY "$SKILL\scripts\video_workflow.py" import-image "$RUN" --source "$RUN\raw_shots\L01.png" --id L01 --generator "ComfyUI MiniMax-H3-Image"
& $PY "$SKILL\scripts\video_workflow.py" contact-sheet "$RUN"
```

4. **强制人工/Agent 目视复核**：查看 `qa/asset-sheet.jpg` 全表以及开头 `L01–L04`、人物手部特写、道具交互、解剖模型等关键原图。如有瑕疵，立即用 `--only L04 --seed <新种子>`（或微调提示词）单张重出并重新入库。

---

## 阶段六：视频渲染与全量验证

```powershell
& $PY "$SKILL\scripts\video_workflow.py" render "$RUN"
& $PY "$SKILL\scripts\video_workflow.py" verify "$RUN"
```

`verify` 会完成 FFmpeg 全片无错解码校验、原 AAC ADTS 比特级比对、全部字幕 ≤10 字与字体宽度检查、原图改动防陈旧签名检查，并生成抽帧总览 `<RUN>/qa/key-scenes.jpg`。请再抽查成片帧截图确认字效、字幕、人像无遮挡。

---

## 阶段七：剪映实体草稿导出与置顶部署

```powershell
& $PY "$SKILL\scripts\core\export_jianying.py" "$RUN" --draft-name "<草稿显示名>"
& $PY "$SKILL\scripts\deploy_jianying_draft.py" "$RUN\剪映工程\<草稿显示名>" --library "<JIANYING_DRAFTS>" --index "<ROOT_META_INFO_JSON>"
```

详见 [剪映部署手册](jianying-deploy.md)。注意操作索引前确保剪映处于关闭状态。

---

## 阶段八：3 张 AI 原生视频号封面制作

按 [原生封面手册](covers-native.md) 编写 `<RUN>/covers_h3.json`（参考 `templates/covers-h3.example.json`），一次性出 `1536×2048` 原生图并**逐张全分辨率复核每一个汉字、红墨团/红印、五指及锁脸相似度**，最后用 `export_covers_pack.py` 导出 `1080×1440` JPG/PNG 与 ZIP。

**本机生图与封面全部质检完成后，立刻终止 ComfyUI 后台进程释放显卡显存。**

---

## 阶段九：验收与交付

对照 [返工与质检手册](revisions-qa.md) 核查所有产物实存，在运行或输出目录写明成片路径、草稿名、3 张封面、ZIP 路径、使用的音色/原音信息、生图工具与实际核验状态，交付给用户。
