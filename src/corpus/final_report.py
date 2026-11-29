"""Render the evaluated structural metrics and show evidence that awaits review."""
from __future__ import annotations

import json
from pathlib import Path

from .gold_review import read_tsv, tri_draft_path


def pct(n, d=1):
    return f"{n/d:.2%}" if n is not None and d else "chưa đo"


def current_evaluation(folder, name, sha256):
    path = folder / name
    if path.is_file():
        result = json.loads(path.read_text(encoding="utf-8"))
        if result["final_sha256"] == sha256:
            return result
    return None


def publish(out, review_dir):
    folder = out / "evaluation"
    metrics = json.loads((folder / "corpus_metrics.json").read_text(encoding="utf-8"))
    review = json.loads((folder / "gold_metrics.json").read_text(encoding="utf-8"))
    wood_file = folder / "long_thu_cer.json"
    wood = json.loads(wood_file.read_text(encoding="utf-8")) if wood_file.is_file() else None
    submitted = current_evaluation(folder, "submission_metrics.json", metrics["final_sha256"])
    coverage = current_evaluation(folder, "source_coverage.json", metrics["final_sha256"])
    before, revised, after = metrics["v1"], metrics["v2_before_dedup"], metrics["final"]
    long_thu = metrics.get("long_thu_realignment")
    paired_counts = dict(revised)
    if long_thu:
        paired_counts["Long Thư Tịnh Độ Văn"] = long_thu["before_dedup"]
    sentence = sum(book["sentence"] for book in after.values())
    lines = ["# Kết quả corpus Hán–Việt — Nhóm 1", "",
             f"Bản nộp có **{metrics['pairs']:,} bản ghi**, gồm **{sentence:,} cặp cấp câu**. "
             f"Đã gộp {sum(metrics['deduplicated_pairs'].values())} bản ghi trùng và giữ vị trí in lặp trong `extra.other_occurrences`.",
             "", "## 1. Thống kê bản nộp", "",
             "| Sách | Bản ghi | Cặp cấp câu | Tỉ lệ cặp cấp câu | Tỉ lệ chữ Hán cấp câu |",
             "| --- | ---: | ---: | ---: | ---: |"]
    for book, final in after.items():
        lines.append(f"| {book} | {final['pairs']} | {final['sentence']} | {pct(final['sentence'], final['pairs'])} | "
                     f"{pct(final['han_in_sentence'], final['han'])} |")
    lines.extend(["", "Tỉ lệ chữ Hán cấp câu đếm trên loại `dich_sat` để mỗi nguyên văn có nhiều bản dịch tính một lần.",
             "", "## 2. Trước và sau cải tiến căn chỉnh", "",
             "| Sách | Cặp v1 → v2 | Cặp cấp câu v1 → v2 | Chữ Hán cấp câu v1 → v2 |",
             "| --- | ---: | ---: | ---: |"])
    for book, base in before.items():
        new = revised[book]
        lines.append(f"| {book} | {base['pairs']} → {new['pairs']} | "
                     f"{pct(base['sentence'], base['pairs'])} → {pct(new['sentence'], new['pairs'])} | "
                     f"{pct(base['han_in_sentence'], base['han'])} → {pct(new['han_in_sentence'], new['han'])} |")
    punct = metrics["punctuation"]
    lines.extend(["", f"Vi Chánh dùng mô hình chấm câu cổ văn có sẵn (ngưỡng {punct['confidence']}), "
                  "Gale–Church và mốc từ vựng lấy từ cụm âm Hán Việt xuất hiện trong bản dịch. "
                  f"Thêm {punct['added_boundaries']} ranh giới. Chuỗi chữ Hán giữ đúng thứ tự sau khi bỏ dấu câu. "
                  "Bảng so trên cùng phạm vi bốn sách trước bước khử trùng.",
                  "", "## 3. Gold và phép đo căn chỉnh", "", "### Đối chiếu v1 và v2", "",
                  "| Phạm vi | Precision | Recall | Dự đoán đã chấm | Cặp gold |",
                  "| --- | ---: | ---: | ---: | ---: |"])
    names = {"main_v1": "Phần chính, v1", "main_v2": "Phần chính, v2", "extension_v2": "Long Thư, v2",
             "all_v2": "Toàn bộ, v2"}
    for name, score in review["alignment"].items():
        lines.append(f"| {names.get(name, name)} | {pct(score['precision'])} | {pct(score['recall'])} | "
                     f"{score['reviewed_predictions']} | {score['gold_pairs']} |")
    agreement = review.get("agreement", {})
    kappa = agreement.get("cohen_kappa")
    pairs = agreement.get("per_annotator", {})
    pretty_kappa = f"{kappa:.3f}" if kappa is not None else "chưa tính được"
    lines.extend(["", f"Đã nhập {pairs.get('24120098', 0)}/100 và {pairs.get('23120378', 0)}/100 quyết định từ hai phiếu. "
                  f"Có {agreement.get('gold_pairs', 0)} cặp gold duy nhất và {agreement.get('shared_reviews', 0)}/30 mẫu chung. "
                  f"Cohen’s κ trên nhãn ghép v2 là {pretty_kappa}.",
                  "Precision tính trên ứng viên cấp câu tại các vị trí đã chấm. Recall dùng số cặp gold làm mẫu số. "
                  "Với đánh giá thủ công, cặp giữ đúng hai ranh giới vẫn có thể đúng ghép dù còn lỗi OCR.",
                  "Ngưỡng đánh giá corpus là precision ≥90%, recall ≥80% và κ ≥0,8."])
    if submitted and submitted["alignment"]:
        lines.extend(["", "### Kết quả trên corpus nộp", "",
                      "| Bộ tham chiếu | Phạm vi | Precision | Recall |",
                      "| --- | --- | ---: | ---: |"])
        for prefix, sample in (("", "Gold đã chấm tay"), ("tri_", "Phiếu Trí điền theo từng hàng"),
                               ("pooled_", "Hai phiếu gộp theo mã mẫu")):
            for scope, label in (("main", "Phần chính"), ("extension", "Long Thư"), ("all", "Toàn bộ")):
                if score := submitted["alignment"].get(f"{prefix}{scope}_final"):
                    lines.append(f"| {sample} | {label} | {pct(score['precision'])} "
                                 f"({score['correct_predictions']}/{score['reviewed_predictions']}) | {pct(score['recall'])} "
                                 f"({score['gold_found']}/{score['gold_pairs']}) |")
        lines.extend(["", "Dùng lại kết quả chấm cho các cặp v2 giữ nguyên. Với cặp mới, chọn ứng viên cấp câu "
                      "theo trang và chữ Hán, sau đó kiểm hai vế, loại dịch và trang Việt. "
                      "Một phần gold Long Thư đã được dùng khi chỉnh ranh giới."])
        if pooled := submitted.get("pooled"):
            matching = pooled["both_correct"] + pooled["both_incorrect"]
            k = pooled["cohen_kappa_mixed"]
            pretty = f"{k:.3f}" if k is not None else "chưa xác định"
            lines.extend(["", f"Bộ gộp dùng {pooled['human_samples']} quyết định đã chấm tay và "
                          f"{pooled['automatic_samples']} quyết định điền theo hàng. Với mẫu chung, ưu tiên quyết định đã chấm tay. "
                          f"Nhãn đúng hoặc sai ghép trùng nhau ở {matching}/{pooled['shared_samples']} mẫu chung. "
                          f"Cohen’s κ của phép đối chiếu này là {pretty}, tính giữa phiếu Nam và các nhãn điền theo hàng."])
        lines.append("[Số liệu và ID từng mẫu](evaluation/submission_metrics.json)")
    draft_file = folder / "tri_draft_metrics.json"
    if draft_file.is_file() and tri_draft_path(review_dir).is_file():
        draft = json.loads(draft_file.read_text(encoding="utf-8"))
        if draft["after_sha256"] != review["after_sha256"] or draft["final_sha256"] != metrics["final_sha256"]:
            raise ValueError("TRI metrics refer to different corpus snapshots")
        score = draft["alignment"]["all_v2"]
        lt = draft["final_long_thu_exact"]
        counts = draft["audit_counts"]
        lines.extend(["", "### Đánh giá bổ sung trên bản nháp TRI", "",
                      f"Phiếu gồm {draft['draft_pairs']} mẫu gán bằng Codex. Trên v2, precision là "
                      f"{pct(score['precision'])} và recall là {pct(score['recall'])}. "
                      f"Bản Long Thư hiện hành khớp hai vế và trang nguồn ở {lt['matches']}/{lt['gold_pairs']} mẫu nháp. "
                      f"Đã cập nhật {counts.get('Đã cập nhật', 0)} mẫu theo bảng rà.",
                      "[Số liệu lượt gán Codex](evaluation/tri_draft_metrics.json)"])
    lines.extend(["", "## 4. Phần mở rộng Long Thư", "",
                  f"Đã xử lý {metrics['long_thu']['han_pages']} trang Hán–phiên âm và "
                  f"OCR {metrics['long_thu']['viet_ocr_pages']} trang dịch Việt."])
    if long_thu:
        extraction = long_thu["extraction"]
        lines.extend(["", "### Phương pháp", ""])
        if recovery := extraction.get("viet_unicode_recovery"):
            lines.append(f"Phục hồi chữ Việt trên **{recovery['text_pages']}/{extraction['viet_ocr_pages']} trang** "
                         "từ bảng Unicode của phông TrueType nhúng. Tesseract cung cấp vị trí khối và bản dự phòng "
                         "cho trang còn glyph chưa giải mã được. [FontTools](https://fonttools.readthedocs.io/en/latest/ttLib/ttFont.html)")
        lines.extend(["Dùng quyển, tiêu đề và số mục in làm mốc. Dấu câu phiên âm xác định ranh giới vế Hán. "
                      "Vế Việt giữ dấu câu của bản dịch. Multilingual E5 tìm ứng viên và Qwen3-Reranker chấm độ khớp nội dung. "
                      "Quy hoạch động chọn đường ghép theo thứ tự nguồn và cho phép giữ riêng vế thiếu đối ứng.",
                      "", "### Khó khăn và cách xử lý", "",
                      "- **Lớp chữ PDF.** Ghép các glyph Hán theo tọa độ và giải mã CID. Trong bản Việt, bảng `ToUnicode` "
                      "làm mất nhiều chữ khi sao chép. Việc đọc bảng `cmap` của phông nhúng khôi phục chữ, dấu thanh và dấu câu.",
                      "- **Hai ấn bản khác phân trang.** Một trang Việt có thể chứa cuối quyển cũ và đầu quyển mới. "
                      "Nhận dòng “Hết quyển”, dùng số mục làm mốc và lưu riêng trang Hán, phiên âm, Việt trong `extra`.",
                      "- **Phạm vi câu khác nhau.** Bản dịch có chỗ diễn giải dài, trích lại phiên âm hoặc gộp nhiều vế thành một câu. "
                      "Công cụ xét các phương án có độ dài khác nhau và giữ bản in của mỗi vế."])
        ranker = extraction["edition_alignment"].get("reranker", {})
        if ranker.get("skip_inline_readings"):
            lines.append("- **Phiên âm chen trong bản dịch.** Giữ riêng câu trích gần trùng phiên âm Hán Việt "
                         "khi ngay sau đó có lời dẫn “Nghĩa là”, để ghép nguyên văn Hán với phần giải nghĩa.")
        if ranker.get("recover_gaps"):
            lines.append("- **Vùng chưa ghép.** Chấm lại các khoảng ngắn còn cả Hán và Việt giữa hai cặp đã ghép. "
                         "Lượt này dùng ngưỡng cao hơn và giữ nguyên các cặp hai bên.")
        if ranker.get("refine_boundaries"):
            lines.append("- **Ranh giới câu trích.** So dấu câu của phiên âm và bản dịch để tìm vị trí tách lời dẫn "
                         "hoặc hai vế trong lời thoại. E5 kiểm tra thứ tự tương ứng và Qwen chấm từng cặp sau khi tách. "
                         "Câu trích bị cắt có thể lấy lại phần cuối từ vế Việt đứng kề. Lời dẫn thừa được giữ thành vế riêng.")
        lines.extend(["", "### Kết quả", ""])
        base = revised["Long Thư Tịnh Độ Văn"]
        current = long_thu["before_dedup"]
        lines.append(f"Tỷ lệ chữ Hán có vế Việt giảm từ {pct(base['han_paired'], base['han'])} xuống "
                     f"{pct(current['han_paired'], current['han'])}. Những vế thiếu căn cứ để ghép được giữ riêng.")
        exact = long_thu.get("exact_gold_matches")
        if exact and exact["realigned"]["gold_pairs"]:
            old, new = exact["v2"], exact["realigned"]
            lines.extend(["", f"Trong {new['gold_pairs']} cặp gold Long Thư đã xác nhận, số cặp tự động khớp "
                          f"hai vế và trang nguồn là {old['matches']} ở v2 và {new['matches']} ở bản căn mới. "
                          "Phép so bỏ qua dấu câu và cách dòng, vẫn xét khác biệt ký tự OCR."])
    else:
        lines.append("Ghép theo quyển và mốc tiêu đề, rồi dùng Gale–Church với mốc từ vựng. "
                     "Hai PDF có hệ phân trang riêng, lưu trong `extra.han_pdf_pages` và `extra.viet_pdf_pages`.")
    lines.extend(["", "| Sách | Cặp giữ lại | Hán giữ / Hán trích xuất | Hán có dịch / Hán trích xuất |",
                  "| --- | ---: | ---: | ---: |"])
    for book, source_count in metrics["source_han_extracted"].items():
        lines.append(f"| {book} | {after[book]['pairs']} | {metrics['source_han_retained'][book]}/{source_count} | "
                     f"{pct(paired_counts[book]['han_paired'], source_count)} |")
    lines.extend(["", "Đếm chữ Hán trên tầng nguyên văn đã trích xuất, mỗi vị trí nguồn tính một lần. "
                  "Giữ vị trí lặp khi khử trùng và giữ riêng các đoạn không có bản dịch tương ứng."])
    if coverage:
        scan = coverage["books"]["Kinh Thi (Quyển I)"]
        lines.extend(["", "## 5. Độ phủ chữ Hán theo PDF nguồn", "",
                      f"Ước tính **{pct(coverage['coverage'])}** với {coverage['retained_chars']:,}/"
                      f"{coverage['source_chars']:,} vị trí chữ Hán. "
                      f"Đếm glyph Hán trên bốn PDF có lớp chữ và đối chiếu {scan['sample_pages']}/"
                      f"{scan['source_pages']} trang ảnh thân bài Kinh Thi, lấy mẫu theo bốn nhóm kích thước. "
                      "Ngưỡng của hướng dẫn là 85%. Bản khắc gỗ Long Thư dùng để đối chiếu OCR.",
                      "[Số liệu nguồn và danh sách trang kiểm tra](evaluation/source_coverage.json)"])
    if wood:
        found = sum(s["status"] == "automatic_match" for s in wood["samples"])
        lines.extend(["", "## 6. CER chữ Hán bản khắc gỗ Long Thư", "",
                      f"Đọc {len(wood['samples'])} trang mẫu, tự tìm được đoạn tương ứng cho {found} trang "
                      f"với tổng {wood['reference_characters']:,} chữ Hán tham chiếu. "
                      "Bảng tính micro CER từ tổng phép chèn, xóa, thay trên cùng các đoạn đối chiếu.",
                      "", "| Công cụ | Lỗi / ký tự tham chiếu | Micro CER |", "| --- | ---: | ---: |"])
        for engine, score in wood["micro_cer"].items():
            lines.append(f"| {engine} | {score['errors']}/{wood['reference_characters']} | {pct(score['cer'])} |")
        lines.extend(["", "Kết quả trên các đoạn khớp tự động. Phiếu `gold/review/woodblock.tsv` ghi vị trí để hai bạn "
                      "kiểm tra đầu/cuối đoạn và sai khác giữa hai bản in."])
        worksheet = review_dir / "woodblock.tsv"
        checked = ({int(r["trang_go"]): r["khop_dau_cuoi"].strip().lower()
                   for r in read_tsv(worksheet) if r["khop_dau_cuoi"].strip()} if worksheet.exists() else {})
        if any(decision not in ("yes", "no") for decision in checked.values()):
            raise ValueError("Phiếu khắc gỗ yêu cầu khop_dau_cuoi=yes/no hoặc để trống.")
        verified = [s for s in wood["samples"] if s["status"] == "automatic_match"
                    and checked.get(s["wood_pdf_page"]) == "yes"]
        lines.append(f"Đã đối chiếu đầu/cuối {len(checked)}/{len(wood['samples'])} trang. "
                     f"Có {len(verified)}/{found} đoạn khớp tự động đã được xác nhận.")
        if verified:
            n = sum(len(s["reference"]) for s in verified)
            by_model = ", ".join(f"{name} {pct(sum(s['errors'][name] for s in verified), n)}"
                                 for name in wood["micro_cer"])
            lines.append(f"Micro CER riêng trên {n:,} chữ ở các đoạn đã xác nhận là {by_model}.")
    lines.extend(["", "## 7. Kiểm tra nguồn và cặp nghi ngờ", "",
                  f"Có {metrics['review_queue_rows']} dòng trong `gold/review/flagged.tsv` đã chia người xử lý. "
                  "Các dòng có ký hiệu 〓 được xếp lên trước. Dịch thêm, thiếu đoạn giữa hai ấn bản và bản in sai "
                  "cần đối chiếu với PDF. Lỗi bản gốc đã xác nhận nằm trong [source_errors.tsv](source_errors.tsv).", ""])
    path = out / "report.md"
    pending = path.with_suffix(".tmp")
    pending.write_text("\n".join(lines), encoding="utf-8")
    pending.replace(path)
