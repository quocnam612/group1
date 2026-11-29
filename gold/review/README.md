# Phiếu đối chiếu Tuần 4–5

Mỗi bạn có **100 mẫu chính** gồm 70 mẫu riêng và 30 mẫu chung. Mỗi sách có 20 mẫu chính và 4 mẫu dự phòng cho mỗi người. Mẫu được lấy ngẫu nhiên theo sách với seed 42, có một số đoạn cần tự tách câu. Chỉ cặp đã đối chiếu đủ Hán, phiên âm và Việt mới tính vào 100.

| Người | Phiếu gán gold | Phần PDF kiểm chính |
| --- | --- | --- |
| Nguyễn Quốc Nam · 24120098 | [24120098.tsv](24120098.tsv) | Kinh Thi 1–173, Vi Chánh 1–165, Đạo Đức Kinh 1–116, Tăng Quảng 1–61, Long Thư Hán 1–113 |
| Nguyễn An Trí · 23120378 | [23120378.tsv](23120378.tsv) | Kinh Thi 174–346, Vi Chánh 166–330, Đạo Đức Kinh 117–231, Tăng Quảng 62–122, Long Thư Hán 114–226 |

Phiếu xếp mẫu chính theo sách và trang, với 20 mẫu dự phòng ở cuối. Hai bạn chấm các dòng `chung` độc lập rồi mới trao đổi để tính Cohen’s κ.

## Rà bản nháp nhánh `TRI`

[Phiếu nháp](tri_draft.tsv) giữ 100 mẫu đã điền và 20 mẫu dự phòng từ commit `cae9bcb`. Tài liệu ở commit đó ghi đây là lượt gán của Codex. Các trường quyết định, văn bản và ghi chú của cả 30 mẫu chung giống nhau trên hai phiếu. Cả 100 dòng trong file gold xuất ở nhánh đó đều bỏ trống `annotator`. Bản nháp được ghi rõ người gán là `Codex` và nằm ngoài lượt chấm tay chính thức.

[Bảng rà từng mẫu](tri_audit.tsv) xếp theo số dòng trong phiếu nháp, đếm hàng tiêu đề là dòng 1. Cả 100 mẫu được kiểm tra với ID, snapshot và trang nguồn. Phần Kinh Thi được đối chiếu trên ảnh PDF. Với các sách còn lại, nhóm trích lại lớp chữ từ PDF và mở ảnh ở những vị trí cần phân biệt bố cục, chữ hoặc dấu thanh. Cột `trang_doi_chieu` ghi số trang PDF tìm được, kể cả trang phiên âm riêng của Long Thư. “Đã đối chiếu” ghi nhận phần khớp trong các bước rà trên. Lọc cột `ket_qua` để xem các dòng “Cần sửa” và “Cần xác nhận”.

Khi chấm tay, mở phiếu mang MSSV và PDF. Với các dòng `chung`, hoàn tất lượt độc lập trước khi mở nhãn trong bảng rà. Bảng chấm tay dùng phiếu mang MSSV.

Lệnh xuất báo cáo cũng chạy lượt đánh giá bổ sung trên phiếu nháp ở trên. Mỗi dòng trong [bộ đánh giá nháp](../gold_tri_draft.jsonl) ghi `annotator=Codex` và giữ ghi chú rà tương ứng. [Số liệu lượt nháp](../../out/evaluation/tri_draft_metrics.json)

## Cách chấm theo PDF

Mở sách ở **số trang PDF** ghi trong `trang_pdf`. Khi hai phần dùng chung trang, phiếu ghi trang một lần. Với Long Thư, đọc số trang Hán và Việt trên hai PDF tương ứng.

| Sách | PDF trên máy |
| --- | --- |
| Kinh Thi | [Quyển I](<../../chinh/Kinh Thi - Ta Quang Phát 1 (tr1-346).pdf>) |
| Vi Chánh | [Vi Chánh](<../../chinh/Vi Chánh (tr1-330).pdf>) |
| Đạo Đức Kinh | [Đạo Đức Kinh](<../../chinh/Dao Duc Kinh Han Van.pdf>) |
| Tăng Quảng Hiền Văn | [Tăng Quảng Hiền Văn](<../../chinh/Tang Quang Hien.pdf>) |
| Long Thư Tịnh Độ Văn | [Hán và phiên âm](<../../mo_rong/Long Thư Tịnh Độ Văn 龍舒淨土文 (txt Hán Việt).pdf>), [bản Việt](<../../mo_rong/LongThuTinhDo (txt Việt).pdf>) |

1. Dò `han_v2` và `phien_am_v2` ở phần nguyên văn. Dò `viet_v2` theo `loai_dich`, với `dich_sat` là dịch nghĩa và `dich_tho` là dịch thơ.
2. Với cặp cấp câu khớp cả ba phần, điền `quyet_dinh=accept`.
3. Khi cần sửa chữ, phiên âm, bản dịch hoặc ranh giới, điền `quyet_dinh=edit`, đủ ba ô `han_gold`, `phien_am_gold`, `viet_gold` và `ghep_gold` (ví dụ `1-1`). Giữ chữ phồn thể và chính tả của nguồn. Phiên âm viết thường, mỗi chữ Hán một âm, cách nhau một dấu cách. Với ứng viên cấp đoạn, lấy một cặp có tối đa hai câu mỗi bên. Chỉ điền `trang_han_gold` hoặc `trang_viet_gold` khi cần sửa vị trí, ví dụ `38,39`.
4. Với `edit`, điền `v2_dung=yes` nếu hai ranh giới câu ghép đúng và chỉ có lỗi chép/OCR. Điền `no` nếu ghép sai ranh giới, sai câu dịch hoặc v2 ở cấp đoạn.
5. Dùng `quyet_dinh=absent` khi đã xác nhận đoạn Hán thiếu bản dịch tương ứng. Lấy thêm một mẫu ở phần dự phòng để đủ 100 cặp gold. Chỗ chưa kiểm để trống.

[Bảng tra v1](tham_chieu_v1.tsv) chỉ liệt kê cặp v1 cấp câu. Lọc `khac_v2=yes` để thấy những cặp v1 khác đề xuất v2. Nếu bạn sửa phần Hán hay Việt khi gán gold, tra thêm `ma_mau` ở cuối phiếu. Khi cặp v1 khác gold, điền `v1_dung=yes` nếu v1 vẫn ghép đúng câu, hoặc `no` nếu ghép sai. Các trường hợp còn lại để trống `v1_dung`.

Mở và lưu TSV với dấu phân cách tab, mã UTF-8. Các ô điền nằm từ `quyet_dinh` đến `ghi_chu`. `tasks.json` giữ ID và hash hai bản corpus để hai người chấm cùng dữ liệu.

Sau khi lưu phiếu, chạy ở root:

```sh
.venv-ocr/bin/python src/finalize_corpus.py --stage report
```

Nếu có bất đồng, công cụ xuất `reconcile.tsv`. Hai bạn thống nhất và điền MSSV của bản gán được chọn ở cột `chon`, rồi chạy lại. Giữ nguyên các quyết định độc lập trong hai phiếu ban đầu. Công cụ tạo `gold/gold.jsonl` từ cặp do hai bạn xác nhận và ghi bảng precision/recall ở `out/report.md`; điểm κ dùng quyết định trước khi thống nhất. Nếu cả hai chỉ dùng một nhãn trong toàn bộ mẫu chung, κ không xác định và báo cáo sẽ ghi rõ.

[flagged.tsv](flagged.tsv) là hàng đợi Tuần 5 có sẵn MSSV. Chia nửa mỗi sách như bảng trên. Ưu tiên kiểm các mẫu gold, rồi các dòng có `reading_placeholder`, `han_only`, `viet_only`. Phiếu [woodblock.tsv](woodblock.tsv) có ghi chú rà ảnh các đoạn khắc gỗ. Xác nhận đầu và cuối đoạn trước khi điền `khop_dau_cuoi=yes/no` và ghi rõ khác biệt ấn bản. Phiếu ghi MSSV phụ trách các trang PDF 1–74 và 75–148.

Lỗi chữ/âm đã xác nhận từ ảnh PDF ghi vào `out/source_errors.tsv`. Khi cần sửa đầu ra corpus, ghi ID, trường, giá trị trước/sau và căn cứ trong [patches/corpus.tsv](../../patches/corpus.tsv). Điền văn bản Unicode một dòng trong ô `before` và `after`. Chạy `python src/finalize_corpus.py --stage data` để áp dụng. Bộ chấm giữ bản v2 trước sửa tay để so sánh công bằng.

Mỗi bạn kiểm thêm vài trang cùng nửa được giao bằng cách đếm chữ Hán trên ảnh PDF rồi so với phần `han` trong `out/layers/`. Ghi trang nào bị sót cả câu hoặc cả vùng. Bảng độ phủ trong báo cáo hiện dùng nguyên văn đã trích xuất làm mẫu số.
