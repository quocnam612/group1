"""Run the Week 4 refinement, Long Thư extension, deduplication, and review preparation."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import subprocess
import sys

import yaml

from ocr import ROOT
from pages import page_lock, save_json
from corpus.gold_review import (exact_long_thu_matches, prepare as prepare_reviews, read_jsonl,
                               snapshot_path, tri_draft_path, write_tsv)
from corpus.longthu import build_han_sections, build_viet_sections, extract_han, make_segments, populate_han
from corpus.longthu_ocr import digest, read_translation, recover_translation
from corpus.normalize import han_body, han_len, is_han
from corpus.output import SLUGS, align_segments, atomic_jsonl, validate
from corpus.quality import (apply_patches, deduplicate, flag_confirmed_source_errors,
                            restore_repeated_readings, stats)
from corpus.refine_prose import refine_segments
from corpus.segments import join_lines, text_segments
from corpus.text import extract_book

TESSERACT = ROOT / ".cache/ocr/tesseract"
LONG_THU = "Long Thư Tịnh Độ Văn"
MAIN_PAGES = {"Kinh Thi (Quyển I)": 346, "Vi Chánh": 330, "Đạo Đức Kinh": 231,
              "Tăng Quảng Hiền Văn": 122}


def manifest_paths(config):
    manifest = json.loads((ROOT / config["manifest"]).read_text(encoding="utf-8"))
    result = {}
    for entry in manifest["files"]:
        if entry["part"] == "mo_rong":
            result[entry["type"]] = entry
    if set(result) != {"text_horizontal", "text_broken", "scan"}:
        raise ValueError("Long Thư needs its Han, Vietnamese, and woodblock editions")
    return result


def data_file(config, entry):
    return ROOT / config.get("data_dir", ".") / entry["file"]


def freeze_baseline(config, cache, explicit):
    target = cache / "baseline.jsonl"
    if explicit:
        content = explicit.read_bytes()
    else:
        revision = config["final"]["baseline_revision"]
        content = subprocess.check_output(["git", "-C", str(ROOT), "show", f"{revision}:out/corpus.jsonl"])
    if not target.exists() or target.read_bytes() != content:
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_suffix(".tmp")
        temp.write_bytes(content)
        temp.replace(target)
    rows = read_jsonl(target)
    validate(rows)
    if set(r["book"] for r in rows) != set(SLUGS)-{"Long Thư Tịnh Độ Văn"}:
        raise ValueError("Baseline must contain all four Week 3 books")
    return target, rows


def refine_main(config, cache, baseline):
    book = next(r for r in baseline if r["book"] == "Vi Chánh")
    source_cache = ROOT / config["corpus"]["cache_dir"] / "vi-chanh/text"
    records = extract_book(data_file(config, book), source_cache)
    first = config["corpus"]["first_body_page"]["vi-chanh"]
    segments, _ = text_segments([p for p in records if p["page"] >= first], "vi-chanh")
    options = config["final"]["punctuation"]
    old_affinity = None
    if hasattr(os, "sched_getaffinity") and options.get("device") == "cpu":
        # Pin model initialization to one core to avoid nonmonotonic TSC errors.
        old_affinity = os.sched_getaffinity(0)
        os.sched_setaffinity(0, {min(old_affinity)})
    try:
        refined, metadata = refine_segments(segments, options, cache / "punctuation.json")
    finally:
        if old_affinity is not None:
            os.sched_setaffinity(0, old_affinity)
    rows, _ = align_segments(refined, dict(book, type="text_vertical"), config["group"],
                             "gale_church+punctuation+reading_anchors", use_reading_anchors=True)
    old = [r for r in baseline if r["book"] == "Vi Chánh"]
    old_by_segment, new_by_segment = defaultdict(list), defaultdict(list)
    for sequence, destination in ((old, old_by_segment), (rows, new_by_segment)):
        for row in sequence:
            destination[row["extra"]["segment"]].append(row)
    accepted = []
    fallback = []
    applied = 0
    for segment, group in old_by_segment.items():
        revisions = new_by_segment[segment]
        boundaries = metadata["boundaries_by_segment"].get(segment, 0)
        if not boundaries or any(not r["han"] or not r["viet"] for r in revisions):
            accepted.extend(group)
            if boundaries:
                fallback.append(segment)
        else:
            accepted.extend(revisions)
            applied += boundaries
    rows = accepted
    metadata["proposed_boundaries"] = metadata["added_boundaries"]
    metadata["added_boundaries"] = applied
    metadata["fallback_segments"] = fallback
    han_stream = lambda values: "".join(c for r in values for c in r["han"] if is_han(c))
    if han_stream(old) != han_stream(rows):
        raise ValueError("Vi Chánh changed source characters between v1 and v2")
    main = []
    for row in baseline:
        if row["id"] == book["id"]:
            main.extend(rows)
        if row["book"] != "Vi Chánh":
            main.append(row)
    recovered = restore_repeated_readings(main)
    return main, metadata, recovered


def extend(config, cache, manifest, baseline, out, *, alignment=None):
    han_entry, viet_entry = manifest["text_horizontal"], manifest["text_broken"]
    options = config["final"]["long_thu"]
    dataset = extract_han(data_file(config, han_entry), options["cmap"], cache / "han.json")
    viet_pdf = data_file(config, viet_entry)
    ocr = read_translation(viet_pdf, viet_entry["source_pages"][1], cache, TESSERACT, dpi=options["viet_dpi"])
    viet = ocr
    recovered = None
    if alignment and alignment.get("recover_viet_text"):
        recovered = recover_translation(viet_pdf, ocr, cache / "viet_unicode.json")
        viet = recovered["pages"]
    if len(dataset["pages"]) != han_entry["source_pages"][1] or any(not p["lines"] for p in viet):
        raise ValueError("Incomplete Long Thư Han/Vietnamese extraction")
    source, blocks = build_han_sections(dataset["pages"], options, reading_boundaries=alignment is not None)
    translation = build_viet_sections(viet, options, edition_boundaries=alignment is not None)
    votes = {}
    for row in baseline:
        if any(x in row["flags"] for x in ("reading_mismatch", "odd_reading")):
            continue
        chars = [c for c in row["han"] if is_han(c)]
        for char, syllable in zip(chars, row["phien_am"].split(), strict=True):
            if syllable != "〓":
                votes.setdefault(char, Counter())[syllable] += 1
    lex = {c: evidence.most_common(1)[0][0] for c, evidence in votes.items()}
    count = populate_han(source, blocks, known=lex, reading_boundaries=alignment is not None)
    segments, headings = make_segments(source, translation, options, reading_boundaries=alignment is not None)
    book = dict(han_entry, book=LONG_THU, viet_file=viet_entry["file"],
                viet_page_offset=viet_entry.get("page_offset", 0))
    if recovered:
        book["viet_text_pages"] = {p["page"] for p in viet} - set(recovered["ocr_fallback_pages"])
    if alignment is None:
        rows, parameters = align_segments(segments, book, config["group"],
                                          "gale_church+headings+reading_anchors+tesseract(vie)",
                                          use_reading_anchors=True)
    else:
        from corpus.longthu_align import encode_editions, rerank_editions, semantic_links

        revision = "v4" if recovered else "v3"
        for segment in segments:
            segment.id = f"long-thu-{revision}-" + segment.id.removeprefix("long-thu-")
        model_cache = ROOT / ".cache/ocr/huggingface/hub"
        model_name = alignment["model"].rsplit("/", 1)[-1]
        vectors = encode_editions(segments, alignment, model_cache, cache / f"embeddings-{model_name}.npz")
        method = f"headings+printed_punctuation+{model_name}+reading_anchors"
        if recovered:
            method += "+embedded_font"
        if ranker := alignment.get("reranker"):
            links = rerank_editions(segments, vectors, alignment, model_cache, cache / "edition_rerank.npz")
            method += "+" + ranker["model"].rsplit("/", 1)[-1]
            rows, parameters = align_segments(segments, book, config["group"], method,
                                              linker=lambda segment, _: links[segment.id])
        else:
            rows, parameters = align_segments(segments, book, config["group"], method,
                                              linker=lambda segment, ratio: semantic_links(segment, ratio, vectors, alignment))
        by_segment = defaultdict(list)
        for row in rows:
            by_segment[row["extra"]["segment"]].append(row)
        for segment in segments:
            paired = by_segment[segment.id]
            if ("".join(r["han"] for r in paired) != "".join(u.text for u in segment.han)
                    or join_lines(r["viet"] for r in paired if r["viet"]) != join_lines(segment.viet)):
                raise ValueError(f"Long Thư alignment changed the source stream in {segment.id}")
    atomic_jsonl(out / "layers/long-thu-han.jsonl", (
        {"file": han_entry["file"], "pdf_page": p["page"], "lines": p["lines"]} for p in dataset["pages"]))
    atomic_jsonl(out / "layers/long-thu-viet.jsonl", (
        {"file": viet_entry["file"], "pdf_page": p["page"], "lines": p["lines"],
         **({"source_layer": "text" if p["page"] in book["viet_text_pages"] else "ocr"} if recovered else {})}
        for p in viet))
    metadata = {"han_pages": len(dataset["pages"]), "viet_ocr_pages": len(ocr), "han_extraction": dataset["settings"],
                "han_glyphs": dataset["counts"], "pho_projected": count, "viet_ocr": ocr[0]["settings"],
                "sections": headings, "alignment_parameters": parameters,
                "han_source_chars": sum(han_len(u.text) for values in source.values() for section in values for u in section.han)}
    if alignment is not None:
        metadata["edition_alignment"] = alignment
    if recovered:
        metadata["viet_unicode_recovery"] = {"text_pages": len(book["viet_text_pages"]),
                                              "ocr_fallback_pages": recovered["ocr_fallback_pages"],
                                              "settings": recovered["settings"]}
    return rows, metadata


def source_counts(config, out):
    source_counts = {}
    for book, slug in SLUGS.items():
        if slug == "long-thu":
            continue
        layers = read_jsonl(out / "layers" / f"{slug}.jsonl")
        limit = config["corpus"]["first_body_page"][slug]
        source_counts[book] = sum(han_len(han_body(text, preserve_unknown=slug == "kinh-thi"))
                                  for page in layers if page["pdf_page"] >= limit for text in page["layers"]["han"])
    return source_counts


def retained_counts(rows):
    retained = Counter()
    for row in rows:
        if row["viet_type"] == "dich_sat":
            retained[row["book"]] += han_len(row["han"])
            for origin in row["extra"].get("other_occurrences", []):
                retained[origin["book"]] += han_len(origin["han_as_printed"])
    return dict(retained)


def queue(rows, directory, source_sizes):
    prioritized = []
    critical = ("reading_recovered_needs_review", "reading_mismatch", "han_only", "viet_only",
                "ocr_truncated", "heading_unverified", "edition_unmatched", "length_ratio", "odd_reading")
    for r in rows:
        reasons = [f for f in critical if f in r["flags"]]
        if "〓" in r["phien_am"]:
            reasons.insert(0, "reading_placeholder")
        if not reasons:
            continue
        extra = r["extra"]
        midpoint = ((source_sizes.get("long_thu_viet", 155) + 1)//2 if not r["han"] and "han_file" in extra
                    else (source_sizes[r["book"]] + 1)//2)
        owner = "24120098" if r["pages"][0] <= midpoint else "23120378"
        prioritized.append({"nguoi": owner, "sach": r["book"], "id": r["id"],
                            "han_pdf": extra.get("han_file", r["file"]),
                            "trang_han": ",".join(map(str, extra.get("han_pdf_pages", r["pages"]))),
                            "viet_pdf": extra.get("viet_file", r["file"]),
                            "trang_viet": ",".join(map(str, extra.get("viet_pdf_pages", r["pages"]))),
                            "ly_do": ",".join(reasons), "han": r["han"], "phien_am": r["phien_am"],
                            "viet": r["viet"]})
    prioritized.sort(key=lambda r: (r["nguoi"], "reading_placeholder" not in r["ly_do"], r["sach"],
                                    int((r["trang_han"] or r["trang_viet"]).split(",")[0]), r["id"]))
    write_tsv(directory / "flagged.tsv", ("nguoi", "sach", "id", "han_pdf", "trang_han", "viet_pdf",
                                         "trang_viet", "ly_do", "han", "phien_am", "viet"), prioritized)
    return len(prioritized)


def publish_data(rows, metrics, config, out):
    revisions = metrics.get("long_thu_realignment")
    long_thu = revisions["extraction"] if revisions else metrics["long_thu"]
    sizes = MAIN_PAGES | {LONG_THU: long_thu["han_pages"], "long_thu_viet": long_thu["viet_ocr_pages"]}
    patches = apply_patches(rows, ROOT / "patches/corpus.tsv")
    validate(rows)
    corpus_path = out / "corpus.jsonl"
    atomic_jsonl(corpus_path, rows)
    queue_size = queue(rows, ROOT / config["final"]["review_dir"], sizes)
    metrics.update(final_sha256=digest(corpus_path), source_han_retained=retained_counts(rows),
                   final=stats(rows), pairs=len(rows), manual_patches=patches, review_queue_rows=queue_size)
    save_json(out / "evaluation/corpus_metrics.json", metrics)
    print(f"Exported {len(rows)} corpus rows; {sum(metrics['deduplicated_pairs'].values())} repeated rows preserved as provenance",
          flush=True)
    return metrics


def realign_long_thu(config, manifest, cache, out, baseline, frozen, metrics):
    alignment = config["final"]["long_thu"].get("edition_alignment")
    if not alignment:
        raise ValueError("Set final.long_thu.edition_alignment in config.yaml")
    extension, metadata = extend(config, cache / "long-thu", manifest, baseline, out, alignment=alignment)
    flag_confirmed_source_errors(extension, out / "source_errors.tsv")
    validate(extension)
    rows, duplicates = deduplicate(extension)
    # Preserve the four books from the frozen evaluation corpus, including IDs.
    main = [row for row in frozen if row["book"] != LONG_THU]
    final = main + rows
    metrics["source_han_extracted"][LONG_THU] = metadata["han_source_chars"]
    metrics["deduplicated_pairs"] = {book: n for book, n in metrics["deduplicated_pairs"].items()
                                     if book != LONG_THU} | duplicates
    metrics["pairs_before_dedup"] = len(final) + sum(metrics["deduplicated_pairs"].values())
    metrics["long_thu_realignment"] = {"extraction": metadata, "before_dedup": stats(extension)[LONG_THU]}
    if retained_counts(rows).get(LONG_THU) != metadata["han_source_chars"]:
        raise ValueError("Deduplicating Long Thư lost source Han characters")
    return publish_data(final, metrics, config, out)


def build_data(config, manifest, cache, out, baseline_path=None):
    old_path, baseline = freeze_baseline(config, cache, baseline_path)
    main, punctuation, recovered = refine_main(config, cache, baseline)
    extension, metadata = extend(config, cache / "long-thu", manifest, baseline, out)
    merged = main + extension
    flag_confirmed_source_errors(merged, out / "source_errors.tsv")
    validate(merged)
    final, duplicates = deduplicate(merged)
    validate(final)
    sizes = MAIN_PAGES | {LONG_THU: metadata["han_pages"]}
    midpoints = {book: (pages+1)//2 for book, pages in sizes.items()}
    # Keep the automatically generated v2 as the benchmark even if a later
    # human source patch changes the submission corpus.
    pending = cache / "candidate.tmp.jsonl"
    atomic_jsonl(pending, final)
    rev_dir = ROOT / config["final"]["review_dir"]
    ids = {"v1": digest(old_path), "v2": digest(pending)}
    prepare_reviews(baseline, final, rev_dir, midpoints, config["seed"], ids)
    pending.replace(cache / "candidate.jsonl")
    source = source_counts(config, out)
    source[LONG_THU] = metadata["han_source_chars"]
    result = {"v1_sha256": ids["v1"], "v2_evaluation_sha256": ids["v2"],
              "v1": stats(baseline), "v2_before_dedup": stats(merged), "source_han_extracted": source,
              "deduplicated_pairs": duplicates, "pairs_before_dedup": len(merged),
              "punctuation": punctuation, "reading_recovered": recovered, "long_thu": metadata}
    if config["final"]["long_thu"].get("edition_alignment"):
        return realign_long_thu(config, manifest, cache, out, baseline, final, result)
    return publish_data(final, result, config, out)


def rerun_long_thu(config, manifest, cache, out):
    result = json.loads((out / "evaluation/corpus_metrics.json").read_text(encoding="utf-8"))
    review = ROOT / config["final"]["review_dir"]
    paths = {"v1": cache / "baseline.jsonl", "v2": cache / "candidate.jsonl"}
    identities = {name: digest(path) for name, path in paths.items()}
    approved = json.loads((review / "tasks.json").read_text(encoding="utf-8"))["identities"]
    if identities != approved or result["v2_evaluation_sha256"] != identities["v2"]:
        raise ValueError("Long Thư needs the v1 and v2 snapshots pinned in gold/review/tasks.json")
    realign_long_thu(config, manifest, cache, out, read_jsonl(paths["v1"]), read_jsonl(paths["v2"]), result)


def wood_layout(config, entries, cache):
    from corpus.woodblock import prepare
    options = config["final"]["long_thu"]
    return prepare(data_file(config, entries["scan"]), options["wood_pages"], cache, options["wood_dpi"])


def score_wood(config, entries, cache, out):
    from corpus.woodblock import ENGINES, benchmark
    layout = wood_layout(config, entries, cache)
    layout_hash = digest(cache / "layout.json")
    all_outputs = {}
    for engine in ENGINES:
        results = [json.loads((cache / engine / f'{p["page"]:04}.json').read_text()) for p in layout["pages"]]
        if any(p["layout_sha256"] != layout_hash for p in results):
            raise ValueError(f"Woodblock OCR cache differs from prepared columns: {engine}")
        all_outputs[engine] = results
    source = extract_han(data_file(config, entries["text_horizontal"]), config["final"]["long_thu"]["cmap"],
                         cache.parent / "han.json")
    calibration = json.loads((ROOT / config["corpus"]["calibration"]).read_text(encoding="utf-8"))
    rank = [engine for engine in calibration["engine_order_by_reference_cer"]["han"] if engine in ENGINES]
    result = benchmark(source["pages"], all_outputs, rank)
    result.update(source_pdf=entries["scan"]["file"], reference_pdf=entries["text_horizontal"]["file"],
                  layout=layout["source"], settings={e: values[0]["settings"] for e, values in all_outputs.items()},
                  reference_settings=source["settings"], rank=rank)
    save_json(out / "evaluation/long_thu_cer.json", result)
    reviews = []
    for sample in result["samples"]:
        page = sample["wood_pdf_page"]
        ref = sample.get("reference", "")
        reviews.append({"nguoi": "24120098" if page <= 74 else "23120378", "pdf_go": entries["scan"]["file"],
                        "trang_go": page, "pdf_han": entries["text_horizontal"]["file"],
                        "trang_han": ",".join(map(str, sample.get("han_pdf_pages", []))),
                        "dau_doan": ref[:22], "cuoi_doan": ref[-22:], "trang_thai": sample["status"]})
    review_file = ROOT / config["final"]["review_dir"] / "woodblock.tsv"
    if not review_file.exists():
        write_tsv(review_file, ("nguoi", "pdf_go", "trang_go", "pdf_han", "trang_han", "dau_doan", "cuoi_doan",
                                "trang_thai", "khop_dau_cuoi", "ghi_chu"), reviews)
    print(f"Woodblock CER computed over {result['reference_characters']} reference characters", flush=True)
    return result


def report(config, cache, out):
    output = out / "evaluation/gold_metrics.json"
    review = ROOT / config["final"]["review_dir"]
    gold = review.parent / "gold.jsonl"
    packaged = ROOT / "eval"
    before = snapshot_path(cache / "baseline.jsonl", packaged / "baseline-v1.jsonl")
    after = snapshot_path(cache / "candidate.jsonl", packaged / "candidate-v2.jsonl")
    command = [sys.executable, str(packaged / "eval.py"), "--before", str(before), "--after", str(after),
               "--reviews", str(review)]
    subprocess.run([*command, "--gold", str(gold), "--output", str(output)], check=True)
    subprocess.run([*command, "--submission", "--gold", str(gold), "--final", str(out / "corpus.jsonl"),
                    "--output", str(output.with_name("submission_metrics.json"))], check=True)
    if tri_draft_path(review).is_file():
        subprocess.run([*command, "--tri-draft", "--final", str(out / "corpus.jsonl"),
                        "--output", str(output.with_name("tri_draft_metrics.json"))], check=True)
    metrics_path = out / "evaluation/corpus_metrics.json"
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    if realigned := metrics.get("long_thu_realignment"):
        final = out / "corpus.jsonl"
        if digest(final) != metrics["final_sha256"]:
            raise ValueError("Corpus and statistics refer to different exports")
        gold_rows = read_jsonl(gold) if gold.exists() else []
        realigned["exact_gold_matches"] = {
            "v2": exact_long_thu_matches(read_jsonl(after), gold_rows),
            "realigned": exact_long_thu_matches(read_jsonl(final), gold_rows),
        }
        save_json(metrics_path, metrics)
        matches = realigned["exact_gold_matches"]["realigned"]
        print(f"Long Thư hiện hành | khớp hai vế và trang nguồn: {matches['matches']}/{matches['gold_pairs']} cặp gold")
    from corpus.final_report import publish
    publish(out, review)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config.yaml")
    parser.add_argument("--baseline", type=Path, help="Week 3 corpus snapshot for shallow checkouts")
    parser.add_argument("--stage", choices=("all", "data", "long-thu", "wood-engine", "wood-score", "report"), default="all")
    parser.add_argument("--engine", choices=("paddleocr", "got-ocr2", "tesseract"))
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    cache = ROOT / config["final"]["cache_dir"]
    out = ROOT / config.get("out_dir", "out")
    wood = cache / "long-thu/wood"
    entries = manifest_paths(config)
    try:
        if args.stage == "wood-engine":
            from corpus.woodblock import engine_outputs
            if not args.engine:
                parser.error("--stage wood-engine needs --engine")
            device = config["final"]["long_thu"]["wood_got_device"]
            if args.engine == "got-ocr2" and hasattr(os, "sched_getaffinity"):
                os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
            engine_outputs(args.engine, wood, wood_layout(config, entries, wood), TESSERACT, device, config["seed"])
            return
        with page_lock(out / "corpus.jsonl"):
            if args.stage in ("all", "data"):
                build_data(config, entries, cache, out, args.baseline)
            if args.stage == "long-thu":
                rerun_long_thu(config, entries, cache, out)
            if args.stage == "all":
                from corpus.woodblock import ENGINES
                cache.mkdir(parents=True, exist_ok=True)
                with (cache / "run.log").open("a", encoding="utf-8") as stream:
                    for engine in ENGINES:
                        cmd = [sys.executable, __file__, "--config", str(args.config), "--stage", "wood-engine", "--engine", engine]
                        print(f"Reviewing woodblock OCR cache/output for {engine}", flush=True)
                        subprocess.run(cmd, check=True, stdout=stream, stderr=subprocess.STDOUT)
            if args.stage in ("all", "wood-score"):
                score_wood(config, entries, wood, out)
            report(config, cache, out)
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Error: {exc}\n")


if __name__ == "__main__":
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    main()
