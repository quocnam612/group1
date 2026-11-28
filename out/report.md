# Corpus Hán–Việt — Tuần 4 và 5

Corpus hiện có **7,000 cặp** từ phần chính và Long Thư Tịnh Độ Văn.
Gộp **96 cặp trùng**, lưu vị trí in lặp trong `extra.other_occurrences`.

## Trước và sau cải tiến Tuần 4

| Sách | Cặp v1 → v2 | Cặp cấp câu v1 → v2 | Chữ Hán cấp câu v1 → v2 |
| --- | ---: | ---: | ---: |
| Kinh Thi (Quyển I) | 2505 → 2505 | 97.33% → 97.33% | 97.22% → 97.22% |
| Vi Chánh | 190 → 324 | 44.21% → 76.54% | 23.69% → 59.64% |
| Đạo Đức Kinh | 1090 → 1090 | 100.00% → 100.00% | 100.00% → 100.00% |
| Tăng Quảng Hiền Văn | 709 → 709 | 100.00% → 100.00% | 100.00% → 100.00% |

Vi Chánh dùng mô hình chấm câu cổ văn có sẵn (ngưỡng 0.75), Gale–Church và mốc từ vựng lấy từ cụm âm Hán Việt xuất hiện trong bản dịch. Thêm 150 ranh giới; chuỗi chữ Hán trước/sau đã kiểm khớp nguyên vẹn.
So sánh trên cùng phạm vi bốn sách trước bước khử trùng.

## Chấm gold

| Phạm vi | Precision | Recall | Dự đoán đã chấm | Cặp gold |
| --- | ---: | ---: | ---: | ---: |
| Phần chính, v1 | 100.00% | 82.50% | 66 | 80 |
| Phần chính, v2 | 100.00% | 95.00% | 76 | 80 |
| Long Thư, v2 | 27.78% | 25.00% | 18 | 20 |

Một lượt gán (Codex: 100 cặp gold); mẫu chung được gán một lần 30/30; Cohen’s κ không tính vì không có hai lượt độc lập.
Precision và recall tính trên mẫu đã đối chiếu PDF. Khác biệt ký tự OCR được xét riêng khi người chấm xác nhận hai ranh giới câu.
Ngưỡng cuối kỳ là precision ≥90%, recall ≥80% và κ ≥0,8.

## Phần mở rộng Tuần 5

Đã xử lý 226 trang Hán–phiên âm và OCR 155 trang dịch Việt. Ghép theo quyển và mốc tiêu đề, rồi dùng Gale–Church với mốc từ vựng. Hai PDF có hệ phân trang riêng, lưu trong `extra.han_pdf_pages` và `extra.viet_pdf_pages`.

| Sách | Cặp giữ lại | Hán giữ / Hán trích xuất | Hán có dịch / Hán trích xuất |
| --- | ---: | ---: | ---: |
| Kinh Thi (Quyển I) | 2418 | 5067/5067 | 97.85% |
| Vi Chánh | 324 | 10289/10289 | 100.00% |
| Đạo Đức Kinh | 1081 | 5272/5272 | 100.00% |
| Tăng Quảng Hiền Văn | 709 | 3825/3825 | 100.00% |
| Long Thư Tịnh Độ Văn | 2468 | 40250/40250 | 89.82% |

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

Có 1678 dòng trong `gold/review/flagged.tsv` đã chia người xử lý. Các dòng có ký hiệu 〓 được xếp lên trước. Dịch thêm, thiếu đoạn giữa hai ấn bản và bản in sai cần đối chiếu với PDF; chỉ lỗi bản gốc đã xác nhận mới ghi ở `source_errors.tsv`.
