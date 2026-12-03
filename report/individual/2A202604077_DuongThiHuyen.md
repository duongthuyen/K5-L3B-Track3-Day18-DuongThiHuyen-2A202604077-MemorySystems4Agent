# Báo cáo cá nhân — Day18 Track3: Memory Systems for AI Agent

## Thông tin và cách tái hiện

- Họ và tên: Dương Thị Huyền.
- MSSV: 2A202604077.
- Repo: https://github.com/duongthuyen/K5-L3B-Track3-Day18-DuongThiHuyen-2A202604077-MemorySystems4Agent
- Commit code đã kiểm tra: `e5328043fa75da049235ce2fe51474754b52bcf8`. Commit báo cáo và log kế tiếp không thay đổi code.
- Môi trường chạy: Windows, PowerShell, Python 3.14.4; pytest 8.4.2, python-dotenv 1.0.1, tabulate 0.9.0.
- Ngày thực hiện: 03/12/2026 (GMT+7). Chỉ thực hiện core offline, không gọi model/API.

Từ root repo, cài dependency và chạy:

```powershell
python -m pip install -r lab/config/requirements.txt
$env:LAB_FORCE_OFFLINE = "1"
$env:COMPACT_THRESHOLD_TOKENS = "600"
$env:COMPACT_KEEP_MESSAGES = "4"
python lab/tools/check_frozen.py
python lab/tools/test_lab.py lab/tests/autograder -q
python lab/tools/test_lab.py lab/tests/student -q
python lab/tools/test_lab.py -q
python lab/src/benchmark.py
python lab/src/benchmark.py
```

Các log được thu trực tiếp bằng `subprocess.run`, gộp stdout/stderr và ghi nguyên byte vào `lab/results/`; mỗi lệnh được kiểm tra exit code 0. Không sửa tay kết quả. Hai file benchmark được đối chiếu byte và giống hệt nhau. State của từng suite nằm ở thư mục tạm khác nhau và tự dọn khi chạy xong.

## Thiết kế CP1–CP3

`estimate_tokens(text)` dùng `ceil(len(text.strip()) / 4)`, trả 0 cho chuỗi trống. Cùng estimator được dùng cho cả hai agent, các lượt hội thoại và summary. Đây là ước lượng ký tự, không phải tokenizer hay hóa đơn API.

Baseline lưu `SessionState` theo cặp `(user_id, thread_id)`: messages, tổng token lượt và tổng prompt. Mỗi lần trả lời, agent đọc lại các lời người dùng trong thread để rút fact. Thread mới không có fact cũ; không tạo `User.md`. Tách theo cặp giúp hai người cùng đặt tên thread giống nhau không lẫn lịch sử. Counter có interface chỉ nhận thread ID nên tổng hợp các lượt mang cùng nhãn thread; benchmark dùng nhãn duy nhất trong suite.

Advanced gồm ba lớp:

1. Recent messages: giữ nguyên các tin gần nhất trong từng cặp user/thread.
2. Persistent profile: `UserProfileStore` lưu các field dưới dạng Markdown `- key: value`, đọc lại từ đĩa kể cả khi tạo instance mới.
3. Compact summary: `CompactMemoryManager` chuyển tin cũ thành JSON chứa fact và tối đa 6 ghi chú, mỗi ghi chú tối đa 120 ký tự. Summary trước được đưa vào lần nén sau; các fact nhận diện được không bị mất chỉ vì có nhiều đoạn nhiễu. Recent messages giữ nguyên nội dung và thứ tự.

`path_for()` mã hóa UTF-8 user ID thành hex, tránh dấu phân cách đường dẫn và tránh va chạm chữ hoa/thường trên Windows. ID có 1–100 byte; đường dẫn sau resolve phải ở trong root. CRUD hỗ trợ đọc user chưa tồn tại, ghi UTF-8, thay đúng một lần bằng `edit_text`, và đo byte thực tế trên đĩa. Không lưu dữ liệu cá nhân thật trong thư mục kết quả.

`extract_profile_updates()` chuẩn hóa NFC, dùng mẫu câu khẳng định tiếng Việt và lấy giá trị từ lời người dùng, không tra đáp án benchmark. Bỏ câu hỏi, giả định, kế hoạch tương lai, mệnh đề phủ định hoặc nhiễu đi họp/câu đùa. Correction được tách thành mệnh đề; fact khẳng định mới thay field cũ. Tên và địa danh không giới hạn trong danh sách dataset; test riêng dùng Thu Hà, Ánh Tuyết, Lisbon, Vinh, Hội An và nghề kiến trúc sư/kỹ sư dữ liệu.

Luồng Advanced: trích fact → cập nhật profile → append user và compact nếu cần → đo profile + summary + recent → trả lời → append assistant → cộng token. `offline_answer()` dùng chung cho hai agent, chọn field theo ý hỏi và trả lời chưa có thông tin khi không tìm thấy. Advanced kết hợp fact trong summary và recent, rồi ưu tiên hồ sơ hiện tại để correction ở thread khác không bị lịch sử cũ ghi đè. Không có system prompt trong mô phỏng này.

## Hai bảng benchmark CP4

Nguồn: [benchmark.txt](../../lab/results/benchmark.txt), đối chiếu [benchmark-repeat.txt](../../lab/results/benchmark-repeat.txt). Ngưỡng compact 600 token, giữ 4 message. Standard có 10 conversation, 101 lượt training, 14 câu recall; Stress có 1 conversation, 16 lượt training, 3 câu recall.

### Standard

| Agent | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |
|---|---:|---:|---:|---:|---:|---:|
| Baseline | 2502 | 11394 | 0.0000 | 0.0000 | 0 | 0 |
| Advanced | 2809 | 19241 | 1.0000 | 5.0000 | 297 | 0 |

### Long-context Stress

| Agent | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |
|---|---:|---:|---:|---:|---:|---:|
| Baseline | 2636 | 22131 | 0.0000 | 0.0000 | 0 | 0 |
| Advanced | 2677 | 9269 | 1.0000 | 5.0000 | 415 | 13 |

Công thức và giao thức:

- Agent tokens only = tổng `estimate_tokens(user) + estimate_tokens(assistant)` của tất cả lượt, kể cả recall; không cộng lịch sử lặp lại.
- Prompt tokens processed = tổng tải ngữ cảnh mỗi lần sinh câu trả lời. Baseline tính toàn bộ messages đến user hiện tại; Advanced tính profile + summary + recent. User hiện tại chỉ nằm một lần trong recent. Assistant mới chưa được tính vào prompt lượt đó.
- Recall chuẩn hóa NFC và `casefold()`. Mỗi câu được 1 nếu đủ tất cả chuỗi kỳ vọng, 0.5 nếu chỉ có một phần, 0 nếu không có hoặc expected rỗng. Bảng lấy trung bình trên các câu recall.
- Quality mỗi câu = `5 * recall_points`; bảng lấy trung bình. Đây là phép đổi thang của recall, không phải phép đánh giá độc lập về ngữ nghĩa, độ tự nhiên hay tuân thủ style của LLM.
- Memory growth = tổng byte profile các user sau suite trừ trước suite; Baseline luôn 0. Đây là kích thước cuối trừ đầu, không phải tổng lượng ghi đĩa.
- Compactions = tổng counter tất cả training và recall threads. Counter chỉ tăng khi có tin cũ được chuyển vào summary.
- Mỗi conversation được train xong rồi recall ngay. Mỗi câu recall dùng một thread mới. Cùng user được dùng tiếp hồ sơ trong suite; hai suite dùng state riêng. Agent chỉ nhận câu hỏi, không nhận `expected_contains`.

## Phân tích và test CP5

Advanced đạt recall 1.0 ở cả hai suite, Baseline đạt 0.0 khi hỏi bằng thread mới. Đây là hành vi mong đợi của memory persistence trong bộ dữ liệu này; không có nghĩa Advanced đúng với mọi cách diễn đạt. Test restart tạo instance khác và vẫn lấy được tên/nơi ở từ file, nên kết quả không chỉ dựa trên dict trong RAM.

Ở Standard, Advanced xử lý thêm 7.847 token prompt, tăng khoảng 68,87% so với Baseline. Mỗi thread ngắn chưa kích hoạt compact; việc đưa profile vào mọi lượt có overhead. Agent tokens only tăng 307 vì các câu recall có thông tin dài hơn câu chưa biết của Baseline.

Ở Stress, prompt giảm 12.862 token, tương đương khoảng 58,12% (22.131 xuống 9.269). Có 13 lần compact; agent tokens only chỉ tăng 41. Điều này minh họa vì sao chỉ đếm text đầu vào/đầu ra chưa phản ánh chi phí đọc lại lịch sử. Ngưỡng 600 là điều kiện kích hoạt, không phải trần tuyệt đối: một message dài, recent hoặc summary vẫn có thể vượt ngưỡng.

Profile cuối Standard là 297 byte, Stress là 415 byte. Upsert thay giá trị cũ giúp tránh chồng chất các phiên bản nghề/nơi ở. Profile vẫn có thể tăng khi giá trị field dài hơn; triển khai chưa đặt budget cho độ dài từng fact. Fact sai đã ghi có thể lan qua các phiên, vì vậy lọc câu hỏi/nhiễu và kiểm tra giá trị cũ không xuất hiện đều cần thiết.

Bốn test yêu cầu đã hoàn thiện:

1. CRUD: đọc/ghi/sửa đúng một lần, byte UTF-8, restart store, tách `An`/`an`, containment đường dẫn.
2. Compact trigger: nhiều lần nén vẫn giữ tên/nơi ở ban đầu, recent chính xác, summary nhỏ hơn lịch sử thay thế, thread độc lập.
3. Cross-session recall: Baseline nhớ trong thread nhưng quên thread mới; Advanced nhớ sau instance mới.
4. Prompt dài: cùng 25 lượt, Advanced có compact, prompt nhỏ hơn Baseline, tổng token lượt bằng nhau khi hai agent trả cùng response.

Các ca bổ sung kiểm tra: hai user cùng nhãn thread (cả hai agent), correction từ thread mới ưu tiên hơn thread cũ, nhiễu không đổi profile, prompt đếm đúng một lần, Unicode NFD, địa danh ngoài dataset, benchmark chạy lại sạch và câu đùa nằm sau dấu phẩy. Có 11 test case cá nhân sau parametrization.

Một lỗi tìm được khi chạy test: câu `Mình làm ca sĩ, nhưng đó chỉ là câu đùa.` từng lưu `ca sĩ`, vì bộ tách mệnh đề xử lý khẳng định trước khi thấy disclaimer. Đã sửa bằng cách bỏ các mệnh đề từ đầu câu đến mệnh đề đánh dấu câu đùa, chỉ xét phần khẳng định còn lại. Test `test_joke_assertion_is_not_saved` đã fail trước sửa và pass sau sửa, giữ đúng nghề kiến trúc sư. Ngoài ra, toàn bộ test phát hiện UTF-8 BOM do PowerShell ghi file; đã chuyển các file được sửa sang UTF-8 không BOM và LF, không thay checker.

Bằng chứng cuối cùng:

- [Core](../../lab/results/pytest-core.txt): 27 passed.
- [Student](../../lab/results/pytest-student.txt): 11 passed.
- [Toàn bộ](../../lab/results/pytest-all.txt): 58 passed.
- [Frozen](../../lab/results/frozen.txt): 39/39 protected files match.

Giới hạn: regex chưa hiểu đầy đủ phủ định, sarcasm, chủ ngữ ẩn hay mọi mẫu correction. Summary chỉ giữ fact đã nhận diện và vài trích đoạn; có thể mất chi tiết/chủ đề cũ, không chứng minh giữ trọn bốn tin tức trong Stress. Các câu recall Stress chỉ hỏi profile, không chấm recall nội dung tin tức. Bộ trả lời chưa diễn giải ngữ nghĩa hoặc thực thi đầy đủ yêu cầu 3 bullet; nó chủ yếu truy xuất field. Recall substring có thể bỏ sót đồng nghĩa và không tự phát hiện câu có cả fact cũ sai. Test correction riêng kiểm tra vắng giá trị cũ. Không suy quality 5/5 thành chất lượng LLM thật.

## Bonus và tự đánh giá

Không thực hiện bonus confidence threshold, memory decay hoặc live provider. Bonus tự đánh giá: **0/10**.

Tự đánh giá kỹ thuật tham khảo, không phải điểm do TA xác nhận:

| Tiêu chí | Điểm dự kiến | Căn cứ / phần còn hạn chế |
|---|---:|---|
| C1 | 5/5 | Estimator dùng chung, xác định |
| C2 | 10/10 | CRUD, byte và containment, tách user |
| C3 | 12/15 | Giảm prompt, giữ recent/fact; còn mất chi tiết ngoài schema |
| C4 | 10/10 | Baseline/counter và quên thread mới |
| C5 | 15/15 | Restart persistence và tính đủ profile trong prompt |
| C6 | 9/10 | Correction/nhiễu qua test, grammar chưa tổng quát |
| C7 | 10/10 | Đủ sáu chỉ số, công thức minh bạch |
| C8 | 10/10 | Fresh recall threads, clean suite, hai lần giống nhau |
| C9 | 5/5 | Bốn test bắt buộc và regression tests có assertion |
| C10 | 9/10 | Báo cáo/log đủ; học viên cần đọc lại và giải thích độc lập |
| Tổng core | **95/100** | Điểm cuối do giảng viên đánh giá code và vấn đáp |

Repo hiện có mã `L3B` trong tên, khác mẫu `L34` được hướng dẫn. Báo cáo ghi đúng URL đang dùng; chưa đổi tên remote GitHub. Học viên cần đối chiếu quy định đặt tên của lớp và tự nộp link trên LMS; kết quả kỹ thuật không xác nhận đã nộp LMS hay đúng hạn.

## AI, tài liệu tham khảo và khó khăn

Công cụ hỗ trợ: OpenAI Codex. Codex đọc yêu cầu, triển khai bốn module, viết test cá nhân, chạy lệnh kiểm tra/benchmark, sửa lỗi, tổng hợp báo cáo và thao tác Git theo yêu cầu. Báo cáo này công khai mức hỗ trợ đó, không coi đây là bằng chứng học viên đã tự viết toàn bộ code hoặc đã tự kiểm chứng độc lập. Theo `docs/RULES.md`, học viên cần đọc lại, tự chạy, hiểu và giải thích bài, đồng thời kiểm tra mức hỗ trợ AI này có được giảng viên chấp nhận hay không.

Nguồn sử dụng là tài liệu có sẵn trong repo: [contracts](../../docs/contracts.md), [checkpoints](../../docs/CHECKPOINTS.md), [rubric](../../docs/RUBRIC.md), [quy định](../../docs/RULES.md), [nộp bài](../../docs/SUBMISSION.md); scaffold và helper `config.py`, `vi_text.py`, `model_provider.py`. Không dùng lời giải bên ngoài hay dịch vụ live. Nội dung news trong dataset chỉ là dữ liệu mô phỏng, không được kiểm chứng như thông tin thời sự.

Khó khăn chính là tách fact ổn định khỏi lời kể, correction và nhiễu mà không viết rule theo tên riêng trong dataset. Quyết định dùng schema giới hạn và bộ trả lời chung làm thí nghiệm dễ tái hiện, nhưng đánh đổi khả năng hiểu ngôn ngữ và recall chi tiết. Các điểm học viên cần tự giải thích: khác biệt token lượt/prompt, vì sao profile tăng chi phí thread ngắn, vì sao compact phải kế thừa summary cũ, và vì sao chuỗi đúng trong response chưa đủ chứng minh không có thông tin sai.
