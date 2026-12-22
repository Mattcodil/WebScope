# WebScope

ابزار بررسی وب‌سایت با Python و Streamlit: خزیدن، لینک‌های خراب، سئو و هدرهای امنیتی.

## امکانات
- خزیدن BFS روی یک سایت، با رعایت `robots.txt` و `Crawl-delay`
- نقشه عمق سایت، گزارش صفحه‌ها و امتیاز سئو
- بررسی موازی لینک‌های خراب
- امتیاز هدرهای امنیتی
- تاریخچه در SQLite و خروجی CSV / JSON

## اجرا روی ویندوز
```powershell
cd WebScope
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

## تنظیمات (متغیر محیطی)
| نام | کاربرد |
|---|---|
| `WEBSCOPE_PASSWORD` | اگر تنظیم شود، ورود به برنامه رمز می‌خواهد (در `.streamlit/secrets.toml` هم می‌شود). |
| `WEBSCOPE_PUBLIC=1` | حالت عمومی: هر نشست فقط تاریخچه خودش را می‌بیند و سقف‌ها کمتر می‌شوند. |
| `WEBSCOPE_DB` | مسیر فایل دیتابیس. |
| `WEBSCOPE_TRUST_PROXY=1` | فقط برای اجرای شخصی پشت پراکسی سیستم. روی سرور عمومی فعال نکنید. |

## انتشار
```bash
docker build -t webscope .
docker run -p 8501:8501 -v webscope-data:/app/data -e WEBSCOPE_PASSWORD='یک رمز قوی' webscope
```
- ایمیج Docker به‌صورت پیش‌فرض در حالت عمومی است.
- جلوی برنامه یک reverse proxy با HTTPS بگذارید (WebSocket هم باید عبور کند).
- محدودیت نرخ بر اساس IP را روی همان proxy تنظیم کنید؛ برنامه فقط تعداد کارهای همزمان را محدود می‌کند.
- در Streamlit Community Cloud فایل اصلی `WebScope/app.py` است و `WEBSCOPE_PUBLIC = "1"` را در Secrets بگذارید.
  فایل `.streamlit/config.toml` در ریشه‌ی مخزن هم هست تا رنگ و فونت هنگام اجرا از ریشه (مثل Streamlit Cloud) اعمال شود.
- در حالت عمومی تاریخچه با بارگذاری دوباره صفحه دیده نمی‌شود.

## تست
```bash
pip install -r requirements-dev.txt
python -m pytest
```

## نکته ایمنی
فقط سایت‌هایی را بررسی کنید که اجازه‌اش را دارید. برنامه پیش از هر اتصال، IP مقصد را می‌سنجد و
آدرس‌های داخلی را رد می‌کند؛ روی سرور عمومی، محدودکردن ترافیک خروجی با فایروال هم توصیه می‌شود.

فونت [وزیرمتن](https://github.com/rastikerdar/vazirmatn) با مجوز OFL (فایل `static/OFL.txt`).
