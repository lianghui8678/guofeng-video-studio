"""Deploy an unopened Jianying draft as a physical directory copy and prepend it to root_meta_info.json."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent


def atomic_write_json(path: Path, data: dict) -> None:
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}")
    try:
        temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("draft", type=Path, help="Source unopened draft directory")
    ap.add_argument("--library", type=Path, required=True, help="JianyingPro Drafts root folder")
    ap.add_argument("--index", type=Path, required=True, help="Path to root_meta_info.json")
    ap.add_argument("--overwrite", action="store_true", help="Replace an existing physical draft of the same name")
    args = ap.parse_args()

    if os.name != "nt":
        raise OSError(
            "Automatic root_meta_info.json deployment is Windows-only; copy the self-contained draft manually on macOS/Linux."
        )

    draft = args.draft.resolve(strict=True)
    library = args.library.resolve(strict=True)
    index_file = args.index.resolve(strict=True)

    for required in ("draft_content.json", "draft_meta_info.json", "Resources", "修复素材路径.py"):
        if not (draft / required).exists():
            raise FileNotFoundError(f"Source draft is missing required entry '{required}': {draft}")

    dest = (library / draft.name).resolve()
    if not dest.is_relative_to(library):
        raise ValueError(f"Destination escapes --library: {dest}")
    if dest == draft:
        raise ValueError("Source draft is already inside destination path; choose the staged source draft")

    if dest.exists() or dest.is_symlink():
        if not args.overwrite:
            raise FileExistsError(f"Draft already exists in Jianying library (pass --overwrite to replace): {dest}")
        if dest.is_symlink():
            dest.unlink()
        else:
            shutil.rmtree(dest)

    shutil.copytree(draft, dest)

    # Repair all media and bundled open-font paths so they point to the physical library copy.
    subprocess.run([sys.executable, str(dest / "修复素材路径.py")], check=True)

    data = json.loads((dest / "draft_content.json").read_text(encoding="utf-8-sig"))
    meta = json.loads((dest / "draft_meta_info.json").read_text(encoding="utf-8-sig"))

    now_us = time.time_ns() // 1000
    identifier = str(uuid.uuid4()).upper()
    data["id"] = identifier
    atomic_write_json(dest / "draft_content.json", data)

    dest_posix = dest.as_posix()
    lib_posix = library.as_posix()
    cover_posix = (dest / "draft_cover.jpg").as_posix()

    meta.update(
        draft_id=identifier,
        draft_name=dest.name,
        draft_fold_path=dest_posix,
        draft_root_path=lib_posix,
        draft_cover=cover_posix,
        tm_draft_create=now_us,
        tm_draft_modified=now_us,
        tm_duration=data["duration"],
    )
    atomic_write_json(dest / "draft_meta_info.json", meta)

    original_bytes = index_file.read_bytes()
    index = json.loads(original_bytes.decode("utf-8-sig"))
    entries = index.get("all_draft_store")
    if not isinstance(entries, list):
        raise ValueError(f"Unexpected index format in {index_file}: missing all_draft_store list")

    resources_size = sum(f.stat().st_size for f in (dest / "Resources").iterdir() if f.is_file())
    entry = dict(
        meta,
        draft_json_file=(dest / "draft_content.json").as_posix(),
        draft_new_version=data.get("new_version", ""),
        draft_timeline_materials_size=resources_size,
        draft_is_invisible=False,
        cloud_draft_cover=False,
        cloud_draft_sync=False,
        draft_is_cloud_temp_draft=False,
        streaming_edit_draft_ready=True,
    )

    if index_file.read_bytes() != original_bytes:
        raise RuntimeError("Jianying index changed concurrently; close Jianying and retry")

    backup = index_file.with_name(f"{index_file.name}.backup-{uuid.uuid4().hex[:8]}")
    backup.write_bytes(original_bytes)

    filtered = [
        e for e in entries
        if Path(str(e.get("draft_fold_path", ""))).as_posix() != dest_posix
    ]
    filtered.insert(0, entry)
    index["all_draft_store"] = filtered
    if isinstance(index.get("draft_ids"), int):
        index["draft_ids"] = max(index["draft_ids"] + 1, len(filtered))

    if index_file.read_bytes() != original_bytes:
        raise RuntimeError("Jianying index changed while preparing update; aborting write")
    atomic_write_json(index_file, index)

    check_report_path = dest / "jianying-check.json"
    proc = subprocess.run(
        [sys.executable, str(HERE / "check_draft.py"), str(dest), "--report", str(check_report_path)],
        capture_output=True,
        text=True,
        check=True,
    )
    check_report = json.loads(proc.stdout.strip())

    result = {
        "deployed": True,
        "physical_copy": True,
        "draft": dest_posix,
        "draft_id": identifier,
        "index": index_file.as_posix(),
        "index_backup": backup.as_posix(),
        "check_report": check_report,
        "ui_open_verified": False,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
