"""Regressions for corpus v2, especially provenance and manual gold."""
from pathlib import Path
import json
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from corpus.gold_review import TASK_FIELDS, import_reviews, interpret, kappa, review_metrics, write_tsv
from corpus.longthu import han_line_chars
from corpus.output import align_segments
from corpus.quality import deduplicate
from corpus.refine_prose import add_boundaries
from corpus.segments import Segment, Unit
from corpus.woodblock import make_index, register


class FinalCorpusTests(unittest.TestCase):
    def candidate(self):
        book = {"book": "Vi Chánh", "type": "text_vertical", "file": "chinh/Vi Chánh.pdf"}
        han = Unit("民惟邦本", ["dân", "duy", "bang", "bản"], pages=[10])
        segment = Segment("vc", [han], ["Dân là gốc của nước."], [10], verse=True)
        return align_segments([segment], book, 1, "gale_church")[0][0]

    def test_inserted_boundaries_preserve_traditional_characters_and_printed_punctuation(self):
        text = "民惟邦本本固邦寧。天道無親常與善人"
        output = add_boundaries(text, [(4, "。", .91), (8, "；", .95), (13, "。", .59)], .75)
        self.assertEqual(output, "民惟邦本。本固邦寧。天道無親常與善人")

    def test_dedup_pdf_glyphs_uses_box_to_distinguish_real_repetition(self):
        slot = {"x0": 0, "x1": 20, "top": 2, "bottom": 22, "fontname": "PingFang", "text": "⿓龍"}
        self.assertEqual(han_line_chars([slot, dict(slot), dict(slot, x0=20, x1=40)], {}), "龍龍")

    def test_duplicate_provenance_preserves_page_and_translation_type(self):
        row = self.candidate()
        repeated = dict(row, id="repeat", pages=[27], extra={})
        poem = dict(row, id="poem", viet_type="dich_tho", extra={})
        kept, removed = deduplicate([row, repeated, poem])
        self.assertEqual(removed, {"Vi Chánh": 1})
        self.assertEqual(len(kept), 2)
        self.assertEqual(kept[0]["extra"]["other_occurrences"][0]["pages"], [27])

    def test_unpaired_translation_points_to_the_vietnamese_pdf(self):
        book = {"book": "Long Thư Tịnh Độ Văn", "file": "mo_rong/Han.pdf",
                "viet_file": "mo_rong/Viet.pdf", "type": "text_horizontal"}
        segment = Segment("extra", [], ["Lời nói đầu."], [14], viet_pages=[[6]])
        row = align_segments([segment], book, 1, "gale_church")[0][0]
        self.assertEqual((row["file"], row["source_layer"], row["pages"]), ("mo_rong/Viet.pdf", "ocr", [6]))

    def test_blank_review_templates_do_not_make_gold(self):
        row = self.candidate()
        task = {"sample": "sample", "stratum": "chung", "v1": row["id"], "v2": row["id"]}
        with tempfile.TemporaryDirectory() as name:
            path = Path(name)
            (path / "tasks.json").write_text(json.dumps({"tasks": {"24120098": [task], "23120378": [task]}}))
            for reviewer in ("24120098", "23120378"):
                write_tsv(path / f"{reviewer}.tsv", TASK_FIELDS, [{"ma_mau": "sample"}])
            reviewed, agreement = import_reviews(path, [row], [row], path / "gold.jsonl")
            self.assertEqual(reviewed, [])
            self.assertEqual(agreement["gold_pairs"], 0)
            self.assertIsNone(agreement["cohen_kappa"])
            self.assertFalse((path / "gold.jsonl").exists())

    def test_alignment_can_be_correct_when_ocr_spelling_differs(self):
        row = self.candidate()
        before = dict(row, id="before", level="paragraph")
        after = dict(row, id="after", viet="Đân là gốc của nước.")
        task = {"sample": "sample", "stratum": "rieng", "v1": "before", "v2": "after"}
        review = dict.fromkeys(TASK_FIELDS, "")
        review.update(quyet_dinh="edit", han_gold=row["han"], phien_am_gold=row["phien_am"],
                      viet_gold=row["viet"], ghep_gold="1-1", v2_dung="yes")
        observed = interpret(review, task, {"before": before}, {"after": after}, "24120098")
        scores = review_metrics([observed], [before], [after])
        self.assertEqual(scores["main", "v1"]["recall"], 0)
        self.assertIsNone(scores["main", "v1"]["precision"])
        self.assertEqual(scores["main", "v2"]["recall"], 1)

    def test_cohen_kappa_adjusts_for_marginal_agreement(self):
        self.assertAlmostEqual(kappa([True, True, False, False], [True, False, False, False]), .5)
        self.assertIsNone(kappa([True]*30, [True]*30))

    def test_woodblock_registration_matches_longer_reference_span_without_other_engines(self):
        ref = "前言天地玄黃宇宙洪荒日月盈昃辰宿列張尾聲"
        sample = "天地玄黃宇宙洪荒日月盈失辰宿列張"
        location = register(sample, ref, make_index(ref))
        self.assertEqual(ref[location["start"]:location["end"]], "天地玄黃宇宙洪荒日月盈昃辰宿列張")
        self.assertEqual(location["edit_distance"], 1)
