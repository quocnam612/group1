"""Keep source occurrences when deduplicating, and count Han coverage by occurrence."""
from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy

from .normalize import han_len, is_han, norm_viet


def han_key(text):
    return "".join(c for c in text if is_han(c))


def stats(rows):
    counts = defaultdict(Counter)
    for row in rows:
        count = counts[row["book"]]
        count["pairs"] += 1
        count["sentence"] += row["level"] == "sentence"
        for flag in ("reading_mismatch", "han_only", "viet_only", "length_ratio"):
            count[flag] += flag in row["flags"]
        count["missing_reading_pairs"] += "〓" in row["phien_am"]
        if row["viet_type"] != "dich_sat":
            continue
        n = han_len(row["han"])
        count["han"] += n
        count["han_in_sentence"] += n if row["level"] == "sentence" else 0
        count["han_paired"] += n if row["viet"] else 0
    return {book: dict(count) for book, count in counts.items()}


def deduplicate(rows):
    """Only collapse identical pairs of the same translation kind and reading."""
    result = []
    seen = {}
    removed = Counter()
    for row in rows:
        row = deepcopy(row)
        row["flags"] = [f for f in row["flags"] if f != "duplicate"]
        row["extra"].pop("duplicate_of", None)
        h = han_key(row["han"])
        v = norm_viet(row["viet"])
        key = h, row["phien_am"], v, row["viet_type"]
        if len(h) >= 4 and v and "〓" not in h + row["phien_am"] + v and key in seen:
            first = seen[key]
            first["extra"].setdefault("other_occurrences", []).append({
                "id": row["id"], "book": row["book"], "file": row["file"], "pages": row["pages"],
                "han_as_printed": row["han"], "phien_am_goc": row["phien_am_goc"],
                "level": row["level"], "align": row["align"], "flags": row["flags"], "extra": row["extra"],
            })
            removed[row["book"]] += 1
        else:
            if len(h) >= 4 and v and "〓" not in h + row["phien_am"] + v:
                seen[key] = row
            result.append(row)
    return result, dict(removed)


def restore_repeated_readings(rows):
    # Use observed readings from separate stanzas of the same work. Keep
    # uncertain source occurrences flagged for review.
    evidence = defaultdict(lambda: defaultdict(set))
    for row in rows:
        if "reading_mismatch" in row["flags"] or "〓" in row["phien_am"] or not row["han"]:
            continue
        key = row["book"], han_key(row["han"])
        evidence[key][row["phien_am"]].add(row["extra"].get("segment", row["id"]))
    changed = 0
    for row in rows:
        if row["book"] != "Kinh Thi (Quyển I)" or "〓" not in row["phien_am"] or not row["han"]:
            continue
        alternatives = evidence[row["book"], han_key(row["han"])]
        if len(alternatives) != 1:
            continue
        reading, segments = next(iter(alternatives.items()))
        if len(segments) < 2 or len(reading.split()) != han_len(row["han"]):
            continue
        old, new = row["phien_am"].split(), reading.split()
        if any(a != "〓" and a != b for a, b in zip(old, new, strict=True)):
            continue
        row["extra"]["reading_recovery"] = {"from_segments": sorted(segments), "previous": row["phien_am"]}
        row["phien_am"] = reading
        row["flags"] = sorted(set(row["flags"]) | {"reading_recovered_needs_review"})
        changed += 1
    return changed


def apply_patches(rows, path):
    from .gold_review import read_tsv
    if not path.exists():
        return 0
    by_id = {r["id"]: r for r in rows}
    count = 0
    for patch in read_tsv(path):
        field = patch["field"].strip()
        if field not in {"han", "viet", "phien_am"}:
            raise ValueError(f"Unsupported corpus patch field: {field}")
        row = by_id[patch["id"]]
        before, after = patch["before"], patch["after"]
        if not isinstance(before, str) or not isinstance(after, str) or row[field] != before or not patch["note"].strip():
            raise ValueError(f"Corpus patch source mismatch or missing evidence: {patch['id']}")
        row["extra"].setdefault("source_patches", []).append(
            {"field": field, "before": before, "note": patch["note"], "reviewer": patch["reviewer"]})
        row[field] = after
        count += 1
    return count


def flag_confirmed_source_errors(rows, path):
    from .gold_review import read_tsv
    observations = defaultdict(list)
    for item in read_tsv(path):
        if item["layer"] == "phien_am" and ":" in item["original"]:
            char, reading = item["original"].split(":", 1)
            observations[item["file"], int(item["page"])].append((char.strip(), reading.strip().lower()))
    for row in rows:
        found = [(char, reading) for page in row["pages"] for char, reading in observations[row["file"], page]]
        if not found:
            continue
        readings = set(zip(han_key(row["han"]), row["phien_am"].split(), strict=True))
        if any(entry in readings for entry in found):
            row["flags"] = sorted(set(row["flags"]) | {"odd_reading"})
