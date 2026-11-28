"""Read the rendered Vietnamese translation, with one reusable record per page."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
from importlib.metadata import version
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from pages import save_json
from .normalize import norm_viet


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def render(pdf, page, dpi, destination):
    destination = Path(destination)
    subprocess.run(["pdftoppm", "-f", str(page), "-l", str(page), "-r", str(dpi), "-png",
                    "-gray", "-singlefile", str(pdf), str(destination.with_suffix(""))], check=True)


def recover_translation(pdf, ocr_pages, checkpoint):
    """Use the font's Unicode cmap when the PDF ToUnicode maps ink to spaces."""
    import pdfplumber
    from fontTools.ttLib import TTFont, TTLibError
    from pdfminer.cmapdb import FileUnicodeMap
    from pdfminer.pdffont import PDFCIDFont
    from pdfminer.pdfinterp import PDFResourceManager
    from pdfminer.psparser import literal_name

    signature = {"schema": 1, "pdf_sha256": digest(pdf), "fonttools": version("fonttools"),
                 "pdfplumber": version("pdfplumber"), "pdfminer": version("pdfminer.six"),
                 "ocr": ocr_pages[0]["settings"], "layout": hashlib.sha256(
                     json.dumps(ocr_pages, ensure_ascii=False).encode()).hexdigest()}
    if checkpoint.exists():
        saved = json.loads(checkpoint.read_text(encoding="utf-8"))
        if saved["settings"] == signature:
            return saved

    class EmbeddedUnicodeFonts(PDFResourceManager):
        recovered = 0

        def get_font(self, objid, spec):
            font = super().get_font(objid, spec)
            if (isinstance(font, PDFCIDFont) and hasattr(font, "fontfile")
                    and literal_name(spec.get("CIDToGIDMap", "")) == "Identity"):
                mapping = FileUnicodeMap()
                try:
                    with TTFont(io.BytesIO(font.fontfile.get_data())) as ttf:
                        for code, name in sorted((ttf.getBestCmap() or {}).items(), reverse=True):
                            if chr(code).isprintable():
                                mapping.add_cid2unichr(ttf.getGlyphID(name), code)
                except TTLibError:
                    return font
                if mapping.cid2unichr:
                    font.unicode_map = mapping
                    self.recovered += 1
            return font

    recovered, fallback = [], []
    with pdfplumber.open(pdf) as document:
        manager = document.rsrcmgr = EmbeddedUnicodeFonts()
        for page, raw in zip(document.pages, ocr_pages, strict=True):
            if page.page_number != raw["page"]:
                raise ValueError("Long Thư translation page numbering changed")
            rows = page.dedupe_chars(tolerance=.2).extract_text_lines(y_tolerance=2, return_chars=False)
            lines = []
            scale = 72 / raw["settings"]["dpi"]
            for row in rows:
                text = norm_viet(row["text"])
                if not text or re.fullmatch(r"Trang\s+\d+", text, re.IGNORECASE):
                    continue
                nearby = [line for line in raw["lines"] if abs(line["top"]*scale-row["top"]) <= 5]
                para = nearby[0]["paragraph"] if len(nearby) == 1 else None
                lines.append({"text": text, "top": row["top"], "left": row["x0"],
                              "paragraph": para, "confidence": None})
            if (not manager.recovered or not lines or any(re.search(r"\(cid:\d+\)|〓", line["text"]) for line in lines)
                    or sum(len(line["text"]) for line in lines) < .9*sum(len(line["text"]) for line in raw["lines"])):
                fallback.append(raw["page"])
                lines = [dict(line, left=line["left"]*scale, top=line["top"]*scale) for line in raw["lines"]]
            recovered.append({"page": raw["page"], "lines": lines})
            page.close()
    result = {"settings": signature, "pages": recovered, "ocr_fallback_pages": fallback}
    save_json(checkpoint, result)
    return result


class Tesseract:
    def __init__(self, prefix, languages):
        self.binary = prefix / "usr/bin/tesseract"
        self.models = prefix / "tessdata"
        self.env = dict(os.environ)
        self.env["LD_LIBRARY_PATH"] = os.pathsep.join(
            [str(prefix / "usr/lib"), *filter(None, [os.environ.get("LD_LIBRARY_PATH")])]
        )
        self.env["OMP_THREAD_LIMIT"] = "1"
        version = subprocess.check_output([str(self.binary), "--version"], text=True, env=self.env)
        self.identity = {"version": version.splitlines()[0], "models": {
            lang: digest(self.models / f"{lang}.traineddata") for lang in languages}}

    def read(self, image, lang, psm, dpi, output=None):
        command = [str(self.binary), str(image), "stdout", "--tessdata-dir", str(self.models),
                   "-l", lang, "--oem", "1", "--psm", str(psm), "--dpi", str(dpi)]
        if output == "tsv":
            command.extend(["-c", "tessedit_create_tsv=1"])
        return subprocess.run(command, env=self.env, text=True, capture_output=True,
                              check=True, timeout=120).stdout


def text_lines(tsv):
    lines = {}
    reader = csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE)
    if not {"level", "conf", "text"}.issubset(reader.fieldnames or []):
        raise ValueError("Tesseract did not produce TSV output")
    for row in reader:
        word = (row.get("text") or "").strip()
        if not word or row["level"] != "5":
            continue
        identity = tuple(int(row[k]) for k in ("block_num", "par_num", "line_num"))
        entry = lines.setdefault(identity, {"words": [], "scores": [], "top": int(row["top"]),
                                            "left": int(row["left"]), "paragraph": list(identity[:2])})
        entry["words"].append(word)
        entry["scores"].append(float(row["conf"]))
        entry["top"] = min(entry["top"], int(row["top"]))
        entry["left"] = min(entry["left"], int(row["left"]))
    result = []
    for identity, entry in sorted(lines.items()):
        text = " ".join(entry.pop("words"))
        scores = entry.pop("scores")
        result.append(dict(entry, text=text, confidence=round(sum(scores) / len(scores), 2)))
    return result


def read_translation(pdf, total_pages, cache, prefix, dpi=240, jobs=3, pages=None):
    tess = Tesseract(prefix, ["vie"])
    sig = {"pdf_sha256": digest(pdf), "ocr": tess.identity, "dpi": dpi, "psm": 6,
           "renderer": subprocess.run(["pdftoppm", "-v"], capture_output=True,
                                      text=True, check=True).stderr.splitlines()[0],
           "schema": 2}
    directory = cache / "viet"
    directory.mkdir(parents=True, exist_ok=True)

    def recognize(page):
        target = directory / f"page-{page:04}.json"
        if target.exists():
            record = json.loads(target.read_text(encoding="utf-8"))
            if record["settings"] == sig:
                return record
        with tempfile.TemporaryDirectory(dir=cache, prefix="render-") as work:
            image = Path(work) / "page.png"
            render(pdf, page, dpi, image)
            raw = tess.read(image, "vie", 6, dpi, "tsv")
        lines = text_lines(raw)
        # The running footer is isolated at the end, including on short pages.
        if lines and re.fullmatch(r"Trang\s+\d+", lines[-1]["text"], re.IGNORECASE):
            lines.pop()
        record = {"page": page, "settings": sig, "lines": lines}
        save_json(target, record)
        return record

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        records = []
        for record in pool.map(recognize, pages or range(1, total_pages + 1)):
            records.append(record)
            if len(records) % 10 == 0 or len(records) == total_pages:
                print(f"Long Thư OCR Việt {len(records)}/{total_pages} trang", flush=True)
    return records
