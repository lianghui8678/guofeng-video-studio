"""JSON-manifest driven batch MiniMax H3 Image generator via local ComfyUI HTTP API."""
from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from comfy_h3_image import build_workflow, http_json, upload_image, wait_and_download  # noqa: E402


def wait_for_ready(base_url: str, max_wait_sec: int) -> None:
    """Poll ComfyUI /system_stats until ready or raise TimeoutError."""
    if max_wait_sec <= 0:
        return
    t0 = time.monotonic()
    url = f"{base_url.rstrip('/')}/system_stats"
    last_err: Exception | None = None
    while time.monotonic() - t0 < max_wait_sec:
        try:
            data = http_json(url, timeout=3)
            if isinstance(data, dict):
                return
        except Exception as exc:  # noqa: BLE001
            last_err = exc
        time.sleep(2)
    raise TimeoutError(f"ComfyUI not ready at {url} within {max_wait_sec}s: {last_err}")


def resolve_ref_path(ref_key: str, ref_map: dict[str, str], manifest_dir: Path) -> Path:
    """Resolve a reference alias or file path relative to the manifest or CWD."""
    raw = ref_map.get(ref_key, ref_key)
    candidate = Path(raw).expanduser()
    if candidate.is_absolute():
        return candidate.resolve(strict=True)
    rel_manifest = (manifest_dir / candidate).resolve()
    if rel_manifest.exists():
        return rel_manifest.resolve(strict=True)
    return candidate.resolve(strict=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest", required=True, type=Path, help="JSON manifest describing shots or covers")
    ap.add_argument("--out-dir", type=Path, help="Output directory (overrides manifest out_dir)")
    ap.add_argument("--base-url", default="http://127.0.0.1:8188")
    ap.add_argument("--only", help="Comma-separated item IDs to generate (e.g. L04 or L01,L04)")
    ap.add_argument("--seed", type=int, help="Override seed when regenerating a single --only item")
    ap.add_argument("--skip-existing", action="store_true")
    ap.add_argument("--wait-ready", type=int, default=60, help="Seconds to wait for /system_stats (0 to skip)")
    args = ap.parse_args()

    manifest_path = args.manifest.resolve(strict=True)
    manifest_dir = manifest_path.parent
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))

    out_dir_raw = args.out_dir or manifest.get("out_dir")
    if not out_dir_raw:
        raise ValueError("Provide --out-dir or set out_dir in the manifest JSON")
    out_dir = Path(out_dir_raw)
    if not out_dir.is_absolute() and not args.out_dir:
        out_dir = manifest_dir / out_dir
    out_dir = out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    defaults = {
        "width": int(manifest.get("width", 1536)),
        "height": int(manifest.get("height", 2720)),
        "unet": manifest.get("unet", "minimax_h3_image_pruned_w4a8.safetensors"),
        "clip": manifest.get("clip", "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors"),
        "vae": manifest.get("vae", "minimax_h3_image_vae_fp16.safetensors"),
        "timeout": int(manifest.get("timeout", 420)),
    }
    ref_map = {str(k): str(v) for k, v in (manifest.get("refs") or {}).items()}
    items = list(manifest.get("items") or [])
    if not items:
        raise ValueError("Manifest contains no items")

    if args.only:
        wanted = [x.strip() for x in args.only.split(",") if x.strip()]
        selected = [row for row in items if str(row["id"]) in wanted]
        missing = sorted(set(wanted) - {str(r["id"]) for r in selected})
        if missing:
            raise ValueError(f"Unknown item IDs in --only: {missing}")
    else:
        selected = items

    if args.seed is not None and len(selected) != 1:
        raise ValueError("--seed override requires --only selecting exactly one item")

    wait_for_ready(args.base_url, args.wait_ready)

    upload_cache: dict[Path, str] = {}
    for row in selected:
        item_id = str(row["id"])
        prompt = str(row.get("prompt", "")).strip()
        if not prompt:
            raise ValueError(f"Item {item_id} has an empty prompt")
        filename = str(row.get("filename") or f"{item_id}.png")
        out_path = out_dir / filename
        if args.skip_existing and out_path.is_file() and out_path.stat().st_size > 0:
            print(f"[{item_id}] Skip existing {out_path}", flush=True)
            continue

        seed = args.seed if args.seed is not None else int(row.get("seed", 42))
        width = int(row.get("width", defaults["width"]))
        height = int(row.get("height", defaults["height"]))
        prefix = str(row.get("prefix") or f"h3_batch/{item_id}")
        timeout = int(row.get("timeout", defaults["timeout"]))

        ref_names: list[str] = []
        for ref_key in row.get("refs") or []:
            ref_path = resolve_ref_path(str(ref_key), ref_map, manifest_dir)
            if ref_path not in upload_cache:
                upload_cache[ref_path] = upload_image(args.base_url, ref_path)
            ref_names.append(upload_cache[ref_path])

        workflow = build_workflow(
            prompt=prompt,
            width=width,
            height=height,
            seed=seed,
            prefix=prefix,
            unet_name=str(row.get("unet", defaults["unet"])),
            clip_name=str(row.get("clip", defaults["clip"])),
            vae_name=str(row.get("vae", defaults["vae"])),
            ref_names=ref_names,
        )
        t0 = time.monotonic()
        resp = http_json(
            f"{args.base_url.rstrip('/')}/prompt",
            payload={"prompt": workflow, "client_id": uuid.uuid4().hex},
            timeout=30,
        )
        prompt_id = resp["prompt_id"]
        print(f"[{item_id}] Submitted prompt_id={prompt_id} seed={seed} ({width}x{height})", flush=True)
        elapsed, nbytes = wait_and_download(args.base_url, prompt_id, out_path, timeout)
        print(
            f"[{item_id}] Saved {out_path} ({nbytes} bytes) in {time.monotonic() - t0:.1f}s (poll={elapsed:.1f}s)",
            flush=True,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
