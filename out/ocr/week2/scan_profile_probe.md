# Thử nghiệm cấu hình OCR Kinh Thi

Các thử nghiệm dùng cùng 11 trang PDF 38–48 và bản chép đã đối chiếu
SHA-256. Bản chép được dùng để tính CER và xếp thứ tự khi hòa. Mô hình đọc
ảnh và vùng cắt đã cấu hình.

| Voting | Micro CER Hán | Micro CER Việt | Micro CER gộp |
| --- | ---: | ---: | ---: |
| Trước hiệu chỉnh | 12,30% (30/244) | 3,28% (276/8.405) | 3,54% (306/8.649) |
| Sau hiệu chỉnh | 8,61% (21/244) | 0,80% (67/8.405) | 1,02% (88/8.649) |

## Chọn tiền xử lý

| Công cụ | Phép thử trên mẫu | Cấu hình dùng |
| --- | --- | --- |
| PaddleOCR | Cắt từng dòng làm CER Việt tăng từ 15,21% lên 21,37%. | Giữ pipeline Việt gốc và ảnh dòng Hán. |
| GOT-OCR2 | Tách Hán theo dòng giảm CER Hán từ 45,49% xuống 39,75%. CER Việt là 22,82%. | Dùng `scan`, giữ phần Việt theo khối. |
| Qwen2.5-VL | Thử cắt theo dòng trên trang 38–40. Lượt chốt chạy lại 12 crop Hán và tiêu đề Hán. | Dùng `balanced`. Giữ khối Việt, NF4 4-bit, CPU offload và giới hạn 512 token. |
| Tesseract | PSM 7 trên từng dòng Việt đạt 11,87%. PSM 6 trên khối Việt đạt 3,70%. | PSM 7 cho dòng Hán với `chi_tra`, PSM 6 cho khối Việt với `vie`. |

Ở lượt Qwen, 110 crop giữ được kết quả cache khi model, revision, ảnh,
prompt, seed, phân giải và decoder tương đương. Nguồn cache được ghi trong
metadata từng crop.

## Chọn cách bỏ phiếu

Căn chuỗi các công cụ theo cùng một trục bằng Levenshtein. Một phiếu
trống được tính vào số phiếu. Khi các lựa chọn hòa, ưu tiên công cụ có
CER thấp hơn trên hệ chữ tương ứng. Xác định hệ chữ theo ký tự OCR trục.

Bỏ phiếu cả bốn công cụ cho mọi vị trí cho 21 lỗi Hán và 84 lỗi Việt. Giữ
bốn phiếu Hán và ba phiếu Việt (PaddleOCR, Qwen, Tesseract) cho 21 lỗi Hán
và 67 lỗi Việt. Kết quả này áp dụng cho tập cấu hình đã thử.
[Bảng CER theo công cụ và tầng](comparison.md) · [Cấu hình voting](vote_settings.json)

Chạy lại phép đo từ JSON trong repo bằng `python src/ocr_week2_report.py`.
Chạy `python src/ocr_week2_pipeline.py` để thực hiện lại OCR và voting khi
có PDF nguồn. [Cách chạy](../../../README.md)
