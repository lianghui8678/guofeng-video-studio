# 随包资源与第三方依赖说明

- `assets/fonts/MaShanZheng-Regular.ttf`：Copyright 2018 The Ma Shan Zheng Project Authors；按 SIL Open Font License 1.1 分发，完整许可在同目录 `OFL.txt`。未修改字体。
- `assets/reference`：随包提供的最小技术验收参考图（`physician.png`、`bone.png`），仅用于 `smoke_test.py` 流水线验证与风格示例，不是患者照片、文物图谱或真实医生背书。
- `scripts/core/pipeline.py`、`scripts/video_workflow.py`、`scripts/comfy_h3_image.py`、`scripts/batch_gen_h3.py`、`scripts/deploy_jianying_draft.py` 等脚本均为自研本地编排与校验工具，未打包第三方库源码、模型权重或软件安装包。
- Pillow、numpy、pyJianYingDraft、Faster Whisper、CTranslate2、huggingface-hub：使用者按需要通过各自发行渠道安装，遵循相应项目许可；包内 `requirements.txt` 不等于附带其二进制。
- FFmpeg、剪映专业版、ComfyUI、MiniMax H3 Image 模型权重、Voicebox 与 Faster-Whisper 模型权重均不随包提供；其软件许可、模型协议、配音与素材授权由使用者依据实际来源自行核对。
- 微软雅黑属于 Windows 系统字体，本包只在 Windows 使用已安装字体，不转发其字体文件。非 Windows 环境请使用系统已安装且获许可的中文字体，并通过 `--font` 与 `--font-family` 指定。

本安装包不包含任何个人原始录音、克隆音色档案、真实 `profile_id`、本机私有路径、账号令牌、Cookie 或个人界面截图。分享 Skill 不等于授权发布用户视频、传播他人的声音或访问其账号。
