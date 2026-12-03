#!/usr/bin/env python3
"""Frame every approved /og/topic card once (1200x630 JPEG) into og_topic_cards/<topic>/<NN>.jpg beside this file.

Runs in the Dockerfile at image build (cd app && python3 bake_og_topic_cards.py); the output is not committed (app/og_topic_cards/ is git-ignored).
The bytes are exactly what topic_og.frame_jpeg() produced at request time before, so ETags and X / Cloudflare caches do not change.
tests.test_topic_og_baked checks the baked path serves without PIL and matches frame_jpeg.
"""
import hashlib, json, os, sys
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))
os.environ.setdefault("NEWSLETTER_NO_WORKER", "1")
import topic_og  # noqa: E402


def source_sha(topic: str, variant: int) -> str:
    return hashlib.sha1(Path(topic_og._load_sources()[topic][variant - 1]).read_bytes()).hexdigest()


def main() -> int:
    out = topic_og.BAKED_DIR
    manifest = {}
    n = 0
    for k in topic_og.TOPICS:
        for v in range(1, topic_og.variant_count(k) + 1):
            body = topic_og.frame_jpeg(topic_og._read_source(topic_og._load_sources()[k][v - 1]))
            p = topic_og.baked_path(k, v)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(body)
            manifest[f"{k}/{v:02d}"] = {"src_sha1": source_sha(k, v), "bytes": len(body)}
            n += 1
    (out / "VERSION").write_text(topic_og.VERSION + "\n")
    (out / "manifest.json").write_text(json.dumps({"version": topic_og.VERSION, "crop_top": topic_og.CROP_TOP,
                                                    "quality": topic_og.JPEG_QUALITY, "cards": manifest}, indent=0, sort_keys=True) + "\n")
    print(f"baked {n} cards into {out} ({sum(m['bytes'] for m in manifest.values()) / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
