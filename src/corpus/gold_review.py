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
DECISION_SOURCE = "nguon_quyet_dinh"
AUTO_DECISION = "tu_dong"
CONFIRMED_DECISION = "tri_xac_nhan"
EDIT_FIELDS = ("quyet_dinh", "v2_dung", "han_gold", "phien_am_gold", "viet_gold",
               "ghep_gold", "v1_dung", "trang_han_gold", "trang_viet_gold", "ghi_chu")
TASK_FIELDS = ("sach", "trang_pdf", "phan", "loai_dich", "cap_v2", "han_v2", "phien_am_v2",
               "viet_v2", *EDIT_FIELDS, "ma_mau")
BASELINE_FIELDS = ("ma_mau", "sach", "trang_pdf", "loai_dich", "han_v1", "viet_v1", "khac_v2")
RECONCILE_FIELDS = ("ma_mau", "sach", "nam", "tri", "chon", "ghi_chu")
VIET_TYPES = {"dich_sat", "dich_tho", "dien_ca", "nghia_tung_chu"}


def snapshot_path(cached, packaged):
    return packaged if not cached.is_file() and packaged.is_file() else cached


def tri_draft_path(directory):
    renamed = directory / "TRI.tsv"
    return renamed if renamed.is_file() else directory / "tri_draft.tsv"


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


def exact_long_thu_matches(rows, gold):
    """Count known sentence pairs recovered at the two source locations."""
    book = "Long Thư Tịnh Độ Văn"
    by_text = defaultdict(list)
    for row in rows:
        occurrences = [row, *row["extra"].get("other_occurrences", [])]
        for occurrence in occurrences:
            if occurrence["book"] != book or occurrence["level"] != "sentence":
                continue
            source = occurrence["extra"]
            han = occurrence.get("han_as_printed", row["han"])
            key = (occurrence["file"], source["viet_file"], normalized_pair(han, row["viet"]))
            by_text[key].append((set(source["han_pdf_pages"]), set(source["viet_pdf_pages"])))
    matched = []
    total = 0
    for ref in gold:
        if ref["book"] != book or ref["level"] != "sentence":
            continue
        total += 1
        source = ref["extra"]
        hp, vp = set(source["han_pdf_pages"]), set(source["viet_pdf_pages"])
        key = (ref["file"], source["viet_file"], normalized_pair(ref["han"], ref["viet"]))
        if any(hp & h and vp & v for h, v in by_text[key]):
            matched.append(ref["id"])
    return {"matches": len(matched), "gold_pairs": total, "matched_ids": matched}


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


def pdf_pages(row):
    extra = row["extra"]
    return extra.get("han_pdf_pages", row["pages"]), extra.get("viet_pdf_pages", row["pages"])


def pdf_page_label(row):
    han, viet = pdf_pages(row)
    if han == viet and row["file"] == row["extra"].get("viet_file", row["file"]):
        return page_list(han)
    return f"Hán {page_list(han) or '—'} | Việt {page_list(viet) or '—'}"


def tsv_row(task, after):
    current = after[task["v2"]]
    return {"ma_mau": task["sample"], "phan": task["stratum"], "sach": current["book"],
            "trang_pdf": pdf_page_label(current), "loai_dich": current["viet_type"],
            "cap_v2": current["level"], "han_v2": current["han"],
            "phien_am_v2": current["phien_am"], "viet_v2": current["viet"]}


def write_review_sheets(directory, tasks, before, after):
    book_order = {book: i for i, book in enumerate(SLUGS)}

    def order(task):
        row = after[task["v2"]]
        han, _ = pdf_pages(row)
        return task["stratum"] == "du_phong", book_order[row["book"]], han, task["sample"]

    for reviewer, members in tasks.items():
        path = directory / f"{reviewer}.tsv"
        if not path.exists():
            write_tsv(path, TASK_FIELDS, (tsv_row(task, after) for task in sorted(members, key=order)))

    reference = directory / "tham_chieu_v1.tsv"
    if not reference.exists():
        rows = {}
        for members in tasks.values():
            for task in members:
                old = before.get(task["v1"])
                if old and old["level"] == "sentence":
                    current = after[task["v2"]]
                    different = normalized_pair(old["han"], old["viet"]) != normalized_pair(
                        current["han"], current["viet"])
                    rows[task["sample"]] = {"ma_mau": task["sample"], "sach": old["book"],
                                            "trang_pdf": pdf_page_label(old), "loai_dich": old["viet_type"],
                                            "han_v1": old["han"], "viet_v1": old["viet"],
                                            "khac_v2": "yes" if different else ""}
        write_tsv(reference, BASELINE_FIELDS, (rows[sample] for sample in sorted(rows)))


def prepare(before, after, directory, midpoints, seed, identities):
    manifest_path = directory / "tasks.json"
    existing = manifest_path.exists()
    if existing:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest["identities"] != identities:
            raise ValueError("The gold task corpus changed. Continue grading the frozen snapshot or use a new review folder.")
    else:
        manifest = {"identity_version": 1, "identities": identities, "seed": seed,
                    "tasks": choices(before, after, midpoints, seed)}
    before_by_id = {row["id"]: row for row in before}
    after_by_id = {row["id"]: row for row in after}
    write_review_sheets(directory, manifest["tasks"], before_by_id, after_by_id)
    if not existing:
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
        viet_type = current["viet_type"]
        if action == "accept":
            if current["level"] != "sentence":
                raise ValueError("Ứng viên cấp đoạn. Hãy dùng edit để chép một cặp cấp câu trong đoạn.")
            han, reading, viet = current["han"], current["phien_am"], current["viet"]
            align = current["align"]
        else:
            han, reading, viet = (norm_viet(review[key]).strip() for key in ("han_gold", "phien_am_gold", "viet_gold"))
            reading = reading.lower()
            align = review["ghep_gold"].strip()
            viet_type = (review.get("loai_dich") or "").strip() or viet_type
            if viet_type not in VIET_TYPES:
                raise ValueError("loai_dich phải là dich_sat, dich_tho, dien_ca hoặc nghia_tung_chu")
        if not han or not reading or not viet or "〓" in han+reading+viet:
            raise ValueError("Gold cần đủ Hán, âm, Việt đã kiểm tra trên nguồn")
        if not re.fullmatch(r"[12]-[12]", align):
            raise ValueError("ghep_gold phải là 1-1, 1-2, 2-1 hoặc 2-2")
        extra = current["extra"]
        source_han_pages, source_viet_pages = pdf_pages(current)
        han_pages = parse_pages(review["trang_han_gold"], source_han_pages)
        viet_pages = parse_pages(review["trang_viet_gold"], source_viet_pages)
        pages = han_pages if "viet_file" in extra else sorted(set(han_pages + viet_pages))
        gold = {**current, "id": task["sample"], "pages": pages, "level": "sentence", "align": align,
                "han": han, "phien_am": reading, "phien_am_goc": None, "viet": viet, "viet_type": viet_type, "score": 1.0,
                "method": "human_source_review", "flags": [], "annotator": reviewer,
                "extra": {"han_pdf_pages": han_pages, "viet_pdf_pages": viet_pages,
                          "viet_file": extra.get("viet_file", current["file"]),
                          "note": review["ghi_chu"].strip()}}
        if review.get(DECISION_SOURCE) == CONFIRMED_DECISION:
            gold["extra"]["decision_source"] = CONFIRMED_DECISION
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
    return not a or all(a[k] == b[k] for k in ("han", "phien_am", "viet", "viet_type", "align", "pages"))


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
            annotator = (row.get("annotator") or "").strip()
            if row["quyet_dinh"].strip() and annotator and annotator != reviewer:
                raise ValueError(f"Mẫu {sample} trong phiếu {reviewer} mang nhãn người gán {annotator}.")
            if (row.get(DECISION_SOURCE) or "").strip() == AUTO_DECISION:
                continue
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
    scopes = {"main": ("chinh/",), "extension": ("mo_rong/",), "all": ("chinh/", "mo_rong/")}
    for scope, source_dirs in scopes.items():
        selected = [r for r in reviews if versions["v2"][r["task"]["v2"]]["file"].startswith(source_dirs)]
        for version, rows in versions.items():
            if scope != "main" and version == "v1":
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
