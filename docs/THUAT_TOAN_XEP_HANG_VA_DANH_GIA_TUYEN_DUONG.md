# Thuật toán Xếp hạng và Đánh giá Tuyến đường Thích ứng Ngập lụt

Tài liệu này mô tả chi tiết thiết kế toán học, kiến trúc triển khai trong backend (`multi_criteria_flood_risk_v2`), cấu trúc dữ liệu API trả về, và bộ chỉ số đánh giá sau tìm đường (Post-Routing Evaluation) cho hệ thống cảnh báo ngập lụt đô thị.

---

## 1. Bối cảnh và Hạn chế của Thuật toán Cũ

Trong phiên bản trước (`V3`), hàm `_rank_routes` trong [routing.py](file:///D:/CODE/IOT/IOT-Code/backend/app/routing.py) sử dụng quy tắc sắp xếp từ điển cứng (lexicographic):
1. Sắp xếp tăng dần theo `round(warning_exposure_m, 1)` (tổng chiều dài cắt qua vùng cảnh báo).
2. Trong cùng nhóm exposure, gom cụm theo cửa sổ ETA `<= 60 s` (không có tính bắc cầu) rồi ưu tiên `nearest_warning_zone_distance_m` bị kẹp cứng ở ngưỡng `50 m`.
3. Phá vỡ đồng hạng bằng `duration_s`, sau đó `distance_m`.

**Các hạn chế chính đã được xác định:**
- **Bỏ qua độ sâu ngập (`water_depth_cm`):** Vùng cảnh báo `10.5 cm` và `19.5 cm` bị đối xử ngang nhau dù mức độ nguy hiểm thực tế khác biệt rõ rệt.
- **Ngưỡng kẹp cứng `50 m` vô hiệu hóa tiêu chí khoảng cách an toàn:** Trên bộ dữ liệu kiểm thử Hà Nội `S2–S4`, chính sách cũ cho kết quả **giống hệt** `exposure-only` ở toàn bộ `17/17` ca hợp lệ (`0/17` khác biệt).
- **Thiếu đánh đổi liên tục với thời gian đi vòng:** Một tuyến có `exposure = 0.0 m` luôn thắng tuyến `exposure > 0` bất kể chi phí đi vòng.
- **Chưa tính đến loại phương tiện (`vehicle`):** Ô tô, xe máy và người đi bộ có mức độ nhạy cảm với nước ngập khác nhau nhưng dùng chung một hàm xếp hạng.

---

## 2. Thuật toán Mới: Multi-Criteria Flood-Risk-Aware Route Ranking

### 2.1. Quy trình xử lý tổng thể

Sơ đồ luồng hoạt động chi tiết:

![Multi-Criteria Flood-Risk-Aware Route Ranking Pipeline](./routing_ranking_workflow.png)

1. **Nhận yêu cầu & Snapshot thủy văn:** Nhận điểm đi/đến, loại phương tiện (`car`, `motorcycle`, `pedestrian`) và snapshot trạng thái trạm mới nhất (gồm vùng cấm **Danger** và vùng cảnh báo **Warning** kèm `water_depth_cm`, kết hợp cảnh báo từ mô hình Two-Stage XGBoost).
2. **Kiểm tra dữ liệu & Điểm đầu/cuối (`require_data`):** Từ chối nếu dữ liệu trạm thiếu/quá hạn hoặc điểm đi/đến nằm trong vùng cấm.
3. **Sinh ứng viên & Lọc vùng cấm cứng:** Gọi engine định tuyến (ORS / Valhalla / OSRM) với `avoid_polygons` / `exclude_polygons`, sau đó lọc lại một lần nữa bằng `_select_non_intersecting` đối với snapshot mới nhất.
4. **Trích xuất đặc trưng không gian–thủy văn (`_evaluate_candidate_features`):** Tính đồng thời 3 nhóm đặc trưng cho từng tuyến ứng viên hợp lệ.
5. **Chuẩn hóa & Tính điểm tổng hợp (`_rank_routes`):** Tính chỉ số rủi ro–chi phí $J(r_i)$ và sắp xếp tăng dần.
6. **Trả về tuyến tối ưu & Đánh giá giải thích được (`_finalize_route_response`).**

---

### 2.2. Mô hình Toán học

Với mỗi tuyến ứng viên hợp lệ $r_i \in \mathcal{R}_{\text{valid}}$, hàm mục tiêu tổng hợp được định nghĩa là:

$$J(r_i) = w_{\text{exp}} \cdot \tilde{R}_{\text{exp}}(r_i) + w_{\text{clr}} \cdot R_{\text{clr}}(r_i) + w_{\text{time}} \cdot \tilde{C}_{\text{time}}(r_i)$$

Trong đó các thành phần được tính như sau:

#### a) Phơi nhiễm có trọng số độ sâu và phương tiện ($R_{\text{exp}}$)
- Hệ số nhạy cảm phương tiện $\gamma_v$ (`_vehicle_sensitivity`):
  - `car`: $1.00$
  - `motorcycle`: $1.15$
  - `pedestrian`: $1.30$
- Trọng số mức độ ngập cho từng vùng cảnh báo $Z_k$ có độ sâu $d_k$ (`_zone_severity_weight`):

$$\phi(d_k, v) = \gamma_v \cdot \operatorname{clip}\left(\frac{d_k - d_{\text{warn}}}{\max(d_{\text{danger}} - d_{\text{warn}}, 1.0)},\ 0.2,\ 1.0\right)$$

- Để tránh tính trùng chiều dài khi nhiều vùng cảnh báo chồng lấn nhau, các vùng giao cắt được sắp xếp giảm dần theo $\phi(d_k, v)$ và trừ dần phần hình học đã tính (`remaining = remaining.difference(zone)`). Nhờ đó, mỗi đoạn đường chồng lấn nhận trọng số của vùng nghiêm trọng nhất.
- Chuẩn hóa Min-Max trên tập ứng viên hợp lệ để đưa về thang $[0, 1]$:

$$\tilde{R}_{\text{exp}}(r_i) = \begin{cases} \dfrac{R_{\text{exp}}(r_i) - \min_j R_{\text{exp}}(r_j)}{\max_j R_{\text{exp}}(r_j) - \min_j R_{\text{exp}}(r_j)} & \text{nếu } \max_j R_{\text{exp}}(r_j) > \min_j R_{\text{exp}}(r_j) \\ 1.0 & \text{nếu tất cả bằng nhau và } > 0 \\ 0.0 & \text{nếu tất cả } = 0 \end{cases}$$

#### b) Rủi ro khoảng cách an toàn liên tục ($R_{\text{clr}}$)
Thay cho ngưỡng kẹp cứng `50 m`, khoảng cách trắc địa tối thiểu $d_{\min}(r_i)$ từ tuyến tới các vùng cảnh báo (tính trên hệ quy chiếu AEQD cục bộ theo từng vùng) được ánh xạ qua hàm suy giảm mũ liên tục:

$$R_{\text{clr}}(r_i) = \begin{cases} 1.0 & \text{nếu } r_i \text{ cắt vùng cảnh báo } (d_{\min} = 0) \\ \exp\left(-\dfrac{d_{\min}(r_i)}{d_0}\right) & \text{nếu } d_{\min}(r_i) > 0 \text{ và } d_0 > 0 \\ 0.0 & \text{nếu không có vùng cảnh báo hoặc } d_0 = 0 \end{cases}$$

Mặc định $d_0 = 50.0\text{ m}$ (`route_clearance_decay_m`). Tuyến đi sát mép vùng ngập có $R_{\text{clr}} \approx 1$, càng tách xa thì rủi ro giảm mượt về $0$ mà không bị mất phân biệt sau mốc `50 m`.

#### c) Chi phí thời gian đi vòng tương đối ($\tilde{C}_{\text{time}}$)

$$\tilde{C}_{\text{time}}(r_i) = \frac{t(r_i) - t_{\min}}{\max(t_{\min}, 1.0)}, \quad \text{với } t_{\min} = \min_{r_j \in \mathcal{R}_{\text{valid}}} t(r_j)$$

#### d) Quy tắc sắp xếp & Phá vỡ đồng hạng
Các tuyến được sắp xếp tăng dần theo bộ khóa:
1. `composite_score` ($J(r_i)$ làm tròn 4 chữ số thập phân)
2. `depth_weighted_exposure_m`
3. `duration_s`
4. `distance_m`

---

### 2.3. Tham số Cấu hình và Giao diện API

Các tham số cấu hình nằm trong [config.py](file:///D:/CODE/IOT/IOT-Code/backend/app/config.py#L34-L40):

| Tham số | Giá trị mặc định (Safety-First) | Ý nghĩa |
|---|---|---|
| `route_rank_weight_exposure` | `0.60` | Trọng số phơi nhiễm vùng ngập ($w_{\text{exp}}$) |
| `route_rank_weight_clearance` | `0.25` | Trọng số rủi ro khoảng cách gần ($w_{\text{clr}}$) |
| `route_rank_weight_time` | `0.15` | Trọng số thời gian đi vòng ($w_{\text{time}}$) |
| `route_clearance_decay_m` | `50.0` | Hằng số suy giảm khoảng cách an toàn ($d_0$, mét) |
| `route_vehicle_sensitivity_car` | `1.00` | Hệ số nhạy cảm ô tô |
| `route_vehicle_sensitivity_motorcycle` | `1.15` | Hệ số nhạy cảm xe máy |
| `route_vehicle_sensitivity_pedestrian` | `1.30` | Hệ số nhạy cảm người đi bộ |

Trong response trả về từ `_finalize_route_response`, trường `ranking_policy` mang giá trị `"multi_criteria_flood_risk_v2"`, và mỗi tuyến trong `routes[].assessment` cung cấp đầy đủ các chỉ số giải thích (explainability):
- `warning_zone_count`: số trạm cảnh báo bị cắt qua
- `warning_exposure_m`: chiều dài hình học cắt vùng cảnh báo (m)
- `depth_weighted_exposure_m`: phơi nhiễm có trọng số độ sâu & phương tiện (m)
- `nearest_warning_zone_distance_m`: khoảng cách an toàn tối thiểu $d_{\min}$ (m)
- `clearance_risk`: điểm rủi ro khoảng cách $R_{\text{clr}} \in [0, 1]$
- `detour_duration_s`, `detour_distance_m`: phần thời gian/quãng đường tăng thêm so với tuyến nhanh nhất/ngắn nhất trong tập ứng viên
- `composite_score`: điểm tổng hợp $J(r_i)$

---

## 3. Phương pháp Đánh giá Tuyến đường (Post-Routing Evaluation)

Script đánh giá [compare_policies.py](file:///D:/CODE/IOT/IOT-Code/benchmarks/routing/hanoi-table-iv/compare_policies.py) thực hiện so sánh 4 chính sách trên cùng tập ứng viên hợp lệ đã qua lọc vùng cấm của ORS:
1. **ORS Baseline (`ors`):** Tuyến hợp lệ đầu tiên trong phản hồi của ORS.
2. **Exposure-Only (`exposure_only`):** Sắp xếp từ điển theo `(warning_exposure_m, duration_s, distance_m)`.
3. **Multi-Criteria Safety-First (`mc_safety`):** Bộ trọng số mặc định `(0.60, 0.25, 0.15)`.
4. **Multi-Criteria Balanced (`mc_balanced`):** Bộ trọng số cân bằng thời gian `(0.50, 0.20, 0.30)`.

### 3.1. Bộ chỉ số đánh giá
- **Zero-Exposure Count:** Số ca chọn được tuyến hoàn toàn không cắt vùng cảnh báo.
- **Mean Warning Exposure (m) & Mean DWE (m):** Trung bình phơi nhiễm hình học và phơi nhiễm có trọng số độ sâu.
- **Mean Minimum Clearance (m):** Trung bình khoảng cách an toàn tối thiểu $d_{\min}$ trên các ca có vùng cảnh báo.
- **Mean ETA (s) & Mean Distance (m):** Chi phí hành trình trung bình.
- **Risk-Reduction Efficiency (RRE, m/min):** Lượng phơi nhiễm giảm được so với ORS baseline trên mỗi phút thời gian đi vòng tăng thêm:

$$\text{RRE} = \frac{\sum (E_{\text{ORS}} - E_{\text{policy}})}{\sum \max(0,\ t_{\text{policy}} - t_{\text{ORS}}) / 60}$$

- **Policy Differentiation (`Diff vs EO`):** Số ca mà chính sách mới chọn tuyến khác với `exposure_only`.

### 3.2. Kết quả thực nghiệm trên tập kịch bản Hà Nội (`S1–S4`)

Chạy kiểm chứng từ [compare_policies.py](file:///D:/CODE/IOT/IOT-Code/benchmarks/routing/hanoi-table-iv/compare_policies.py):

| Nhóm kịch bản (Hợp lệ) | Zero-Exp (`ORS → MC-S`) | Mean Exp. (`ORS → MC-S`) | Mean Clr. (`EO → MC-S`) | Mean ETA (`ORS / EO / MC-S`) | RRE (m/min) | Diff vs EO |
|---|---:|---:|---:|---:|---:|---:|
| **S1** (6/6) | 0/6 → 4/6 | 75.8 → 25.3 m | 150.1 → 423.4 m | 564.5 / 628.5 / 630.6 s | 45.91 | 2/6 |
| **S2** (6/6) | 0/6 → 4/6 | 130.6 → 25.3 m | 110.4 → 261.2 m | 564.5 / 648.5 / 650.6 s | 73.40 | 2/6 |
| **S3** (6/6) | 6/6 → 6/6 | 0.0 → 0.0 m | 565.7 → 758.3 m | 637.3 / 637.3 / 637.5 s | 0.00 | 1/6 |
| **S4** (5/6) | 4/6 → 4/6 | 32.0 → 25.8 m | 422.5 → 422.5 m | 645.8 / 667.1 / 667.1 s | 17.50 | 0/5 |
| **S2–S4** (17/18) | **10/18 → 14/18** | **55.5 → 16.5 m** | **362.9 → 484.1 m** | **614.1 / 650.0 / 650.8 s** | **63.78** | **3/17** |
| **All** (23/24) | **10/24 → 18/24** | **60.8 → 18.8 m** | **307.4 → 468.2 m** | **601.2 / 644.4 / 645.8 s** | **56.84** | **5/23** |

**Nhận xét chính:**
1. **`mc_safety` và `mc_balanced` giữ nguyên 100% số ca Zero-Exposure** (`14/18` trên `S2–S4`), giảm **70.3%** phơi nhiễm trung bình so với ORS baseline.
2. **Tạo khác biệt thực chất ở tiêu chí khoảng cách an toàn:** Khác với quy tắc `50 m` cap cũ (`0/17` khác biệt trên `S2–S4`), hàm suy giảm mũ liên tục đã cải thiện lựa chọn ở **3/17** ca `S2–S4` (**5/23** ca toàn bộ), giúp `Mean Clearance` tăng thêm **+121.2 m (+33.4%)** trên `S2–S4` và **+273.3 m (+182.0%)** trên `S1` trong khi thời gian trung bình chỉ tăng lần lượt **+0.8 s** và **+2.1 s**.
3. **Giới hạn của bộ dữ liệu S1–S4:** Vì toàn bộ trạm warning trong `S1–S4` đang gán chung độ sâu `15 cm`, tác động phân biệt theo độ sâu (`11 cm` vs `19 cm`) và loại phương tiện đã được kiểm chứng bằng unit test trong [test_routing.py](file:///D:/CODE/IOT/IOT-Code/backend/tests/test_routing.py) (`40/40 passed`) và sẵn sàng cho đánh giá thực địa có độ sâu biến thiên.

---

## 4. Cách chạy kiểm chứng lại

### Chạy Unit Test Backend
```powershell
cd D:\CODE\IOT\IOT-Code\backend
.\.venv\Scripts\pytest.exe tests/test_routing.py -q
```

### Chạy Benchmark Đánh giá Chính sách (xuất CSV & JSON)
```powershell
$env:PYTHONPATH="D:\CODE\IOT\IOT-Code\backend"
D:\CODE\IOT\IOT-Code\backend\.venv\Scripts\python.exe `
  D:\CODE\IOT\IOT-Code\benchmarks\routing\hanoi-table-iv\compare_policies.py `
  --csv .\table_iv_results.csv `
  --json .\table_iv_summary.json
```
