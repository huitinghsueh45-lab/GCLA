"""Phase 0 步驟 6 與步驟 8：主流程管線、版本去重、快取、輸出與審核保留。"""

from __future__ import annotations

import csv
import io
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import Image

from gcla_kb.phase0.config import (
    DEFAULT_PROJECT_ROOT,
    CourseConfig,
    Phase0Config,
    load_course_config,
    load_phase0_config,
)
from gcla_kb.phase0.diff_flags import compute_diff_ratios, compute_flags
from gcla_kb.phase0.pdf_parser import extract_file_date, parse_pdf
from gcla_kb.phase0.providers import create_provider
from gcla_kb.phase0.providers.base import VisionProvider
from gcla_kb.phase0.schemas import (
    SlideRecord,
    TokenUsage,
    TranscribeResult,
    VisionTranscriptPayload,
)

CHAPTER_FILENAME_RE = re.compile(r"chap[\s_\-]*0?(\d{1,2})", re.I)

REVIEW_CSV_COLUMNS = [
    "chapter_no",
    "slide_no",
    "section",
    "slide_role",
    "flags",
    "visible_preview",
    "hidden_preview",
    "reviewer_visibility",
    "reviewer_note",
]

KNOWN_DATA_QUALITY_NOTES = """# 教材資料品質備忘（data_quality_notes.md）

> 本檔僅記錄教材中發現的疑似筆誤或前後矛盾，**絕不修改原始教材檔案**（依據 `AGENTS.md` 不可違反規則第 1、7 條）。
> 以下項目請於 Phase 0 完成後向授課教師確認。

## 已知教材問題（來自 SPEC_phase0.md 第 7 節）

1. **Ch6 投影片 43、44**：投影片寫「vs. 5,437」，但投影片 41、42 的計算結果是 `5,471`。
2. **Ch6 投影片 52**：算式寫「`8,400,000 – 5,800,000`」，但結果 `2,000,000` 實際是由 `7,000,000 – 5,000,000` 算出。
3. **Ch5 投影片 25**：式 5.2 使用「`=`」，而投影片 22 與 34 同式為「`≤`」。
"""


def slide_cache_key(slide: dict[str, Any]) -> str:
    """產生單張投影片的穩定快取鍵。"""
    if slide["slide_no"] is not None:
        return f"s{int(slide['slide_no']):03d}"
    return f"inferred_{int(slide['inferred_no']):03d}_p{int(slide['pdf_page'])}h{int(slide['half'])}"


def slide_image_filename(pdf_stem: str, slide: dict[str, Any]) -> str:
    """產生單張投影片 PNG 檔名（{stem}_s{NNN}.png）。"""
    num = slide["slide_no"] if slide["slide_no"] is not None else slide["inferred_no"]
    return f"{pdf_stem}_s{int(num):03d}.png"


def image_to_png_bytes(img: Image.Image) -> bytes:
    """將 PIL Image 轉為 PNG bytes。"""
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _infer_chapter_from_filename(pdf_path: Path) -> int | None:
    m = CHAPTER_FILENAME_RE.search(pdf_path.name)
    return int(m.group(1)) if m else None


def select_latest_materials(
    materials_dir: Path,
) -> tuple[list[Path], list[dict[str, Any]]]:
    """依檔名章節與日期去重：同章僅保留最新日期，舊版記入 superseded_files。"""
    pdfs = sorted(materials_dir.glob("*.pdf"))
    grouped: dict[str, list[tuple[str, Path, int | None]]] = {}

    for pdf_path in pdfs:
        chap_no = _infer_chapter_from_filename(pdf_path)
        file_date = extract_file_date(pdf_path) or ""
        group_key = f"chapter_{chap_no}" if chap_no is not None else f"file_{pdf_path.stem}"
        grouped.setdefault(group_key, []).append((file_date, pdf_path, chap_no))

    selected: list[Path] = []
    superseded: list[dict[str, Any]] = []

    for group_key in sorted(grouped.keys()):
        items = grouped[group_key]
        # 依日期由新到舊、同日期依檔名降冪排序
        items_sorted = sorted(items, key=lambda x: (x[0], x[1].name), reverse=True)
        latest_date, latest_path, latest_chap = items_sorted[0]
        selected.append(latest_path)
        for old_date, old_path, old_chap in items_sorted[1:]:
            superseded.append(
                {
                    "source_file": old_path.name,
                    "chapter_no": old_chap,
                    "file_date": old_date or None,
                    "superseded_by": latest_path.name,
                    "superseded_by_date": latest_date or None,
                }
            )

    selected.sort(key=lambda p: p.name)
    return selected, superseded


def load_transcript_cache(
    cache_path: Path, expected_model: str
) -> dict[str, dict[str, Any]]:
    """讀取指定 PDF 與供應商的轉寫快取，僅保留成功且模型相符的項目。"""
    cache: dict[str, dict[str, Any]] = {}
    if not cache_path.exists():
        return cache

    with cache_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if entry.get("error"):
                continue
            if entry.get("model") != expected_model:
                continue
            key = entry.get("slide_key")
            payload_dict = entry.get("payload")
            if key and isinstance(payload_dict, dict):
                try:
                    VisionTranscriptPayload.model_validate(payload_dict)
                    cache[key] = entry
                except Exception:
                    continue
    return cache


def append_transcript_cache(
    cache_path: Path,
    *,
    slide_key: str,
    slide_no: int | None,
    pdf_page: int,
    result: TranscribeResult,
    lock: threading.Lock,
) -> None:
    """將單筆成功的轉寫結果即時追加至快取 JSONL（失敗不寫入）。"""
    if not result.ok or result.payload is None:
        return
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "slide_key": slide_key,
        "slide_no": slide_no,
        "pdf_page": pdf_page,
        "provider": result.provider,
        "model": result.model,
        "payload": result.payload.model_dump(),
        "raw_text": result.raw_text,
        "usage": result.usage.model_dump(),
        "elapsed_sec": result.elapsed_sec,
        "cached_at": datetime.now().isoformat(timespec="seconds"),
    }
    line = json.dumps(record, ensure_ascii=False)
    with lock:
        with cache_path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
            f.flush()


def transcribe_slide_with_cache(
    *,
    slide: dict[str, Any],
    provider: VisionProvider,
    cache: dict[str, dict[str, Any]],
    cache_path: Path,
    cache_lock: threading.Lock,
) -> tuple[TranscribeResult, bool]:
    """若快取命中則直接回傳，否則呼叫供應商 API 並在成功時即時寫入快取。"""
    key = slide_cache_key(slide)
    if key in cache:
        entry = cache[key]
        payload = VisionTranscriptPayload.model_validate(entry["payload"])
        usage = TokenUsage.model_validate(entry.get("usage") or {})
        return (
            TranscribeResult(
                payload=payload,
                raw_text=entry.get("raw_text", ""),
                provider=entry.get("provider", provider.name),
                model=entry.get("model", provider.model),
                usage=usage,
                elapsed_sec=0.0,
                error=None,
            ),
            True,
        )

    png_bytes = image_to_png_bytes(slide["image"])
    res = provider.transcribe(png_bytes, slide["layer_text"])
    if res.ok:
        append_transcript_cache(
            cache_path,
            slide_key=key,
            slide_no=slide["slide_no"],
            pdf_page=slide["pdf_page"],
            result=res,
            lock=cache_lock,
        )
        with cache_lock:
            cache[key] = {
                "slide_key": key,
                "slide_no": slide["slide_no"],
                "pdf_page": slide["pdf_page"],
                "provider": res.provider,
                "model": res.model,
                "payload": res.payload.model_dump() if res.payload else None,
                "raw_text": res.raw_text,
                "usage": res.usage.model_dump(),
                "elapsed_sec": res.elapsed_sec,
            }
    return res, False


def build_slide_record(
    *,
    course_cfg: CourseConfig,
    source_file: str,
    slide: dict[str, Any],
    image_rel_path: str,
    result: TranscribeResult,
    phase0_cfg: Phase0Config,
) -> SlideRecord:
    """結合解析結果、模型轉寫與比對旗標，建立 Phase 1 契約 SlideRecord。"""
    payload = result.payload
    visible_markdown = payload.visible_markdown if payload else ""
    slide_role = payload.slide_role if payload else "other"
    hidden_text = list(payload.hidden_in_layer) if payload else []
    has_blank_fields = payload.has_blank_fields if payload else False
    layer_garbled = payload.layer_garbled if payload else False
    topic_tags = list(payload.topic_tags) if payload else []
    notes = payload.notes if payload else ""

    if result.error:
        layer_only_ratio, visible_only_ratio = 0.0, 0.0
    else:
        layer_only_ratio, visible_only_ratio = compute_diff_ratios(
            slide["layer_text"], visible_markdown
        )

    flags = compute_flags(
        error=result.error,
        has_blank_fields=has_blank_fields,
        hidden_text=hidden_text,
        layer_garbled=layer_garbled,
        slide_role=slide_role,
        layer_only_ratio=layer_only_ratio,
        visible_only_ratio=visible_only_ratio,
        slide_no_inferred=bool(slide["slide_no_inferred"]),
        thresholds=phase0_cfg.thresholds,
    )

    section = slide["section"] or slide["chapter_title"] or ""

    return SlideRecord(
        course_id=course_cfg.course_id,
        subject=course_cfg.course_name,
        source_file=source_file,
        file_date=slide["file_date"],
        chapter_no=slide["chapter_no"],
        chapter_title=slide["chapter_title"],
        section=section,
        slide_no=slide["slide_no"],
        pdf_page=slide["pdf_page"],
        slide_role=slide_role,
        visible_markdown=visible_markdown,
        layer_text=slide["layer_text"],
        hidden_text=hidden_text,
        has_blank_fields=has_blank_fields,
        layer_garbled=layer_garbled,
        topic_tags=topic_tags,
        notes=notes,
        layer_only_ratio=layer_only_ratio,
        visible_only_ratio=visible_only_ratio,
        flags=flags,
        image_path=image_rel_path,
        provider=result.provider,
        model=result.model,
        error=result.error,
    )


def _collapse_preview(text: str, max_len: int = 120) -> str:
    compact = re.sub(r"\s+", " ", (text or "")).strip()
    if len(compact) <= max_len:
        return compact
    return compact[: max_len - 1] + "…"


def _load_existing_review_annotations(
    csv_path: Path,
) -> dict[tuple[str, str], tuple[str, str]]:
    """讀取既有 slides_review.csv 中人工填入的 reviewer_visibility 與 reviewer_note。"""
    saved: dict[tuple[str, str], tuple[str, str]] = {}
    if not csv_path.exists():
        return saved
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            ch_key = (row.get("chapter_no") or "").strip()
            sl_key = (row.get("slide_no") or "").strip()
            vis = (row.get("reviewer_visibility") or "").strip()
            note = (row.get("reviewer_note") or "").strip()
            if vis or note:
                saved[(ch_key, sl_key)] = (vis, note)
    return saved


def write_review_csv(csv_path: Path, records: list[SlideRecord]) -> None:
    """輸出 slides_review.csv（utf-8-sig），並依 (chapter_no, slide_no) 保留既有審核欄。"""
    existing = _load_existing_review_annotations(csv_path)
    csv_path.parent.mkdir(parents=True, exist_ok=True)

    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=REVIEW_CSV_COLUMNS)
        writer.writeheader()
        for rec in records:
            ch_str = "" if rec.chapter_no is None else str(rec.chapter_no)
            sl_str = "" if rec.slide_no is None else str(rec.slide_no)
            rev_vis, rev_note = existing.get((ch_str, sl_str), ("", ""))
            writer.writerow(
                {
                    "chapter_no": ch_str,
                    "slide_no": sl_str,
                    "section": rec.section,
                    "slide_role": rec.slide_role,
                    "flags": "; ".join(rec.flags),
                    "visible_preview": _collapse_preview(rec.visible_markdown, 120),
                    "hidden_preview": _collapse_preview(" | ".join(rec.hidden_text), 160),
                    "reviewer_visibility": rev_vis,
                    "reviewer_note": rev_note,
                }
            )


def write_slides_jsonl(jsonl_path: Path, records: list[SlideRecord]) -> None:
    """輸出 slides_transcribed.jsonl（每行一筆 Phase 1 契約 JSON）。"""
    jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    with jsonl_path.open("w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec.model_dump(), ensure_ascii=False) + "\n")


def ensure_data_quality_notes(
    notes_path: Path, extra_notes: list[str] | None = None
) -> None:
    """輸出 courses/{course_id}/index/phase0/data_quality_notes.md（只記錄不修改教材）。"""
    notes_path.parent.mkdir(parents=True, exist_ok=True)
    content = KNOWN_DATA_QUALITY_NOTES.rstrip() + "\n"
    if extra_notes:
        content += "\n## 處理過程中額外偵測之異常\n\n"
        for idx, item in enumerate(extra_notes, start=1):
            content += f"{idx}. {item}\n"
    notes_path.write_text(content, encoding="utf-8")


def run_phase0(
    *,
    course_id: str,
    provider_override: str | None = None,
    limit_override: int | None = None,
    project_root: Path | None = None,
    phase0_config: Phase0Config | None = None,
    provider_instance: VisionProvider | None = None,
    show_progress: bool = True,
) -> dict[str, Any]:
    """執行 Phase 0 完整管線並寫出所有輸出檔，回傳 manifest 字典。"""
    started_all = time.perf_counter()
    root = project_root or DEFAULT_PROJECT_ROOT
    cfg = phase0_config or load_phase0_config(root / "config" / "phase0.yaml")
    course_cfg = load_course_config(course_id, project_root=root)

    provider_name = (provider_override or cfg.vision_provider).lower().strip()
    provider = provider_instance or create_provider(
        provider_name, cfg, project_root=root
    )

    # --limit 0 表示全部處理；None 表示沿用設定檔 test_limit
    if limit_override is None:
        effective_limit = cfg.test_limit
    elif limit_override <= 0:
        effective_limit = None
    else:
        effective_limit = limit_override

    course_dir = root / "courses" / course_id
    materials_dir = course_dir / "materials"
    output_dir = course_dir / "index" / "phase0"
    images_dir = output_dir / "images"
    transcripts_dir = output_dir / "transcripts"
    images_dir.mkdir(parents=True, exist_ok=True)
    transcripts_dir.mkdir(parents=True, exist_ok=True)

    selected_pdfs, superseded_files = select_latest_materials(materials_dir)
    if not selected_pdfs:
        raise FileNotFoundError(f"在 {materials_dir} 找不到任何 PDF 教材檔。")

    all_records: list[SlideRecord] = []
    files_manifest: list[dict[str, Any]] = []
    flag_counts: dict[str, int] = {}
    total_api_calls = 0
    total_cache_hits = 0
    total_input_tokens = 0
    total_output_tokens = 0
    total_tokens = 0
    total_slides_in_pdfs = 0

    for pdf_path in selected_pdfs:
        all_slides = parse_pdf(pdf_path, dpi=cfg.dpi, max_edge=cfg.max_image_edge)
        total_slides_in_pdfs += len(all_slides)
        slides_to_process = (
            all_slides[:effective_limit] if effective_limit is not None else all_slides
        )

        # 先將圖片存檔（確定路徑）
        image_rel_paths: list[str] = []
        for slide in slides_to_process:
            img_name = slide_image_filename(pdf_path.stem, slide)
            img_path = images_dir / img_name
            if not img_path.exists():
                slide["image"].save(img_path, format="PNG")
            rel = img_path.relative_to(course_dir).as_posix()
            image_rel_paths.append(rel)

        cache_path = transcripts_dir / f"{pdf_path.stem}.{provider.name}.jsonl"
        cache = load_transcript_cache(cache_path, expected_model=provider.model)
        cache_lock = threading.Lock()

        results_by_idx: dict[int, tuple[TranscribeResult, bool]] = {}
        workers = max(1, getattr(provider, "workers", 1))

        if show_progress:
            print(
                f"[Phase0] 處理 {pdf_path.name}：{len(slides_to_process)}/{len(all_slides)} 張"
                f"（provider={provider.name}, model={provider.model}, workers={workers}）",
                flush=True,
            )

        def _process_one(idx: int) -> tuple[int, TranscribeResult, bool]:
            res, hit = transcribe_slide_with_cache(
                slide=slides_to_process[idx],
                provider=provider,
                cache=cache,
                cache_path=cache_path,
                cache_lock=cache_lock,
            )
            return idx, res, hit

        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [
                executor.submit(_process_one, idx)
                for idx in range(len(slides_to_process))
            ]
            done_count = 0
            for fut in as_completed(futures):
                idx, res, hit = fut.result()
                results_by_idx[idx] = (res, hit)
                done_count += 1
                if show_progress:
                    sl_no = slides_to_process[idx]["slide_no"]
                    status = "CACHE" if hit else ("OK" if res.ok else "ERR")
                    print(
                        f"  [{done_count:3d}/{len(slides_to_process):3d}] "
                        f"slide={sl_no} -> {status} ({res.elapsed_sec:.1f}s)",
                        flush=True,
                    )

        file_flagged = 0
        file_errors = 0
        file_chapter_no = next(
            (s["chapter_no"] for s in slides_to_process if s["chapter_no"] is not None),
            _infer_chapter_from_filename(pdf_path),
        )
        file_date = (
            slides_to_process[0]["file_date"]
            if slides_to_process
            else extract_file_date(pdf_path)
        )

        for idx, slide in enumerate(slides_to_process):
            res, hit = results_by_idx[idx]
            if hit:
                total_cache_hits += 1
            else:
                total_api_calls += 1
                total_input_tokens += res.usage.input_tokens or 0
                total_output_tokens += res.usage.output_tokens or 0
                total_tokens += res.usage.total_tokens or (
                    (res.usage.input_tokens or 0) + (res.usage.output_tokens or 0)
                )

            rec = build_slide_record(
                course_cfg=course_cfg,
                source_file=pdf_path.name,
                slide=slide,
                image_rel_path=image_rel_paths[idx],
                result=res,
                phase0_cfg=cfg,
            )
            all_records.append(rec)

            if rec.flags:
                file_flagged += 1
                for fl in rec.flags:
                    flag_key = fl.split("=")[0]
                    flag_counts[flag_key] = flag_counts.get(flag_key, 0) + 1
            if rec.error:
                file_errors += 1

        files_manifest.append(
            {
                "source_file": pdf_path.name,
                "file_date": file_date,
                "chapter_no": file_chapter_no,
                "total_slides_in_pdf": len(all_slides),
                "processed_slides": len(slides_to_process),
                "flagged_slides": file_flagged,
                "error_slides": file_errors,
            }
        )

    # 寫出所有輸出檔
    write_slides_jsonl(output_dir / "slides_transcribed.jsonl", all_records)
    write_review_csv(output_dir / "slides_review.csv", all_records)
    ensure_data_quality_notes(output_dir / "data_quality_notes.md")

    elapsed_total = round(time.perf_counter() - started_all, 3)
    manifest: dict[str, Any] = {
        "course_id": course_id,
        "subject": course_cfg.course_name,
        # 依 AGENTS.md 第 6 節預留研究與使用紀錄欄位
        "student_id": None,
        "session_id": None,
        "strategy_version": None,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "provider": provider.name,
        "model": provider.model,
        "test_limit": effective_limit,
        "files_processed": files_manifest,
        "superseded_files": superseded_files,
        "totals": {
            "total_slides_in_pdfs": total_slides_in_pdfs,
            "processed_slides": len(all_records),
            "flagged_slides": sum(1 for r in all_records if r.flags),
            "error_slides": sum(1 for r in all_records if r.error),
            "flag_counts": flag_counts,
        },
        "usage": {
            "api_calls": total_api_calls,
            "cache_hits": total_cache_hits,
            "input_tokens": total_input_tokens,
            "output_tokens": total_output_tokens,
            "total_tokens": total_tokens,
            "elapsed_sec": elapsed_total,
        },
    }

    (output_dir / "phase0_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return manifest
