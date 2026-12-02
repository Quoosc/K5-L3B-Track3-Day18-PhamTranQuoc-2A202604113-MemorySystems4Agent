# Quy định — Day18 Track3: Memory Systems for AI Agent

## Làm cá nhân và sử dụng AI

Đây là bài cá nhân. Được trao đổi khái niệm, cách đọc lỗi và dùng AI để hỏi kiến thức, nhận gợi ý code hoặc chẩn đoán lỗi. Bạn phải tự kiểm chứng, hiểu và giải thích code nộp. Ghi công cụ AI, phần hỗ trợ và nguồn tham khảo trong báo cáo. Không nhận bài làm thay, sao chép bài người khác, bịa log hay nhờ AI viết kết quả chưa chạy.

## Phạm vi được sửa

Bạn sửa bốn module `memory_store.py`, `agent_baseline.py`, `agent_advanced.py`, `benchmark.py` trong `lab/src/`; hoàn thiện `lab/tests/student/test_agents.py`, thêm test cá nhân trong cùng thư mục; điền báo cáo và thêm kết quả ở `lab/results/`. Giữ tên lớp, hàm, chữ ký và field `LabConfig` được cấp. Mở rộng có thể thêm helper trong các module được phép sửa.

Không sửa raw-data, helper cho sẵn, autograder, conftest, checker, dependency hoặc hướng dẫn được khóa để thay đổi cách chấm. Không đọc `expected_contains` từ agent hay viết rule chỉ khớp câu chữ dataset. Người chấm có thể dùng hội thoại với tên, user ID, correction và cách diễn đạt khác.

## File khóa và cách xử lý lỗi

`lab/config/FROZEN.sha256` liệt kê SHA-256 của hạ tầng, dữ liệu và tài liệu đề. Chạy `python lab/tools/check_frozen.py` từ root. `.gitattributes` giữ LF cho code/tài liệu; hai JSON đầu vào được đánh dấu `-text` để giữ nguyên byte CRLF của nguồn. Hash vì vậy nhất quán trên Windows/Linux. Khi lỗi, khôi phục từ bản đề tin cậy; không tự cập nhật manifest. Nếu lỗi thuộc hạ tầng, báo coach/TA kèm commit, môi trường, lệnh và thông báo lỗi.

Sửa file khóa hoặc manifest để đổi phép kiểm/chấm bị **0 điểm toàn bài**. Coach đối chiếu manifest của bản phát hành, không tin manifest tự tạo trong bài nộp. Checksum phát hiện thay đổi so với manifest, không xác thực tác giả hoặc ngăn việc sửa đồng thời checker và manifest. Báo cáo đã đổi tên và output học viên không bị khóa.

## Secret, dữ liệu và phần live

Core chạy offline và không cần API key. Không commit `.env`, token, mật khẩu, dữ liệu thật của người dùng hoặc hồ sơ người khác. Nếu làm bonus live, copy `lab/config/env.example` thành `.env` ở root, đặt secret qua biến môi trường và chỉ cài dependency live trong môi trường riêng. Không gửi dữ liệu cá nhân thật vào demo. Xóa secret khỏi log/notebook trước khi push; `.gitignore` không xóa secret đã nằm trong lịch sử Git.

## Deadline, nộp muộn và sửa sau hạn

Deadline mặc định **23:59 GMT+7 ngày tổ chức lab**, ngày cụ thể theo lịch Track3 trên LMS. Coach có thể thông báo ngoại lệ/gia hạn trong phạm vi 48 giờ theo quy ước chung. Mức trừ điểm muộn theo coach/LMS; hai chuẩn không ấn định một tỷ lệ phần trăm chung nên bài này không tự thêm mức phạt.

Mỗi cá nhân tự nộp link repo trên LMS. Giữ commit đã nộp làm mốc; sửa sau hạn phải ghi commit mới và báo coach/TA để xác định phiên bản được chấm. Không sửa lịch sử hoặc log để che thời điểm thay đổi. Lỗi kỹ thuật không tự động gia hạn.
