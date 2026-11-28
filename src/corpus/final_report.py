"""Render the evaluated structural metrics and show evidence that awaits review."""
from __future__ import annotations

import json
from pathlib import Path

from .gold_review import read_tsv


def pct(n, d=1):
    return f"{n/d:.2%}" if n is not None and d else "chưa đo"


def publish(out, review_dir):
    folder = out / "evaluation"
    metrics = json.loads((folder / "corpus_metrics.json").read_text(encoding="utf-8"))
    review = json.loads((folder / "gold_metrics.json").read_text(encoding="utf-8"))
    wood_file = folder / "long_thu_cer.json"
    wood = json.loads(wood_file.read_text(encoding="utf-8")) if wood_file.is_file() else None
    before, revised, after = metrics["v1"], metrics["v2_before_dedup"], metrics["final"]
    lines = ["# Corpus Hán–Việt — Tuần 4 và 5", "",
             f"Corpus hiện có **{metrics['pairs']:,} cặp** từ phần chính và Long Thư Tịnh Độ Văn.",
             f"Gộp **{sum(metrics['deduplicated_pairs'].values())} cặp trùng**, lưu vị trí in lặp trong `extra.other_occurrences`.",
             "", "## Trước và sau cải tiến Tuần 4", "",
             "| Sách | Cặp v1 → v2 | Cặp cấp câu v1 → v2 | Chữ Hán cấp câu v1 → v2 |",
             "| --- | ---: | ---: | ---: |"]
    for book, base in before.items():
        new = revised[book]
        lines.append(f"| {book} | {base['pairs']} → {new['pairs']} | "
                     f"{pct(base['sentence'], base['pairs'])} → {pct(new['sentence'], new['pairs'])} | "
                     f"{pct(base['han_in_sentence'], base['han'])} → {pct(new['han_in_sentence'], new['han'])} |")
    punct = metrics["punctuation"]
    lines.extend(["", f"Vi Chánh dùng mô hình chấm câu cổ văn có sẵn (ngưỡng {punct['confidence']}), "
                  "Gale–Church và mốc từ vựng lấy từ cụm âm Hán Việt xuất hiện trong bản dịch. "
                  f"Thêm {punct['added_boundaries']} ranh giới; chuỗi chữ Hán trước/sau đã kiểm khớp nguyên vẹn.",
                  "So sánh trên cùng phạm vi bốn sách trước bước khử trùng.",
                  "", "## Chấm gold", "",
                  "| Phạm vi | Precision | Recall | Dự đoán đã chấm | Cặp gold |",
                  "| --- | ---: | ---: | ---: | ---: |"])
    names = {"main_v1": "Phần chính, v1", "main_v2": "Phần chính, v2", "extension_v2": "Long Thư, v2"}
    for name, score in review["alignment"].items():
        lines.append(f"| {names.get(name, name)} | {pct(score['precision'])} | {pct(score['recall'])} | "
                     f"{score['reviewed_predictions']} | {score['gold_pairs']} |")
    agreement = review.get("agreement", {})
    kappa = agreement.get("cohen_kappa")
    pairs = agreement.get("per_annotator", {})
    if agreement.get("single_reviewer_mode"):
        reviewer_summary = ", ".join(f"{name}: {count} cặp gold" for name, count in sorted(pairs.items())) or "chưa có cặp gold"
        agreement_summary = (f"Một lượt gán ({reviewer_summary}); "
                             f"mẫu chung được gán một lần {agreement.get('single_shared_reviews', 0)}/30; "
                             "Cohen’s κ không tính vì không có hai lượt độc lập.")
    else:
        pretty_kappa = f"{kappa:.3f}" if kappa is not None else "chưa tính được"
        agreement_summary = (f"Nam {pairs.get('24120098', 0)}/100, Trí {pairs.get('23120378', 0)}/100. "
                             f"Đã gán độc lập {agreement.get('shared_reviews', 0)}/30 mẫu chung; Cohen’s κ {pretty_kappa}.")
    lines.extend(["", agreement_summary,
                  "Precision và recall tính trên mẫu đã đối chiếu PDF. Khác biệt ký tự OCR được xét riêng khi người chấm xác nhận hai ranh giới câu.",
                  "Ngưỡng cuối kỳ là precision ≥90%, recall ≥80% và κ ≥0,8.",
                  "", "## Phần mở rộng Tuần 5", "",
                  f"Đã xử lý {metrics['long_thu']['han_pages']} trang Hán–phiên âm và "
                  f"OCR {metrics['long_thu']['viet_ocr_pages']} trang dịch Việt. "
                  "Ghép theo quyển và mốc tiêu đề, rồi dùng Gale–Church với mốc từ vựng. "
                  "Hai PDF có hệ phân trang riêng, lưu trong `extra.han_pdf_pages` và `extra.viet_pdf_pages`.",
                  "", "| Sách | Cặp giữ lại | Hán giữ / Hán trích xuất | Hán có dịch / Hán trích xuất |",
                  "| --- | ---: | ---: | ---: |"])
    for book, source_count in metrics["source_han_extracted"].items():
        lines.append(f"| {book} | {after[book]['pairs']} | {metrics['source_han_retained'][book]}/{source_count} | "
                     f"{pct(revised[book]['han_paired'], source_count)} |")
    lines.append("")
    lines.append("Đếm chữ Hán trên tầng nguyên văn đã trích xuất, mỗi vị trí nguồn tính một lần. "
                 "Giữ vị trí lặp khi khử trùng và giữ riêng các đoạn không có bản dịch tương ứng. "
                 "Độ phủ trên bản in cần đối chiếu thêm để phát hiện vùng bị bỏ sót lúc trích xuất.")
    if wood:
        found = sum(s["status"] == "automatic_match" for s in wood["samples"])
        lines.extend(["", "## CER chữ Hán bản khắc gỗ Long Thư", "",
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
    lines.extend(["", "## Cặp cần xem lại", "",
                  f"Có {metrics['review_queue_rows']} dòng trong `gold/review/flagged.tsv` đã chia người xử lý. "
                  "Các dòng có ký hiệu 〓 được xếp lên trước. Dịch thêm, thiếu đoạn giữa hai ấn bản và bản in sai "
                  "cần đối chiếu với PDF; chỉ lỗi bản gốc đã xác nhận mới ghi ở `source_errors.tsv`.", ""])
    path = out / "report.md"
    pending = path.with_suffix(".tmp")
    pending.write_text("\n".join(lines), encoding="utf-8")
    pending.replace(path)
