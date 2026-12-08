# 剪映实体草稿导出、路径修复与索引置顶手册

本工程导出的剪映专业版草稿**完整保留可编辑结构**：独立镜头底片关键帧（缓推/缓拉与 0.167s 叠化转场）、单行短句字幕轨、手写毛笔章标题轨（随包开源 `MaShanZheng-Regular.ttf`）、原声 PCM 旁白轨与示意标识轨。

---

## 一、生成自包含原始草稿

成片 `final.mp4` 渲染验证通过后运行：

```powershell
& $PY "$SKILL\scripts\core\export_jianying.py" "$RUN" --draft-name "<草稿显示名>"
& $PY "$SKILL\scripts\check_draft.py" "$RUN\剪映工程\<草稿显示名>"
```

输出位置：
- `<RUN>/剪映工程/<草稿显示名>/`（含 `Resources/` 全部图片、旁白 `voice.wav`、开源毛笔字体与 `修复素材路径.py`）
- `<RUN>/可编辑剪映工程.zip`（未曾被剪映二次重存过的干净冷备份；转发给他人或重做修复时优先从此包恢复）

> 注意：Windows 上字幕使用的“微软雅黑 (`Microsoft YaHei`)”属于系统字体，不随包分发；若在 macOS 或其他精简系统上打开，请在剪映文本样式中替换为系统已装中文字体。

---

## 二、Windows 实体草稿直接落盘与置顶（推荐）

相较于目录软链接（Junction），直接将完整工程**实体复制**进剪映草稿库并修正正斜杠索引，在跨盘移动、剪映重存与长期保留时更稳定：

1. **先保存当前剪映工程并关闭剪映进程**（防止 `root_meta_info.json` 并发覆写）。
2. 查看剪映设置中的草稿保存目录（如 `D:/JianyingPro Drafts`）以及本地索引文件（Windows 常见路径为 `%LOCALAPPDATA%\JianyingPro\User Data\Projects\com.lveditor.draft\root_meta_info.json`）。
3. 执行实体部署脚本：

```powershell
& $PY "$SKILL\scripts\deploy_jianying_draft.py" `
  "$RUN\剪映工程\<草稿显示名>" `
  --library "<JIANYING_DRAFTS_DIR>" `
  --index "<ROOT_META_INFO_JSON>"
```

若需要覆盖同名旧草稿，可显式追加 `--overwrite`。脚本会自动完成以下 5 件事：
- **实体复制**：将整个草稿文件夹实体拷贝至 `<JIANYING_DRAFTS_DIR>/<草稿显示名>`（非软链）；
- **路径修复**：自动运行草稿内的 `修复素材路径.py`，将全部音视频与 `MaShanZheng-Regular.ttf` 路径更新为实体目录；
- **正斜杠统一**：生成新唯一 `draft_id`，并把 `draft_meta_info.json` 与索引条目的 `draft_fold_path`、`draft_root_path`、`draft_cover`、`draft_json_file` 统一规范为正斜杠路径；
- **原子备份并置顶**：为原 `root_meta_info.json` 生成 `.backup-<hex>` 备份，检测期间无并发改动后将该草稿插到首页列表首位；
- **结构自检**：运行 `check_draft.py` 输出完整校验报告。

---

## 三、手工移动与跨平台导入

- **Windows 换目录**：将解压后的草稿目录放进目标库，双击或运行其中的 `python 修复素材路径.py`，再打开剪映即可。
- **macOS / Linux**：保留 `<RUN>/可编辑剪映工程.zip` 自包含压缩包，解压后先运行 `python3 修复素材路径.py`（必要时将系统字体切为苹方/思源黑体），然后按剪映客户端本地导入方式载入，不要直接调用 Windows 专用的 `deploy_jianying_draft.py`。

---

## 四、实机界面复核要点

脚本检验通过后，`ui_open_verified` 与 `native_font_rendering_ui_verified` 字段默认保持 `false`。启动剪映并打开首页置顶草稿后，人工或宿主 Agent 界面检查以下项目后方可标为已核验：
1. 首页草稿卡片存在、封面与总时长正常；
2. 画面满屏无黑边，随机抽看非转场帧的字幕单行、章标题毛笔字体回退情况；
3. 音轨唯一（只有中文旁白），底片缩放关键帧与叠化转场可正常选中编辑；
4. 切勿在剪映已经加密覆盖 `draft_content.json` 后把加密文件当成空 JSON 覆写。
