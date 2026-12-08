# ComfyUI + MiniMax H3 Image 生图管线手册

本技能优先支持本机离线 **ComfyUI + MiniMax H3 Image** 进行多参考图身份锁脸与 AI 原生文字排版；若当前宿主 Agent 环境中没有本地 ComfyUI，可无缝替换为宿主内置绘图工具或云端图像模型，保持同一套多参考图与质检标准即可。

---

## 一、推荐本地模型组合

- **UNET**：`minimax_h3_image_pruned_w4a8.safetensors`
- **CLIP / VLM**：`qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors`（`type="minimax"`）
- **VAE**：`minimax_h3_image_vae_fp16.safetensors`
- **默认分辨率**：
  - 视频竖屏分镜：`1536×2720`（9:16）
  - 视频号封面原生直出：`1536×2048`（3:4）
- **内置采样参数**（已在 `comfy_h3_image.py` 固化）：`steps=6`、`scheduler="simple"`、`SamplerLCM (s_noise=1.1, s_noise_end=0.9)`、`CFGGuider (cfg=1.0)`。

---

## 二、标准后台启动与显存管理

在 Windows 本机启动示例（路径从 `.local.json` 读取）：

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
Set-Location "<COMFYUI_ROOT>"
& "<COMFYUI_PYTHON>" -u main.py `
  --listen 127.0.0.1 --port 8188 `
  --extra-model-paths-config "<MODEL_PATHS_YAML>" `
  --input-directory "<COMFY_WORK_DIR>\input" `
  --output-directory "<COMFY_WORK_DIR>\output" `
  --temp-directory "<COMFY_WORK_DIR>\work" `
  --disable-smart-memory --reserve-vram 6 --offline --preview-method none
```

**显存释放铁律**：ComfyUI 常驻会占用大量 GPU 显存。每次全部分镜或 3 张封面生成并经全分辨率目视质检通过后，**必须立即关闭 ComfyUI 后台进程**，再进行后续的 ASR CUDA 推理或高分辨率视频编码。

---

## 三、`<Picture 1> / <Picture 2> / <Picture 3>` 多参考图锚定策略

`comfy_h3_image.py` 会按 `--ref`（或 manifest 中 `refs` 数组）顺序上传图片，自动绑定到 `MiniMaxH3ImageConditioning` 的 `images.image_1`、`images.image_2`、`images.image_3`：

| 场景 | `<Picture 1>` | `<Picture 2>` | `<Picture 3>` |
| :--- | :--- | :--- | :--- |
| **单人分镜** | 主角洁净锚点图 | 场景/服饰补充（可选） | — |
| **双人同框分镜** | 人物 A（如老郎中） | 人物 B（如青年女子） | — |
| **纯物件/解剖特写** | **不要传全身人物照！** | 只用文字或纯环境/道具参考 | — |
| **单人封面 01/02** | 主角洁净锚点图 | 同款书法排版标杆图 | — |
| **双人封面 03** | 左侧人物锚点 | 右侧人物锚点 | 无黑边书法排版标杆图 |

### 防参考图污染实战经验
1. **单人封面 01 严禁误传配角场景图**：若只需要单人女子出镜，绝不把含有另一位角色的环境照放进 `<Picture 3>`，否则模型容易把第二个人硬画进背景。
2. **三视图与水印隔离**：先用 `crop_clean_refs.py` 切出单人正/半身无水印锚点；否则九宫格白线或角落水印会被复制到成片里。
3. **特写去人物**：拍手部、药杯、草药、骨头特写时省略人物全身参考，以免在角落多出半张无关人脸。

---

## 四、通用批量执行与局部重试

编写 JSON 清单（参考 `templates/shots-h3.example.json` / `templates/covers-h3.example.json`）：

```powershell
# 全量生成（支持断点续跑 --skip-existing）
& $PY "$SKILL\scripts\batch_gen_h3.py" --manifest "$RUN\shots_h3.json" --out-dir "$RUN\raw_shots" --skip-existing

# 质检发现 L04 手指或道具不对：仅重跑 L04 并换 seed
& $PY "$SKILL\scripts\batch_gen_h3.py" --manifest "$RUN\shots_h3.json" --out-dir "$RUN\raw_shots" --only L04 --seed 99881122
```

---

## 五、无本机 ComfyUI 时的无缝适配

若接收本 Skill 的宿主 Agent 运行在云端或没有部署本机 ComfyUI：
- 保持相同的 `shots_h3.json` / `storyboard.json` 提示词规范、洁净单人参考图策略和视觉质检要求；
- 改用宿主内置生图工具或云端图像 API 逐一生成 `9:16` 分镜与 `3:4` 封面；
- 生成后仍用 `video_workflow.py import-image` 归档进工程 `assets/` 并核对哈希与分辨率，**不可用同一张母图重复充数**。
