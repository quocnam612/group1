# Phiếu đối chiếu Tuần 4–5

Mỗi bạn có **100 mẫu chính** gồm 70 mẫu riêng và 30 mẫu chung. Mỗi sách có 20 mẫu chính và 4 mẫu dự phòng cho mỗi người. Mẫu được lấy ngẫu nhiên theo sách với seed 42, có một số đoạn cần tự tách câu. Chỉ cặp đã đối chiếu đủ Hán, phiên âm và Việt mới tính vào 100.

| Người | Phiếu gán gold | Phần PDF kiểm chính |
| --- | --- | --- |
| Nguyễn Quốc Nam · 24120098 | [24120098.tsv](24120098.tsv) | Kinh Thi 1–173, Vi Chánh 1–165, Đạo Đức Kinh 1–116, Tăng Quảng 1–61, Long Thư Hán 1–113 |
| Nguyễn An Trí · 23120378 | [23120378.tsv](23120378.tsv) | Kinh Thi 174–346, Vi Chánh 166–330, Đạo Đức Kinh 117–231, Tăng Quảng 62–122, Long Thư Hán 114–226 |

Mỗi phiếu chung có cùng mã mẫu và cùng đề xuất v2. Hai bạn làm độc lập rồi mới trao đổi để tính Cohen’s κ. Số trang trong phiếu là **số trang PDF**. Với Long Thư, mở cả hai PDF theo cột `pdf_han` và `pdf_viet`.

1. Đọc PDF, xác định đoạn Hán và câu dịch tương ứng. Một cặp cấp câu có tối đa hai câu mỗi bên. Giữ chữ phồn thể, dấu/chính tả nguồn và phiên âm viết thường cách nhau một dấu cách. Số âm phải bằng số chữ Hán.
2. Điền `quyet_dinh=accept` khi cặp v2 đúng và cả ba trường đã khớp nguồn. Các cột gold có thể để trống.
3. Điền `quyet_dinh=edit` khi cần sửa chữ, phiên âm, bản dịch hoặc ranh giới. Nhập cả ba trường `han_gold`, `phien_am_gold`, `viet_gold`, cùng `ghep_gold` (ví dụ `1-1`). Điền `trang_han_gold` hoặc `trang_viet_gold` nếu số trang gợi ý cần sửa, ví dụ `38,39`. Với ứng viên cấp đoạn, lấy một cặp câu thật từ đoạn đó.
4. Khi dùng `edit`, điền `v2_dung=yes` nếu cặp v2 vẫn ghép đúng hai ranh giới câu và chỉ có lỗi chép/OCR. Điền `no` nếu ranh giới hoặc câu dịch khác, hoặc v2 đang ở cấp đoạn. Với v1 cấp câu, điền `v1_dung=yes/no` nếu nội dung khác cặp gold. Cặp v1 và gold có nội dung giống nhau được so tự động. Nếu v1 cấp đoạn hoặc v1 trống thì để trống cột này.
5. Dùng `quyet_dinh=absent` cho đoạn thực sự thiếu bản dịch tương ứng trong phạm vi. Mẫu này chấm được đề xuất sai nhưng không bổ sung một cặp gold. Dùng mẫu dự phòng để đủ 100 cặp mỗi người. Chỗ chưa kiểm để trống.

Mở TSV với dấu phân cách tab, mã UTF-8. Chỉ sửa các cột từ `quyet_dinh` trở đi. `tasks.json` giữ ID và hash hai bản corpus để hai người chấm cùng dữ liệu.

Sau khi lưu phiếu, chạy ở root:

```sh
.venv-ocr/bin/python src/finalize_corpus.py --stage report
```

Nếu có bất đồng, công cụ xuất `reconcile.tsv`. Hai bạn thống nhất và điền MSSV của bản gán được chọn ở cột `chon`, rồi chạy lại. Giữ nguyên các quyết định độc lập trong hai phiếu ban đầu. Công cụ tạo `gold/gold.jsonl` từ cặp do hai bạn xác nhận và ghi bảng precision/recall ở `out/report.md`; điểm κ dùng quyết định trước khi thống nhất. Nếu cả hai chỉ dùng một nhãn trong toàn bộ mẫu chung, κ không xác định và báo cáo sẽ ghi rõ.

[flagged.tsv](flagged.tsv) là hàng đợi Tuần 5 có sẵn MSSV. Nam và Trí chia nửa mỗi sách như bảng trên. Ưu tiên kiểm các mẫu gold, rồi các dòng có `reading_placeholder`, `han_only`, `viet_only`. Kiểm đầu/cuối các đoạn khắc gỗ ở [woodblock.tsv](woodblock.tsv); Nam nhận PDF 1–74, Trí 75–148. Ghi `khop_dau_cuoi=yes/no` và khác biệt ấn bản vào ghi chú.

Lỗi chữ/âm đã xác nhận từ ảnh PDF ghi vào `out/source_errors.tsv`. Khi cần sửa đầu ra corpus, ghi ID, trường, giá trị trước/sau và căn cứ trong [patches/corpus.tsv](../../patches/corpus.tsv). Điền văn bản Unicode một dòng trong ô `before` và `after`. Chạy `python src/finalize_corpus.py --stage data` để áp dụng. Bộ chấm giữ bản v2 trước sửa tay để so sánh công bằng.

Mỗi bạn kiểm thêm vài trang cùng nửa được giao bằng cách đếm chữ Hán trên ảnh PDF rồi so với phần `han` trong `out/layers/`. Ghi trang nào bị sót cả câu hoặc cả vùng. Bảng độ phủ trong báo cáo hiện dùng nguyên văn đã trích xuất làm mẫu số.
