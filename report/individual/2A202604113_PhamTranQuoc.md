# Báo cáo cá nhân — Day 18 Track3: Memory Systems for AI Agent

## Thông tin và tái hiện

- Họ và tên: Phạm Trấn Quốc
- MSSV: 2A202604113
- Fork cá nhân: [K5-L3B-Track3-Day18-PhamTranQuoc-2A202604113-MemorySystems4Agent](https://github.com/Quoosc/K5-L3B-Track3-Day18-PhamTranQuoc-2A202604113-MemorySystems4Agent)
- Commit code và test đã đo: [c91ca2d06eda83e3b5111159cb0bdecd4690759b](https://github.com/Quoosc/K5-L3B-Track3-Day18-PhamTranQuoc-2A202604113-MemorySystems4Agent/commit/c91ca2d06eda83e3b5111159cb0bdecd4690759b)
- Môi trường: Python 3.11.9, Windows build 26300, pytest 8.4.2 trong `.venv`. Core chạy offline và dùng dữ liệu giả lập.

Môi trường core của lần đo được tạo bằng `python -m venv --without-pip .venv` và cài requirements bằng `uv pip install --no-config --no-cache --index-url https://pypi.org/simple --python .venv/Scripts/python.exe -r lab/config/requirements.txt`. Có thể tái hiện từ root repo với venv mới và pip theo lệnh dưới đây. Khi thư mục tạm mặc định bị từ chối quyền, đặt `TMP` và `TEMP` vào một thư mục mới dưới `.venv` trước khi gọi runner.

```powershell
python -m venv .venv
$core = '.venv/Scripts/python.exe'
& $core -m pip install -r lab/config/requirements.txt
$env:LAB_FORCE_OFFLINE = '1'
$env:PROFILE_DECAY_SECONDS = '0'
$runTmp = Join-Path (Resolve-Path .venv).Path ('tmp-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $runTmp | Out-Null
$env:TMP = $runTmp
$env:TEMP = $runTmp
& $core -B lab/tools/check_frozen.py --json
& $core lab/tools/test_lab.py --smoke -q
& $core lab/tools/test_lab.py lab/tests/autograder -q
& $core lab/tools/test_lab.py lab/tests/student -q
& $core lab/tools/test_lab.py -q
& $core -X utf8 -B lab/tests/student/probe_core.py
& $core -X utf8 -B lab/src/benchmark.py
& $core -X utf8 -B lab/src/benchmark.py
```

Checker xác nhận 39 file với `issues: []` sau khi khôi phục duy nhất `docs/RULES.md` từ `fab9df1fdb1654067011e421e7fe56078792d5dc` và đối chiếu SHA-256 với manifest. Chạy bằng runner chính thức, smoke đạt 20/20, autograder đạt 27/27, test cá nhân đạt 5/5 và toàn suite đạt 52/52. [FROZEN](../../lab/results/frozen-acceptance.txt) · [Smoke](../../lab/results/pytest-smoke.txt) · [Autograder](../../lab/results/pytest-core.txt) · [Test cá nhân](../../lab/results/pytest-student.txt) · [Toàn suite](../../lab/results/pytest-suite.txt)

## Thiết kế ba lớp nhớ

1. **Short-term.** Baseline giữ toàn bộ lịch sử của từng cặp user và thread trong RAM. `session_key` ghép độ dài ID, ID và thread nên hai user dùng cùng tên thread vẫn có context riêng. Thread mới của Baseline bắt đầu trống. Advanced giữ các tin gần nhất nguyên văn trong `CompactMemoryManager`.
2. **Persistent.** `UserProfileStore` ghi `User.md` bằng UTF-8, trong thư mục riêng theo mã hex của từng user ID. `path_for` từ chối ID chứa thành phần đường dẫn không an toàn và đường dẫn resolve sang vị trí khác. Ghi tệp tạm rồi thay thế đích để mỗi lần đọc thấy một bản hoàn chỉnh. Advanced đọc hồ sơ ngay cả khi agent được tạo lại. Fact mới thay giá trị cũ của cùng trường. Khi compose câu trả lời offline, hồ sơ hiện hành được ưu tiên hơn fact trong summary và recent.
3. **Compact.** `append` đo token của tin nhắn và summary. Nếu vượt ngưỡng và có tin cũ đủ để nén, manager giữ nguyên recent, mang fact từ summary trước sang và rút ngắn ghi chú cũ. `compactions` tăng khi thực sự nén tin cũ. Ngưỡng kích hoạt không bảo đảm context vừa ngân sách nếu một tin recent quá dài.

`estimate_tokens` bỏ khoảng trắng đầu cuối rồi chia số ký tự cho 4 và làm tròn lên. Cả hai agent dùng cùng estimator cho user và assistant trong lượt, đồng thời đo tổng context ở từng lần gọi. Advanced đưa profile, summary, recent và system nếu có vào ngân sách, với câu user hiện tại tính một lần. [Kho bộ nhớ](../../lab/src/memory_store.py) · [Baseline](../../lab/src/agent_baseline.py) · [Advanced](../../lab/src/agent_advanced.py)

### Hồi quy C6 và kiểm thử C9

Trước bản sửa, dạy “Mình đang sống ở Huế.” rồi nhắn “Hôm nay mình ở Hội An để dự họp một buổi.” làm `User.md` đổi thành Hội An. Tạo instance mới và hỏi “Hiện tại mình sống ở đâu?” cũng nhận Hội An. `extract_profile_candidates` giờ dùng dấu thời gian hoặc mục đích chuyến đi để lọc các câu “ở” không có tín hiệu cư trú lâu dài. Ca hồi quy kiểm cả file và câu trả lời đều có Huế và vắng Hội An. Câu nói rõ đã chuyển đến sống ở Tuy Hòa cập nhật cả hai. Câu hỏi nhắc Huế và user khác ở Trà Vinh không làm nhiễu hồ sơ.

Autograder còn phát hiện câu hỏi gộp tên với “nơi mình đang sống” chỉ trả tên dù nơi ở đã có trong hồ sơ. Mẫu nhận diện trường `location` trong `offline_answer` được mở rộng và test recall cá nhân kiểm hai giá trị trong cùng câu hỏi.

Bốn test được giao kiểm CRUD UTF-8 và tách user, compact qua nhiều lần và thứ tự recent, recall trong thread cũ so với thread mới và instance mới, và prompt trên một chuỗi dài giống nhau. Test thứ năm kiểm hồi quy C6. [Log hồi quy](../../lab/results/regression-c6.txt) · [Mã test](../../lab/tests/student/test_agents.py) · [Phép kiểm API bổ sung](../../lab/results/api-core.txt)

## Benchmark offline

Hai lần chạy có state mới cho từng agent và suite. Sau mỗi hội thoại, runner hỏi ngay từng câu recall trên một thread mới riêng. Standard có 101 lượt huấn luyện và 14 lượt recall. Stress có 16 lượt huấn luyện và 3 lượt recall. Cả lượt huấn luyện và recall đều đi vào các bộ đếm. `expected_contains` chỉ được dùng ở phần chấm. Hai log benchmark giống từng byte sau khi chuẩn hóa xuống dòng LF và bỏ dòng trống cuối. SHA-256 là `f57dcda34c4f34d10f146bb2c728ce05b1b17b38f371b67da7000dc5618ca267`. [Lần 1](../../lab/results/benchmark.txt) · [Lần 2](../../lab/results/benchmark-repeat.txt)

### Standard benchmark

| Agent | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | 2330 | 10835 | 0.0000 | 0.0000 | 0 | 0 |
| Advanced | 2480 | 17334 | 1.0000 | 5.0000 | 260 | 0 |

### Long-context stress benchmark

| Agent | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | 2542 | 21201 | 0.0000 | 0.0000 | 0 | 0 |
| Advanced | 2621 | 8088 | 1.0000 | 5.0000 | 289 | 7 |

- Ở Standard, Advanced xử lý thêm **6.499 token prompt ước lượng (60,0%)**. Các hội thoại ngắn chưa kích hoạt compact. Advanced đưa hồ sơ vào nhiều lượt train và recall nên chi phí bộ nhớ bền vững xuất hiện ngay cả khi thread mới.
- Ở Stress, Advanced giảm **13.113 token prompt ước lượng (61,9%)** qua **7 lần compact**. Baseline gửi lại phần lịch sử dài ở các lượt sau. Advanced giữ recent và summary ngắn hơn. Ghi chú đã rút gọn có thể mất chi tiết như con số và ngoại lệ, kể cả khi tên và nơi ở vẫn được nhớ.
- Memory growth là tổng byte tăng thêm của các hồ sơ sau suite. Advanced tăng **260 byte** ở Standard và **289 byte** ở Stress. Baseline bằng 0 vì không tạo hồ sơ bền vững.

Chuẩn hóa câu trả lời và chuỗi kỳ vọng bằng NFC và `casefold()`. Recall bằng 1 nếu khớp tất cả, 0,5 nếu khớp một phần và 0 nếu không có chuỗi khớp hoặc kỳ vọng rỗng. Với `m` chuỗi khớp trong `n` chuỗi kỳ vọng và `w` từ, quality bằng 0 khi `m=0`. Trường hợp còn lại, `Q = 4 × m/n + I(1 ≤ w ≤ 40)`. Hai điểm lấy trung bình trên lượt recall. So chuỗi có thể cho điểm cả câu nêu đồng thời nơi ở đúng và nơi ở cũ, hoặc bỏ sót câu diễn đạt lại đúng nghĩa. Token offline là ước lượng từ độ dài chữ. Usage live do provider trả và phụ thuộc tokenizer cùng định dạng chat. [Mã benchmark](../../lab/src/benchmark.py)

## Đối chứng bonus

- **B1 — Confidence.** `python -X utf8 -B lab/tests/student/probe_bonuses.py confidence` dùng cùng các lời khai và state sạch ở ngưỡng 0,50 và 0,70. Cả hai lưu tên Gia Hân. “Có lẽ tôi thích leo núi” chỉ được lưu và nhớ sau khi mở lại ở ngưỡng 0,50. Tín hiệu do dự làm giảm confidence. Ngưỡng cao hơn giảm nguy cơ ghi nhầm và có thể bỏ sót thông tin hữu ích. [Log B1](../../lab/results/bonus-confidence.txt)
- **B2 — Decay.** `python -X utf8 -B lab/tests/student/probe_bonuses.py decay` so TTL tắt (0) và TTL 60 giây bằng đồng hồ giả. Tuy Hòa được xác nhận ở `t=10`, xuất hiện sau khi mở lại ở `t=69` và bị ẩn ở `t=70` khi bật decay. Khi tắt decay, nơi ở vẫn được trả tại `t=70`. Tên được xác nhận lại ở `t=50` vẫn có mặt ở cả hai nhánh. Pleiku không hồi sinh trong thread cũ. Tuổi fact chỉ cho biết đã bao lâu chưa xác nhận. Người dùng có thể vẫn sống ở Tuy Hòa ngoài đời lúc `t=70`, nhưng TTL vẫn khiến agent bỏ câu trả lời. Xác nhận lại trước khi dựa vào một fact cũ để ra quyết định sẽ tránh coi sự im lặng là thông tin đã thay đổi. [Log B2](../../lab/results/bonus-decay.txt)
- **B3 — Live.** Chạy lại Qwen2.5-0.5B-Instruct Q4_K_M qua llama.cpp build 11193 và langchain-openai 1.8.5 sau bản sửa C6. Baseline đạt recall 0 ở cả hai mode. Advanced đạt 1, giữ Gia Hân và Tuy Hòa, không nêu lại Pleiku. Lượt recall Advanced mất 0,002 giây offline và 0,330 giây live. Provider báo 107 token input và 18 token output. Server đạt khoảng 499 MiB RAM đỉnh và dùng 17,72 giây CPU cho toàn phiên đo, gồm cả khởi động. Chạy loopback với dữ liệu giả lập nên không có phí API. Model từng hiểu câu hỏi Baseline thành câu hỏi về chính nó và từng lặp lại nội dung hồ sơ Advanced. Khi dùng dữ liệu thật hay provider từ xa, việc đưa profile vào prompt có thể làm lộ thông tin ngoài mục đích của lượt hỏi. [Log B3](../../lab/results/bonus-live.txt)

Tái hiện B3 bằng venv riêng có `langchain-openai==1.8.5`. Khởi động `llama-server` với GGUF đã nêu, alias `qwen2.5-0.5b-instruct-q4_k_m`, loopback `127.0.0.1:11862`, 4 luồng CPU, context 1024 và giới hạn 120 token đầu ra. Đặt `LLM_PROVIDER=custom`, `LLM_MODEL=qwen2.5-0.5b-instruct-q4_k_m`, `CUSTOM_BASE_URL=http://127.0.0.1:11862/v1`, `LLM_TEMPERATURE=0` và `LAB_FORCE_OFFLINE=0` rồi chạy `python -X utf8 -B lab/src/benchmark.py --bonus-live`. [llama.cpp](https://github.com/ggml-org/llama.cpp/releases/tag/b11193) · [Qwen GGUF](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/blob/main/qwen2.5-0.5b-instruct-q4_k_m.gguf)

## Đối chiếu điểm và khai báo hỗ trợ

| Tiêu chí | Tối đa | Tự chấm | Bằng chứng chính |
| --- | ---: | ---: | --- |
| C1 | 5 | 5 | `estimate_tokens`, autograder CP1 và probe |
| C2 | 10 | 10 | `UserProfileStore`, autograder CP1 và test CRUD |
| C3 | 15 | 15 | `CompactMemoryManager`, autograder CP1 và test compact |
| C4 | 10 | 10 | `BaselineAgent`, autograder CP2 và log API |
| C5 | 15 | 15 | `AdvancedAgent`, autograder CP3 và test tạo lại instance |
| C6 | 10 | 10 | `extract_profile_candidates`, test hồi quy đi họp và autograder CP3 |
| C7 | 10 | 10 | `recall_points`, `heuristic_quality`, hai bảng và autograder CP4 |
| C8 | 10 | 10 | `run_agent_benchmark`, test spy, hai lần chạy khớp nhau |
| C9 | 5 | 5 | Bốn test được giao đều có assertion và qua runner |
| C10 | 10 | 10 | Báo cáo cá nhân, hai bảng benchmark, phân tích, phần phản ánh, SHA code và log chạy kèm lệnh tái hiện |
| B1 | 3 | 3 | Log confidence với threshold 0,50 và 0,70 |
| B2 | 3 | 3 | Log decay TTL bật/tắt và phân tích nguy cơ ẩn fact vẫn đúng |
| B3 | 4 | 4 | Log thật từ Qwen qua llama.cpp, có phản hồi và usage |

Dựa trên các bằng chứng trong bảng, bài tự chấm **100/100 điểm bắt buộc và 10/10 điểm bonus**. Giảng viên xác nhận điểm chính thức.

Công cụ AI đã dùng là Codex (SOL). SOL hỗ trợ triển khai bốn module, chẩn đoán và sửa lỗi C5/C6, viết gợi ý assertion và test hồi quy trong `test_agents.py`, chạy test và các đối chứng, khôi phục bản đề khớp manifest ở `docs/RULES.md` và dựng lại phần tiếng Việt bị lỗi từ code và log thật. Codex cũng hỗ trợ diễn đạt phần phản ánh cuối từ các kết quả tôi đã xem xét. Tài liệu đối chiếu gồm [hợp đồng](../../docs/contracts.md), [rubric](../../docs/RUBRIC.md) và [quy định](../../docs/RULES.md).

### Phản ánh cá nhân

Qua ca Huế và Hội An, tôi thấy quyết định quan trọng nhất là khi nào agent được phép sửa hồ sơ. Một buổi họp ở Hội An chỉ có ý nghĩa trong cuộc trò chuyện hôm đó. Nếu ghi Hội An vào trường nơi ở, lỗi sẽ theo người dùng sang cả phiên sau. Vì vậy, ca kiểm thử cần đọc lại cả `User.md` lẫn câu trả lời của một instance mới. Đối chứng chuyển nhà sang Tuy Hòa cũng quan trọng: nếu agent luôn giữ Huế thì vẫn sai. [Kết quả kiểm thử hồi quy](../../lab/results/regression-c6.txt)

Khi đối chiếu hai bảng benchmark, tôi thấy lợi ích của compact phụ thuộc vào độ dài hội thoại. Ở Standard, việc mang theo hồ sơ làm Advanced xử lý thêm 6.499 token prompt ước lượng. Ở Stress, bảy lần nén giúp giảm 13.113 token so với Baseline. Recall bằng 1 ở cả hai bộ chỉ xác nhận các câu hỏi đã đo. Nếu muốn biết summary có làm mất một con số hay một ngoại lệ, tôi sẽ đặt thêm câu hỏi về chính chi tiết đó sau vài lần nén. [Hai bảng benchmark](../../lab/results/benchmark.txt)

Các phép đo được chạy tại local trên commit code và test đã ghi ở đầu báo cáo. Các log FROZEN cũ lưu lại lỗi trước khi phục hồi bản đề. [Chẩn đoán ban đầu](../../lab/results/frozen-diagnostic.txt) · [Kiểm tra trước khi khôi phục](../../lab/results/frozen-final.txt) · [Nghiệm thu sau khi khôi phục](../../lab/results/frozen-acceptance.txt)

Tôi đã nộp link fork cá nhân trên LMS.
