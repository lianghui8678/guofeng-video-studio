# guofeng-video-studio (v2.0.0)

**国风写实竖屏视频与原生封面全流程 Agent Skill**

把中文文案、原音录音（或本地配音）与角色参考图，端到端制作成 `1080×1920 @ 24fps` 写实竖屏成片、**剪映专业版可编辑实体草稿**与 **3 张 AI 原生 3:4 视频号封面**。

## 核心能力

- **洁净角色锚点裁剪**：`scripts/crop_clean_refs.py` 自动从三视图、九宫格或含平台角标原图中裁出无水印单人参考锚点，避免拼图框与水印污染。
- **ComfyUI + MiniMax H3 Image 多参考图锁脸**：`scripts/comfy_h3_image.py` 与 `scripts/batch_gen_h3.py` 支持 JSON 清单驱动批量出图、`--only --seed` 局部返工与显存释放规范（无本地 ComfyUI 时可按文档无缝切换宿主或云端绘图工具）。
- **黄金开头与五景别分镜**：固化前 10–15 秒高画面密度与 `远/全/中/近/特` 五景别节奏、防参考图污染及解剖教学模型示意规范。
- **原音无损与十字语义字幕**：原音 AAC 直拷与 ADTS 比对、默认零音乐音效、Faster-Whisper 实测词级时间与人工差异复核、单行 ≤10 字自然断句。
- **剪映实体草稿落盘**：`scripts/deploy_jianying_draft.py` 在 Windows 上直接实体复制到剪映草稿目录、自动修复素材与随包开源字体路径，并置顶正斜杠索引 `root_meta_info.json`。
- **AI 原生 3:4 视频号封面**：支持横刷红墨团、右侧大红印、飞白金划三大经典版式，`scripts/export_covers_pack.py` 提供 `LANCZOS` `1080×1440` JPG/PNG 导出、并排预览与 CRC 校验 ZIP。

## 快速接入（给任意 Agent 使用）

### 方式一：直接 `git clone` 到工作区

```bash
git clone https://github.com/lianghui8678/guofeng-video-studio.git .agents/skills/guofeng-video-studio
```

- **Antigravity / Codex / Cursor**：克隆到项目 `.agents/skills/guofeng-video-studio` 即可自动发现。
- **Claude Code**：克隆到 `.claude/skills/guofeng-video-studio` 或全局 `~/.claude/skills/guofeng-video-studio`。

### 方式二：下载 Release 一键安装

在 GitHub Releases 下载 `guofeng-video-studio-v2.0.0-安装包.zip`（或 `.skill`），解压后运行：

```powershell
.\安装Skill.ps1 -ProjectRoot "D:\projects\my-video-workspace"
```

macOS / Linux 运行 `sh install.sh /path/to/my-video-workspace`。

### 初始化环境与校验

1. 复制 `.local.example.json` 为 `.local.json` 并按需填写本地 Python、ASR 模型、ComfyUI 与剪映草稿库路径（`.local.json` 已被 `.gitignore` 忽略）。
2. 安装 Python 依赖（`Pillow`、`numpy`、`pyJianYingDraft`）：
   ```powershell
   python scripts/bootstrap.py --venv ".video-runtime"
   ```
3. 运行完整 8 秒端到端冒烟测试：
   ```powershell
   python scripts/smoke_test.py --output "./runs/_smoke_test"
   ```

详细步骤见 [SKILL.md](./SKILL.md) 与 [安装手册](./references/installation.md)。

## 许可与声明

本仓库仅包含自研编排脚本、随包开源毛笔字体 `MaShanZheng-Regular.ttf`（SIL Open Font License 1.1，见 `assets/fonts/OFL.txt`）与最小技术测试参考图。不含任何个人录音、克隆音色、API 密钥、模型权重或本机私有路径。详见 [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md)。
