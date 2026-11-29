"""Fill worksheet decisions and measure the submitted corpus on source-anchored samples."""
from __future__ import annotations

from collections import Counter, defaultdict
from difflib import SequenceMatcher
import unicodedata

from .gold_review import (AUTO_DECISION, DECISION_SOURCE, REVIEWERS, TASK_FIELDS, interpret, kappa,
                          normalized_pair, parse_pages, pdf_pages, read_tsv, tsv_row, write_tsv)
from .normalize import norm_viet
from .quality import han_key


def source_key(row):
    return row["book"], row["file"], row["extra"].get("viet_file", row["file"])


def shares_pages(prediction, reference):
    return all(set(a) & set(b) for a, b in zip(pdf_pages(prediction), pdf_pages(reference), strict=True))


def viet_with_no_accents(text):
    expanded = unicodedata.normalize("NFD", text.replace("đ", "d"))
    return "".join(c for c in expanded if not unicodedata.combining(c))


def same_ocr_scope(prediction, reference):
    """Allow a single Han substitution or a few Vietnamese diacritic differences."""
    if (prediction["level"] != "sentence" or source_key(prediction) != source_key(reference)
            or prediction["viet_type"] != reference["viet_type"] or not shares_pages(prediction, reference)):
        return False
    a, v = normalized_pair(prediction["han"], prediction["viet"])
    b, w = normalized_pair(reference["han"], reference["viet"])
    same_han = a == b or (len(a) == len(b) >= 4 and sum(x != y for x, y in zip(a, b, strict=True)) == 1)
    same_viet = v == w or (len(v) == len(w) and viet_with_no_accents(v) == viet_with_no_accents(w)
                           and sum(x != y for x, y in zip(v, w, strict=True)) <= 3)
    return bool(a and v and same_han and same_viet)


def tri_reviews(directory, manifest, before, after, *, fill=False):
    reviewer = REVIEWERS[1]
    tasks = {t["sample"]: t for t in manifest["tasks"][reviewer]}
    path = directory / f"{reviewer}.tsv"
    rows = read_tsv(path)
    fields = list(rows[0]) if rows else list(TASK_FIELDS)
    filled = Counter()
    selected = []
    seen = set()
    for row in rows:
        sample = row["ma_mau"]
        if sample in seen or sample not in tasks:
            raise ValueError(f"Unexpected or duplicate sample {sample} in {path}")
        seen.add(sample)
        task = tasks[sample]
        candidate = after[task["v2"]]
        old = before.get(task["v1"])
        if (fill and task["stratum"] != "du_phong" and not row["quyet_dinh"].strip()
                and all(row[key].strip() for key in ("han_gold", "phien_am_gold", "viet_gold", "ghep_gold"))):
            source_row = tsv_row(task, after)
            if any(row[key] != value for key, value in source_row.items() if key != "loai_dich"):
                raise ValueError(f"Candidate columns changed on worksheet row {sample}")
            han_pages, viet_pages = pdf_pages(candidate)
            target = {**candidate, "han": norm_viet(row["han_gold"]), "viet": norm_viet(row["viet_gold"]),
                      "viet_type": row["loai_dich"].strip() or candidate["viet_type"],
                      "extra": {**candidate["extra"],
                                "han_pdf_pages": parse_pages(row["trang_han_gold"], han_pages),
                                "viet_pdf_pages": parse_pages(row["trang_viet_gold"], viet_pages)}}
            same_text = all(norm_viet(target[f]) == norm_viet(candidate[f]) for f in ("han", "viet"))
            same_reading = norm_viet(row["phien_am_gold"]).lower() == candidate["phien_am"]
            aligned = same_ocr_scope(candidate, target)
            accept = (aligned and same_text and same_reading and row["ghep_gold"] == candidate["align"]
                      and pdf_pages(target) == pdf_pages(candidate) and row["v2_dung"].strip() != "no")
            updates = {"quyet_dinh": "accept" if accept else "edit", "v2_dung": "yes" if aligned else "no"}
            if old and old["level"] == "sentence":
                updates["v1_dung"] = "yes" if same_ocr_scope(old, target) else "no"
            for key, value in updates.items():
                if not row[key].strip():
                    row[key] = value
                    filled[key] += 1
            row[DECISION_SOURCE] = AUTO_DECISION
        if row.get(DECISION_SOURCE) == AUTO_DECISION:
            review = interpret(row, task, before, after, AUTO_DECISION)
            if review:
                if review["gold"]:
                    review["gold"]["method"] = "worksheet_inference"
                selected.append(review)
    if filled:
        if DECISION_SOURCE not in fields:
            fields.append(DECISION_SOURCE)
        write_tsv(path, fields, rows)
    auto_rows = [r for r in rows if r.get(DECISION_SOURCE) == AUTO_DECISION and r["quyet_dinh"].strip()]
    columns = {key: sum(bool(r[key].strip()) for r in auto_rows) for key in ("quyet_dinh", "v2_dung", "v1_dung")}
    return selected, {"auto_cells": columns, "auto_rows": len(auto_rows),
                      "reserve_rows": sum(t["stratum"] == "du_phong" for t in tasks.values())}


def pooled_worksheet(directory, manifest, before, after, human, automatic):
    """Join provisional rows by sample ID, preferring the checked shared labels."""
    if not automatic:
        return [], None
    primary = REVIEWERS[0]
    auto = {r["task"]["sample"]: r for r in automatic}
    shared = {t["sample"]: t for t in manifest["tasks"][primary]
              if t["stratum"] == "chung" and t["sample"] in auto}
    checked = {}
    for row in read_tsv(directory / f"{primary}.tsv"):
        sample = row["ma_mau"]
        if sample in shared and (row.get(DECISION_SOURCE) or "").strip() != AUTO_DECISION:
            result = interpret(row, shared[sample], before, after, primary)
            if result:
                checked[sample] = result
    official = {r["task"]["sample"]: r for r in human}
    chosen = auto | checked | official
    human_samples = len(checked.keys() | official.keys())
    left = [review["v2"] for review in checked.values()]
    right = [auto[sample]["v2"] for sample in checked]
    votes = Counter(zip(left, right, strict=True))
    metadata = {"policy": "official reviews first, then checked shared labels, then automatic worksheet",
                "human_samples": human_samples, "automatic_samples": len(chosen) - human_samples,
                "shared_samples": len(checked), "both_correct": votes[True, True], "both_incorrect": votes[False, False],
                "only_nam_correct": votes[True, False], "only_tri_correct": votes[False, True],
                "cohen_kappa_mixed": kappa(left, right), "independent_human_agreement": False}
    return list(chosen.values()), metadata


def han_rank(target, candidate):
    if target == candidate:
        return 1, 1.
    if min(len(target), len(candidate)) < 3:
        return 0, 0.
    # A merged/split sentence can still be a proposal for this anchor.
    if target in candidate or candidate in target:
        return 0, min(len(target), len(candidate)) / max(len(target), len(candidate))
    ratio = SequenceMatcher(None, target, candidate, autojunk=False).ratio()
    return 0, ratio if ratio >= .75 else 0.


class FinalPredictions:
    def __init__(self, rows):
        self.by_id = {}
        self.by_page = defaultdict(dict)
        for row in rows:
            for origin in [row, *row["extra"].get("other_occurrences", [])]:
                if origin["level"] != "sentence" or not row["viet"]:
                    continue
                candidate = {**origin, "han": origin.get("han_as_printed", row["han"]),
                             "viet": row["viet"], "viet_type": row["viet_type"]}
                if not han_key(candidate["han"]):
                    continue
                self.by_id[candidate["id"]] = candidate
                key = source_key(candidate)
                for page in pdf_pages(candidate)[0]:
                    self.by_page[key, page][candidate["id"]] = candidate

    def locate(self, reference):
        """Find candidates by Han page and Han text before checking the translation."""
        key = source_key(reference)
        window = {}
        for page in pdf_pages(reference)[0]:
            window.update(self.by_page[key, page])
        han = han_key(reference["han"])
        ranked = [(han_rank(han, han_key(row["han"])), row) for row in window.values()]
        best = max((rank for rank, _ in ranked), default=(0, 0.))
        if best == (0, 0.):
            return [], []
        # Preserve the requested translation class when both copies are present.
        nearest = [r for rank, r in ranked if rank == best]
        preferred = [r for r in nearest if r["viet_type"] == reference["viet_type"]]
        return preferred or nearest, [r for rank, r in ranked if rank[0] == 1]


def same_printed_pair(candidate, reference):
    return (candidate["viet_type"] == reference["viet_type"] and shares_pages(candidate, reference)
            and normalized_pair(candidate["han"], candidate["viet"]) ==
            normalized_pair(reference["han"], reference["viet"]))


def score_case(review, after, final):
    previous = after[review["task"]["v2"]]
    reference = review["gold"]
    retained = final.by_id.get(previous["id"])
    unchanged = (retained and source_key(retained) == source_key(previous)
                 and retained["align"] == previous["align"] and pdf_pages(retained) == pdf_pages(previous)
                 and same_printed_pair(retained, previous))
    if unchanged:
        predictions = [retained]
        exact = final.locate(reference)[1] if reference and not review["v2"] else []
        hits = predictions if review["v2"] else []
    else:
        predictions, exact = final.locate(reference or previous)
        hits = [r for r in predictions if reference and same_printed_pair(r, reference)]
    found = bool(hits or (reference and any(same_printed_pair(r, reference) for r in exact)))
    return {"sample": review["task"]["sample"], "book": previous["book"], "extension": previous["file"].startswith("mo_rong/"),
            "reference": reference is not None, "gold_found": found, "reused_v2_decision": bool(unchanged),
            "predictions": sorted(r["id"] for r in predictions), "correct": sorted(r["id"] for r in hits)}


def aggregate(cases):
    checked = {p for case in cases for p in case["predictions"]}
    correct = {p for case in cases for p in case["correct"]}
    gold = sum(case["reference"] for case in cases)
    found = sum(case["gold_found"] for case in cases)
    return {"reviewed_predictions": len(checked), "correct_predictions": len(correct), "gold_pairs": gold,
            "gold_found": found, "precision": len(correct) / len(checked) if checked else None,
            "recall": found / gold if gold else None, "without_sentence_proposal": sum(not case["predictions"] for case in cases),
            "tied_anchors": sum(len(case["predictions"]) > 1 for case in cases)}


def score_submission(rows, after, human, automatic, *, pooled=()):
    final = FinalPredictions(rows)
    official = [score_case(review, after, final) for review in human]
    tri = [score_case(review, after, final) for review in automatic]
    joined = [score_case(review, after, final) for review in pooled]
    result = {}
    for prefix, cases in (("", official), ("tri_", tri), ("pooled_", joined)):
        if cases:
            result[f"{prefix}main_final"] = aggregate([r for r in cases if not r["extension"]])
            result[f"{prefix}extension_final"] = aggregate([r for r in cases if r["extension"]])
            result[f"{prefix}all_final"] = aggregate(cases)
    return result, {"human_gold": official, "tri_worksheet": tri, "pooled_worksheet": joined}
