# Định nghĩa dữ liệu

confirmed_total_vnd là tổng amount_vnd với status IN ('confirmed', 'paid').
confirmed_orders đếm cùng tập đơn; open_requests đếm yêu cầu submitted.
Trần VND: sme 400.000.000; mid 2.000.000.000; enterprise 10.000.000.000.
Vùng: HN Hà Nội và đồng bằng sông Hồng; DB Đông Bắc; TB Tây Bắc;
BTB Bắc Trung Bộ; NTB Nam Trung Bộ; TN Tây Nguyên; DNB Đông Nam Bộ;
DCL Đồng bằng sông Cửu Long.
Python stdlib, random.Random(seed), mặc định 42. CSV UTF-8, LF, header;
240 công ty, 2400 đơn, 360 yêu cầu; SHA256SUMS theo thứ tự bảng.
Mốc cố định 2026-12-16 00:00 UTC đảm bảo cùng seed cùng bytes.
Mỗi công ty có sáu đơn paid trong sáu ngày trước mốc dữ liệu mẫu.
Hạn mức tối đa nửa trần; tiền là bội 1.000.000 VND.
