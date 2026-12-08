"""End-to-end integration test for guofeng-video-studio v2.0.0 (no voice clone or GPU image gen required)."""
from __future__ import annotations

import argparse
import json
import os
import py_compile
import shutil
import subprocess
import sys
from pathlib import Path
from PIL import Image

os.environ.setdefault("PYTHONUTF8", "1")
HERE = Path(__file__).resolve().parent
SKILL = HERE.parent


def run_cli(*args) -> None:
    subprocess.run([sys.executable, str(HERE / "video_workflow.py"), *map(str, args)], check=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--font", type=Path)
    ap.add_argument("--8k", dest="eightk", action="store_true")
    a = ap.parse_args()

    run = a.output.resolve()
    if run.exists():
        raise FileExistsError("Smoke test uses a fresh isolated output directory: " + str(run))
    run.parent.mkdir(parents=True, exist_ok=True)

    # 1. Syntax check & CLI help checks on all new scripts.
    for py_file in sorted(SKILL.rglob("*.py")):
        py_compile.compile(str(py_file), doraise=True)
    for cli_name in ("comfy_h3_image.py", "batch_gen_h3.py", "crop_clean_refs.py", "export_covers_pack.py", "deploy_jianying_draft.py"):
        subprocess.run([sys.executable, str(HERE / cli_name), "--help"], stdout=subprocess.DEVNULL, check=True)

    # 2. Crop clean reference fixture check.
    cropped_ref = run / "qa/clean_ref.jpg"
    subprocess.run(
        [
            sys.executable,
            str(HERE / "crop_clean_refs.py"),
            "--source",
            str(SKILL / "assets/reference/physician.png"),
            "--out",
            str(cropped_ref),
            "--box",
            "0.1,0.05,0.9,0.85",
            "--max-side",
            "900",
        ],
        stdout=subprocess.DEVNULL,
        check=True,
    )
    assert cropped_ref.is_file()

    # 3. Core 8-second video workflow + negative guards.
    script = run / "qa/smoke-script.txt"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text("庭院里草木繁茂。\n老先生整理药案。\n骨骼模型仅作示意。\n", encoding="utf-8")
    extra = ["--font", str(a.font)] if a.font else []
    run_cli("init", run, "--script", script, "--title", "技术验收短片", *extra)

    audio = run / "qa/synthetic-fixture.m4a"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=330:sample_rate=44100:duration=8", "-c:a", "aac", "-b:a", "96k", str(audio)],
        check=True,
    )
    run_cli("ingest", run, "--audio", audio)

    words = [
        {"text": "庭院里草木繁茂", "start": 0.1, "end": 2.3},
        {"text": "老先生整理药案", "start": 2.6, "end": 4.6},
        {"text": "骨骼模型仅作示意", "start": 5.0, "end": 7.8},
    ]
    (run / "asr-raw.json").write_text(json.dumps(words, ensure_ascii=False), encoding="utf-8")
    run_cli("review", run)
    run_cli("captions", run)
    run_cli("align", run)

    for img, img_id in [("physician.png", "P01"), ("bone.png", "B01")]:
        run_cli(
            "import-image",
            run,
            "--source",
            SKILL / "assets/reference" / img,
            "--id",
            img_id,
            "--generator",
            "packaged AI reference; technical fixture only",
        )

    board = {
        "title": "技术验收",
        "scenes": [
            {"start": 0, "file": "assets/P01.png", "meaning": "技术测试人物", "shot_size": "中"},
            {"start": 2.6, "file": "assets/P01.png", "meaning": "技术测试药案", "shot_size": "近"},
        ],
        "bone_library": [{"file": "assets/B01.png", "meaning": "技术测试骨模型", "shot_size": "特"}],
        "titles": [{"start": 0.1, "end": 2, "text": "技术验收", "size": 80, "native_pop": True}],
        "require_bone_visuals": True,
    }
    storyboard = run / "qa/storyboard.json"
    storyboard.write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")
    run_cli("plan", run, "--storyboard", storyboard)
    run_cli("contact-sheet", run)
    run_cli("render", run)
    run_cli("verify", run)

    # Guard: reject >10-char caption line.
    good = (run / "caption-source.txt").read_text(encoding="utf-8")
    (run / "caption-source.txt").write_text("庭院里草木繁茂老先生整理药案骨骼模型仅作示意", encoding="utf-8")
    rejected = (
        subprocess.run(
            [sys.executable, str(HERE / "video_workflow.py"), "captions", str(run)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ).returncode
        != 0
    )
    (run / "caption-source.txt").write_text(good, encoding="utf-8")
    assert rejected

    # Guard: detect stale modified asset after render.
    source_asset = run / "assets/B01.png"
    stamp = source_asset.stat().st_mtime_ns
    os.utime(source_asset, ns=(stamp + 1_000_000_000, stamp + 1_000_000_000))
    stale_rejected = (
        subprocess.run(
            [sys.executable, str(HERE / "video_workflow.py"), "verify", str(run)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ).returncode
        != 0
    )
    os.utime(source_asset, ns=(stamp, stamp))
    assert stale_rejected

    # 4. Jianying draft export + relocate + physical library deploy in sandboxed mock library.
    subprocess.run(
        [sys.executable, str(HERE / "core/export_jianying.py"), str(run), "--draft-name", "技术验收草稿", "--no-archive"],
        check=True,
    )
    draft = run / "剪映工程/技术验收草稿"
    subprocess.run([sys.executable, str(HERE / "check_draft.py"), str(draft)], check=True)

    relocated = run / "qa/relocated/技术验收草稿"
    relocated.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(draft, relocated)
    subprocess.run([sys.executable, str(relocated / "修复素材路径.py")], check=True)
    subprocess.run(
        [sys.executable, str(HERE / "check_draft.py"), str(relocated), "--report", str(run / "qa/relocated-check.json")],
        check=True,
    )

    deployed_physical = False
    if os.name == "nt":
        mock_lib = run / "qa/mock_jianying_library"
        mock_lib.mkdir(parents=True, exist_ok=True)
        mock_index = run / "qa/mock_root_meta_info.json"
        mock_index.write_text(json.dumps({"all_draft_store": [], "draft_ids": 0}), encoding="utf-8")
        subprocess.run(
            [
                sys.executable,
                str(HERE / "deploy_jianying_draft.py"),
                str(draft),
                "--library",
                str(mock_lib),
                "--index",
                str(mock_index),
            ],
            stdout=subprocess.DEVNULL,
            check=True,
        )
        idx_data = json.loads(mock_index.read_text(encoding="utf-8"))
        assert len(idx_data["all_draft_store"]) == 1
        assert "\\" not in idx_data["all_draft_store"][0]["draft_fold_path"]
        assert not (mock_lib / "技术验收草稿").is_symlink()
        deployed_physical = True

    # 5. Cover pack export test (3 synthetic 3:4 fixtures -> 1080x1440 JPG/PNG + preview + CRC ZIP).
    raw_covers = run / "qa/raw_covers"
    raw_covers.mkdir(parents=True, exist_ok=True)
    with Image.open(SKILL / "assets/reference/physician.png") as im:
        base_cover = im.convert("RGB").resize((768, 1024), Image.Resampling.LANCZOS)
        for cid in ("01_测试款一", "02_测试款二", "03_测试款三"):
            base_cover.save(raw_covers / f"{cid}_raw.png", format="PNG")
    out_covers = run / "qa/out_covers"
    subprocess.run(
        [
            sys.executable,
            str(HERE / "export_covers_pack.py"),
            "--raw-dir",
            str(raw_covers),
            "--out-dir",
            str(out_covers),
            "--zip-name",
            "smoke_covers.zip",
        ],
        stdout=subprocess.DEVNULL,
        check=True,
    )
    assert (out_covers / "smoke_covers.zip").is_file()
    assert (out_covers / "00_三张封面并排预览.jpg").is_file()

    if a.eightk:
        subprocess.run([sys.executable, str(HERE / "export_8k.py"), str(run)], check=True)

    report = {
        "passed": True,
        "fixture_audio": "synthetic sine; not speech or a cloned voice",
        "duration": 8,
        "crop_clean_refs": True,
        "original_aac_integrity": True,
        "ten_character_guard": True,
        "stale_source_guard": True,
        "self_contained_draft": True,
        "relocated_draft": True,
        "physical_draft_deploy": deployed_physical,
        "cover_pack_export": True,
        "ui_review": "not_performed_by_this_test",
        "eightk_requested": a.eightk,
    }
    (run / "qa/smoke-result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
