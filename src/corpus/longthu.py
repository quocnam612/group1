"""Extract Long Thư's two editions and align volumes, headings, then sentences."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher
import importlib.metadata
import json
from pathlib import Path
import re
from statistics import median_low
import unicodedata

from pages import save_json
from .anchors import ngrams, words
from .longthu_ocr import digest
from .normalize import han_body, han_len, is_han, is_han_punct, norm_viet
from .segments import Segment, Unit, split_han_units, viet_units

CID = re.compile(r"^\(cid:(\d+)\)$")
AUTHOR = re.compile(r"^宋國學進士王日休[譔撰]$")
VOLUME = re.compile(r"^龍舒淨土文卷第?[一二三四五六七八九十]+終?$")
VI_SECTION = re.compile(r"^\s*(\d{1,2})\s*[.)]\s*(.+)")
VI_END = re.compile(r"\bhe+t\s+quy[ef]n\b")
HAN_ORDINALS = {word: n for n, word in enumerate(
    [*"一二三四五六七八九十", *("十" + digit for digit in "一二三四五六七八九")], 1)}
READING_WORD = re.compile(r"[^\W\d_]+")
VI_BOUNDARY = re.compile(r'([.!?;,:…]+)[”’"»\])]*(?=\s|$)')


def folded(text):
    simple = unicodedata.normalize("NFD", text.casefold().replace("đ", "d"))
    return " ".join(re.findall(r"[a-z0-9]+", "".join(c for c in simple if not unicodedata.combining(c))))


def heading(text):
    letters = [c for c in text if c.isalpha()]
    return len(letters) >= 3 and sum(c.isupper() for c in letters) / len(letters) >= .87


def cid_map(path):
    from pdfminer.cmapdb import CMapParser, FileUnicodeMap
    cmap = FileUnicodeMap()
    with Path(path).open("rb") as stream:
        CMapParser(cmap, stream).run()
    return cmap.cid2unichr


def decode_char(char, mapping):
    match = CID.fullmatch(char["text"])
    if match:
        # The embedded CID fonts use CIDSystemInfo Adobe/Japan1.
        if "Hiragino" in char["fontname"]:
            return mapping.get(int(match[1]), "〓")
        return "〓"
    return char["text"]


def unique_glyphs(chars):
    # A PDF glyph can decode to two codepoints or to a (cid:...) string.
    # pdfplumber's line character map lists that same glyph per codepoint.
    by_box = {(c["x0"], c["x1"], c["top"], c["bottom"], c["fontname"], c["text"]): c for c in chars}
    return sorted(by_box.values(), key=lambda c: c["x0"])


def han_line_chars(chars, mapping):
    return han_body("".join(decode_char(c, mapping) for c in unique_glyphs(chars)))


def extract_han(pdf_path, cmap_path, checkpoint):
    import pdfplumber
    signature = {"pdf_sha256": digest(pdf_path), "cmap_sha256": digest(cmap_path),
                 "pdfplumber": importlib.metadata.version("pdfplumber"), "rules": 3}
    if checkpoint.exists():
        cache = json.loads(checkpoint.read_text(encoding="utf-8"))
        if cache["settings"] == signature:
            return cache
    mapping = cid_map(cmap_path)
    records = []
    counts = Counter()
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            extracted = page.dedupe_chars(tolerance=.2).extract_text_lines(y_tolerance=4, return_chars=True)
            han_lines, latin_lines = [], []
            for row in extracted:
                content = row["text"]
                chars = unique_glyphs(row["chars"])
                row["chars"] = chars
                tokens = "".join(decode_char(c, mapping) for c in chars)
                has_han = han_len(tokens)
                latin = sum(c.isascii() and c.isalpha() for c in tokens)
                if has_han and has_han >= latin:
                    han_lines.append(row)
                elif content.strip("_ ").strip():
                    latin_lines.append({"text": norm_viet(content), "top": row["top"],
                                        "layer": "phien_am", "heading": heading(content)})
            # Some uncommon glyphs were inserted on a different baseline.
            # Reattach one-glyph fragments only where an actual slot is empty.
            removed = set()
            for index, row in enumerate(han_lines):
                if han_len(han_line_chars(row["chars"], mapping)) != 1:
                    continue
                sign = next((c for c in row["chars"] if han_len(decode_char(c, mapping))), None)
                if sign is None:
                    continue
                center = (sign["x0"] + sign["x1"]) / 2
                candidates = []
                for other in han_lines:
                    if abs(other["top"] - row["top"]) > 10 or len(other["chars"]) < 8:
                        continue
                    if not other["x0"] - 21 <= center <= other["x1"] + 14:
                        continue
                    if any(abs((c["x0"] + c["x1"]) / 2 - center) < 9
                           for c in other["chars"] if han_len(decode_char(c, mapping))):
                        continue
                    candidates.append(other)
                if len(candidates) == 1:
                    candidates[0]["chars"].append(sign)
                    removed.add(index)
                    counts["reattached_glyphs"] += 1
            lines = list(latin_lines)
            for index, row in enumerate(han_lines):
                if index in removed:
                    continue
                string = han_line_chars(row["chars"], mapping)
                if not han_len(string):
                    continue
                for char in row["chars"]:
                    if CID.fullmatch(char["text"]):
                        counts["unmapped_cid" if decode_char(char, mapping) == "〓" else "mapped_cid"] += 1
                is_title = han_len(string) <= 30 and any(
                    "W6" in c["fontname"] or "Semibold" in c["fontname"] for c in row["chars"]
                )
                lines.append({"text": string, "top": row["top"], "layer": "han",
                              "heading": is_title, "x0": round(row["x0"], 2)})
            lines.sort(key=lambda r: r["top"])
            records.append({"page": page.page_number, "lines": lines})
            page.close()
    result = {"settings": signature, "counts": dict(counts), "pages": records}
    save_json(checkpoint, result)
    return result


@dataclass
class Section:
    number: int | None
    heading: str = ""
    han: list = field(default_factory=list)
    viet: list = field(default_factory=list)
    viet_pages: list = field(default_factory=list)
    flags: list = field(default_factory=list)
    reading_title: str = ""
    viet_layout: list = field(default_factory=list)


def volume_for(page, starts):
    return sum(page >= start for start in starts)


def build_han_sections(records, options, *, reading_boundaries=False):
    volumes = defaultdict(list)
    raw_blocks = []
    starts = options["han_volume_starts"]
    section = None
    block = None
    last_volume = None
    for record in records:
        page = record["page"]
        if page in options["han_excluded_pages"]:
            continue
        volume = volume_for(page, starts)
        if volume != last_volume:
            section = Section(None)
            volumes[volume].append(section)
            block = None
        last_volume = volume
        for line in record["lines"]:
            text = line["text"]
            if line["layer"] == "han":
                if VOLUME.fullmatch(text) or AUTHOR.fullmatch(text):
                    continue
                # A stray bold glyph can make a body line look like a title.
                # Chapter headings in this edition have no sentence punctuation.
                if line["heading"] and not (
                        reading_boundaries and any(c in text for c in "。！？；，")):
                    if reading_boundaries and block is None and han_len(text) == 1 and han_len(section.heading) >= 2:
                        section.heading += text
                        continue
                    section = Section(len(volumes[volume]), text)
                    volumes[volume].append(section)
                    block = None
                    continue
                if block is None or block["reading"]:
                    block = {"section": section, "han": [], "pages": [], "reading": [],
                             "reading_text": [], "reading_pages": []}
                    raw_blocks.append(block)
                block["han"].append(text)
                block["pages"].append(page)
            elif volume != 0 or not text.startswith("Hình ảnh"):
                if heading(text) and any(key in folded(text) for key in (
                        "long thu tinh do van quyen", "tong quoc hoc tien si", "long thu tinh do van muc luc")):
                    continue
                if heading(text) and section.heading and not section.reading_title and (block is None or not block["reading"]):
                    section.reading_title = text
                    section.heading += " " + text
                    continue
                if block is None:
                    continue
                tokens = words(text)
                block["reading"].extend(tokens)
                block["reading_text"].append(text)
                block["reading_pages"].extend([page] * len(tokens))
    return volumes, raw_blocks


def project_readings(chars, readings, known):
    """Map Han characters to printed token indices, leaving uncertain gaps."""
    if len(chars) == len(readings):
        return list(range(len(readings)))
    if not readings:
        return [None] * len(chars)
    expected = [known.get(c, "") for c in chars]
    matcher = SequenceMatcher(None, expected, readings, autojunk=False)
    projected = [None] * len(chars)
    for tag, i, end, j, right in matcher.get_opcodes():
        if tag == "equal" or tag == "replace" and end-i == right-j:
            projected[i:end] = range(j, right)
    return projected


def reading_clauses(block, indices):
    """Project the printed reading's punctuation onto source character offsets."""
    han = "".join(block["han"])
    locations = [i for i, char in enumerate(han) if is_han(char)]
    if not locations:
        return []
    pages = [p for line, p in zip(block["han"], block["pages"], strict=True) for _ in line]
    raw = " ".join(block["reading_text"])
    tokens = list(READING_WORD.finditer(raw))
    source_ends = [t.start() for t in tokens[1:]] + [len(raw)] if tokens else []
    readings = block["reading"]
    bounds = []
    previous = 0
    for offset, (left, right) in enumerate(zip(indices, indices[1:]), 1):
        # Adjacent mapped syllables give an exact location for the printed
        # reading separator even when other positions in the block are missing.
        original = han[locations[offset-1]+1:locations[offset]]
        if left is not None and right == left + 1:
            between = raw[tokens[left].end():tokens[right].start()]
        else:
            between = original
        hard = any(c in between for c in ".?!。？！…")
        if hard or any(c in between for c in ",;:，、；：") or any(c in original for c in "。！？；，"):
            bounds.append((offset, hard))
    bounds.append((len(locations), True))
    units = []
    for end, hard in bounds:
        start_char = locations[previous] if previous else 0
        end_char = locations[end] if end < len(locations) else len(han)
        ids = indices[previous:end]
        projected = [readings[i] if i is not None else "〓" for i in ids]
        printed = " ".join(raw[tokens[i].start():source_ends[i]].strip() if i is not None else "〓" for i in ids)
        reading_pages = sorted({block["reading_pages"][i] for i in ids if i is not None})
        flags = ["reading_mismatch"] if "〓" in projected else []
        units.append(Unit(han[start_char:end_char], projected, norm_viet(printed),
                          sorted(set(pages[start_char:end_char])), flags,
                          sentence_end=hard, reading_pages=reading_pages))
        previous = end
    return units


def populate_han(volumes, blocks, known=None, *, reading_boundaries=False):
    evidence = defaultdict(Counter)
    for block in blocks:
        chars = [c for row in block["han"] for c in row if is_han(c)]
        if len(chars) == len(block["reading"]):
            for c, reading in zip(chars, block["reading"], strict=True):
                evidence[c][reading] += 1
    lexicon = dict(known or {})
    lexicon.update({c: counts.most_common(1)[0][0] for c, counts in evidence.items()})
    populated = 0
    for block in blocks:
        chars = [c for row in block["han"] for c in row if is_han(c)]
        readings = block["reading"]
        uncertain = len(chars) != len(readings)
        raw_reading = " ".join(block["reading_text"])
        printed_tokens = re.findall(r"[^\W\d_]+", raw_reading)
        indices = project_readings(chars, readings, lexicon)
        if reading_boundaries:
            block["section"].han.extend(reading_clauses(block, indices))
            populated += sum(i is not None for i in indices)
            continue
        projected = [readings[i] if i is not None else "〓" for i in indices]
        original_tokens = [printed_tokens[i] if i is not None else "〓" for i in indices]
        index = 0
        units = []
        for text, page in zip(block["han"], block["pages"], strict=True):
            count = han_len(text)
            tokens = projected[index:index+count]
            flags = ["reading_mismatch"] if "〓" in tokens else []
            original = " ".join(original_tokens[index:index+count])
            units.append(Unit(text, tokens, original, [page], flags))
            index += count
        # This printed edition uses 。 for many short Han clauses. When it
        # has exactly one reading per character, use the printed phonetic
        # sentence boundaries while preserving the original Han punctuation.
        breaks = []
        if not uncertain:
            offset = 0
            for phrase in re.split(r'(?<=[.!?])\s+(?=[“"(]?[A-ZÀ-Ỹ0-9])', raw_reading):
                offset += len(words(phrase))
                if len(chars)-offset >= 3 and offset >= 3:
                    breaks.append(offset)
        block["section"].han.extend(split_han_units(units, False, breaks=sorted(set(breaks)) or None))
        populated += sum(r != "〓" for r in projected)
    return populated


def build_viet_sections(records, options, *, edition_boundaries=False):
    volumes = defaultdict(list)
    current = Section(None)
    last_volume = None

    def ends_volume(text):
        return edition_boundaries and heading(text) and VI_END.search(folded(text))

    def consume(lines, page, volume, current):
        heading_lines = 0
        for line in lines:
            text = line["text"]
            folded_text = folded(text)
            if not folded_text or text.startswith("---") or ends_volume(text):
                continue
            if re.match(r"^(?:[ivxhl]+ )?quy\w+ ", folded_text) and heading(text):
                heading_lines = 2
                continue
            if heading_lines and (heading(text) or re.search(r"v[uơ]ơng|soạn", text, re.IGNORECASE)):
                heading_lines -= 1
                continue
            heading_lines = 0
            match = VI_SECTION.match(text)
            if match and heading(match[2]):
                current = Section(int(match[1]), match[2])
                volumes[volume].append(current)
                continue
            if heading(text) and (folded_text.startswith("loi bat ") or folded_text.startswith("loi mong ky ")):
                current = Section(None, text)
                volumes[volume].append(current)
                continue
            if heading(text) and current.heading and not current.viet:
                current.heading += " " + text
                continue
            current.viet.append(text)
            current.viet_pages.append(page)
            current.viet_layout.append(line)
            if line["confidence"] is not None and line["confidence"] < 60:
                current.flags.append("ocr_low_conf")
        return current

    for record in records:
        page = record["page"]
        if page < options["viet_first_preface"]:
            continue
        volume = volume_for(page, options["viet_volume_starts"])
        lines = record["lines"]
        if volume != last_volume:
            # A volume change can occur halfway through a PDF page.
            markers = [i for i, line in enumerate(lines) if ends_volume(line["text"])]
            if last_volume is not None and volume == 1 and not markers:
                markers = [i-1 for i, line in enumerate(lines)
                           if re.match(r"^quyen 1\b", folded(line["text"]))]
            if last_volume is not None and markers:
                consume(lines[:markers[0]], page, last_volume, current)
                lines = lines[markers[0]+1:]
            current = Section(None)
            volumes[volume].append(current)
            last_volume = volume
        current = consume(lines, page, volume, current)
    return volumes


def heading_similarity(left, right):
    left = folded(left).replace("sinh", "sanh").replace("nhat", "nhut")
    right = folded(right).replace("sinh", "sanh").replace("nhat", "nhut")
    a, b = left.split(), right.split()
    if not a or not b:
        return 0.
    overlap = len(ngrams(a) & ngrams(b))
    ratio = SequenceMatcher(None, a, b, autojunk=False).ratio()
    return max(ratio, min(.82, overlap * .16)) if overlap else ratio * .72


def section_anchors(han, viet, volume, *, printed_ordinals=False):
    """Find monotone matching headings within one volume."""
    n, m = len(han), len(viet)
    dp = [[0.] * (m+1) for _ in range(n+1)]
    back = {}
    # For numbered volumes the editions print the same ordinal. For named
    # chapters require either title words or a verified uniform count.
    numbered = (1 <= volume <= 10 and n == m and n >= 2
                and [s.number for s in viet[1:]] == list(range(1, m)))
    for i, h in enumerate(han, 1):
        ordinal = re.search(r"([一二三四五六七八九十]+)(?: |$)", h.heading) if printed_ordinals and 1 <= volume <= 4 else None
        printed = HAN_ORDINALS.get(ordinal[1]) if ordinal else None
        for j, v in enumerate(viet, 1):
            if dp[i-1][j] >= dp[i][j-1]:
                dp[i][j], back[i, j] = dp[i-1][j], (i-1, j)
            else:
                dp[i][j], back[i, j] = dp[i][j-1], (i, j-1)
            sim = heading_similarity(h.heading, v.heading)
            if printed and v.number:
                sim = max(.9, sim) if printed == v.number else 0.
            elif numbered and h.number == v.number and h.number is not None:
                sim = max(.75, sim)
            if sim >= .47 and h.heading and v.heading and dp[i-1][j-1] + sim > dp[i][j]:
                dp[i][j], back[i, j] = dp[i-1][j-1] + sim, (i-1, j-1)
    anchors = []
    i, j = n, m
    while i and j:
        previous = back[i, j]
        if previous == (i-1, j-1):
            anchors.append((i-1, j-1))
        i, j = previous
    return list(reversed(anchors))


def vietnamese_clauses(lines, pages, layout=None):
    """Keep original Vietnamese separators and page spans on each clause."""
    chunks, page_by_char, forced = [], [], {}
    margin = median_low([line["left"] for line in layout]) if layout else None
    previous = None
    for i, (text, page) in enumerate(zip(lines, pages, strict=True)):
        text = norm_viet(text)
        if not text:
            continue
        if layout and previous is not None:
            last_page, last_line = previous
            line = layout[i]
            new_paragraph = (page == last_page and line["paragraph"] is not None
                             and last_line["paragraph"] is not None and line["paragraph"] != last_line["paragraph"])
            centered = min(line["left"], last_line["left"]) > 2.5 * max(margin, 1)
            if new_paragraph or centered:
                forced[len(page_by_char)] = True
        if layout:
            previous = (page, layout[i])
        prefix = " " if chunks and not chunks[-1].endswith("-") else ""
        chunks.append(prefix + text)
        page_by_char.extend([page] * len(chunks[-1]))
    text = "".join(chunks)
    parts, origins, ends = [], [], []
    start = 0
    boundaries = {hit.end(): any(c in hit[1] for c in ".?!…") for hit in VI_BOUNDARY.finditer(text)}
    boundaries.update(forced)
    boundaries[len(text)] = True
    for stop, hard in sorted(boundaries.items()):
        clause = norm_viet(text[start:stop])
        # Keep printed item numbers and other punctuation-only prefixes.
        if not READING_WORD.search(clause):
            continue
        first = start
        while text[first].isspace():
            first += 1
        parts.append(clause)
        origins.append(sorted(set(page_by_char[first:stop])))
        ends.append(hard)
        start = stop
    if parts and start < len(text):
        parts[-1] = norm_viet(parts[-1] + text[start:])
        origins[-1] = sorted(set(origins[-1]) | set(page_by_char[start:]))
    elif text and not parts:
        return [text], [sorted(set(page_by_char))], [True]
    if ends:
        ends[-1] = True
    return parts, origins, ends


def make_segments(han, viet, options, *, reading_boundaries=False):
    segments, counts = [], {}
    for volume in sorted(set(han) | set(viet)):
        h, v = han[volume], viet[volume]
        anchors = section_anchors(h, v, volume, printed_ordinals=reading_boundaries)
        counts[str(volume)] = {"han_sections": len(h), "viet_sections": len(v), "heading_anchors": len(anchors)}
        # Each accepted anchor starts a new block. Earlier portions of
        # introductions without common headings stay available as one-sided rows.
        bounds = [(0, 0), *anchors, (len(h), len(v))]
        bounds = list(dict.fromkeys(bounds))
        for index, ((i, j), (ni, nj)) in enumerate(zip(bounds, bounds[1:])):
            hu = [unit for section in h[i:ni] for unit in section.han]
            vlines = [line for section in v[j:nj] for line in section.viet]
            vp = [p for section in v[j:nj] for p in section.viet_pages]
            if reading_boundaries:
                layout = [line for section in v[j:nj] for line in section.viet_layout]
                vu, origins, ends = vietnamese_clauses(vlines, vp, layout)
            else:
                vu, origins = viet_units(vlines, False, vp)
                ends = []
            pages = sorted({p for u in hu for p in u.pages})
            flags = sorted({f for s in v[j:nj] for f in s.flags})
            if hu and vu:
                flags.append("cross_edition_alignment")
            if volume in (0, 11) and (i, j) not in anchors and hu and vu:
                flags.append("edition_unmatched")
                groups = [(hu, [], [], []), ([], vu, origins, ends)]
            else:
                groups = [(hu, vu, origins, ends)]
                if (i, j) not in anchors and hu and vu:
                    flags.append("heading_unverified")
            for side, (units, phrases, origin, sentence_ends) in enumerate(groups):
                if not units and not phrases:
                    continue
                fallback = pages or [options["han_volume_starts"][min(max(volume-1, 0), 9)]]
                segments.append(Segment(f"long-thu-{volume:02}-{index:03}-{side}", units, phrases,
                                        fallback, flags=flags.copy(), viet_pages=origin, viet_sentence_ends=sentence_ends,
                                        metadata={"volume": volume,
                                                  "section_han": h[i].heading if i < ni else "",
                                                  "section_viet": v[j].heading if j < nj else ""}))
    return segments, counts
