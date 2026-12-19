# Kiểm tra các bản sửa tính toán

Cài thư viện Python trong `backend/requirements.txt` cùng `httpx`, và cài thư viện JavaScript bằng `npm ci`.

Từ thư mục gốc dự án:

```sh
python -m unittest discover -s tests -p 'test_*.py'
npm test
npm run build:web
```

Trên Windows có thể dùng `py` thay cho `python`. Các kiểm thử dùng phép tính cục bộ và mock tại ranh giới API; không cần khóa Gemini và không gửi dữ liệu lên dịch vụ AI.

Các tình huống hồi quy gồm:

- Phương trình đồng nhất, vô nghiệm, nghiệm thực bậc hai, điều kiện mẫu số và căn thức.
- Giới hạn hai phía, một phía, tại vô cực, gián đoạn có thể khử và dao động; cú pháp văn bản và một số mẫu LaTeX.
- Tỉ lệ đơn vị a độc lập với cạnh đáy; giá trị a được cho cụ thể và kích thước dạng số.
- Tứ diện thường không bị đổi thành tứ diện đều; câu hỏi ngoài khả năng kernel được chuyển sang backend.
- Không đưa thể tích tính từ chiều cao giả định thành đáp án.
- Không nhầm mặt phẳng (P), (Q) với ý p), q); nhận dạng trường hợp thiết diện đặc biệt.
- Giữ nguyên lệnh LaTeX khi AI trả JSON với backslash chưa được escape đúng.
- Endpoint giải đa môn trả lại kết quả kernel đã sửa và không gọi AI cho những ca này.

Workflow `Math regression tests` chạy các kiểm thử và build web trên GitHub Actions.

Để đưa thay đổi frontend vào Android, chạy `npm run android:sync`; để tạo APK mới, chạy `npm run android:apk` trong môi trường có JDK 21 và Android SDK 36. Thay đổi backend phải được triển khai riêng lên máy chủ. File APK cũ không tự được cập nhật khi chỉ sửa mã nguồn.
