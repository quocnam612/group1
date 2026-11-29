# Corpus Hán–Việt — Tuần 4 và 5

Corpus hiện có **8,255 cặp** từ phần chính và Long Thư Tịnh Độ Văn.
Gộp **100 cặp trùng**, lưu vị trí in lặp trong `extra.other_occurrences`.

## Trước và sau cải tiến Tuần 4

| Sách | Cặp v1 → v2 | Cặp cấp câu v1 → v2 | Chữ Hán cấp câu v1 → v2 |
| --- | ---: | ---: | ---: |
| Kinh Thi (Quyển I) | 2505 → 2505 | 97.33% → 97.33% | 97.22% → 97.22% |
| Vi Chánh | 190 → 324 | 44.21% → 76.54% | 23.69% → 59.64% |
| Đạo Đức Kinh | 1090 → 1090 | 100.00% → 100.00% | 100.00% → 100.00% |
| Tăng Quảng Hiền Văn | 709 → 709 | 100.00% → 100.00% | 100.00% → 100.00% |

Vi Chánh dùng mô hình chấm câu cổ văn có sẵn (ngưỡng 0.75), Gale–Church và mốc từ vựng lấy từ cụm âm Hán Việt xuất hiện trong bản dịch. Thêm 150 ranh giới; chuỗi chữ Hán trước/sau đã kiểm khớp nguyên vẹn.
So sánh trên cùng phạm vi bốn sách trước bước khử trùng.

## Chấm gold trên v1 và v2

| Phạm vi | Precision | Recall | Dự đoán đã chấm | Cặp gold |
| --- | ---: | ---: | ---: | ---: |
| Phần chính, v1 | 96.00% | 85.71% | 50 | 56 |
| Phần chính, v2 | 100.00% | 94.64% | 53 | 56 |
| Long Thư, v2 | 25.00% | 21.43% | 12 | 14 |
| Toàn bộ, v2 | 86.15% | 80.00% | 65 | 70 |

Nam 100/100, Trí 0/100. Đã gán độc lập 0/30 mẫu chung; Cohen’s κ chưa tính được.
Precision và recall tính trên mẫu đã đối chiếu PDF. Khác biệt ký tự OCR được xét riêng khi người chấm xác nhận hai ranh giới câu.
Ngưỡng đánh giá corpus là precision ≥90%, recall ≥80% và κ ≥0,8.

### Đánh giá bổ sung trên bản nháp TRI

Phiếu gồm 100 mẫu gán bằng Codex. Trên v2, precision là 86.17% và recall là 81.00%. Bản Long Thư hiện hành khớp hai vế và trang nguồn ở 7/20 mẫu nháp. Phiếu còn 10 mẫu cần sửa và 3 mẫu cần xác nhận.
[Số liệu lượt gán Codex](evaluation/tri_draft_metrics.json)

## Phần mở rộng Tuần 5

Đã xử lý 226 trang Hán–phiên âm và OCR 155 trang dịch Việt.

### Phương pháp

Phục hồi chữ Việt trên **155/155 trang** từ bảng Unicode của phông TrueType nhúng. Tesseract cung cấp vị trí khối và bản dự phòng cho trang còn glyph chưa giải mã được. [FontTools](https://fonttools.readthedocs.io/en/latest/ttLib/ttFont.html)
Dùng quyển, tiêu đề và số mục in làm mốc. Dấu câu phiên âm xác định ranh giới vế Hán. Vế Việt giữ dấu câu của bản dịch. Multilingual E5 tìm ứng viên và Qwen3-Reranker chấm độ khớp nội dung. Quy hoạch động chọn đường ghép theo thứ tự nguồn và cho phép giữ riêng vế thiếu đối ứng.

### Khó khăn và cách xử lý

- **Lớp chữ PDF.** Ghép các glyph Hán theo tọa độ và giải mã CID. Trong bản Việt, bảng `ToUnicode` làm mất nhiều chữ khi sao chép. Việc đọc bảng `cmap` của phông nhúng khôi phục chữ, dấu thanh và dấu câu.
- **Hai ấn bản khác phân trang.** Một trang Việt có thể chứa cuối quyển cũ và đầu quyển mới. Nhận dòng “Hết quyển”, dùng số mục làm mốc và lưu riêng trang Hán, phiên âm, Việt trong `extra`.
- **Phạm vi câu khác nhau.** Bản dịch có chỗ diễn giải dài, trích lại phiên âm hoặc gộp nhiều vế thành một câu. Công cụ xét các phương án có độ dài khác nhau và giữ bản in của mỗi vế.
- **Phiên âm chen trong bản dịch.** Giữ riêng câu trích gần trùng phiên âm Hán Việt khi ngay sau đó có lời dẫn “Nghĩa là”, để ghép nguyên văn Hán với phần giải nghĩa.
- **Vùng chưa ghép.** Chấm lại các khoảng ngắn còn cả Hán và Việt giữa hai cặp đã ghép. Lượt này dùng ngưỡng cao hơn và giữ nguyên các cặp hai bên.
- **Ranh giới câu trích.** So dấu câu của phiên âm và bản dịch để tìm vị trí tách lời dẫn hoặc hai vế trong lời thoại. E5 kiểm tra thứ tự tương ứng và Qwen chấm từng cặp sau khi tách. Câu trích bị cắt có thể lấy lại phần cuối từ vế Việt đứng kề. Lời dẫn thừa được giữ thành vế riêng.

### Kết quả

Tỷ lệ chữ Hán có vế Việt giảm từ 89.82% xuống 76.43%. Những vế thiếu căn cứ để ghép được giữ riêng.

Trong 14 cặp gold Long Thư đã xác nhận, số cặp tự động khớp hai vế và trang nguồn là 3 ở v2 và 14 ở bản căn mới. Phép so bỏ qua dấu câu và cách dòng, vẫn xét khác biệt ký tự OCR. Precision của bản căn mới cần chấm thêm trên chính các dự đoán mới.

| Sách | Cặp giữ lại | Hán giữ / Hán trích xuất | Hán có dịch / Hán trích xuất |
| --- | ---: | ---: | ---: |
| Kinh Thi (Quyển I) | 2418 | 5067/5067 | 97.85% |
| Vi Chánh | 324 | 10289/10289 | 100.00% |
| Đạo Đức Kinh | 1081 | 5272/5272 | 100.00% |
| Tăng Quảng Hiền Văn | 709 | 3825/3825 | 100.00% |
| Long Thư Tịnh Độ Văn | 3723 | 40270/40270 | 76.43% |

Đếm chữ Hán trên tầng nguyên văn đã trích xuất, mỗi vị trí nguồn tính một lần. Giữ vị trí lặp khi khử trùng và giữ riêng các đoạn không có bản dịch tương ứng. Độ phủ trên bản in cần đối chiếu thêm để phát hiện vùng bị bỏ sót lúc trích xuất.

## CER chữ Hán bản khắc gỗ Long Thư

Đọc 14 trang mẫu, tự tìm được đoạn tương ứng cho 12 trang với tổng 4,158 chữ Hán tham chiếu. Bảng tính micro CER từ tổng phép chèn, xóa, thay trên cùng các đoạn đối chiếu.

| Công cụ | Lỗi / ký tự tham chiếu | Micro CER |
| --- | ---: | ---: |
| tesseract | 581/4158 | 13.97% |
| paddleocr | 227/4158 | 5.46% |
| got-ocr2 | 418/4158 | 10.05% |
| voting | 239/4158 | 5.75% |

Kết quả trên các đoạn khớp tự động. Phiếu `gold/review/woodblock.tsv` ghi vị trí để hai bạn kiểm tra đầu/cuối đoạn và sai khác giữa hai bản in.
Đã đối chiếu đầu/cuối 0/14 trang. Có 0/12 đoạn khớp tự động đã được xác nhận.

## Cặp cần xem lại

Có 1687 dòng trong `gold/review/flagged.tsv` đã chia người xử lý. Các dòng có ký hiệu 〓 được xếp lên trước. Dịch thêm, thiếu đoạn giữa hai ấn bản và bản in sai cần đối chiếu với PDF; chỉ lỗi bản gốc đã xác nhận mới ghi ở `source_errors.tsv`.
