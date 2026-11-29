# Gold và phiếu đối chiếu

Mỗi người chấm 100 cặp, gồm 70 mẫu riêng và 30 mẫu chung. Mẫu lấy theo
sách với seed 42. Mỗi phiếu có 20 mẫu dự phòng. Trang dưới đây là số trang
trong PDF nguồn.

| Người chấm | Phiếu | Phần kiểm chính |
| --- | --- | --- |
| Nguyễn Quốc Nam · 24120098 | [24120098.tsv](24120098.tsv) | Kinh Thi 1–173, Vi Chánh 1–165, Đạo Đức Kinh 1–116, Tăng Quảng 1–61, Long Thư Hán 1–113. |
| Nguyễn An Trí · 23120378 | [23120378.tsv](23120378.tsv) | Kinh Thi 174–346, Vi Chánh 166–330, Đạo Đức Kinh 117–231, Tăng Quảng 62–122, Long Thư Hán 114–226. |

## Đánh giá đã chốt

Hai phiếu có đủ 100 quyết định mỗi người. Trên 30 mẫu chung, 26 cặp cùng
được đánh đúng ghép và 4 cặp cùng được đánh sai ghép. Cohen’s κ = **1,000**
tính trên nhãn v2 trước khi thống nhất văn bản tham chiếu. Bốn mẫu khác về
chữ chép, trang hoặc loại dịch có lý do chọn theo PDF trong
[bảng đối chiếu](reconcile.tsv).

Quyết định Trí xác nhận được nhập theo `ma_mau` từ
`1644d7b:gold/review/TRI.tsv`. Nhãn ghép được giữ khi hiệu đính cách chép
và trang nguồn. Bộ
[gold cuối](../gold.jsonl) gộp mẫu chung một lần, có 170 ID duy nhất và lưu
người đã chấm trong `extra.reviewers`.

## Đọc và ghi phiếu

1. Tra trang theo `trang_pdf` trong phiếu. Với Long Thư, mở PDF
   Hán–phiên âm và PDF bản dịch riêng. Khi vị trí đã sửa, dùng
   `trang_han_gold`, `trang_viet_gold` và trang phiên âm trong `ghi_chu`.
2. Dùng `accept` nếu ứng viên cấp câu khớp bản in. Dùng `edit` khi cần
   sửa chữ, vị trí, loại dịch hoặc tách một cặp cấp câu từ đoạn. Điền đủ
   Hán, phiên âm, Việt và kiểu ghép, mỗi vế tối đa hai câu.
3. `v2_dung` đánh giá phạm vi hai vế. Một lỗi OCR trong cặp có ranh giới
   đúng vẫn có thể ghi `yes`. Tra [tham chiếu v1](tham_chieu_v1.tsv) để điền
   `v1_dung` khi có ứng viên v1 cấp câu. Dùng `absent` khi xác nhận nguồn
   thiếu vế dịch. Phiếu dự phòng có thể thay mẫu đó để đủ 100 cặp.
4. Giữ mã mẫu và cột ứng viên. Lưu với dấu phân cách tab và mã UTF-8.
   `tasks.json` ghim ID mẫu, seed và SHA-256 của hai snapshot.

Chạy lại `python src/finalize_corpus.py --stage report` ở root. Bộ chấm
ghi [thống kê gold](../../out/evaluation/gold_metrics.json) và [kết quả bản
nộp](../../out/evaluation/submission_metrics.json).

## Đối chiếu bổ sung

- [flagged.tsv](flagged.tsv) giữ vị trí và cờ của các cặp cần rà. Sửa chữ
  hoặc phiên âm của đầu ra qua [patches/corpus.tsv](../../patches/corpus.tsv).
  Ghi lỗi in đã xác nhận vào [source_errors.tsv](../../out/source_errors.tsv).
- [kinh_thi_coverage.tsv](kinh_thi_coverage.tsv) đếm chữ Hán ở câu thơ gốc
  trên 48 trang ảnh lấy mẫu phân tầng. Lệnh `python eval/source_coverage.py`
  dùng phiếu này để ước tính độ phủ.
- [woodblock.tsv](woodblock.tsv) lưu 14 trang mẫu bản khắc gỗ. Có 12 đoạn
  tìm được tự động. Cột `khop_dau_cuoi` ghi kết quả xác nhận theo hai bản
  in, gồm cả trường hợp khác biệt ấn bản.
