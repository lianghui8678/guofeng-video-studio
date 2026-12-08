"""Resize visually verified AI-native 3:4 covers to 1080x1440 JPG/PNG, side-by-side preview, and CRC ZIP."""
from __future__ import annotations

import argparse
import json
import zipfile
from pathlib import Path
from PIL import Image

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}


def collect_items(raw_dir: Path | None, items: list[str]) -> list[tuple[str, Path]]:
    resolved: list[tuple[str, Path]] = []
    if items:
        for spec in items:
            if "=" not in spec:
                raise ValueError(f"Expected label=path in --item, got: {spec}")
            label, raw_path = spec.split("=", 1)
            stem = label.strip()
            if not stem:
                raise ValueError(f"Empty label in --item: {spec}")
            resolved.append((stem, Path(raw_path.strip()).resolve(strict=True)))
        return resolved

    if not raw_dir:
        raise ValueError("Provide --raw-dir or --item label=path")
    folder = raw_dir.resolve(strict=True)
    files = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES)
    if not files:
        raise FileNotFoundError(f"No cover images found in {folder}")
    for p in files:
        stem = p.stem[:-4] if p.stem.endswith("_raw") else p.stem
        resolved.append((stem, p))
    return resolved


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--raw-dir", type=Path, help="Directory of visually verified raw cover images")
    ap.add_argument("--item", action="append", default=[], help="Explicit cover spec as stem=path (repeatable)")
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--zip-name", default="covers_1080x1440.zip")
    ap.add_argument("--preview-name", default="00_三张封面并排预览.jpg")
    ap.add_argument("--width", type=int, default=1080)
    ap.add_argument("--height", type=int, default=1440)
    ap.add_argument("--pad", type=int, default=24)
    args = ap.parse_args()

    pairs = collect_items(args.raw_dir, args.item)
    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    exported: list[Path] = []
    resized_imgs: list[Image.Image] = []
    items_report: list[dict] = []

    for stem, src in pairs:
        with Image.open(src) as im:
            ratio = im.width / im.height
            expected_ratio = args.width / args.height
            if abs(ratio - expected_ratio) > 0.02:
                raise ValueError(
                    f"Aspect ratio mismatch for {src}: {im.width}x{im.height}; regenerate 3:4 instead of cropping text"
                )
            resized = im.convert("RGB").resize((args.width, args.height), Image.Resampling.LANCZOS)
        jpg_path = out_dir / f"{stem}.jpg"
        png_path = out_dir / f"{stem}.png"
        resized.save(jpg_path, format="JPEG", quality=95, subsampling=0)
        resized.save(png_path, format="PNG")
        exported.extend([jpg_path, png_path])
        resized_imgs.append(resized)
        items_report.append(
            {
                "stem": stem,
                "source": str(src),
                "jpg": jpg_path.name,
                "jpg_bytes": jpg_path.stat().st_size,
                "png": png_path.name,
                "png_bytes": png_path.stat().st_size,
            }
        )

    pad = args.pad
    canvas_w = pad * (len(resized_imgs) + 1) + args.width * len(resized_imgs)
    canvas_h = pad * 2 + args.height
    preview = Image.new("RGB", (canvas_w, canvas_h), (246, 244, 239))
    for idx, img in enumerate(resized_imgs):
        preview.paste(img, (pad + idx * (args.width + pad), pad))
    preview_path = out_dir / args.preview_name
    preview.save(preview_path, format="JPEG", quality=95, subsampling=0)
    exported.append(preview_path)

    zip_path = out_dir / args.zip_name
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in exported:
            zf.write(p, arcname=p.name)

    with zipfile.ZipFile(zip_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"ZIP CRC check failed at: {bad}")
        members = zf.namelist()

    report = {
        "out_dir": str(out_dir),
        "dimensions": [args.width, args.height],
        "items": items_report,
        "preview": preview_path.name,
        "preview_size": [canvas_w, canvas_h],
        "zip": str(zip_path),
        "zip_bytes": zip_path.stat().st_size,
        "zip_members": members,
        "crc_ok": True,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
