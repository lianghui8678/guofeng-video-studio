# 安装、跨 Agent 分发与环境配置指南

本 Skill 采用完全自包含设计（仅随附开源代码、开源 `MaShanZheng-Regular.ttf` 字体与最小技术测试图，不含任何私有路径、个人原音、克隆音色或 API 密钥），可直接安装或复制给任意支持 Agent Skills 的客户端使用。

---

## 一、如何把本 Skill 交给其他 Agent 使用

将整套目录 `guofeng-video-studio/`（或解压后的 `.skill` / 安装包 `.zip`）放入目标 Agent 识别的 Skills 目录即可：

| Agent / 平台 | 推荐放置路径 | 触发 / 调用方式 |
| :--- | :--- | :--- |
| **Antigravity / Gemini** | `<项目根目录>/.agents/skills/guofeng-video-studio/` 或 `~/.gemini/config/skills/guofeng-video-studio/` | 对话描述视频需求，或直接点名 `guofeng-video-studio` |
| **Codex CLI** | `<项目根目录>/.agents/skills/guofeng-video-studio/` | 使用 `$guofeng-video-studio` 触发 |
| **Claude Code** | `<项目根目录>/.claude/skills/guofeng-video-studio/` 或 `~/.claude/skills/guofeng-video-studio/` | 对话自动发现或 `/guofeng-video-studio` |
| **Cursor / OpenClaw** | `<工作区>/.agents/skills/guofeng-video-studio/` | 将 `SKILL.md` 作为工作流技能载入 |

也可在安装包根目录运行一键安装器（自动核验 `SHA256SUMS.json` 完整性）：

```powershell
# Windows PowerShell
.\安装Skill.ps1 -ProjectRoot "D:\projects\my-video-workspace"

# 或直接调用 Python 安装器
python guofeng-video-studio/scripts/install_skill.py --project-root "D:/projects/my-video-workspace"
```

```sh
# macOS / Linux
sh install.sh /path/to/my-video-workspace
```

---

## 二、准备运行环境与依赖

本技能包不随附系统级安装程序或大模型权重，请在使用机器上备好以下组件：

1. **Python 3.10–3.12 与核心依赖**（Pillow, numpy, pyJianYingDraft）：

```powershell
python guofeng-video-studio/scripts/bootstrap.py --venv "D:/projects/my-video-workspace/.video-runtime"
```

2. **Faster-Whisper ASR（可选，若本地做词级时间戳对齐）**：

```powershell
python guofeng-video-studio/scripts/bootstrap.py --venv "D:/projects/my-video-workspace/.video-runtime" --with-asr
```

3. **FFmpeg & FFprobe**：确保 `ffmpeg` 与 `ffprobe` 在系统 `PATH` 中，且支持 `ass` 与 `xfade` 滤镜。
4. **生图引擎（二选一）**：
   - **本机离线方案（默认优先）**：ComfyUI + MiniMax H3 Image 模型（`minimax_h3_image_pruned_w4a8.safetensors` + `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors` + `minimax_h3_image_vae_fp16.safetensors`），通过 `scripts/batch_gen_h3.py` 调用。
   - **宿主 / 云端方案**：如果接收本 Skill 的 Agent 没有本地 ComfyUI，直接使用其内置或云端图像生成工具，并沿用本技能的提示词规范、`import-image` 与逐图质检步骤即可。
5. **剪映专业版**（可选，用于打开与微调生成的实体草稿）。
6. **Voicebox**（可选，仅在无用户原音且需要本地克隆音色配音时使用）。

---

## 三、本机指针配置（`.local.json`）

将技能目录下的 `.local.example.json` 复制为 `.local.json` 并填入本机真实路径（如 `runtime_python`、`asr_model`、`comfyui_root`、`jianying_library`、`jianying_index`）：

```json
{
  "project_root": "D:/projects/my-video-workspace",
  "output_root": "D:/projects/my-video-workspace/runs",
  "runtime_python": "D:/projects/my-video-workspace/.video-runtime/Scripts/python.exe",
  "asr_model": "D:/models/faster-whisper-large-v3-turbo",
  "asr_device": "cuda",
  "jianying_library": "D:/JianyingPro Drafts",
  "jianying_index": "C:/Users/<YOUR_USER>/AppData/Local/JianyingPro/User Data/Projects/com.lveditor.draft/root_meta_info.json"
}
```

> `.local.json` 在打包分发时会被 `build_package.py` 自动排除，确保分享给其他 Agent 时不泄漏本机路径。

---

## 四、安装后验证（8 秒端到端冒烟测试）

```powershell
& $PY "$SKILL\scripts\smoke_test.py" --output "D:/projects/my-video-workspace/runs/_smoke_test"
```

输出 `"passed": true` 即代表裁剪、渲染、防 10 字截断、防缓存过期、剪映实体草稿部署与封面打包全部可用。验证完成后可删除 `_smoke_test` 临时目录。
