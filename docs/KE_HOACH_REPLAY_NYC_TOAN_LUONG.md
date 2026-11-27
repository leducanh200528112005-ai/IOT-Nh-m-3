# Kế hoạch NYC: phát lại dữ liệu FloodNet qua toàn bộ ứng dụng

**Trạng thái:** tạm lưu kế hoạch, chưa triển khai replay toàn luồng.

## Mục tiêu

Dùng số đo lịch sử của [FloodNet NYC](https://doi.org/10.5281/zenodo.10211443) để kiểm thử tích hợp: **MQTT → FastAPI/PostgreSQL → Two-Stage XGBoost → vùng né và WebGIS → ORS → kiểm tra/xếp hạng tuyến → hiển thị**. Trạm ảo đặt tại tọa độ đã xác minh của deployment; không cần phần cứng ESP32 cho lần thử này.

[Benchmark NYC hiện có](../benchmarks/routing/nyc-floodnet/README.md) được giữ làm đối chứng phụ. Nó bật/tắt AI trên **cùng tập ứng viên lấy trước**, không gửi vùng né cho ORS. Kết quả không có tuyến thay thế trong tập đó không trả lời liệu ORS có thể tìm một đường vòng khi nhận vùng né dự báo hay không.

## Thiết kế dự kiến

1. **Chuẩn bị replay.** Bắt đầu ở trạm Hoyt St/5th St, Brooklyn; xác minh tọa độ, đơn vị, dữ liệu thiếu và điều kiện cấp phép. Chọn và khóa một nhóm cửa sổ bình thường, cảnh báo, và thiếu dữ liệu trước khi chạy. Phát số đo theo thứ tự qua MQTT với mã trạm ảo; nạp ít nhất 35 phút lịch sử trước mốc đánh giá. Chỉ đưa các số đo `≤ t` vào backend trước mỗi quyết định. Dùng đồng hồ replay nhất quán cho kiểm tra dữ liệu mới/cũ, snapshot và inference; không đổi timestamp lịch sử sang ngày hiện tại. Giữ nguyên trọng số Two-Stage và cách mã hóa timestamp của chúng.
2. **Chạy A/B trên backend thật.** Với cùng cửa sổ và điểm đi–đến, chế độ A dùng vùng theo số đo; chế độ B dùng cùng quy tắc đó và thêm vùng do `FLOOD_ALERT`. Ở **cả hai chế độ**, backend gửi các polygon tương ứng cho ORS bằng `avoid_polygons` nếu có vùng né. Cho phép ORS sinh **tập ứng viên khác nhau**: đây là tác động cần quan sát trong kiểm thử toàn luồng. Dùng cùng profile và cấu hình, lưu engine thực tế và mã lỗi, phân biệt ORS với mọi fallback nếu được bật. Không coi `PRE_ALERT` là vùng né.
3. **Xác minh frontend và lưu bằng chứng.** Kiểm tra số đo, dự báo +10 phút, nguồn gốc vùng né, hướng tuyến, thời điểm yêu cầu và trạng thái không có tuyến. Lưu yêu cầu/phản hồi ORS đã bỏ thông tin xác thực, mã ca, timestamp replay, trạng thái AI, số ứng viên hợp lệ, thay đổi ETA/quãng đường và ảnh màn hình đủ để đọc hai chế độ.
4. **Chấm độc lập với bước chọn tuyến.** Chỉ sau quyết định mới đối chiếu số đo processed trong bin `(t+5, t+10]` tại trạm. Báo cả cảnh báo đúng/sai theo ngưỡng 10 cm, các ca đổi tuyến, đi vòng, mất tuyến và thiếu dữ liệu. Một số đo tại cảm biến không xác nhận cả đoạn đường, và 10 cm không phải ngưỡng phương tiện lưu thông. ORS dùng mạng đường lúc truy vấn, không tái tạo giao thông lịch sử.

**Tiêu chí hoàn thành:** phát lại được cùng một ca; truy vết được số đo → dự báo → polygon → yêu cầu ORS → tuyến hoặc trạng thái không có tuyến; phân biệt rõ kết quả khi bật/tắt AI. Đây là kiểm thử tích hợp bằng dữ liệu lịch sử, không phải thử nghiệm dẫn đường thực địa. Chỉ chia sẻ kết quả và hiện vật phù hợp với [điều khoản FloodNet](https://docs.google.com/document/d/1jd5Q2UYj_0PwMRplFISmhT6LswpS08D9/edit); không đưa chuỗi đo gốc hay trọng số vào gói báo cáo.
