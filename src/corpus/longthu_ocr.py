"""Read the rendered Vietnamese translation, with one reusable record per page."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from pages import save_json


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def render(pdf, page, dpi, destination):
    destination = Path(destination)
    subprocess.run(["pdftoppm", "-f", str(page), "-l", str(page), "-r", str(dpi), "-png",
                    "-gray", "-singlefile", str(pdf), str(destination.with_suffix(""))], check=True)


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
