"""Regressions for corpus v2, especially provenance and manual gold."""
from pathlib import Path
import json
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from corpus.align import Link
from corpus.gold_review import (AUTO_DECISION, DECISION_SOURCE, TASK_FIELDS, exact_long_thu_matches, import_reviews, interpret,
                               kappa, review_metrics, write_tsv)
from corpus.longthu import Section, build_viet_sections, han_line_chars, reading_clauses, section_anchors, vietnamese_clauses
from corpus.longthu_align import (apply_boundary_options, boundary_options, gap_proposals, inline_reading_units,
                                 score_signature, score_translations, store_scores, translation_key)
from corpus.output import align_segments
from corpus.quality import deduplicate
from corpus.refine_prose import add_boundaries
from corpus.segments import Segment, Unit
from corpus.submission_eval import score_submission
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

    def test_printed_reading_boundaries_keep_each_editions_punctuation_and_pages(self):
        block = {"han": ["民惟。邦本。"], "pages": [10], "reading": ["dân", "duy", "bang", "bản"],
                 "reading_text": ["Dân duy,", "bang bản."], "reading_pages": [11, 11, 12, 12]}
        han = reading_clauses(block, [0, 1, 2, 3])
        self.assertEqual([(u.text, u.sentence_end) for u in han], [("民惟。", False), ("邦本。", True)])
        viet, pages, ends = vietnamese_clauses(["1. Dân là gốc", "của nước!"], [14, 15])
        self.assertEqual((viet, pages, ends), (["1. Dân là gốc của nước!"], [[14, 15]], [True]))
        book = {"book": "Long Thư Tịnh Độ Văn", "file": "mo_rong/Han.pdf", "viet_file": "mo_rong/Viet.pdf",
                "type": "text_horizontal"}
        segment = Segment("long-thu", han, viet, [10], viet_pages=pages, viet_sentence_ends=ends)
        row = align_segments([segment], book, 1, "test", linker=lambda *_: [Link(0, 2, 0, 1, 0., (1, 1))])[0][0]
        self.assertEqual((row["align"], row["phien_am_goc"], row["viet"]),
                         ("1-1", "Dân duy, bang bản.", "1. Dân là gốc của nước!"))
        self.assertEqual(row["extra"]["phien_am_pdf_pages"], [11, 12])
        self.assertEqual(row["extra"]["han_pdf_pages"], [10])
        self.assertEqual(row["extra"]["viet_pdf_pages"], [14, 15])
        wrong_page = dict(row, id="wrong", extra=dict(row["extra"], viet_pdf_pages=[16]))
        self.assertEqual(exact_long_thu_matches([wrong_page], [row])["matches"], 0)
        self.assertEqual(exact_long_thu_matches([row], [row])["matches"], 1)

    def test_volume_boundary_midpage_keeps_tail_with_preceding_volume(self):
        records = [{"page": page, "lines": [{"text": text, "confidence": 99} for text in lines]}
                   for page, lines in [(5, ["Mở đầu."]), (6, ["Kết quyển trước.", "HÉT QUYỀN 1",
                                                               "II - QUYÊN 2", "Mở quyển sau."])]]
        sections = build_viet_sections(records, {"viet_first_preface": 5, "viet_volume_starts": [5, 6]},
                                       edition_boundaries=True)
        self.assertEqual(sections[1][0].viet, ["Mở đầu.", "Kết quyển trước."])
        self.assertEqual(sections[2][0].viet, ["Mở quyển sau."])

    def test_printed_ordinals_prevent_a_similar_title_from_matching_the_wrong_chapter(self):
        han = [Section(None), Section(1, "大菩薩修淨土法門四 Đại Bồ Tát tu Tịnh Độ Pháp Môn Tứ"),
               Section(2, "修持法門六 Tu Trì Pháp Môn Lục")]
        viet = [Section(None), Section(4, "TU TRÌ PHÁP MÔN THỨ TƯ")]
        self.assertEqual(section_anchors(han, viet, 4, printed_ordinals=True), [(1, 1)])

    def test_reranker_reuses_cached_pairs_after_shortlist_changes(self):
        options = {"model": "reranker", "revision": "pinned", "device": "cuda:0", "max_tokens": 384}
        pair = ("民惟邦本。", "Dân là gốc của nước.")
        other = ("非爲大賢而何。", "Không phải kẻ đại hiền chớ chi?")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "scores.npz"
            store_scores(path, score_signature(options), {translation_key(pair): 3.25, translation_key(other): 1.0})
            self.assertEqual(score_translations([pair], options, Path(directory), path), {pair: 3.25})

    def test_inline_reading_requires_a_matching_quote_and_a_gloss(self):
        reading = Unit("民惟邦本本固邦寧", "dân duy bang bản bản cố bang ninh".split())
        quote = ["“Dân duy bang bản,", "bản cố bang ninh”."]
        viet = ["Lời xưa dạy rằng:", *quote, "Nghĩa là:", "Dân là gốc của nước."]
        self.assertEqual(inline_reading_units(Segment("test", [reading], viet)), {1, 2})
        self.assertEqual(inline_reading_units(Segment("test", [reading], quote)), set())

    def test_gap_proposal_keeps_accepted_neighbors_in_place(self):
        segment = Segment("test", [Unit("其一。"), Unit("民惟邦本。"), Unit("其三。")],
                          ["Một.", "Dân là gốc của nước.", "Ba."])
        links = [Link(0, 1, 0, 1, 0.), Link(1, 2, 1, 1, 0.),
                 Link(2, 2, 1, 2, 0.), Link(2, 3, 2, 3, 0.)]
        self.assertEqual(gap_proposals(segment, links, {}),
                         [(1, 3, (1, 2, 1, 2), ("民惟邦本。", "Dân là gốc của nước."))])
        self.assertEqual(gap_proposals(segment, links[:-1], {}), [])

    def test_quote_boundary_recovers_tail_and_keeps_attribution_and_neighbor(self):
        han = Unit("地獄眾生亦能往生。", original_reading="Địa ngục chúng sinh diệc năng vãng sinh”.")
        viet = ["Ngài nói:", "“Chúng sinh địa ngục,", "cũng có thể vãng sinh”.", "Lời bàn tiếp theo."]
        segment = Segment("test", [han], viet, viet_sentence_ends=[False, False, True, True])
        links = [Link(0, 1, 0, 2, 0.), Link(1, 1, 2, 4, 0.)]
        vectors = {text: np.ones(2) for text in [han.text, *viet]}
        candidates = boundary_options(segment, links, vectors, {"reading_weight": .25, "reranker": {}}, {})
        pair = han.text, "“Chúng sinh địa ngục, cũng có thể vãng sinh”."
        self.assertEqual(len(candidates), 1)
        self.assertEqual(apply_boundary_options(segment, links, candidates, {pair: 2.})[0], links)
        updated, count = apply_boundary_options(segment, links, candidates, {pair: 4.})
        self.assertEqual(count, 1)
        self.assertEqual([(r.han_start, r.han_end, r.viet_start, r.viet_end) for r in updated],
                         [(0, 0, 0, 1), (0, 1, 1, 3), (1, 1, 3, 4)])

    def test_colon_boundary_splits_full_attribution_and_keeps_short_one(self):
        spoken = Unit("吾今意已決。", original_reading="Ngô kim ý dĩ quyết.")
        viet = ["Người chèo thuyền nói:", "Ta nay đã quyết định."]
        options = {"reading_weight": .25, "reranker": {}}
        links = [Link(0, 2, 0, 2, 0.)]
        for intro, expected in (("舟人立埠上曰。", 1), ("舟人曰。", 0)):
            lead = Unit(intro, original_reading="Châu nhân viết:", sentence_end=False)
            segment = Segment("test", [lead, spoken], viet, viet_sentence_ends=[False, True])
            vectors = {intro: np.array([1., 0.]), spoken.text: np.array([0., 1.]),
                       viet[0]: np.array([1., 0.]), viet[1]: np.array([0., 1.])}
            available = {(intro, viet[0]): 5., (spoken.text, viet[1]): 5.}
            candidates = boundary_options(segment, links, vectors, options, available)
            updated, count = apply_boundary_options(segment, links, candidates, available)
            self.assertEqual(count, expected)
            self.assertEqual(len(updated), 1+expected)

    def test_boundary_refinement_keeps_temporal_clause_with_its_predicate(self):
        han = [Unit("其人誓曰。", original_reading="Kỳ nhân thệ viết:", sentence_end=False),
               Unit("我得道後。", original_reading="Ngã đắc đạo hậu,", sentence_end=False),
               Unit("必濟汝等。", original_reading="Tất tế nhữ đẳng.")]
        viet = ["Ông thề rằng:", "Sau khi ta đắc đạo,", "ta sẽ độ các ngươi."]
        segment = Segment("test", han, viet, viet_sentence_ends=[False, False, True])
        vectors = {text: vector for i, vector in enumerate(np.eye(3)) for text in (han[i].text, viet[i])}
        checked = {(unit.text, text): 7. for unit, text in zip(han, viet, strict=True)}
        links = [Link(0, 1, 0, 1, 0.), Link(1, 3, 1, 3, 0.)]
        options = {"reading_weight": .25, "reranker": {}}
        self.assertEqual(boundary_options(segment, links, vectors, options, checked), [])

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

    def test_human_gold_import_rejects_draft_with_codex_annotator(self):
        row = self.candidate()
        reviewer = "23120378"
        task = {"sample": "sample", "stratum": "rieng", "v1": row["id"], "v2": row["id"]}
        with tempfile.TemporaryDirectory() as name:
            path = Path(name)
            (path / "tasks.json").write_text(json.dumps({"tasks": {reviewer: [task]}}))
            write_tsv(path / f"{reviewer}.tsv", (*TASK_FIELDS, "annotator"),
                      [{"ma_mau": "sample", "quyet_dinh": "accept", "annotator": "Codex"}])
            gold = path / "gold.jsonl"
            with self.assertRaisesRegex(ValueError, "nhãn người gán Codex"):
                import_reviews(path, [row], [row], gold)
            self.assertFalse(gold.exists())

    def test_auto_completed_vote_is_excluded_from_human_gold_and_agreement(self):
        row = self.candidate()
        task = {"sample": "sample", "stratum": "chung", "v1": row["id"], "v2": row["id"]}
        with tempfile.TemporaryDirectory() as name:
            path = Path(name)
            (path / "tasks.json").write_text(json.dumps({"tasks": {"24120098": [task], "23120378": [task]}}))
            written = {"ma_mau": "sample", "quyet_dinh": "accept"}
            write_tsv(path / "24120098.tsv", TASK_FIELDS, [written])
            write_tsv(path / "23120378.tsv", (*TASK_FIELDS, DECISION_SOURCE),
                      [{**written, DECISION_SOURCE: AUTO_DECISION}])
            reviewed, agreement = import_reviews(path, [row], [row], path / "gold.jsonl")
            self.assertEqual(reviewed, [])
            self.assertEqual(agreement["per_annotator"], {"24120098": 1, "23120378": 0})
            self.assertEqual(agreement["shared_reviews"], 0)

    def test_submission_counts_new_wrong_viet_page_at_same_han_anchor(self):
        row = self.candidate()
        row.update(file="mo_rong/Han.pdf", extra={"han_pdf_pages": [10], "viet_pdf_pages": [15],
                                                 "viet_file": "mo_rong/Viet.pdf"})
        review = {"task": {"sample": "sample", "v2": row["id"]}, "gold": row, "v2": True}
        correct = dict(row, id="correct")
        wrong = dict(row, id="wrong", extra=dict(row["extra"], viet_pdf_pages=[16]))
        result, details = score_submission([wrong, correct], {row["id"]: row}, [review], [])
        self.assertEqual(result["all_final"]["precision"], .5)
        self.assertEqual(result["all_final"]["recall"], 1.)
        self.assertEqual(details["human_gold"][0]["correct"], ["correct"])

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
