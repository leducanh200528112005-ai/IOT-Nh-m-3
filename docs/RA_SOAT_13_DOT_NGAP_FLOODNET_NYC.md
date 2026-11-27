# Sàng lọc 13 đợt ngập FloodNet NYC cho replay

Phạm vi: 13 đợt trên [FloodNet Flood Event Summaries](https://www.floodnet.nyc/flood-event-summaries), theo đúng khoảng UTC trong liên kết của từng đợt. Đây là sàng lọc số đo và vị trí, chưa chạy mô hình, ORS hay replay toàn luồng.

## Cách đếm

- Chia thời gian thành bin 5 phút `(T−5, T]`. Dùng số đo cuối cùng của mỗi trạm trong bin, không điền bin thiếu. Một trạm đạt ngưỡng nếu độ sâu ≥10 cm. Cột **Cả đợt** đếm trạm đạt ngưỡng ít nhất một lần; **Cùng bin** là số trạm cao nhất trong cùng một bin trên toàn mạng.
- Với hồ sơ công khai, dựng thời điểm đo từ `flood_start_time` và `flood_profile_time_secs`; dùng `flood_profile_depth_inches × 2,54` để đổi inch sang cm. Chọn các hồ sơ chồng lấn khoảng sự kiện và có `max_depth_inches ≥ 10/2,54`. Lấy tọa độ bằng `sensor_id` từ [FloodNet Sensor Deployment Metadata](https://data.cityofnewyork.us/d/kb2e-tjy3); mọi trạm đạt ngưỡng trong chín đợt công khai đều ghép được tọa độ.
- **Cụm lớn nhất** là nhóm trạm cùng đạt ngưỡng trong một bin và **mọi cặp** trong nhóm cách nhau không quá 1 km theo đường chim bay. Với hồ sơ công khai, bỏ cặp cách ≤30 m để giảm trùng vị trí; chưa xác minh mặt nền ngay dưới từng cảm biến. **Bin có cặp** đếm các bin có ít nhất một cặp đạt tiêu chí, không phải số đợt ngập độc lập.
- Nguồn công khai là [Street Flooding Events Measured by FloodNet Sensors](https://data.cityofnewyork.us/d/aq7i-eu5q), chỉ lưu hồ sơ quanh các đợt ngập đã qua QC của FloodNet. Số trạm theo ngưỡng và bin ở đây không đồng nghĩa với số trạm “ghi nhận ngập” trong tin tổng hợp. Hồ sơ công khai không thay thế chuỗi đo thô liên tục trước sự kiện.

## Chín đợt không có CSV cục bộ

| Đợt | Loại | Cả đợt | Cùng bin | Cụm lớn nhất | Bin có cặp | Ví dụ |
|---|---|---:|---:|---:|---:|---|
| 26/09/2026 | Triều (Nor’easter) | 36 | 32 | 7 | 303 | Queens, 13:15 UTC, xa nhất 931 m |
| 20/05/2026 | Mưa | 47 | 34 | 4 | 19 | Queens, 23:55 UTC, 984 m |
| 30/10/2025 | Mưa | 77 | 48 | 5 | 47 | Brooklyn, 19:15 UTC, 901 m |
| 31/07/2025 | Mưa | 14 | 5 | 3 | 9 | Staten Island, 20:00 UTC, 813 m |
| 14/07/2025 | Mưa | 8 | 6 | Không có cặp | 0 | — |
| 18/08/2024 | Mưa | 12 | 8 | 3 | 22 | Queens, 19/08 00:05 UTC, 602 m |
| 02–04/04/2024 | Triều | 12 | 8 | 5 | 72 | Queens, 04/04 08:00 UTC, 602 m |
| 12–13/01/2024 | Triều | 8 | 7 | 3 | 47 | Queens, 13/01 15:15 UTC, 602 m |
| 29/09/2023 | Mưa | 21 | 15 | 4 | 105 | Brooklyn, 12:50 UTC, 686 m |

## Ứng viên công khai đáng kiểm tra tiếp

- **30/10/2025, Brooklyn:** lúc 19:15 UTC, năm trạm Walton/Marcy (28,7 cm), Marcy/Hopkins (17,8 cm), Wythe/Wallabout (15,5 cm), Lee/Middleton (36,3 cm) và Kent/Wallabout (20,8 cm) cùng đạt ngưỡng. Có bốn bin với cụm năm trạm. Ưu tiên nếu muốn thử **ngập do mưa** với cụm lớn.
- **29/09/2023, Brooklyn:** lúc 12:50 UTC, bốn trạm Walton/Marcy (49,4 cm), Wallabout/Throop (62,1 cm), Marcy/Flushing (30,9 cm) và Lee/Middleton (55,9 cm) cùng đạt ngưỡng. Có 19 bin với cụm bốn trạm. Đây là cụm ở Brooklyn khác với cụm Hoyt/5th. Báo cáo [NYC Comptroller](https://comptroller.nyc.gov/reports/is-new-york-city-ready-for-rain/) nêu 26/63 trạm ghi nhận ngập trong cả đợt; không dùng số đó để diễn giải số trạm đồng thời.
- **26/09/2026, Queens:** cụm lớn nhất trong lần quét (bảy trạm), nhưng là đợt ngập do triều; cần kiểm tra vị trí ngay trên đường/vỉa hè và diễn giải riêng với ngập do mưa.

## Bốn đợt có CSV cục bộ

Nguồn: [FloodNet v1 trên Zenodo](https://doi.org/10.5281/zenodo.10211443), các CSV trong `IOT training/`. Dùng `depth_proc_mm` cho nhãn; số trạm là số deployment, còn cụm chỉ tính các vị trí vỉa hè riêng biệt. Kiểm tra độ phủ đầu vào từ `depth_raw_mm` tại thời điểm quyết định `T−10`: có các lag 0, 5, 10, 30 phút và ít nhất 4/6 bin gần nhất.

| Đợt | Cả đợt | Cùng bin | Cụm vỉa hè lớn nhất | Cụm lớn nhất đủ lịch sử tại cùng mốc |
|---|---:|---:|---:|---:|
| 23/12/2022 (triều và mưa) | 8 | 6 | 2 | 2 |
| 13/09/2022 (mưa) | 6 | 6 | 4 | 4 |
| 01/09/2021 (Ida) | 3 | 3 | 3 | 3 |
| 21/08/2021 (Henri) | 7 | 5 | 3 | 3 |

- **13/09/2022 – ưu tiên nếu dùng dữ liệu có sẵn.** Bốn vị trí vỉa hè Brooklyn, cách nhau từng cặp 49–966 m. Tại 08:35 UTC cả bốn có đủ lịch sử và dưới 10 cm; tại 08:45 UTC cả bốn vượt 10 cm. Ba vị trí Hoyt/5th, 9th/Smith và Carroll/4th tiếp tục đồng thời đạt ngưỡng ở 08:50 và 08:55 UTC, vẫn đủ lịch sử cho từng mốc. Bốn vị trí qua kiểm tra lỗi cảm biến của backend tại mốc quyết định 08:35; chưa chạy dự báo.

| Trạm | 08:35 UTC (cm đã lọc) | 08:45 UTC (cm đã lọc) |
|---|---:|---:|
| Hoyt St / 5th St | 1,4 | 15,9 |
| 9th St / Smith St | 0,0 | 17,0 |
| Carroll St / 4th Ave | 0,0 | 72,9 |
| 4th Ave / Garfield Pl | 0,0 | 26,1 |

- **Ida và Henri:** mỗi đợt có cụm ba trạm vỉa hè đủ lịch sử, nhưng không có bin đủ điều kiện mà cả ba đều dưới 10 cm trước đó 10 phút. Có thể dùng cặp Hoyt/5th–Carroll/4th lúc 01:25 → 01:35 UTC ngày 02/09/2021 (Ida), hoặc Hoyt/5th–9th/Smith lúc 04:10 → 04:20 UTC ngày 22/08/2021 (Henri) nếu muốn hai trạm cùng chuyển ngưỡng. Henri có hai deployment trùng tọa độ tại Davenport Ct; gộp lại thì cả đợt có sáu vị trí và đỉnh đồng thời là bốn, không đổi cụm vỉa hè.
- **23/12/2022:** một bin có cặp gần, Hoyt/5th và 9th/Smith cách 365 m, lúc 09:40 UTC. Hoyt/5th đã ở ≥10 cm tại mốc 09:30 UTC. Con số tám ở bảng dùng đúng khoảng chính thức của FloodNet; lần quét rộng ngày 23–24/12 trước đó cho chín.

Đợt 13/09/2022 thích hợp kiểm thử tích hợp, không mặc định là dữ liệu kiểm thử độc lập: [mã huấn luyện](../iot_twostage_final/tools/train_improved.py#L90) liệt kê Hoyt/5th và chia tập huấn luyện trước tháng 01/2023. Cần đối chiếu nguồn gốc trọng số nếu dùng ca này để tuyên bố kết quả dự báo ngoài tập huấn luyện.

Trước khi chọn ca replay, cần có số đo đủ lịch sử trước thời điểm quyết định, kiểm tra hai chế độ có thể tạo vùng né khác nhau và xác nhận mạng đường có tuyến đi gần trạm lẫn tuyến vòng. [FloodNet](https://www.floodnet.nyc/methodology) cho biết có thể yêu cầu chuỗi đo từng phút. Các số đo theo điểm không xác nhận cả đoạn đường ngập hay không thể đi qua.
