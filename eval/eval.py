"""Score checked alignment proposals and report coverage using source counts."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from corpus.gold_review import import_reviews, normalized_pair, read_jsonl, review_metrics
from corpus.longthu_ocr import digest
from corpus.quality import stats
from pages import save_json


def source_key(row):
    return row["book"], row["file"], row["viet_type"]


def exact_text_metrics(rows, gold):
    """Score a stand-alone gold set on its covered file/type/page strata.

    Exact-text matching is appropriate only when the gold shares the extracted
    text. The review workflow supports explicit matching despite OCR errors.
    """
    from collections import defaultdict
    by_source = defaultdict(list)
    for row in gold:
        if row["level"] == "sentence":
            by_source[source_key(row)].append(row)
    reviewed_pages = {key: {page for row in values for page in row["pages"]}
                      for key, values in by_source.items()}
    pred = [row for row in rows if row["level"] == "sentence" and set(row["pages"]).issubset(
        reviewed_pages.get(source_key(row), set()))]
    gold_pairs = [row for values in by_source.values() for row in values]
    used = set()
    hits = 0
    for row in pred:
        pair = normalized_pair(row["han"], row["viet"])
        for target in by_source[source_key(row)]:
            if target["id"] in used or not set(row["pages"]).intersection(target["pages"]):
                continue
            if pair == normalized_pair(target["han"], target["viet"]):
                used.add(target["id"])
                hits += 1
                break
    return {"reviewed_predictions": len(pred), "correct_predictions": hits, "gold_pairs": len(gold_pairs),
            "gold_found": len(used), "precision": hits/len(pred) if pred else None,
            "recall": len(used)/len(gold_pairs) if gold_pairs else None}


def evaluate(before_path, after_path, review_dir, gold, output):
    before, after = read_jsonl(before_path), read_jsonl(after_path)
    if review_dir and (review_dir / "tasks.json").exists():
        import json
        task_manifest = json.loads((review_dir / "tasks.json").read_text(encoding="utf-8"))
        if task_manifest["identities"] != {"v1": digest(before_path), "v2": digest(after_path)}:
            raise ValueError("Review tasks refer to different corpus snapshots")
        reviewed, agreement = import_reviews(review_dir, before, after, gold)
        comparison = {f"{scope}_{version}": value for (scope, version), value in
                      review_metrics(reviewed, before, after).items()}
        if not reviewed and gold.exists() and gold.stat().st_size:
            raise ValueError("Existing gold needs its completed worksheets or --exact-text")
        human_complete = (set(agreement["per_annotator"]) == {"24120098", "23120378"}
                          and min(agreement["per_annotator"].values()) >= 100
                          and agreement["shared_reviews"] == 30
                          and not agreement["shared_disputes_pending"])
        result = {"sampling": "shared source-window tasks with explicitly reviewed candidate IDs",
                  "human_review_complete": human_complete, "agreement": agreement, "alignment": comparison}
    else:
        gold_rows = read_jsonl(gold)
        result = {"sampling": "exact text on source pages in supplied gold",
                  "human_review_complete": False,
                  "alignment": {"v1": exact_text_metrics(before, gold_rows), "v2": exact_text_metrics(after, gold_rows)}}
    result.update(before_sha256=digest(before_path), after_sha256=digest(after_path),
                  before_books=stats(before), after_books=stats(after))
    save_json(output, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, default=ROOT/".cache/corpus-final/baseline.jsonl")
    parser.add_argument("--after", type=Path, default=ROOT/".cache/corpus-final/candidate.jsonl")
    parser.add_argument("--reviews", type=Path, default=ROOT/"gold/review")
    parser.add_argument("--gold", type=Path, default=ROOT/"gold/gold.jsonl")
    parser.add_argument("--output", type=Path, default=ROOT/"out/evaluation/gold_metrics.json")
    parser.add_argument("--exact-text", action="store_true",
                        help="Use a gold set with complete annotation for each included page and translation type")
    args = parser.parse_args()
    try:
        result = evaluate(args.before, args.after, None if args.exact_text else args.reviews, args.gold, args.output)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"{exc}\n")
    for name, score in result["alignment"].items():
        precision, recall = score["precision"], score["recall"]
        print(f'{name} | precision: {f"{precision:.2%}" if precision is not None else "chưa đo"}'
              f' | recall: {f"{recall:.2%}" if recall is not None else "chưa đo"}'
              f' | {score["reviewed_predictions"]} dự đoán, {score["gold_pairs"]} cặp gold')
    print(f"Saved {args.output}")


if __name__ == "__main__":
    main()
