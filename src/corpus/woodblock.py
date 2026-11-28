"""Evaluate printed vertical Han against the corresponding horizontal edition."""
from __future__ import annotations

from argparse import Namespace
from collections import Counter, defaultdict
import json
from pathlib import Path
import subprocess

from ocr import MODEL_REVISIONS, MODELS, paddle_han_line_runner, vlm_runner
from ocr_vote import edit_distance, vote_text
from pages import save_json
from .longthu_ocr import Tesseract, digest
from .normalize import is_han, norm_han

ENGINES = ("tesseract", "paddleocr", "got-ocr2")


def han_only(text):
    return "".join(c for c in norm_han(text) if is_han(c) and c != "〓")


def columns(image):
    import numpy as np
    ink = np.asarray(image) < 160
    height, width = ink.shape
    top, bottom = int(.055*height), int(.97*height)
    projection = ink[top:bottom].sum(axis=0)
    positions = np.flatnonzero(projection > max(14, int(projection.max()*.09)))
    ranges = []
    for x in positions:
        x = int(x)
        if not ranges or x-ranges[-1][1] > 8:
            ranges.append([x, x])
        else:
            ranges[-1][1] = x
    ranges = [(left, right) for left, right in ranges if right-left >= 16]
    # Marginal titles/page numbers are considerably narrower than glyph columns.
    while ranges and ranges[0][1]-ranges[0][0] < 32:
        ranges.pop(0)
    while ranges and ranges[-1][1]-ranges[-1][0] < 32:
        ranges.pop()
    result = []
    for index, (left, right) in enumerate(ranges):
        earlier = (left+ranges[index-1][1])//2 if index else 0
        later = (right+ranges[index+1][0])//2 if index+1 < len(ranges) else width
        result.append((max(earlier, left-8), top, min(later, right+9), bottom))
    return list(reversed(result))


def horizontal_rows(image, max_cells=18):
    """Move upright glyph cells to left-to-right lines without rotating the glyphs."""
    import numpy as np
    from PIL import Image
    array = np.asarray(image)
    ink = array < 160
    height, width = ink.shape
    y = np.arange(height)
    counts = ink.sum(axis=1)
    pitches = np.arange(56., 64.01, .10)
    masses = np.exp(-2j * np.pi * y / pitches[:, None]) @ counts
    index = int(np.argmax(np.abs(masses)))
    pitch = pitches[index]
    phase = (-np.angle(masses[index]) * pitch/(2*np.pi)) % pitch
    boundaries = [0]
    for boundary in np.arange(phase-pitch/2, height, pitch):
        center = round(boundary)
        if 7 < center < height-7:
            local = counts[center-5:center+6]
            choices = np.flatnonzero(local == min(local))
            boundary = center+int(min(choices, key=lambda x: abs(x-5)))-5
            boundaries.append(boundary)
    boundaries.append(height)
    cells = []
    for start, end in zip(boundaries, boundaries[1:]):
        part = ink[start:end]
        if part.sum() < 58 or end-start < 12:
            continue
        cell = Image.fromarray(np.where(part, 0, 255).astype("uint8"))
        cells.append(cell)
    rows = []
    spacing = 4
    line_height = max((c.height for c in cells), default=0)
    for start in range(0, len(cells), max_cells):
        group = cells[start:start+max_cells]
        row = Image.new("L", (len(group)*(width+spacing) + spacing, line_height+16), 255)
        for i, cell in enumerate(group):
            row.paste(cell, (spacing+i*(width+spacing), 8+(line_height-cell.height)//2))
        rows.append(row.convert("RGB"))
    return rows


def prepare(pdf, pages, directory, dpi=300):
    import numpy as np
    from PIL import Image
    directory.mkdir(parents=True, exist_ok=True)
    identity = {"pdf_sha256": digest(pdf), "pages": list(pages), "dpi": dpi, "rules_version": 1}
    manifest_file = directory / "layout.json"
    if manifest_file.is_file():
        cached = json.loads(manifest_file.read_text())
        if cached["source"] == identity and all((directory / p).is_file()
                for page in cached["pages"] for col in page["columns"] for p in [col["vertical"], *col["rows"]]):
            return cached
    prepared = []
    for page in pages:
        folder = directory / f"{page:04}"
        folder.mkdir(parents=True, exist_ok=True)
        stem = folder / "page"
        subprocess.run(["pdftoppm", "-f", str(page), "-l", str(page), "-r", str(dpi), "-png",
                        "-singlefile", str(pdf), str(stem)], check=True)
        with Image.open(stem.with_suffix(".png")) as raw:
            # Red ink annotations disappear in the red channel.
            image = raw.convert("RGB").getchannel("R")
        page_columns = []
        for index, bbox in enumerate(columns(image), 1):
            if bbox[2]-bbox[0] < 15:
                continue
            crop = image.crop(bbox)
            path = folder / f"col-{index:02}.png"
            crop.save(path)
            rows = []
            for line, row in enumerate(horizontal_rows(crop), 1):
                row_path = folder / f"col-{index:02}-row-{line:02}.png"
                row.save(row_path)
                rows.append(str(row_path.relative_to(directory)))
            page_columns.append({"vertical": str(path.relative_to(directory)), "rows": rows, "bbox": list(bbox)})
        if not page_columns:
            raise ValueError(f"No woodblock text columns on PDF page {page}")
        prepared.append({"page": page, "columns": page_columns})
    result = {"source": identity, "pages": prepared}
    save_json(manifest_file, result)
    return result


def engine_outputs(engine, directory, manifest, tesseract_prefix, device="cuda:0", seed=42):
    from PIL import Image
    manifest_hash = digest(directory / "layout.json")
    if engine == "tesseract":
        tess = Tesseract(tesseract_prefix, ["chi_tra_vert"])
        settings = {"engine": engine, "lang": "chi_tra_vert", "psm": 5, **tess.identity}
    elif engine == "got-ocr2":
        model = MODELS[engine]
        settings = {"engine": engine, "model": model, "revision": MODEL_REVISIONS[model], "device": device,
                    "max_new_tokens": 96, "seed": seed}
    else:
        model_dir = Path(tesseract_prefix).parents[1] / "ocr/paddlex/official_models/PP-OCRv5_server_rec"
        settings = {"engine": engine, "model": "PP-OCRv5_server_rec",
                    "weights_sha256": digest(model_dir / "inference.pdiparams")}
    directory_out = directory / engine
    runner = None
    out = []
    for page in manifest["pages"]:
        path = directory_out / f'{page["page"]:04}.json'
        if path.is_file():
            saved = json.loads(path.read_text())
            if saved["settings"] == settings and saved["layout_sha256"] == manifest_hash:
                out.append(saved)
                continue
        texts = []
        for col in page["columns"]:
            if engine == "tesseract":
                text = tess.read(directory / col["vertical"], "chi_tra_vert", 5, manifest["source"]["dpi"])
            else:
                if runner is None:
                    if engine == "paddleocr":
                        runner = paddle_han_line_runner(Namespace())
                    else:
                        runner = vlm_runner(Namespace(
                            **settings, quantization="none", profile=None, cpu_offload=False,
                            max_pixels=401408, allow_cpu=True))
                text = "".join(runner(directory / row)[0] for row in col["rows"])
            texts.append(han_only(text))
        result = {"page": page["page"], "columns": texts, "settings": settings, "layout_sha256": manifest_hash}
        save_json(path, result)
        out.append(result)
        print(f"Long Thư khắc gỗ {engine} PDF {page['page']} {sum(map(len, texts))} chữ", flush=True)
    return out


def make_index(text, size=4):
    index = defaultdict(list)
    for i in range(len(text)-size+1):
        index[text[i:i+size]].append(i)
    return index


def register(hypothesis, reference, index):
    """Semi-global alignment anchored with rare four-character sequences."""
    evidence = Counter()
    for i in range(len(hypothesis)-3):
        candidates = index.get(hypothesis[i:i+4], ())
        if len(candidates) <= 4:
            evidence.update((reference_pos-i)//24 for reference_pos in candidates)
    if not evidence:
        return None
    rough = evidence.most_common(1)[0][0] * 24
    lower = max(0, rough-120)
    upper = min(len(reference), rough+len(hypothesis)+150)
    window = reference[lower:upper]
    previous = [0]*(len(window)+1)
    starts = list(range(len(window)+1))
    for i, a in enumerate(hypothesis, 1):
        row = [i]
        new_starts = [0]
        for j, b in enumerate(window, 1):
            alternatives = (previous[j-1]+(a != b), previous[j]+1, row[j-1]+1)
            direction = min(range(3), key=alternatives.__getitem__)
            row.append(alternatives[direction])
            new_starts.append((starts[j-1], starts[j], new_starts[j-1])[direction])
        previous, starts = row, new_starts
    end = min(range(len(previous)), key=previous.__getitem__)
    lo, hi = lower+starts[end], lower+end
    errors = previous[end]
    return {"start": lo, "end": hi, "edit_distance": errors,
            "locator_cer": errors / max(hi-lo, 1), "anchors": sum(evidence[n] for n in
                                                               range(rough//24-1, rough//24+2))}


def benchmark(han_pages, all_outputs, rank, min_reference_chars=100):
    refs, origins = [], []
    for page in han_pages:
        if page["page"] in (1, 13, 226):
            continue
        for line in page["lines"]:
            if line["layer"] == "han":
                text = han_only(line["text"])
                refs.append(text)
                origins.extend([page["page"]]*len(text))
    ref = "".join(refs)
    index = make_index(ref)
    samples = []
    errors = Counter()
    total = 0
    by_engine = {e: {r["page"]: r for r in results} for e, results in all_outputs.items()}
    for page, record in sorted(by_engine["tesseract"].items()):
        texts = {engine: "".join(data[page]["columns"]) for engine, data in by_engine.items()}
        locator = register(texts["tesseract"], ref, index)
        if not locator or locator["end"]-locator["start"] < min_reference_chars or locator["locator_cer"] > .42 or locator["anchors"] < 10:
            samples.append({"wood_pdf_page": page, "status": "check_reference_span", "locator": locator})
            continue
        lo, hi = locator["start"], locator["end"]
        reference = ref[lo:hi]
        # Ranking is frozen independently of this woodblock sample.
        texts["voting"] = vote_text(texts, rank, {"han": rank, "vietnamese": rank}, "star")
        page_errors = {name: edit_distance(reference, hypo) for name, hypo in texts.items()}
        errors.update(page_errors)
        total += len(reference)
        samples.append({"wood_pdf_page": page, "status": "automatic_match",
                        "han_pdf_pages": sorted(set(origins[lo:hi])),
                        "reference": reference, "ocr": texts, "errors": page_errors, "locator": locator})
    return {"reference_characters": total, "micro_cer": {e: {"errors": errors[e],
            "cer": errors[e]/total if total else None} for e in (*ENGINES, "voting")}, "samples": samples}
