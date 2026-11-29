# Đầu ra nhóm 1

| Tệp hoặc thư mục | Dùng để |
| --- | --- |
| [corpus.jsonl](corpus.jsonl) | Mở bản corpus cuối gồm 8.255 bản ghi và 7.215 cặp cấp câu. |
| [report.md](report.md) | Xem bảng v1/v2, phép chấm bản nộp, độ phủ và CER khắc gỗ. |
| `layers/*.jsonl` | Tra nguyên văn, phiên âm, bản dịch, tiêu đề và chú giải theo trang PDF. Hai bản Long Thư có file riêng. |
| [source_errors.tsv](source_errors.tsv) | Xem dị biệt của bản in đã được xác nhận. |
| [evaluation/corpus_metrics.json](evaluation/corpus_metrics.json) | Số bản ghi, tỉ lệ cấp câu, cờ và kiểm tra khử trùng. |
| [evaluation/gold_metrics.json](evaluation/gold_metrics.json) | Gold, Cohen’s κ và số liệu căn chỉnh v1/v2. |
| [evaluation/submission_metrics.json](evaluation/submission_metrics.json) | Precision và recall của bản nộp, cùng mã mẫu và dự đoán. |
| [evaluation/source_coverage.json](evaluation/source_coverage.json) | Số chữ Hán trong corpus và PDF, gồm mẫu Kinh Thi. |
| [evaluation/long_thu_cer.json](evaluation/long_thu_cer.json) | CER bản khắc gỗ trên 12 đoạn tham chiếu tìm tự động. |
| [Bảng CER Kinh Thi](ocr/week2/comparison.md) | Số liệu OCR mẫu, JSON mỗi trang trong `ocr/week2/pages/<model>/` và cấu hình voting. |

Tra cặp nghi ngờ bằng ID trong [flagged.tsv](../gold/review/flagged.tsv). Sửa
tay đã xác nhận lưu ở [patches/](../patches/). Cách tra hai bản Long Thư,
đối chiếu mẫu chung và nhập gold nằm trong [hướng dẫn phiếu](../gold/review/README.md).

Các lệnh chạy từ root với môi trường OCR đã cài. Để đọc lại số liệu bằng
JSON OCR đã xuất, chạy `python src/ocr_week2_report.py`. Để tính lại bảng
căn chỉnh từ snapshot và gold đã lưu, chạy
`python src/finalize_corpus.py --stage report`. [Cấu hình và cách chạy](../README.md)
