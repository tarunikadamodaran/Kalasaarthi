"""Measure end-to-end listing creation latency (p50/p95) against live services."""

from __future__ import annotations

import argparse
import io
import json
import math
import re
import statistics
import time
import uuid
from pathlib import Path

import httpx
from PIL import Image


def _make_sample_png() -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (320, 320), color=(154, 52, 18))
    img.save(buf, format="PNG")
    return buf.getvalue()


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = math.ceil((pct / 100.0) * len(sorted_vals)) - 1
    return sorted_vals[max(0, min(idx, len(sorted_vals) - 1))]


def _wait_for_otp(log_path: Path, phone_suffix: str) -> str:
    for _ in range(30):
        if log_path.exists():
            lines = log_path.read_text(encoding="utf-8", errors="ignore").splitlines()[::-1]
            for line in lines:
                if "sms_otp_dispatched" in line and phone_suffix in line:
                    m = re.search(r'"otp_code":\s*"(\d{6})"', line)
                    if m:
                        return m.group(1)
        time.sleep(0.15)
    raise RuntimeError(f"Timed out waiting for OTP in {log_path}")


def run_benchmark(
    *, base_url: str, iterations: int, warmup: int, otp_log: Path
) -> dict[str, object]:
    """Execute full seller listing flow and report measured p50/p95 latencies."""
    png_bytes = _make_sample_png()
    totals_ms: list[float] = []
    media_ms: list[float] = []
    ai_ms: list[float] = []
    publish_ms: list[float] = []

    with httpx.Client(base_url=base_url, timeout=30.0) as client:
        suffix = f"{int(time.time()) % 9000 + 1000}"
        phone = f"+91987610{suffix}"
        req = client.post(
            "/api/v1/auth/otp/request",
            json={"phone": phone, "preferred_language": "en"},
        )
        req.raise_for_status()
        otp = _wait_for_otp(otp_log, suffix)
        ver = client.post(
            "/api/v1/auth/otp/verify",
            json={
                "phone": phone,
                "code": otp,
                "full_name": "Benchmark Artisan",
                "preferred_language": "en",
                "accepted_terms": True,
            },
        )
        ver.raise_for_status()
        csrf = client.cookies.get("ks_csrf", "")
        headers = {"X-CSRF-Token": csrf}

        total_runs = warmup + iterations
        for i in range(total_runs):
            t_start = time.perf_counter()

            # 1. Media presign + PUT + server confirm (Pillow + BlurHash + WebP/AVIF + MinIO)
            t0 = time.perf_counter()
            presign = client.post(
                "/api/v1/media/presign",
                headers=headers,
                json={
                    "media_type": "image",
                    "content_type": "image/png",
                    "byte_size": len(png_bytes),
                },
            )
            presign.raise_for_status()
            pdata = presign.json()
            put_res = httpx.put(
                pdata["upload_url"],
                content=png_bytes,
                headers={"Content-Type": "image/png"},
                timeout=30.0,
            )
            put_res.raise_for_status()
            conf = client.post(f"/api/v1/media/{pdata['media_id']}/confirm", headers=headers)
            conf.raise_for_status()
            t_media = (time.perf_counter() - t0) * 1000.0

            # 2. AI listing generation
            t1 = time.perf_counter()
            gen = client.post(
                "/api/v1/ai/listings/generate?inline=true",
                headers=headers,
                json={
                    "image_media_id": pdata["media_id"],
                    "transcript_hint": f"Handcrafted clay pot batch {i} priced at 650 rupees",
                    "language_hint": "en",
                    "idempotency_key": str(uuid.uuid4()),
                },
            )
            gen.raise_for_status()
            jdata = gen.json()
            out = jdata["output_json"]
            t_ai = (time.perf_counter() - t1) * 1000.0

            # 3. Artisan accept + publish + SSR page render
            t2 = time.perf_counter()
            accept = client.post(
                f"/api/v1/ai/jobs/{jdata['id']}/accept?image_media_id={pdata['media_id']}",
                headers=headers,
                json={
                    "source_language": "en",
                    "title_en": out["en"]["title"],
                    "title_hi": out["hi"]["title"],
                    "title_ta": out["ta"]["title"],
                    "description_en": out["en"]["description"],
                    "description_hi": out["hi"]["description"],
                    "description_ta": out["ta"]["description"],
                    "tags_en": out["en"]["tags"],
                    "tags_hi": out["hi"]["tags"],
                    "tags_ta": out["ta"]["tags"],
                    "seo_meta": out["seo_meta"],
                    "price_paise": out["suggested_price_paise"],
                    "stock_qty": 4,
                },
            )
            accept.raise_for_status()
            listing_id = accept.json()["listing_id"]
            pub = client.post(f"/api/v1/listings/{listing_id}/publish", headers=headers)
            pub.raise_for_status()
            slug = pub.json()["slug"]
            ssr = client.get(f"/products/{slug}?lang=en")
            ssr.raise_for_status()
            t_pub = (time.perf_counter() - t2) * 1000.0

            t_total = (time.perf_counter() - t_start) * 1000.0
            if i >= warmup:
                media_ms.append(t_media)
                ai_ms.append(t_ai)
                publish_ms.append(t_pub)
                totals_ms.append(t_total)

    totals_sorted = sorted(totals_ms)
    return {
        "iterations": iterations,
        "warmup": warmup,
        "base_url": base_url,
        "total_e2e_ms": {
            "min": round(min(totals_sorted), 2),
            "p50": round(statistics.median(totals_sorted), 2),
            "p95": round(_percentile(totals_sorted, 95), 2),
            "max": round(max(totals_sorted), 2),
        },
        "step_p50_ms": {
            "media_presign_put_confirm": round(statistics.median(media_ms), 2),
            "ai_listing_generate": round(statistics.median(ai_ms), 2),
            "accept_publish_ssr": round(statistics.median(publish_ms), 2),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark KalaSaarthi listing creation latency")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--iterations", type=int, default=10)
    parser.add_argument("--warmup", type=int, default=2)
    parser.add_argument("--otp-log", required=True, help="Path to uvicorn JSON log file")
    args = parser.parse_args()
    report = run_benchmark(
        base_url=args.base_url,
        iterations=args.iterations,
        warmup=args.warmup,
        otp_log=Path(args.otp_log),
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
