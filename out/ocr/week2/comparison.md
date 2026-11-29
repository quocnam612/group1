# Tuần 2 — Kết quả OCR Kinh Thi trên PDF 38–48

Đánh giá 11 trang của `Kinh Thi - Ta Quang Phát 1 (tr1-346).pdf` (38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48). Bản chép và dự đoán theo trang dùng cùng các tầng.

## Micro CER theo hệ chữ

| Công cụ | Hán | Việt | Gộp Hán và Việt |
| --- | ---: | ---: | ---: |
| paddleocr | 33.20% (81/244) | 15.21% (1278/8405) | 15.71% (1359/8649) |
| got-ocr2 | 39.75% (97/244) | 22.82% (1918/8405) | 23.30% (2015/8649) |
| qwen2.5-vl | 9.02% (22/244) | 0.89% (75/8405) | 1.12% (97/8649) |
| tesseract | 41.80% (102/244) | 3.70% (311/8405) | 4.78% (413/8649) |
| voting | 8.61% (21/244) | 0.80% (67/8405) | 1.02% (88/8649) |

## CER theo tầng nội dung

| Công cụ | tieu_de | han | phien_am | dich_sat | dich_tho | chu_thich |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| paddleocr | 14.81% (60/405) | 5.95% (10/168) | 10.77% (96/891) | 10.96% (145/1323) | 11.16% (135/1210) | 13.68% (974/7121) |
| got-ocr2 | 27.16% (110/405) | 25.60% (43/168) | 32.88% (293/891) | 18.37% (243/1323) | 37.60% (455/1210) | 19.34% (1377/7121) |
| qwen2.5-vl | 0.99% (4/405) | 4.76% (8/168) | 0.67% (6/891) | 0.53% (7/1323) | 2.64% (32/1210) | 0.77% (55/7121) |
| tesseract | 6.42% (26/405) | 33.33% (56/168) | 3.82% (34/891) | 0.45% (6/1323) | 5.21% (63/1210) | 2.86% (204/7121) |
| voting | 0.49% (2/405) | 3.57% (6/168) | 0.90% (8/891) | 0.15% (2/1323) | 1.98% (24/1210) | 0.81% (58/7121) |

Micro CER chia tổng phép chèn, xóa và thay ký tự cho tổng số ký tự tham chiếu. Phép đo theo hệ chữ chuẩn hóa NFC và bỏ khoảng trắng. Hán gồm ký tự CJK trong các tầng, kể cả tiêu đề và chú giải. Phần Việt gồm ký tự còn lại. Tầng `can_kiem_tra` nằm ngoài phép đo.

Voting căn chuỗi bằng Levenshtein rồi lấy ký tự có nhiều phiếu nhất, gồm cả phiếu bỏ ký tự. Khi hòa, ưu tiên công cụ có CER thấp hơn cho hệ chữ tương ứng trên cùng mẫu. Các số đo phản ánh tập đã dùng để hiệu chỉnh cấu hình.

Hán bỏ phiếu bằng paddleocr, got-ocr2, qwen2.5-vl, tesseract. Việt bỏ phiếu bằng paddleocr, qwen2.5-vl, tesseract.

