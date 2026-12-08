# 局部返工、版本隔离与诚实核验手册

---

## 一、常见问题的定向修复（勿推倒重来）

### 1. 个别镜头人物跑脸、五指畸形或道具错误
- 保持其余已合格镜头不变，仅使用 `batch_gen_h3.py --only <ID> --seed <新种子>`（并微调提示词手部/道具位置）重新出图。
- 全分辨率目视通过后，将新图以新版本 ID（如 `L04-v2`）通过 `video_workflow.py import-image` 入库，更新 `storyboard.json` 中对应镜头的 `file` 字段，然后依次重跑：

```powershell
& $PY "$SKILL\scripts\video_workflow.py" plan "$RUN" --storyboard "$RUN\storyboard.json"
& $PY "$SKILL\scripts\video_workflow.py" render "$RUN" --overwrite
& $PY "$SKILL\scripts\video_workflow.py" verify "$RUN"
```

底层缓存会比对每个镜头的源图时间戳与签名，仅重算受影响镜头，未改动镜头秒级复用。

### 2. 某张视频号封面出现错字、笔画粘连或括号符号
- 检查提示词中中文文案是否意外带有 `「」`、`""` 或标点。
- 若因人物站位太高导致顶部文字压住发簪，在提示词中加强 `positioned cleanly in the lower 55% of the frame, generous 42% shadowed bamboo canopy above head`。
- 只重跑该封面：`batch_gen_h3.py --manifest covers_h3.json --only 02 --seed 20269988`，全分辨率目视过关后再跑 `export_covers_pack.py`。
- **绝对禁止**为了省事改用 Pillow 或图片软件强行在 9:16 分镜图上贴字体冒充 AI 原生封面。

### 3. 用户要求改配音、加配乐或重制整个系列风格
- 新建版本目录（如在原目录后缀 `_v2`），完整保留上一版已交付产物与草稿，不覆写原版文件。

---

## 二、逐阶段强制核验点与诚实边界

| 阶段 | 自动化检验 | 宿主 Agent 必须亲眼/亲耳核验 | 诚实汇报边界 |
| :--- | :--- | :--- | :--- |
| **角色锚点** | `crop_clean_refs.py` 输出尺寸与哈希 | 打开锚点图确认无多宫格白边、无平台水印 | 不直接拿九宫格给生图器 |
| **分镜与封面原图** | `contact-sheet` 生成拼图；`verify` 核对文件哈希 | `read_file` 看全表 + 关键大图；封面**逐张全分辨率核验每一个汉字笔画与五指** | 未目视看过的原图不得宣称已质检 |
| **音轨与字幕** | `verify` 核验 ADTS 比特流与全字 ≤10 字 | `review` 差异段必听原音后填写依据 | 非 AAC 转码必须写明经过一次 AAC 编码；不得将 ASR 修复说成未改动 |
| **成片视频** | `verify` FFmpeg 全片无错解码 + `key-scenes.jpg` | 查看 `key-scenes.jpg` 与首/中/尾实抽帧 | 如做了 `export_8k.py`，必须标注“1080P Lanczos 放大版”，不得宣称原生 8K |
| **剪映草稿** | `deploy_jianying_draft.py` + `check_draft.py` (`passed: true`) | 若需确认界面渲染，实际启动剪映打开草稿检查字体与轨道 | 结构检验通过 ≠ 界面已实际打开；未启动剪映看界面时 `ui_open_verified` 保持 `false` |

---

## 三、交付前检查清单

- [ ] 本机 ComfyUI 后台进程已关闭，显卡显存已释放
- [ ] 成片 `final.mp4`、`verify` 报告与关键抽帧均确认无误
- [ ] Windows 剪映草稿已**实体复制**到草稿目录、完成路径修复并置顶 `root_meta_info.json`
- [ ] 3 张 3:4 原生封面全部通过逐字逐笔画核验，已导出 `1080×1440` JPG/PNG、并排预览与 CRC 校验 ZIP
- [ ] 若要分发给其他 Agent：使用 `build_package.py` 生成安装包，确认压缩包内无 `.local.json`、`__pycache__` 或任何本机私有路径
