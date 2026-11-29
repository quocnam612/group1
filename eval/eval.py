"""Score checked alignment proposals and report coverage using source counts."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from corpus.gold_review import (exact_long_thu_matches, import_reviews, interpret, normalized_pair,
                               read_jsonl, read_tsv, review_metrics, snapshot_path, tri_draft_path, tsv_row)
from corpus.longthu_ocr import digest
from corpus.output import atomic_jsonl
from corpus.quality import stats
from corpus.submission_eval import pooled_worksheet, score_submission, tri_reviews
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


def evaluate_tri_draft(before_path, after_path, review_dir, gold, output, final):
    """Score the dated TRI draft with its recorded Codex provenance."""
    identities = {"v1": digest(before_path), "v2": digest(after_path)}
    manifest = json.loads((review_dir / "tasks.json").read_text(encoding="utf-8"))
    if manifest["identities"] != identities:
        raise ValueError("TRI draft refers to different corpus snapshots")
    tasks = {task["sample"]: task for task in manifest["tasks"]["23120378"]}
    before, after = ({row["id"]: row for row in read_jsonl(path)} for path in (before_path, after_path))
    sheet = tri_draft_path(review_dir)
    audit = {row["ma_mau"]: row for row in read_tsv(review_dir / "tri_audit.tsv")}
    reviews, seen, audit_counts = [], set(), Counter()
    for row in read_tsv(sheet):
        if not row["quyet_dinh"].strip():
            continue
        sample = row["ma_mau"]
        task = tasks[sample]
        candidate = tsv_row(task, after)
        if row["quyet_dinh"] == "edit":
            candidate.pop("loai_dich")
        if (sample in seen or row["annotator"] != "Codex"
                or any(row[key] != value for key, value in candidate.items())):
            raise ValueError(f"Invalid TRI draft row {sample}")
        seen.add(sample)
        reviewed = interpret(row, task, before, after, "Codex")
        if ref := reviewed["gold"]:
            finding = audit[sample]
            audit_counts[finding["ket_qua"]] += 1
            ref["method"] = "codex_source_review"
            ref["extra"].update(source_branch="TRI", assigned_worksheet="23120378",
                                audit_status=finding["ket_qua"], audit_note=finding["ghi_chu"])
        reviews.append(reviewed)
    if seen != set(audit):
        raise ValueError("TRI draft and audit cover different samples")
    refs = [review["gold"] for review in reviews if review["gold"]]
    result = {
        "source_branch": "TRI", "annotator": "Codex", "human_review_complete": False,
        "draft_sha256": digest(sheet), "before_sha256": identities["v1"], "after_sha256": identities["v2"],
        "audit_counts": dict(audit_counts), "draft_pairs": len(refs),
        "alignment": {f"{scope}_{version}": score for (scope, version), score in
                      review_metrics(reviews, list(before.values()), list(after.values())).items()},
        "final_sha256": digest(final),
        "final_long_thu_exact": exact_long_thu_matches(read_jsonl(final), refs),
    }
    atomic_jsonl(gold, refs)
    save_json(output, result)
    return result


def evaluate_submission(before_path, after_path, review_dir, gold, output, final, *, fill_tri=False):
    identities = {"v1": digest(before_path), "v2": digest(after_path)}
    manifest = json.loads((review_dir / "tasks.json").read_text(encoding="utf-8"))
    if manifest["identities"] != identities:
        raise ValueError("Review tasks refer to different corpus snapshots")
    before, after = map(read_jsonl, (before_path, after_path))
    submissions = read_jsonl(final)
    human, agreement = import_reviews(review_dir, before, after, gold)
    before_by_id, after_by_id = ({r["id"]: r for r in rows} for rows in (before, after))
    automatic, worksheet = tri_reviews(review_dir, manifest, before_by_id, after_by_id, fill=fill_tri)
    pooled, pooled_metadata = pooled_worksheet(review_dir, manifest, before_by_id, after_by_id, human, automatic)
    alignment, details = score_submission(submissions, after_by_id, human, automatic, pooled=pooled)
    result = {"sampling": "source anchors from frozen review tasks; only sentence proposals at the reviewed anchors",
              "method": "reuse checked labels for unchanged IDs; locate changed proposals by Han text and PDF page; "
                        "compare both printed sides, translation type and both PDF page ranges",
              "before_sha256": identities["v1"], "after_sha256": identities["v2"], "final_sha256": digest(final),
              "agreement": agreement, "worksheet": worksheet, "pooled": pooled_metadata,
              "alignment": alignment, "cases": details}
    save_json(output, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cache = ROOT / ".cache/corpus-final"
    packaged = ROOT / "eval"
    parser.add_argument("--before", type=Path, default=snapshot_path(cache / "baseline.jsonl", packaged / "baseline-v1.jsonl"))
    parser.add_argument("--after", type=Path, default=snapshot_path(cache / "candidate.jsonl", packaged / "candidate-v2.jsonl"))
    parser.add_argument("--reviews", type=Path, default=ROOT/"gold/review")
    parser.add_argument("--gold", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--final", type=Path, default=ROOT/"out/corpus.jsonl", help="Submitted corpus JSONL")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--exact-text", action="store_true",
                        help="Use a gold set with complete annotation for each included page and translation type")
    mode.add_argument("--tri-draft", action="store_true", help="Evaluate the Codex draft from TRI")
    mode.add_argument("--submission", action="store_true", help="Measure the final corpus on the reviewed source anchors")
    parser.add_argument("--fill-tri", action="store_true", help="Fill missing worksheet decisions before scoring")
    args = parser.parse_args()
    if args.fill_tri and not args.submission:
        parser.error("--fill-tri requires --submission")
    gold_name = "gold_tri_draft.jsonl" if args.tri_draft else "gold.jsonl"
    metrics_name = "tri_draft_metrics.json" if args.tri_draft else "gold_metrics.json"
    if args.submission:
        metrics_name = "submission_metrics.json"
    gold = args.gold or (args.reviews.parent if args.tri_draft else ROOT/"gold") / gold_name
    output = args.output or ROOT/"out/evaluation"/metrics_name
    try:
        if args.tri_draft:
            if gold.name == "gold.jsonl" or output.name == "gold_metrics.json" or gold.resolve() == output.resolve():
                parser.error("Use distinct output paths for TRI draft results")
            result = evaluate_tri_draft(args.before, args.after, args.reviews, gold, output, args.final)
        elif args.submission:
            result = evaluate_submission(args.before, args.after, args.reviews, gold, output, args.final,
                                         fill_tri=args.fill_tri)
        else:
            result = evaluate(args.before, args.after, None if args.exact_text else args.reviews, gold, output)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"{exc}\n")
    for name, score in result["alignment"].items():
        precision, recall = score["precision"], score["recall"]
        print(f'{name} | precision: {f"{precision:.2%}" if precision is not None else "chưa đo"}'
              f' | recall: {f"{recall:.2%}" if recall is not None else "chưa đo"}'
              f' | {score["reviewed_predictions"]} dự đoán, {score["gold_pairs"]} cặp gold')
    if (pooled := result.get("pooled")) and pooled["shared_samples"]:
        agree = pooled["both_correct"] + pooled["both_incorrect"]
        measured = pooled["cohen_kappa_mixed"]
        kappa_text = f"{measured:.3f}" if measured is not None else "chưa xác định"
        print(f"Mẫu chung | {agree}/{pooled['shared_samples']} nhãn trùng | κ đối chiếu với nhãn điền sẵn: {kappa_text}")
    print(f"Saved {output}")


if __name__ == "__main__":
    main()
