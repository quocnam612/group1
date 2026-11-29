# Nhóm 1 — Corpus song ngữ Hán–Việt

Bài giữa kỳ môn Nhập môn xử lý ngôn ngữ tự nhiên theo hướng dẫn CV18.
Corpus gồm nguyên văn chữ Hán, phiên âm Hán Việt và bản dịch tiếng Việt của
bốn sách phần chính và phần mở rộng Long Thư Tịnh Độ Văn. [Báo cáo giữa kỳ](report.pdf)

| Thành viên | MSSV | Mã lớp |
| --- | --- | --- |
| Nguyễn Quốc Nam | 24120098 | 24_25 |
| Nguyễn An Trí | 23120378 | 24_25 |

## 1. Dữ liệu được giao

Đường dẫn và trang gốc nằm trong [manifest](manifest.json). Tham số xử lý,
phạm vi thân bài, seed 42 và revision mô hình nằm trong [config](config.yaml).

| Phần | PDF | Trang | Cách đọc |
| --- | --- | ---: | --- |
| Chính | Kinh Thi — Tạ Quang Phát, Quyển I | 1–346 | OCR ảnh, tách nguyên văn, phiên âm, dịch nghĩa, dịch thơ và chú giải. |
| Chính | Vi Chánh | 1–330 | Đọc cột chữ từ phải sang trái theo tọa độ. Thêm ranh giới câu ở v2. |
| Chính | Đạo Đức Kinh | 1–231 | Đọc cột chữ và âm đi kèm, giữ dấu câu của bản in. |
| Chính | Tăng Quảng Hiền Văn | 1–122 | Đọc cột chữ và phần dịch. Tách số thứ tự khỏi nguyên văn. |
| Mở rộng | Long Thư — bản Hán và phiên âm | 1–226 | Đọc lớp chữ in ngang, giải mã CID, lấy dấu câu từ phiên âm để tách vế. |
| Mở rộng | LongThuTinhDo — bản dịch Việt | 1–155 | Khôi phục Unicode từ phông nhúng. Tesseract cung cấp bố cục và bản đọc dự phòng. |
| Đối chiếu OCR | Long Thư — bản khắc gỗ | 1–148 | OCR chữ Hán trên trang mẫu, dùng bản Hán–phiên âm để định vị tham chiếu. |

Đặt PDF được cấp vào `chinh/` và `mo_rong/` khi chạy từ nguồn. Corpus lấy
thân bài theo `corpus.first_body_page` và `final.long_thu.han_excluded_pages`.
Dữ liệu từng tầng vẫn ghi nhận các trang đầu sách để tra bố cục.

## 2. Cách chạy

Chạy các lệnh ở thư mục gốc trên Linux. Dùng Poppler cho ảnh PDF và CMap
Adobe-Japan1, cùng `uv` để cài môi trường Python 3.11. Cấu hình đã chạy dùng
CUDA cho hai VLM và Qwen3-Reranker, CPU cho PaddleOCR và Tesseract.
Script cài Tesseract cục bộ dùng gói Arch Linux x86_64.

```sh
bash scripts/setup_ocr.sh cu128
python3 scripts/setup_tesseract.py
source .venv-ocr/bin/activate
```

| Việc cần làm | Lệnh |
| --- | --- |
| OCR, voting và đo CER 11 trang (Tuần 2) | `python src/ocr_week2_pipeline.py` |
| Xuất lại bảng CER từ các JSON trong gói | `python src/ocr_week2_report.py` |
| Dựng v1 từ bốn PDF chính (Tuần 3) | `python src/build_corpus.py --out-dir .cache/corpus-v1/export` |
| Dựng corpus cuối từ v1 đã ghim, bổ sung Long Thư (Tuần 4–5) | `python src/finalize_corpus.py` |
| Tính lại gold và bảng kết quả từ dữ liệu đã lưu | `python src/finalize_corpus.py --stage report` |
| Đếm lại độ phủ chữ Hán với PDF nguồn | `python eval/source_coverage.py` |
| Chạy kiểm thử | `python -m unittest discover -s tests` |

Lệnh dựng corpus cuối lấy v1 từ commit `9b3b3d1`. Với checkout thiếu lịch
sử, chỉ định bản v1 đã lưu qua `--baseline`. Hai snapshot được giữ ở
`.cache/corpus-final/` và kiểm hash theo [manifest chấm](gold/review/tasks.json).
Lệnh `--stage report` dùng corpus, snapshot và phiếu đã lưu. Lệnh dựng
dữ liệu cần các PDF và mô hình đã cấu hình.

Với tuần 3, `python src/build_corpus.py --stage status` kiểm tiến độ theo
trang. Log ở `.cache/corpus-v1/run.log`. Pipeline lưu checkpoint để chạy tiếp
sau khi ngắt. Tuần 2 hỗ trợ `--dry-run` để xem lệnh và `--skip-ocr` để chạy
lại voting từ JSON dự đoán đã lưu.

## 3. Phương pháp

1. **Khảo sát và baseline.** Đối chiếu 24 trang mẫu của bốn sách chính. Demo
   CV18 đọc ba sách có lớp chữ và xuất 2.126 cặp. Bộ trích xuất dọc của nhóm
   kế thừa cách gom cột của demo, bổ sung giữ số trong tiêu đề và xử lý PUA.
   Các bước OCR, tổ chức tầng, căn chỉnh và đánh giá nằm trong mã nhóm.
2. **OCR và voting.** Render ảnh ở 300 DPI, xác định vùng chữ rồi cắt theo
   dòng Hán và khối Việt. Căn kết quả OCR theo một chuỗi trục bằng
   Levenshtein. Tại mỗi vị trí lấy ký tự có nhiều phiếu nhất, kể cả phiếu bỏ
   ký tự. Khi hòa, ưu tiên công cụ có CER thấp hơn trên tập hiệu chỉnh.
   Cả bốn công cụ bỏ phiếu Hán. PaddleOCR, Qwen và Tesseract bỏ phiếu Việt.
3. **Chuẩn hóa và v1.** Giữ chữ phồn thể, chuẩn hóa bộ thủ về dạng chữ tương
   ứng và thay PUA chưa ánh xạ bằng `〓` kèm cờ. Lưu Việt và phiên âm ở NFC.
   Nối đoạn qua trang theo bài và chương. Nhóm tự cài Gale–Church bằng quy
   hoạch động, dùng số thứ tự câu làm mốc khi bản in có chỉ mục tương ứng.
4. **Cải tiến Vi Chánh.** Chèn 150 ranh giới bằng mô hình chấm câu cổ văn và
   kiểm tra thứ tự 10.289 chữ Hán trước và sau. Khi ghép, ưu tiên cụm hai
   đến ba âm Hán Việt xuất hiện trong vế dịch. Tỉ lệ chữ Hán cấp câu tăng từ
   23,69% ở v1 lên 59,64% ở v2.
5. **Long Thư.** Định vị theo quyển, tiêu đề và số mục. Dấu câu phiên âm
   hướng dẫn tách vế Hán. Vế Việt dùng dấu trong bản in của bản dịch.
   Multilingual E5 tìm ứng viên và Qwen3-Reranker kiểm tra nội dung hai vế.
   Quy hoạch động giữ thứ tự nguồn và có thể giữ riêng vế thiếu đối ứng.
   Lượt cuối kiểm ranh giới lời dẫn, câu trích và lời thoại. Các mô hình có
   sẵn chạy ở chế độ suy luận.

Giữ cờ ở các cặp cần rà, lưu vị trí in lặp trong `extra.other_occurrences`
khi khử trùng. Tệp sửa tay nằm trong `patches/`. Các lỗi in đã xác nhận
được ghi riêng trong [source_errors.tsv](out/source_errors.tsv).

## 4. Đánh giá

### OCR Kinh Thi

Mẫu gồm 11 trang PDF 38–48, có [bản chép tham chiếu](gold/ocr/week2/).
Micro CER lấy tổng số phép chèn, xóa và thay chia cho tổng số ký tự tham
chiếu, tính riêng cho Hán và Việt. Xem số lỗi từng công cụ và từng tầng
trong [bảng CER](out/ocr/week2/comparison.md).

| Công cụ | CER Hán | CER Việt |
| --- | ---: | ---: |
| PaddleOCR | 33,20% | 15,21% |
| GOT-OCR2 | 39,75% | 22,82% |
| Qwen2.5-VL | 9,02% | 0,89% |
| Tesseract | 41,80% | 3,70% |
| **Voting** | **8,61% (21/244)** | **0,80% (67/8.405)** |

Voting thấp hơn từng công cụ theo hai hệ chữ trên mẫu hiệu chỉnh. Cùng
11 trang được dùng để chọn cấu hình và thứ tự ưu tiên khi hòa. Các thử
nghiệm nằm trong [biên bản hiệu chỉnh](out/ocr/week2/scan_profile_probe.md).

### Gold và căn chỉnh

Mỗi sinh viên chấm 100 cặp phân tầng theo sách, gồm 30 cặp chung. Gold có
170 cặp duy nhất. Cohen’s κ **1,000** được tính trên nhãn đúng/sai ghép v2
trước khi thống nhất cách chép bốn mẫu khác nhau. V1 chỉ có bốn sách chính.
[Kết quả chấm và quyết định đối chiếu](gold/review/README.md)

| Phiên bản và phạm vi | Precision | Recall |
| --- | ---: | ---: |
| V1, bốn sách chính | 98,28% (114/116) | 83,82% (114/136) |
| V2, bốn sách chính | 100,00% (129/129) | 94,85% (129/136) |
| V2, toàn bộ | 85,53% (136/159) | 80,00% (136/170) |
| Bản nộp, bốn sách chính | 98,47% (129/131) | 94,85% (129/136) |
| Bản nộp, Long Thư | 64,71% (22/34) | 64,71% (22/34) |
| **Bản nộp, toàn bộ** | **91,52% (151/165)** | **88,82% (151/170)** |

Precision dùng các dự đoán cấp câu tại vị trí mẫu. Recall dùng các cặp gold.
Với cặp mới sau khi căn lại, bộ chấm định vị theo vế Hán và trang nguồn
trước khi so hai vế, trang Việt và loại dịch. Một phần gold Long Thư đã
được dùng khi hiệu chỉnh ranh giới. [Kết quả đến từng mã mẫu](out/evaluation/submission_metrics.json)

### Cấp câu và độ phủ bản nộp

| Sách | Bản ghi | Cặp cấp câu | Tỉ lệ cặp cấp câu | Tỉ lệ chữ Hán cấp câu |
| --- | ---: | ---: | ---: | ---: |
| Kinh Thi | 2.418 | 2.351 | 97,23% | 97,06% |
| Vi Chánh | 324 | 248 | 76,54% | 59,64% |
| Đạo Đức Kinh | 1.081 | 1.081 | 100,00% | 100,00% |
| Tăng Quảng Hiền Văn | 709 | 709 | 100,00% | 100,00% |
| Long Thư | 3.723 | 2.826 | 75,91% | 75,99% |
| **Toàn bộ** | **8.255** | **7.215** | **87,40%** | |

Chữ Hán cấp câu đếm trên loại `dich_sat` để nguyên văn có nhiều bản
dịch được tính một lần. Mẫu số độ phủ lấy từ lớp chữ của bốn PDF và mẫu
phân tầng 48/309 trang thân bài Kinh Thi. Độ phủ theo vị trí chữ Hán ước
tính **97,65% (64.723/66.279)**, kể cả chữ chưa ghép được vế Việt.
[Số đếm và phạm vi kiểm tra](out/evaluation/source_coverage.json)

| Điều kiện CV18 | Kết quả bản nộp |
| --- | --- |
| Precision ≥90%, recall ≥80% | 91,52% và 88,82%. |
| Độ phủ Hán ≥85% | Ước tính 97,65%. |
| Sách thơ ≥95% chữ Hán cấp câu | Kinh Thi 97,06%. |
| Vi Chánh tăng ≥30 điểm phần trăm so với demo | 59,64% so với 22%, tăng 37,64 điểm. |
| Gold ≥100 cặp/người, 30 mẫu chung, κ ≥0,8 | 100 cặp/người, 30 mẫu chung, κ = 1,000. |

### OCR bản khắc gỗ Long Thư

Đo trên 4.158 chữ từ 12/14 trang mẫu được định vị tự động trong bản
Hán–phiên âm. Micro CER của Tesseract, PaddleOCR, GOT-OCR2 và voting lần
lượt là **13,97%**, **5,46%**, **10,05%** và **5,75%**. PaddleOCR có CER
thấp nhất ở phép đo này. Hai trang PDF 15 và 135 chưa định vị được đoạn
tham chiếu. Kết quả đang dùng ranh giới khớp tự động.
[Số liệu](out/evaluation/long_thu_cer.json) · [Phiếu đối chiếu](gold/review/woodblock.tsv)

## 5. Đầu ra theo schema CV18

| Tệp hoặc thư mục | Nội dung |
| --- | --- |
| [out/corpus.jsonl](out/corpus.jsonl) | Corpus cuối, mỗi dòng một bản ghi theo schema chung. |
| [gold/gold.jsonl](gold/gold.jsonl) | Gold theo cùng schema, thêm `annotator` và giữ người chấm chung ở `extra.reviewers`. |
| [out/source_errors.tsv](out/source_errors.tsv) | Dị biệt trong sách nguồn đã xác nhận. |
| [out/report.md](out/report.md) | Thống kê trước/sau, kết quả căn chỉnh, độ phủ, CER khắc gỗ và cờ. |
| [src/](src/) · [eval/eval.py](eval/eval.py) · [tests/](tests/) | Pipeline, bộ chấm và kiểm thử. |
| [report.pdf](report.pdf) | Báo cáo giữa kỳ gồm sáu mục theo yêu cầu nộp bài. |

`pages` lấy số trang PDF cộng `page_offset`. Với Long Thư, tra thêm trang
Hán, phiên âm và Việt riêng trong `extra`. `level=sentence` giới hạn mỗi vế
tối đa hai câu. `phien_am` viết thường, cách nhau một dấu cách và có một ô
cho mỗi chữ Hán. `score` của Gale–Church là `exp(-chi phí / số đơn vị)`.
Với cặp Long Thư được reranker chấm, `score` là `1 / (1 + exp(-logit/2))`.
`han_only`, `viet_only`, `reading_mismatch` và các cờ khác giữ vị trí cần rà.

Gói nộp `CV18_24120098_23120378.zip` chứa corpus, gold, bảng lỗi nguồn và
một PDF báo cáo. Mã nguồn, cách chạy và hồ sơ đánh giá nằm trong repo.
PDF sách nguồn, ảnh OCR/crop, môi trường, trọng số, cache, log và thông tin
đăng nhập lưu riêng. [Sơ đồ thư mục đầu ra](out/README.md)
