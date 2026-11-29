# Nhóm 1 — Corpus song ngữ Hán–Việt

Môn **Nhập môn xử lý ngôn ngữ tự nhiên**. Mục tiêu: xây pipeline từ PDF đến
các cặp chữ Hán, phiên âm Hán Việt và bản dịch Việt theo hướng dẫn CV18.

| MSSV | Thành viên | Mã lớp | Nhiệm vụ |
| --- | --- | --- | --- |
| 24120098 | Nguyễn Quốc Nam | 24_25 | Viết báo cáo, triển khai mô hình OCR |
| 23120378 | Nguyễn An Trí | 24_25 | Viết báo cáo |

## Dữ liệu và cấu hình

`manifest.json` ghi loại PDF, phần được giao và `page_offset`.
`config.yaml` khai báo đủ 4 file chính và 3 file mở rộng, cùng cấu hình OCR và corpus.

| Phần | Sách / file | Trang PDF được giao | Cách xử lý |
| --- | --- | --- | --- |
| Chính | Kinh Thi, Quyển I | 1–346 | OCR; tách Hán, phiên âm, dịch nghĩa, dịch thơ và chú giải |
| Chính | Vi Chánh | 1–330 | Lớp text in dọc; v2 thêm ranh giới câu và mốc từ vựng |
| Chính | Đạo Đức Kinh | 1–231 | Lớp text in dọc |
| Chính | Tăng Quảng Hiền Văn | 1–122 | Lớp text in dọc |
| Mở rộng | Long Thư — Hán + phiên âm | 1–226 | Lớp text in ngang; căn chỉnh với bản dịch Việt |
| Mở rộng | LongThuTinhDo — bản dịch Việt | 1–155 | Font hỏng bảng mã; OCR tiếng Việt |
| Mở rộng | Long Thư — bản khắc gỗ | 1–148 | Đối chiếu, đánh giá OCR chữ Hán |

Các đường dẫn trong config tính từ root project. Trường `pages` của đầu ra
dùng trang PDF cộng `page_offset`; số trang in trên sách được ghi riêng nếu cần.
`source: text` gồm cả in dọc và in ngang; loại chi tiết nằm trong manifest.

## Môi trường và cách chạy baseline

Cần Python ≥ 3.9, Poppler (`pdftoppm`, `pdftotext`) và `pdfplumber`.
Python 3.11 được khuyến nghị khi chuẩn bị thêm các thư viện OCR.

```sh
# Cài Poppler: Ubuntu/Debian dùng sudo apt install poppler-utils;
# macOS dùng brew install poppler; Arch Linux dùng sudo pacman -S poppler.
python3 -m venv .venv
source .venv/bin/activate
python -m pip install pdfplumber==0.11.10
```

Trên PowerShell, kích hoạt môi trường bằng `.venv\Scripts\Activate.ps1`.

Baseline đã chạy và được giữ tại `tutorials/han_viet_corpus_demo/out/`.
Mã demo được cấp riêng trong `tutorials/han_viet_corpus_demo/`; PDF gốc nằm
ở `chinh/`, `mo_rong/`. Các thư mục này đang bị Git bỏ qua, nên cần bổ sung
từ bộ tài liệu được giao khi dùng một bản clone mới.

Các lệnh dưới đây dành cho khi cần chạy lại, thực hiện tại root project;
đầu ra mới được tách khỏi baseline đã lưu:

```sh
# Thử 20 trang đầu của mỗi sách text_vertical
python tutorials/han_viet_corpus_demo/build_corpus.py --group . --pages 1-20 --out out/demo_preview

# Chạy đủ 3 sách text_vertical
python tutorials/han_viet_corpus_demo/build_corpus.py --group . --out out/demo_rerun

# Kiểm tra thứ tự chữ và các tầng ở một khoảng trang
python tutorials/han_viet_corpus_demo/debug_stream.py "chinh/Vi Chánh (tr1-330).pdf" 4 9
```

Mở `tutorials/han_viet_corpus_demo/out/viewer.html` bằng trình duyệt để xem
baseline đã lưu. Mỗi lần chạy tạo `corpus.jsonl`, `char_readings.tsv`,
`report.md`, `viewer.html` trong thư mục được chỉ định bằng `--out`.

Demo **chỉ đọc manifest**, chưa đọc `config.yaml`, chưa có OCR và không xử lý
file `text_horizontal`/`text_broken`. Các tham số OCR, chấm câu, embedding
và seed trong config dành cho pipeline nhóm sẽ triển khai trong `src/`.

## Phương pháp và phần kế thừa

Baseline dùng nguyên mã demo được cấp trong tài liệu CV18:

- `hvcorpus/extract_vertical.py`: trích xuất tọa độ, gom cột và tách tầng.
- `hvcorpus/normalize.py`: chuẩn hóa ký tự Hán, tiếng Việt và phiên âm.
- `hvcorpus/align.py`: gom đoạn, nối qua trang, Gale–Church và mốc âm Hán Việt.
- `build_corpus.py`, `viewer.py`: gắn cờ, thống kê và hiển thị kết quả.

Baseline được giữ để so sánh và không chạy lại trong pipeline Tuần 3.
`src/corpus/extract_vertical.py` kế thừa phần đọc tọa độ của demo, có ghi nguồn;
bổ sung giữ số trong tiêu đề/bản dịch và nhận diện PUA. Thuật toán Gale–Church
trong `src/corpus/align.py`, bước ghép đoạn, chuẩn hóa và xuất schema chung
được triển khai trong `src/corpus/`. Pipeline chính là `src/build_corpus.py`.

## Cài đặt và chạy OCR tuần 2

Mẫu gồm **11 trang PDF 38–48 của Kinh Thi**, render ở 300 DPI. Bản tham chiếu
được đối chiếu với ảnh và lưu tại `gold/ocr/week2/`; nguồn ảnh có manifest và
SHA-256. Các phép thử cấu hình dùng cùng bộ tham chiếu đã chốt.

### Chạy pipeline bằng một lệnh

Môi trường hiện có `.venv-ocr`. Trên máy mới, dùng `bash scripts/setup_ocr.sh cu128`
để chuẩn bị Python 3.11/PyTorch CUDA. Tesseract được cài cục bộ trên Arch Linux
x86_64 bằng `python3 scripts/setup_tesseract.py`; model và thư viện nằm trong
`.cache/ocr/tesseract/`. Script cố định phiên bản, kiểm SHA-256 gói và lưu
revision của `tessdata_best`.

```sh
source .venv-ocr/bin/activate
python src/ocr_week2_pipeline.py
```

Lệnh đọc phần `ocr` của `config.yaml`, khôi phục ảnh/crop còn thiếu từ PDF gốc,
chạy lần lượt các công cụ, voting rồi xuất bảng CER. Trên máy mới, đặt PDF
được cấp vào đường dẫn `ocr.sample_pdf`; ảnh không cần đưa lên git.
`layout/regions.json` giữ tọa độ crop, kích thước, DPI và SHA-256 để kiểm tra
đúng mẫu đã chấm (bản render hiện dùng Poppler 26.10.0; Pillow cố định trong
requirements). Các kết quả cùng ảnh/cấu hình được dùng lại từ cache; thêm
`--overwrite` để suy luận lại toàn bộ. Khi bị ngắt, chạy lại cùng lệnh để tiếp tục.

```sh
# Xem các lệnh sẽ chạy
python src/ocr_week2_pipeline.py --dry-run

# Chỉ dựng lại voting và CER từ OCR thô hiện có
python src/ocr_week2_pipeline.py --skip-ocr
```

### Cấu hình đã chọn

| Công cụ | Thiết bị | Cấu hình |
| --- | --- | --- |
| PaddleOCR 3.3.2 | CPU | Bộ Hán nhận trực tiếp từng dòng; vùng Việt dùng pipeline gốc `vi` |
| GOT-OCR2 | CUDA | `scan`: tách dòng Hán, giữ nguyên khối Việt; tối đa 2.048 token |
| Qwen2.5-VL-7B | CUDA, NF4 4-bit | `balanced`: tách dòng Hán, giữ nguyên khối Việt; CPU offload; 512 token, 401.408 pixel |
| Tesseract 5.5.4 | CPU | `balanced`: `chi_tra` cho Hán; `vie` cho Việt; `vie+chi_tra` cho chú giải |

Seed là 42. Revision hai VLM được cố định trong `src/ocr.py`; Tesseract dùng
`tessdata_best` commit `e12c65a915945e4c28e237a9b52bc4a8f39a0cec`.
Các model có sẵn chạy suy luận. Phiên bản thư viện ở `requirements-ocr.txt`
và metadata từng lượt chạy nằm trong `out/ocr/week2/runs/`.

Tiền xử lý Hán gồm cắt dòng bằng hình ảnh, phóng gấp đôi, thêm viền 16 pixel
và autocontrast. Qwen dùng `repetition_penalty=1.0` khi đọc dòng Hán để giữ
chữ lặp; phần Việt giữ ảnh khối và prompt gốc. Tesseract dùng PSM 7 cho dòng
Hán, PSM 6 cho khối Việt. Tham khảo [hướng dẫn chất lượng Tesseract](https://tesseract-ocr.github.io/tessdoc/ImproveQuality.html)
và [model có sẵn tessdata_best](https://github.com/tesseract-ocr/tessdata_best).

Thử tách mọi dòng Việt làm CER Việt của Paddle tăng từ 15,21% lên 21,37%,
nên giữ cấu hình Paddle gốc. Tesseract giữ khối Việt đạt 3,70%, tốt hơn
11,87% của biến thể tách dòng. Các phép thử và lý do lựa chọn được ghi trong
`out/ocr/week2/scan_profile_probe.md`.

### Voting theo đúng yêu cầu hướng dẫn

Căn chỉnh ký tự bằng **Levenshtein với chi phí đơn vị**. Mỗi công cụ được
căn với cùng chuỗi trục của công cụ có CER tốt hơn để giảm lệch tích lũy
(`star` alignment). Ký tự trống là một phiếu bỏ ký tự. Ở mỗi vị trí lấy
ký tự có nhiều phiếu nhất; hòa thì theo công cụ có CER thấp hơn.

- **Hán:** cả 4 công cụ bỏ phiếu.
- **Việt:** PaddleOCR, Qwen và Tesseract bỏ phiếu; GOT có CER Việt cao nhất
  nên được giữ để so sánh thay vì tham gia phiếu Việt.

Mỗi hệ chữ đều có ít nhất **3 công cụ**. Việc chọn hệ chữ dựa vào Unicode
của chuỗi OCR trục. Đầu vào suy luận gồm ảnh và cấu hình; tham chiếu dùng để
đo CER và xếp thứ tự khi hòa. Các tập công cụ được cố định cho cả 11 trang.
Cấu hình và hash đầu vào được ghi trong `out/ocr/week2/vote_settings.json`.

### Kết quả đã tính lại trên 11 trang

| Kết quả | CER Hán | CER Việt | CER gộp |
| --- | ---: | ---: | ---: |
| PaddleOCR | 33,20% | 15,21% | 15,71% |
| GOT-OCR2 | 39,75% | 22,82% | 23,30% |
| Qwen2.5-VL | 9,02% | 0,89% | 1,12% |
| Tesseract | 41,80% | 3,70% | 4,78% |
| **Voting** | **8,61%** | **0,80%** | **1,02%** |

Voting có **21/244 lỗi Hán** và **67/8.405 lỗi Việt**, thấp hơn từng công cụ
đơn lẻ trên mẫu. Trước hiệu chỉnh, voting là 12,30% Hán và 3,28% Việt;
CER gộp giảm từ 3,54% xuống 1,02%. Riêng tầng Hán nguyên văn, voting đạt
3,57% (6/168). Một số tầng riêng vẫn có thể kém Qwen, như phiên âm và chú giải.

CER dùng NFC; khi chấm theo hệ chữ bỏ khoảng trắng, giữ chữ hoa, dấu câu và
dấu thanh. Hán gồm mọi ký tự CJK trong tiêu đề, nguyên văn và chú giải;
Việt gồm các ký tự còn lại. `can_kiem_tra` được loại khỏi CER. Bảng chi tiết
nằm ở `out/ocr/week2/comparison.md`.

Thứ tự hòa và lựa chọn cấu hình được hiệu chỉnh trên chính tập 11 trang;
đây là kết quả trên mẫu hiệu chỉnh, chưa phải đánh giá độc lập cho cả sách.

### Bản tham chiếu và đầu ra

Mỗi file `page-XXXX.json` có các mảng `tieu_de`, `han`, `phien_am`, `dich_sat`,
`dich_tho`, `chu_thich`, `can_kiem_tra`. Số trang lấy từ tên file; metadata chạy
được lưu riêng. Bản tham chiếu giữ cách in nguồn; sửa tay ghi trong `patches/*.tsv`.

```text
gold/ocr/week2/page-XXXX.json           # bản tham chiếu
out/ocr/week2/
  pages/{paddleocr,got-ocr2,qwen2.5-vl,tesseract,voting}/page-XXXX.json
  runs/<model>.json                    # cấu hình, OCR thô và cache
  comparison.md                       # CER theo hệ chữ và từng tầng
  vote_settings.json                  # phương pháp, công cụ, hash đầu vào
  scan_profile_probe.md               # biên bản thử cấu hình
  layout/regions.json                 # tọa độ, thứ tự, nguồn và hash crop
  images/                             # ảnh trang, được gitignore
  layout/images/                      # ảnh crop, được gitignore
```

`viewer.html` cũ thuộc chế độ archive và chưa phản ánh đầu ra mới theo model.
JSON trong `pages/<model>/` là OCR thô dùng để đánh giá. CLI giữ `--format reference`
cho lệnh chạy riêng; `--profile balanced` chọn cấu hình giữ khối Việt.
Qwen có thể dùng `--native-cache <run.json>` để tái dùng OCR khối Việt nếu
model, revision, ảnh, prompt, seed, độ phân giải và chế độ suy luận tương đương;
nguồn cache được lưu ở từng record. Cấu hình Hán mới vẫn chạy trên ảnh.

Với mẫu mới, chuẩn bị ảnh và bố cục trước khi chạy OCR theo tầng:

```sh
python src/ocr.py render --pdf "chinh/Kinh Thi - Ta Quang Phát 1 (tr1-346).pdf" --pages 38-48 --dpi 300
python src/ocr.py run --engine paddleocr --lang chinese_cht --device cpu --input out/ocr/week2/images
python src/layout.py
```

`src/layout.py` dùng PP-DocLayout cộng luật cho bố cục ngang Kinh Thi, xuất
crop và `regions.json`. Corpus và căn chỉnh câu dùng pipeline Tuần 3 dưới đây.

## Corpus v1 — Tuần 3

Corpus v1 gồm Kinh Thi 346 trang, Vi Chánh 330 trang, Đạo Đức Kinh 231 trang
và Tăng Quảng Hiền Văn 122 trang. Tạo lại bản v1 trong thư mục riêng:

```sh
source .venv-ocr/bin/activate
python src/build_corpus.py --out-dir .cache/corpus-v1/export
```

Lệnh trích xuất text → dò bố cục scan → chạy riêng từng công cụ OCR → voting
→ Gale–Church → xuất corpus. Bốn công cụ và tập phiếu Hán/Việt giữ như Tuần 2;
thứ tự hòa được cố định bằng bản sao calibration, không tính lại trên sách mới.
Mỗi model chạy trong tiến trình riêng để giải phóng RAM/VRAM trước model tiếp theo.
Checkpoint theo trang/crop cho phép chạy lại cùng lệnh để tiếp tục khi bị ngắt.

```sh
# Xem tiến độ mà không nạp model
python src/build_corpus.py --stage status

# Xem log của lần chạy toàn pipeline
tail -f .cache/corpus-v1/run.log

# Xuất lại corpus từ checkpoint, không chạy OCR
python src/build_corpus.py --stage assemble --out-dir .cache/corpus-v1/export
```

Các lựa chọn để xử lý điểm khó:

- Dò bố cục bằng PP-DocLayout và gợi ý tọa độ PaddleOCR; ảnh dò giới hạn
  1.280 pixel, ảnh crop OCR giữ 300 DPI. Khối Việt dài được chia tối đa
  8 dòng/crop để giảm đỉnh RAM và tránh chạm giới hạn token.
- Giữ trạng thái bài/chương qua trang; phần chú giải có chữ Hán vẫn là chú giải.
  Dịch sát và dịch thơ căn chỉnh riêng, có `viet_type` riêng.
- Bìa/mục lục/lời giới thiệu được giữ trong dữ liệu tầng; phạm vi phần tác phẩm
  bắt đầu ở trang PDF 38/4/6/3, khai báo trong `corpus.first_body_page`.
- Gale–Church dùng độ dài Hán/âm tiết Việt với các bước 1–1, 1–2, 2–1,
  2–2, 1–3, 3–1 và ghép rỗng. Không bỏ cặp không khớp; giữ cờ `han_only`/`viet_only`.
  Đoạn Vi Chánh thiếu ranh giới câu được giữ ở cấp đoạn.
- Với Kinh Thi, số thứ tự đọc được ở phiên âm và dịch sát làm mốc cấu trúc
  khi hai dãy số duy nhất và tăng dần. Gale–Church giữ các mốc này trong
  cùng bước ghép, tránh dịch dài làm lệch sang câu khác; dịch thơ dùng độ dài.
- Chuẩn hóa NFKC cho bộ thủ, NFC cho Việt; giữ chữ phồn thể và lặp có nghĩa.
  PUA chưa ánh xạ hoặc âm không lấy được ghi `〓` và gắn cờ, giữ âm nguồn
  trong `phien_am_goc`. Không điền âm đoán hoặc sửa chính tả nguồn.

```text
out/
  corpus.jsonl                # schema chung, luôn ghi rõ tiến độ trong report
  report.md                   # số cặp, độ phủ, tỉ lệ chữ Hán cấp câu, cờ
  source_errors.tsv           # chỉ lỗi nguồn đã xác nhận
  layers/<book>.jsonl         # dữ liệu tầng theo từng trang, bốn file cho bốn sách
  ocr/week2/                  # mẫu đánh giá đã chốt
.cache/corpus-v1/             # ảnh, crop, OCR thô, metadata, checkpoint và log
```

`score = exp(-chi phí Gale–Church/số đơn vị)` là điểm theo độ dài. Độ phủ so với
nguyên văn đã trích xuất. Bản tham chiếu OCR dành riêng cho đánh giá.

## Corpus — Tuần 4 và 5

```sh
source .venv-ocr/bin/activate
python src/finalize_corpus.py
```

Lệnh lấy v1 từ commit `9b3b3d1`, cải tiến Vi Chánh, xử lý Long Thư, gộp
cặp trùng và cập nhật các bảng đánh giá trong `out/`. Với checkout thiếu
lịch sử, dùng `--baseline` trỏ tới corpus v1 đủ bốn sách. Giữ các lớp v1 ở
`out/layers/`. Tesseract cần thêm `chi_tra_vert`. Chạy
`python3 scripts/setup_tesseract.py` để cài cục bộ. Cấu hình CMap Adobe-Japan1
từ Poppler và thiết bị GOT cho mẫu khắc gỗ ở `config.yaml`.

- **Vi Chánh.** Thêm 150 ranh giới câu bằng một mô hình có sẵn, kiểm tra
  nguyên vẹn 10.289 chữ Hán. Gale–Church ưu tiên cụm 2–3 âm Hán Việt xuất
  hiện trong câu dịch. Bốn đoạn giữ bản v1 vì phương án mới để sót một vế.
  Chữ Hán ở cấp câu tăng **23,69% → 59,64%** (+35,95 điểm phần trăm).
  [Mô hình chấm câu cổ văn](https://huggingface.co/raynardj/classical-chinese-punctuation-guwen-biaodian)
- **Long Thư.** Đọc 226 trang Hán–phiên âm và 155 trang dịch Việt.
  Dùng CMap và tọa độ để giải 248 mã CID Hán và gộp glyph chồng vị trí.
  Khôi phục chữ Việt từ bảng `cmap` của phông TrueType nhúng. Tesseract giữ
  vai trò nhận bố cục và dự phòng khi trang còn glyph chưa giải mã được.
  Căn theo quyển, tiêu đề, số mục và nội dung hai bản. Dấu chấm, dấu phẩy
  của phiên âm hướng dẫn tách vế Hán. Vế Việt giữ dấu câu trong bản dịch.
  Mỗi cặp lưu trang Hán, phiên âm và Việt trong `extra` để tra từng PDF.
- **Khắc gỗ.** Đọc 14 trang với Tesseract, PaddleOCR và GOT-OCR2. Dùng bản
  Hán–phiên âm định vị 12 đoạn khớp. Micro CER Hán trên **4.158 chữ** là
  13,97% / 5,46% / 10,05% và voting 5,75%. Paddle tốt nhất trên mẫu này.
  [Phiếu khắc gỗ](gold/review/woodblock.tsv)
- **Đầu ra.** Gộp cặp trùng cùng loại dịch và phiên âm, giữ các vị trí
  in lặp. Hai dị biệt âm in đã đối chiếu ảnh PDF được ghi ở `source_errors.tsv`.

Với Long Thư, `score` của cặp được Qwen chấm là `1 / (1 + exp(-logit/2))`.
Vế thiếu đối ứng có điểm 0. Báo cáo precision và recall dùng phép đánh giá
trên các mẫu tham chiếu.

### Căn lại riêng Long Thư

```sh
source .venv-ocr/bin/activate
python -u src/finalize_corpus.py --stage long-thu
```

Lệnh đọc lại hai bản từ dữ liệu trích xuất đã lưu, dùng Multilingual E5
chọn ứng viên và Qwen3-Reranker chấm độ khớp nội dung. Câu trích gần trùng
phiên âm và đứng ngay trước “Nghĩa là” được giữ riêng để ưu tiên ghép với lời giải nghĩa.
Sau lượt ghép đầu, dấu câu in khoanh vị trí tách lời dẫn và lời thoại.
E5 so hai phương án ghép theo thứ tự và đảo thứ tự. Reranker kiểm tra từng
cặp sau khi tách và kiểm lại câu trích khi lấy thêm phần cuối từ vế Việt kế bên.
Cấu hình và revision nằm trong `final.long_thu.edition_alignment`. Reranker
dùng CUDA ở lượt đầu và CPU ở lượt kiểm lại ranh giới. Điểm đã chấm được lưu
trong `.cache/`.
[Multilingual E5](https://huggingface.co/intfloat/multilingual-e5-small),
[Qwen3-Reranker](https://huggingface.co/Qwen/Qwen3-Reranker-0.6B)

Lệnh dùng snapshot v1 và v2 mà phiếu gold đang tham chiếu. Cập nhật Long Thư
trong `out/corpus.jsonl` và các bảng kết quả đi kèm. Nếu chưa có snapshot, dùng
`python src/finalize_corpus.py --stage data` để tạo trong `.cache/corpus-final/`.
Tra Hán ở `extra.han_pdf_pages`, phiên âm ở `extra.phien_am_pdf_pages` trong
cùng PDF và dịch ở `extra.viet_pdf_pages` trong PDF còn lại. Phiên âm có dấu câu
nằm ở `phien_am_goc`. Các phần thiếu vế tương ứng có cờ `han_only` hoặc `viet_only`.

Corpus hiện hành có **8.255 bản ghi**, gồm **3.723 bản ghi Long Thư**. Phục hồi
được chữ Việt trên **155/155 trang**. Trên 14 cặp dùng khi chỉnh ranh giới, số cặp
khớp hai vế và trang nguồn là **3/14** ở v2, **10/14** ở lần căn dùng chữ OCR,
**11/14** sau khi phục hồi lớp chữ và **14/14** sau khi chỉnh ranh giới.
Trên 20 mẫu cá nhân đã kiểm, các số tương ứng là **5/20**, **13/20**,
**16/20** và **19/20**. Long Thư giữ 40.270 chữ Hán đã trích xuất, với
76,43% có vế dịch. [Bảng kết quả](out/report.md)

Mẫu gold đã chia sẵn cho **Nam và Trí**. Mỗi người gán 100 cặp phân tầng theo
sách, gồm 30 cặp chung để chấm độc lập. Sau khi điền phiếu, chạy
`python src/finalize_corpus.py --stage report` để gộp gold và đo precision,
recall, κ. [Cách gán và phân công](gold/review/README.md)

## Kết quả và tiến độ

| Sách | Số cặp | Cấp câu | Cấp đoạn |
| --- | ---: | ---: | ---: |
| Vi Chánh | 217 | 115 | 102 |
| Đạo Đức Kinh | 1.200 | 1.193 | 7 |
| Tăng Quảng Hiền Văn | 709 | 709 | 0 |
| **Tổng** | **2.126** | **2.017** | **109** |

Có 1.886 cặp không gắn cờ (khoảng 89%); đây không phải precision căn chỉnh.
Số liệu trên là **baseline demo**, lấy từ `tutorials/han_viet_corpus_demo/out/report.md`.
Số liệu v1 và v2 nằm trong [out/report.md](out/report.md).

- **Tuần 1:** ghi nhận 24 trang của 4 sách chính; chi tiết ở
  `tutorials/reports/week1_page_review.md` và `report.pdf`.
  Trang 7 Đạo Đức Kinh chỉ đối chiếu một phần; trang 44 Kinh Thi chỉ lấy
  phần thuộc bài Quan thư.
- **Tuần 2:** hoàn thành đầu ra OCR trên 11 trang PDF 38–48: tham chiếu,
  bốn công cụ có sẵn, voting đa số (4 phiếu Hán/3 phiếu Việt) và CER riêng.
  Voting đạt **8,61% Hán, 0,80% Việt**, thấp hơn từng công cụ trên mẫu.
  Cấu hình đã chốt trong `config.yaml`; `src/ocr_week2_pipeline.py` đọc và chạy
  toàn bộ bước khôi phục ảnh/crop–OCR–voting–CER. Các số liệu là kết quả trên mẫu hiệu chỉnh.
- **Tuần 3:** đã xuất corpus v1 đủ bốn sách phần chính, hoàn tất lúc 15:01
  ngày 20/11/2026. Bốn OCR đều xong 346/346 trang Kinh Thi, cùng 683 trang text.
  Tổng **4.494 cặp**: Kinh Thi 2.505, Vi Chánh 190, Đạo Đức Kinh 1.090,
  Tăng Quảng Hiền Văn 709; gồm 4.321 cặp cấp câu và 173 cặp cấp đoạn.
  Schema, NFC, số âm/chữ và hash nguồn đã kiểm tra; 75 kiểm thử đều qua.
  Còn 626 cặp có `reading_mismatch`, 27 `han_only`, 20 `viet_only` và 99 cờ
  trùng cần xem xét. Tám crop GOT chạm giới hạn token; ba công cụ còn lại không có.
- **Tuần 4–5.** Đã chạy cải tiến, mở rộng Long Thư, đo CER tự động và khử
  trùng. Đã nhập **100 quyết định mỗi người**, xuất **170 cặp gold duy nhất**
  và tính Cohen’s κ trên **30 mẫu chung**. Ranh giới bản khắc gỗ còn chờ
  xác nhận. [Phiếu đối chiếu](gold/review/README.md)

Precision và recall dùng 170 cặp gold, gồm 136 cặp phần chính và 34 cặp
Long Thư. Bản v1 chỉ gồm phần chính. Bản v2 được giữ làm mốc trước khi
căn lại Long Thư.

| Phạm vi | Precision | Recall |
| --- | ---: | ---: |
| Bốn sách chính, v1 | 98,28% (114/116) | 83,82% (114/136) |
| Bốn sách chính, v2 | 100,00% (129/129) | 94,85% (129/136) |
| Long Thư, v2 | 23,33% (7/30) | 20,59% (7/34) |
| **Toàn bộ, v2** | **85,53% (136/159)** | **80,00% (136/170)** |

### Đánh giá corpus nộp

```sh
python eval/eval.py --submission
python eval/source_coverage.py
```

Lệnh thứ hai cần PDF nguồn. Bản ZIP có snapshot v1 và v2 để chạy lại
`python src/finalize_corpus.py --stage report` ngay sau khi giải nén.
Phép đo căn chỉnh dùng lại quyết định trên các
cặp v2 giữ nguyên. Các dự đoán mới được tìm theo chữ Hán và trang nguồn
trước khi so bản dịch và loại dịch. Một phần gold Long Thư đã được dùng
khi chỉnh ranh giới. [Kết quả theo mẫu](out/evaluation/submission_metrics.json)

| Phạm vi | Precision | Recall |
| --- | ---: | ---: |
| Bốn sách chính | 98,47% (129/131) | 94,85% (129/136) |
| Long Thư | 64,71% (22/34) | 64,71% (22/34) |
| **Toàn bộ** | **91,52% (151/165)** | **88,82% (151/170)** |

Hai người cùng nhãn ghép v2 trên 30 mẫu chung, gồm 26 nhãn đúng và 4 nhãn
sai, cho Cohen’s κ = **1,000** trước khi thống nhất văn bản tham chiếu.
Bốn mẫu khác nhau về chữ chép, trang nguồn hoặc loại dịch đã được đối chiếu
lại và ghi căn cứ. [Bảng đối chiếu](gold/review/reconcile.tsv)

Các lỗi còn lại ở Long Thư gồm cặp bị gộp hoặc tách sai, vế thiếu đối ứng
và đoạn kệ đang lưu dưới `dich_sat`. [Phiếu kèm trang đối chiếu](gold/review/23120378.tsv)

Độ phủ chữ Hán ước tính **97,65% (64.723/66.279)**. Mẫu số lấy từ bốn PDF
có lớp chữ và ước tính cho Kinh Thi dựa trên 48/309 trang ảnh được kiểm.
Mỗi vị trí chữ Hán tính một lần, gồm vế Hán chưa có đối ứng.
[Chi tiết độ phủ](out/evaluation/source_coverage.json)

| Chỉ số corpus | Hiện tại | Yêu cầu |
| --- | --- | --- |
| CER OCR theo Hán/Việt | Voting Hán 8,61%, Việt 0,80% trên 11 trang | Đã thấp hơn từng công cụ trên mẫu hiệu chỉnh |
| Precision / recall căn chỉnh | Corpus nộp đạt 91,52% / 88,82% trên 170 cặp gold | ≥90% / ≥80% |
| Độ phủ chữ Hán | Ước tính 97,65% theo PDF nguồn | ≥85% phần được giao |
| Tỉ lệ Hán cấp câu của corpus nộp | Kinh Thi 97,06%, Vi Chánh 59,64%, Đạo Đức Kinh và Tăng Quảng 100% | Thơ ≥95%, Vi Chánh tăng ≥30 điểm phần trăm so với demo |
| Gold / độ đồng thuận | 100 cặp/người, 30 cặp chung, Cohen’s κ = 1,000 | ≥100 cặp/người, 30 cặp chung, Cohen’s κ ≥0,8 |

Điều kiện cấp câu theo chữ Hán: sách thơ ≥95%; Vi Chánh tăng ít nhất
30 điểm phần trăm so với baseline. Không dùng tỉ lệ số cặp trong bảng trên
để thay cho tỉ lệ chữ Hán.

## Đầu ra và quy ước

- `out/corpus.jsonl`: corpus theo schema chung; trường bổ sung đặt trong `extra`.
- `gold/gold.jsonl`: cặp gán tay cùng schema, thêm `annotator`.
- `gold/gold_tri_draft.jsonl`: 100 mẫu từ nhánh TRI, ghi nguồn `Codex` và kết quả rà theo mẫu.
- `eval/eval.py`: chấm precision/recall trên corpus nộp và bản v1/v2, tính κ khi đủ phiếu.
- `out/evaluation/`: số liệu trước/sau, thống kê gold và micro CER Long Thư.
- `out/source_errors.tsv`: lỗi trong sách nguồn; sửa tay lưu riêng vào `patches/*.tsv`.
- `report.pdf`: báo cáo các tuần, phân biệt phần đã hoàn thành và đang xử lý.

Giữ chữ Hán phồn thể; chuẩn hóa bộ thủ và xử lý PUA theo hướng dẫn,
NFC cho tiếng Việt và phiên âm. Giữ riêng dịch nghĩa (`dich_sat`), dịch thơ
(`dich_tho`), chú giải; gắn cờ cặp nghi ngờ. Không sửa PDF gốc hoặc commit
PDF/ảnh OCR. Ghi seed, phiên bản thư viện và revision mô hình khi triển khai;
chỉ dùng mô hình có sẵn để suy luận, không huấn luyện/fine-tune.

Theo mục 7 của hướng dẫn, Git giữ mã nguồn và đầu ra: TXT/JSON OCR,
corpus, gold, file đánh giá, patches và `report.pdf`. `.gitignore` loại PDF
nguồn, ảnh OCR/crop, môi trường, cache, trọng số model, log và các file khóa/
thông tin đăng nhập thông dụng. Không ignore toàn bộ `out/` hoặc `gold/`.
