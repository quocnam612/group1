"""Prepare independent human reviews and adjudicate them without synthesizing gold."""
from __future__ import annotations

import csv
from collections import defaultdict
import json
from pathlib import Path
import random
import re
import unicodedata

from pages import save_json
from .normalize import han_len, is_han, norm_viet
from .output import SLUGS, atomic_jsonl, validate

REVIEWERS = ("24120098", "23120378")
NAMES = dict(zip(REVIEWERS, ("Nguyễn Quốc Nam", "Nguyễn An Trí")))
EDIT_FIELDS = ("quyet_dinh", "han_gold", "phien_am_gold", "viet_gold", "ghep_gold",
               "trang_han_gold", "trang_viet_gold", "v1_dung", "v2_dung", "ghi_chu")
TASK_FIELDS = ("ma_mau", "phan", "sach", "loai_dich", "pdf_han", "trang_han", "pdf_viet", "trang_viet",
               "id_v1", "cap_v1", "han_v1", "viet_v1", "id_v2", "cap_v2",
               "han_v2", "phien_am_v2", "viet_v2", "co_v2", *EDIT_FIELDS)
RECONCILE_FIELDS = ("ma_mau", "sach", "nam", "tri", "chon", "ghi_chu")


def read_jsonl(path):
    with Path(path).open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def read_tsv(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def write_tsv(path, fields, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, delimiter="\t", lineterminator="\n",
                                extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(path)


def normalized_pair(han, viet):
    h = "".join(c for c in han if is_han(c))
    v = "".join(c for c in unicodedata.normalize("NFC", viet.casefold()) if c.isalnum())
    return h, v


def old_candidate(row, by_segment, by_page):
    key = (row["book"], row["viet_type"], row["extra"].get("segment"))
    candidates = by_segment.get(key, [])
    if not candidates:
        candidates = [r for page in row["pages"] for r in by_page.get((row["book"], row["viet_type"], page), [])]
    if not candidates:
        return None
    h, v = normalized_pair(row["han"], row["viet"])

    def suitability(old):
        oh, ov = normalized_pair(old["han"], old["viet"])
        return (h == oh and v == ov, bool(h and h in oh), len(set(h) & set(oh)), -abs(len(h)-len(oh)))

    best = max(candidates, key=suitability)
    return best if suitability(best)[:3] != (False, False, 0) else None


def choices(before, after, midpoints, seed):
    rng = random.Random(seed)
    before_by_segment, before_by_page = defaultdict(list), defaultdict(list)
    for row in before:
        before_by_segment[row["book"], row["viet_type"], row["extra"].get("segment")].append(row)
        for page in row["pages"]:
            before_by_page[row["book"], row["viet_type"], page].append(row)
    pool = defaultdict(lambda: [[], []])
    for row in after:
        if not row["han"]:
            continue
        if row["book"] == "Long Thư Tịnh Độ Văn" and not (1 <= row["extra"]["volume"] <= 10):
            continue
        half = int(row["pages"][0] > midpoints[row["book"]])
        pool[row["book"]][half].append(row)
    records = {reviewer: [] for reviewer in REVIEWERS}
    for book in SLUGS:
        pools = pool[book]
        if min(map(len, pools)) < 21:
            raise ValueError(f"Review sampling needs 21 eligible pairs in each half of {book}")
        halves = []
        for rows in pools:
            ordered = sorted(rows, key=lambda r: r["id"])
            # Include two source spans that the candidate left at paragraph
            # level, when available. They can supply gold the candidate missed.
            missing = [r for r in ordered if r["level"] == "paragraph"]
            challenging = rng.sample(missing, min(2, len(missing)))
            hard_ids = {r["id"] for r in challenging}
            routine = [r for r in ordered if r["id"] not in hard_ids and r["level"] == "sentence"]
            if len(routine) < 21-len(challenging):
                routine = [r for r in ordered if r["id"] not in hard_ids]
            chosen = rng.sample(routine, 21-len(challenging))
            chosen[7:7] = challenging
            halves.append(chosen)
        shared = halves[0][:3] + halves[1][:3]
        for half, reviewer in enumerate(REVIEWERS):
            selection = [(r, "chung") for r in shared]
            selection.extend((r, "rieng") for r in halves[half][3:17])
            selection.extend((r, "du_phong") for r in halves[half][17:21])
            for row, stratum in selection:
                old = old_candidate(row, before_by_segment, before_by_page)
                candidate = {"sample": "g-" + row["id"], "stratum": stratum, "v2": row["id"],
                             "v1": old["id"] if old else None}
                records[reviewer].append(candidate)
    return records


def page_list(pages):
    return ",".join(map(str, pages))


def tsv_row(task, before, after):
    current, old = after[task["v2"]], before.get(task["v1"], {})
    extra = current["extra"]
    return {"ma_mau": task["sample"], "phan": task["stratum"], "sach": current["book"],
            "loai_dich": current["viet_type"], "pdf_han": current["file"],
            "trang_han": page_list(extra.get("han_pdf_pages", current["pages"])),
            "pdf_viet": extra.get("viet_file", current["file"]),
            "trang_viet": page_list(extra.get("viet_pdf_pages", current["pages"])),
            "id_v1": task["v1"] or "", "cap_v1": old.get("level", ""), "han_v1": old.get("han", ""),
            "viet_v1": old.get("viet", ""), "id_v2": task["v2"], "cap_v2": current["level"],
            "han_v2": current["han"], "phien_am_v2": current["phien_am"], "viet_v2": current["viet"],
            "co_v2": ",".join(current["flags"])}


def prepare(before, after, directory, midpoints, seed, identities):
    tasks = choices(before, after, midpoints, seed)
    manifest_path = directory / "tasks.json"
    if manifest_path.exists():
        saved = json.loads(manifest_path.read_text(encoding="utf-8"))
        if saved["identities"] != identities:
            raise ValueError("The gold task corpus changed. Continue grading the frozen snapshot or use a new review folder.")
        return saved
    before_by_id = {row["id"]: row for row in before}
    after_by_id = {row["id"]: row for row in after}
    for reviewer, members in tasks.items():
        path = directory / f"{reviewer}.tsv"
        if not path.exists():
            write_tsv(path, TASK_FIELDS, (tsv_row(t, before_by_id, after_by_id) for t in members))
    manifest = {"identity_version": 1, "identities": identities, "seed": seed, "tasks": tasks}
    save_json(manifest_path, manifest)
    return manifest


def parse_pages(value, default):
    if not value.strip():
        return default
    pages = [int(x) for x in value.split(",")]
    if not pages or min(pages) < 1 or pages != sorted(set(pages)):
        raise ValueError("Trang gold phải là danh sách số tăng dần, ví dụ 38,39")
    return pages


def yes_no(value):
    if value not in ("yes", "no"):
        raise ValueError("Điền yes hoặc no ở cột chấm ghép")
    return value == "yes"


def interpret(review, task, before, after, reviewer):
    current = after[task["v2"]]
    old = before.get(task["v1"])
    action = review["quyet_dinh"].strip().lower()
    if not action:
        return None
    if action not in ("accept", "edit", "absent"):
        raise ValueError("quyet_dinh phải là accept, edit hoặc absent")
    gold = None
    if action != "absent":
        if action == "accept":
            if current["level"] != "sentence":
                raise ValueError("Ứng viên cấp đoạn. Hãy dùng edit để chép một cặp cấp câu trong đoạn.")
            han, reading, viet = current["han"], current["phien_am"], current["viet"]
            align = current["align"]
        else:
            han, reading, viet = (norm_viet(review[key]).strip() for key in ("han_gold", "phien_am_gold", "viet_gold"))
            reading = reading.lower()
            align = review["ghep_gold"].strip()
        if not han or not reading or not viet or "〓" in han+reading+viet:
            raise ValueError("Gold cần đủ Hán, âm, Việt đã kiểm tra trên nguồn")
        if not re.fullmatch(r"[12]-[12]", align):
            raise ValueError("ghep_gold phải là 1-1, 1-2, 2-1 hoặc 2-2")
        extra = current["extra"]
        han_pages = parse_pages(review["trang_han_gold"], extra.get("han_pdf_pages", current["pages"]))
        viet_pages = parse_pages(review["trang_viet_gold"], extra.get("viet_pdf_pages", current["pages"]))
        pages = han_pages if "viet_file" in extra else sorted(set(han_pages + viet_pages))
        gold = {**current, "id": task["sample"], "pages": pages, "level": "sentence", "align": align,
                "han": han, "phien_am": reading, "phien_am_goc": None, "viet": viet, "score": 1.0,
                "method": "human_source_review", "flags": [], "annotator": reviewer,
                "extra": {"han_pdf_pages": han_pages, "viet_pdf_pages": viet_pages,
                          "viet_file": extra.get("viet_file", current["file"]),
                          "note": review["ghi_chu"].strip()}}
        validate([{k: v for k, v in gold.items() if k != "annotator"}])
    if action == "absent":
        after_ok = False
    elif action == "accept":
        after_ok = True
    else:
        after_ok = yes_no(review["v2_dung"].strip().lower())
        if after_ok and current["level"] != "sentence":
            raise ValueError("Ứng viên cấp đoạn không được tính là khớp cấp câu")
    if not old or old["level"] != "sentence" or action == "absent":
        before_ok = False
    else:
        explicit = review["v1_dung"].strip().lower()
        if explicit:
            before_ok = yes_no(explicit)
        elif normalized_pair(old["han"], old["viet"]) == normalized_pair(gold["han"], gold["viet"]):
            before_ok = True
        else:
            raise ValueError("Cặp v1 cấp câu khác bản gold. Điền v1_dung=yes/no sau khi kiểm PDF")
    return {"task": task, "gold": gold, "v1": before_ok, "v2": after_ok}


def kappa(a, b):
    if len(a) != len(b) or not a:
        return None
    n = len(a)
    observed = sum(x == y for x, y in zip(a, b, strict=True)) / n
    pa, pb = sum(a)/n, sum(b)/n
    expected = pa*pb + (1-pa)*(1-pb)
    return (observed-expected)/(1-expected) if expected < 1 else None


def same_review(left, right):
    a, b = left["gold"], right["gold"]
    if (a is None) != (b is None) or (left["v1"], left["v2"]) != (right["v1"], right["v2"]):
        return False
    return not a or all(a[k] == b[k] for k in ("han", "phien_am", "viet", "align", "pages"))


def import_reviews(directory, before, after, gold_path):
    manifest = json.loads((directory / "tasks.json").read_text(encoding="utf-8"))
    before = {row["id"]: row for row in before}
    after = {row["id"]: row for row in after}
    reviews = defaultdict(dict)
    counts = {}
    for reviewer, tasks in manifest["tasks"].items():
        expected = {t["sample"]: t for t in tasks}
        completed = set()
        counts[reviewer] = 0
        for row in read_tsv(directory / f"{reviewer}.tsv"):
            sample = row["ma_mau"]
            if sample not in expected or sample in completed:
                raise ValueError(f"{reviewer}: mẫu thừa hoặc trùng {sample}")
            completed.add(sample)
            try:
                result = interpret(row, expected[sample], before, after, reviewer)
            except ValueError as exc:
                raise ValueError(f"{reviewer} / {sample}: {exc}") from exc
            if result:
                reviews[sample][reviewer] = result
                counts[reviewer] += result["gold"] is not None
    decisions_path = directory / "reconcile.tsv"
    decisions = {r["ma_mau"]: r for r in read_tsv(decisions_path)} if decisions_path.exists() else {}
    pending, reconcile, accepted, gold = [], [], [], []
    a_labels, b_labels = [], []
    for sample, values in reviews.items():
        chosen = next(iter(values.values()))
        shared = chosen["task"]["stratum"] == "chung"
        if shared and not set(REVIEWERS).issubset(values):
            continue
        if shared:
            a, b = (values[person] for person in REVIEWERS)
            a_labels.append(a["v2"])
            b_labels.append(b["v2"])
            if not same_review(a, b):
                decision = decisions.get(sample, {})
                choice = decision.get("chon", "").strip()
                if choice and choice not in REVIEWERS:
                    raise ValueError(f"Invalid adjudicator choice for {sample}: {choice}")
                reconcile.append({"ma_mau": sample, "sach": after[chosen["task"]["v2"]]["book"],
                                  "nam": json.dumps(a["gold"], ensure_ascii=False),
                                  "tri": json.dumps(b["gold"], ensure_ascii=False),
                                  "chon": choice, "ghi_chu": decision.get("ghi_chu", "")})
                if not choice:
                    pending.append(sample)
                    continue
                chosen = values[choice]
        if chosen["gold"]:
            row = chosen["gold"]
            row["extra"]["reviewers"] = list(values)
            gold.append(row)
        accepted.append(chosen)
    if reconcile:
        write_tsv(decisions_path, RECONCILE_FIELDS, reconcile)
    # Empty templates must never overwrite an independently supplied gold set.
    if gold:
        previous = read_jsonl(gold_path) if gold_path.is_file() else []
        if any(row.get("method") != "human_source_review" for row in previous):
            raise ValueError("Existing gold has another origin; choose a separate --gold path")
        atomic_jsonl(gold_path, gold)
    return accepted, {"per_annotator": counts, "shared_reviews": len(a_labels), "cohen_kappa": kappa(a_labels, b_labels),
                      "shared_disputes_pending": pending, "gold_pairs": len(gold)}


def review_metrics(reviews, before, after):
    versions = {"v1": {r["id"]: r for r in before}, "v2": {r["id"]: r for r in after}}
    search = defaultdict(list)
    for version, rows in versions.items():
        for row in rows.values():
            if row["level"] != "sentence":
                continue
            for origin in [row, *row["extra"].get("other_occurrences", [])]:
                key = (version, origin["book"], origin["file"], row["viet_type"],
                       *normalized_pair(row["han"], row["viet"]))
                search[key].append(set(origin["pages"]))
    totals = {}
    for scope in ("main", "extension"):
        selected = [r for r in reviews if versions["v2"][r["task"]["v2"]]["file"].startswith(
            "chinh/" if scope == "main" else "mo_rong/")]
        for version, rows in versions.items():
            if scope == "extension" and version == "v1":
                continue
            checked, matched = set(), set()
            gold = 0
            for review in selected:
                candidate_id = review["task"][version]
                candidate = rows.get(candidate_id)
                gold += review["gold"] is not None
                if candidate and candidate["level"] == "sentence":
                    checked.add(candidate_id)
                    if review[version]:
                        matched.add(candidate_id)
            found = 0
            for review in selected:
                target = review["gold"]
                if not target:
                    continue
                key = (version, target["book"], target["file"], target["viet_type"],
                       *normalized_pair(target["han"], target["viet"]))
                matching = any(set(target["pages"]) & pages for pages in search[key])
                found += review[version] or matching
            totals[scope, version] = {"correct_predictions": len(matched), "reviewed_predictions": len(checked),
                                      "gold_found": found, "gold_pairs": gold,
                                      "precision": len(matched)/len(checked) if checked else None,
                                      "recall": found/gold if gold else None}
    return totals
