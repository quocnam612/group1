"""Compare the submitted Han positions with the source PDFs."""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import random
import re
import sys

import pdfplumber
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from corpus.gold_review import read_jsonl, read_tsv
from corpus.longthu import cid_map, decode_char
from corpus.longthu_ocr import digest
from corpus.normalize import han_body, han_len, norm_han
from corpus.output import SLUGS
from finalize_corpus import retained_counts
from pages import save_json

LONG_THU = "Long Thư Tịnh Độ Văn"
SCAN_SEED = 42
SOURCE_THRESHOLD = .90
CID = re.compile(r"\(cid:\d+\)")


def count_embedded_glyphs(path, pages, mapping):
    def glyph_text(char):
        if mapping is not None:
            return decode_char(char, mapping)
        text = char["text"]
        return "〓" if CID.fullmatch(text) else text

    count = 0
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            if page.page_number in pages:
                count += sum(han_len(norm_han(glyph_text(char))) for char in page.dedupe_chars(tolerance=.2).chars)
            page.close()
    return count


def estimate_scan(layers, pages, counts, retained):
    """Use the observed printed-minus-extracted differences within each stratum."""
    by_page = {row["pdf_page"]: sum(han_len(han_body(s, preserve_unknown=True)) for s in row["layers"]["han"])
               for row in read_jsonl(layers) if row["pdf_page"] in pages}
    if by_page.keys() != pages:
        raise ValueError("Missing Kinh Thi pages in published transcription layer")
    strata = defaultdict(list)
    for page, size in sorted(by_page.items()):
        band = "0" if size == 0 else "1-12" if size <= 12 else "13-20" if size <= 20 else "21+"
        strata[band].append(page)
    printed = {int(row["pdf_page"]): int(row["han_source"]) for row in counts}
    rng = random.Random(SCAN_SEED)
    sample = {band: sorted(rng.sample(group, min(12, len(group)))) for band, group in sorted(strata.items())}
    if len(printed) != len(counts) or printed.keys() != {p for group in sample.values() for p in group}:
        raise ValueError("Kinh Thi count sheet does not match the reproducible page sample")
    details = {}
    missed, extras = 0., 0.
    for band, chosen in sample.items():
        population = len(strata[band])
        weight = population / len(chosen)
        missed += weight * sum(max(0, printed[p] - by_page[p]) for p in chosen)
        extras += weight * sum(max(0, by_page[p] - printed[p]) for p in chosen)
        details[band] = {"population_pages": population, "sample": [
            {"pdf_page": p, "han_source": printed[p], "han_extracted": by_page[p]} for p in chosen]}
    extracted = sum(by_page.values())
    return {"source_chars": round(extracted + missed - extras), "retained_chars": round(min(extracted, retained) - extras),
            "method": "PDF image counts of numbered Han verses, stratified difference estimate",
            "estimated": True, "sample_seed": SCAN_SEED, "sample_pages": len(printed), "source_pages": len(pages),
            "estimated_unextracted_chars": round(missed), "estimated_surplus_extracted_chars": round(extras),
            "strata": details}


def evaluate(config_path, final, counts):
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    manifest = json.loads((ROOT / config["manifest"]).read_text(encoding="utf-8"))
    data = ROOT / config.get("data_dir", ".")
    first = config["corpus"]["first_body_page"]
    long_thu = config["final"]["long_thu"]
    retained = retained_counts(read_jsonl(final))
    results = {}
    for entry in manifest["files"]:
        horizontal = entry["type"] == "text_horizontal"
        scan = entry["part"] == "chinh" and entry["type"] == "scan"
        if not (horizontal or scan or entry["type"] == "text_vertical"):
            continue
        book = LONG_THU if horizontal else entry["book"]
        start, end = (page - entry["page_offset"] for page in entry["source_pages"])
        excluded = set(long_thu["han_excluded_pages"]) if horizontal else set()
        pages = set(range(max(start, first.get(SLUGS[book], start)), end + 1)) - excluded
        path = data / entry["file"]
        if scan:
            layer = final.parent / "layers" / f"{SLUGS[book]}.jsonl"
            result = estimate_scan(layer, pages, read_tsv(counts), retained[book])
        else:
            mapping = cid_map(long_thu["cmap"]) if horizontal else None
            source = count_embedded_glyphs(path, pages, mapping)
            result = {"source_chars": source, "retained_chars": min(retained[book], source),
                      "source_pages": len(pages), "estimated": False,
                      "method": "deduplicated Han glyphs in the embedded PDF text, including in-scope headings"}
        result.update(file=entry["file"], pdf_sha256=digest(path))
        result["coverage"] = result["retained_chars"] / result["source_chars"]
        results[book] = result
        print(f"{book} | {result['retained_chars']}/{result['source_chars']} | {result['coverage']:.2%}", flush=True)
    if results.keys() != retained.keys():
        raise ValueError("Source and corpus book sets differ")
    denominator = sum(result["source_chars"] for result in results.values())
    numerator = sum(result["retained_chars"] for result in results.values())
    coverage = numerator / denominator
    return {"final_sha256": digest(final), "scan_counts_sha256": digest(counts), "books": results,
            "source_chars": denominator, "retained_chars": numerator, "coverage": coverage, "estimated": True,
            "threshold": SOURCE_THRESHOLD, "passes": coverage > SOURCE_THRESHOLD}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config.yaml")
    parser.add_argument("--final", type=Path, default=ROOT / "out/corpus.jsonl")
    parser.add_argument("--scan-counts", type=Path, default=ROOT / "gold/review/kinh_thi_coverage.tsv")
    parser.add_argument("--output", type=Path, default=ROOT / "out/evaluation/source_coverage.json")
    args = parser.parse_args()
    result = evaluate(args.config, args.final, args.scan_counts)
    save_json(args.output, result)
    print(f"Coverage | {result['retained_chars']}/{result['source_chars']} | {result['coverage']:.2%} (estimated)")


if __name__ == "__main__":
    main()
