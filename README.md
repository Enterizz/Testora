# TestGenX

Công cụ sinh test cho lập trình thi đấu (competitive programming). Phân
tích code lời giải, tự suy ra định dạng input, rồi sinh hàng loạt test
theo ràng buộc bạn cấu hình. Chạy hoàn toàn offline.

## Cài đặt & chạy

```bash
pip install -r requirements.txt
python3 main.py
```

Màn hình đầu tiên cho chọn việc muốn làm: **Tạo bộ test và chấm bài** (Giáo viên)
hoặc **Tìm lỗi trong bài của bạn** (Học sinh).

## Giao diện

Mỗi chế độ là một không gian làm việc có sidebar điều hướng (icon + tên mục). Mỗi màn hình
có một việc chính (nút lớn, số liệu lớn), các thao tác phụ nhỏ hơn và thông tin thêm ở mức nhạt.

| Chế độ | Các mục |
|---|---|
| Tạo bộ test | Lời giải, Input, Subtask, Test (trọng tâm), Export |
| Tìm lỗi | Tìm lỗi (2 code cạnh nhau + kết quả), Input |
| Chấm bài | Bảng điểm (trọng tâm), Bài & test, Bài nộp, Thống kê |

Màu sidebar theme "sky_light" (mặc định) được tính từ màu chủ đạo (`accent`) của chính theme đó, làm sáng
hơn 30% (xem `_side_palette()` trong `app/gui/kit.py`) chứ không dùng hằng số cố định nữa. Các giao diện màu
khác dùng bảng màu riêng của chính theme đó (`bg_panel`, `fg_bright`, `accent`...).
Nhật ký và Cài đặt nằm ở góc phải trên cùng mỗi màn hình. Khi cửa sổ hẹp, sidebar tự thu gọn còn biểu tượng;
rê chuột để xem tên mục. Dấu tick phản ánh trạng thái thật (có code, có Input, có Subtask, đã tạo test, đã xuất)
và tự cập nhật ngay khi dữ liệu đổi. Cửa sổ chính và hộp thoại điều chỉnh kích thước để vừa màn hình.

Judge tự cập nhật mọi số liệu (Học sinh, Bài, Đã chấm, Điểm TB, các bảng) khi dữ liệu đổi, và cứ vài giây lại
kiểm tra thư mục bài làm / bộ test: có học sinh mới hoặc file bị sửa là tự quét lại (không làm khi đang chấm).
Bảng dữ liệu dùng `DataGrid` (`app/gui/kit.py`): độ rộng cột tự tính theo nội dung, chữ dài
được cắt bằng "..." và hiện đủ khi rê chuột.

Kiểm thử giao diện (cần màn hình hoặc Xvfb): `python tests/ui/test_layout_notice_log.py` `python tests/ui/test_layout_sections.py` và
`python tests/ui/test_live_updates.py` (thêm hệ số DPI, ví dụ `1.5`). Chúng kiểm tra đóng Log / thông báo
trả lại đúng không gian, khung cuộn không bị ẩn, vùng chính (bảng điểm, editor, kết quả) đủ lớn.

Font giao diện **Be Vietnam Pro**, font code **JetBrains Mono** (OFL) và bộ icon **Tabler Icons** (MIT)
nằm trong `app/assets/fonts/`, được nạp tự động khi mở ứng dụng, không cần cài vào máy. Nếu không nạp được,
ứng dụng dùng Segoe UI / font hệ thống. Đổi màu giao diện ở Settings > Giao diện màu.

## Hai chế độ

### Giáo viên
Dán code lời giải chuẩn (C++ hoặc Python), hệ thống nhận dạng dạng
dữ liệu vào, bạn chỉnh giới hạn cho từng nhóm test rồi tạo test hàng
loạt. Xuất theo định dạng chấm bài quen thuộc: VNOJ, Themis, Codeforces,
ICPC, hoặc plain `.inp`/`.out`.

### Học sinh
Dán Code brute force (chậm nhưng chắc đúng) và code cần kiểm tra. Hệ thống
sinh test ngẫu nhiên liên tục, chạy song song cả hai lời giải và so
sánh kết quả, dừng lại ngay khi tìm được test mà hai bên cho kết quả
khác nhau (stress test).

## Kiểm thử

```bash
cd tests && python3 test_cpp_patterns.py && python3 test_python_patterns.py
```

Chạy các mẫu code phổ biến qua bộ phân tích, sinh test, biên dịch/chạy
thử để đảm bảo không lỗi.

## Cấu trúc project

```
main.py                        Entry point, mở màn hình chọn chế độ
app/
  core/                         Xử lý lõi, không phụ thuộc GUI
    models.py                   Data models (Schema, Subtask, TestCase, ...)
    analyzer.py                 Phát hiện định dạng input (C++/Python)
    schema.py                   Sinh test ngẫu nhiên từ input schema
    judge.py                    Biên dịch, chạy, so sánh kết quả
    exporter.py                 Xuất test theo nhiều định dạng chấm bài
    pattern_learner.py          Suy luận schema từ test mẫu có sẵn
    stress.py                   Vòng lặp stress-test (chế độ Học sinh)
  assets/fonts/                 Font Be Vietnam Pro (OFL)
  gui/
    theme.py                    Bảng màu, tự đảm bảo độ tương phản chữ
    widgets.py                  Font, icon, nút, ô chọn, code editor, hộp thoại dùng chung
    kit.py                      Khung ứng dụng (sidebar), DataGrid, Tile, EmptyState
    launcher.py                 Màn hình chọn Giáo viên / Học sinh
    common/                      UI dùng chung cho cả hai chế độ
      templates.py                Mẫu input nhanh (mảng, ma trận, đồ thị, ...)
      schema_editor.py             Chỉnh sửa dữ liệu vào (các biến đọc vào)
      subtask.py                    Nhóm test & giới hạn dữ liệu
    teacher/app.py               Giao diện chế độ Giáo viên
    teacher/judge_window.py      Cửa sổ chấm bài học sinh
    student/app.py               Giao diện chế độ Học sinh
```


## Bản cập nhật: chấm bài nâng cao

- **Excel**: cột "Tổng điểm"; điểm/tổng/thời gian/bộ nhớ là số thật (SUM/AVERAGE/lọc/sắp xếp dùng được); trạng thái là chữ, ô chưa chấm/lỗi không bị đổi thành 0.
- **MLE vs RE**: giới hạn bộ nhớ được thực thi ở cấp hệ điều hành (RLIMIT_AS trên Linux/macOS, Job Object trên Windows), tính cả bộ nhớ tĩnh (`long long a[1e8]`), phân loại thoát theo bằng chứng (signal/NTSTATUS/bad_alloc). Trần bộ nhớ cấu hình ở *Cài đặt → Cấu hình chấm → Môi trường chấm*.
- **Cấu hình biên dịch** (C++/C/Python, chuẩn, compiler thật đã cài, -O, cảnh báo, sanitizer, flag tùy chỉnh có kiểm tra an toàn): phạm vi ứng dụng < kỳ thi < từng bài; mỗi kết quả lưu lệnh biên dịch đã dùng.
- **Checker**: exact, token, không phân biệt hoa thường, theo dòng, số thực (abs/rel), Special Judge (C++/Python, protocol legacy/testlib/themis/args/stdin), chấm điểm từng phần, output-only, adapter đăng ký thêm được (`checkers.register_adapter`). Có thể đặt checker riêng cho từng test.
- **Áp dụng hàng loạt** (Apply to Selected / Apply to All) có xem trước, xác nhận, báo thành công/lỗi theo từng mục, hoàn tác, lịch sử, sao lưu trước khi áp dụng, đánh dấu kết quả lỗi thời (không xóa điểm). Có ở: bài, test, học sinh, mặc định cho bài mới, subtask (cả giao diện học sinh – chỉ thông số sinh test).
- **Chấm lại linh hoạt** (chuột phải bảng điểm): một số test, học sinh đã chọn, bài lỗi, kết quả lỗi thời; kết quả cũ giữ đến khi chấm lại thành công; lỗi hạ tầng không ghi đè điểm.
- **Kỳ thi `.tgxexam`**: lưu/mở/sao lưu có kiểm tra toàn vẹn (sha256), đường dẫn tương đối; quét lại bài làm giữ điểm; theo dõi thư mục nộp bài (chờ file ổn định, lịch sử, trùng lặp).
- Kiểm thử: `python3 tests/test_*.py`; giao diện: `xvfb-run -a python tests/ui_smoke.py`.
# License administration

Testora's offline license setup, key generation, device activation, SQLite
backup/restore, and zero-cost deployment notes are documented in
[LICENSE_ADMIN.md](LICENSE_ADMIN.md).

