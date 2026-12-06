# WebScope

خزنده وب آموزشی با Python، Requests، BeautifulSoup، Streamlit و SQLite.

## قابلیت‌ها
- خزیدن چندصفحه‌ای با صف BFS
- محدودیت روی hostname شروع
- حذف URLهای تکراری و حذف fragment
- محدودیت تعداد صفحات و عمق
- بررسی robots.txt
- timeout و محدودیت ۲ مگابایت برای هر HTML
- ثبت صفحات، لینک‌ها و تاریخچه در SQLite
- خروجی CSV و JSON

## نصب و اجرا در ویندوز

```powershell
cd D:\WebScope
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
streamlit run app.py
```

پایگاه داده به‌صورت خودکار در `data\webscope.db` ساخته می‌شود.

## نکته ایمنی
این پروژه آموزشی است. پیش از خزیدن در سایت‌ها، مجوز و سیاست‌های سایت را بررسی کنید. اعتبارسنجی DNS در برنامه یک لایه دفاعی پایه است و در برابر همه انواع DNS rebinding یا تغییرات شبکه تضمین کامل ایجاد نمی‌کند.

## نسخه داشبورد مدرن

- داشبورد نمای کلی با کارت‌های KPI و نمودارهای وضعیت اجرا و صفحات
- تاریخچه اجراها با وضعیت موفق، دارای خطا، ناموفق و در حال اجرا
- ذخیره تدریجی صفحات هنگام خزیدن برای کاهش از دست رفتن نتایج در توقف ناگهانی
- گزارش اجرای ناتمام و پیام خطای ثبت‌شده
- رابط کاربری بازطراحی‌شده با بخش‌های نمای کلی، نتایج، تاریخچه و ابزارهای تحلیل

برای اجرا:

```powershell
cd D:\WebScope
.\.venv\Scripts\Activate.ps1
python -m streamlit run app.py
```
