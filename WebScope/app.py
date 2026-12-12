import hmac
import json
import logging
import os
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

import pandas as pd
import streamlit as st

import database as db
import ui
from crawler import crawl_site, normalize_url
from link_checker import check_links
from security import csv_safe, md_escape, validate_public_url
from site_analyzer import analyze_seo, check_security_headers, seo_score

st.set_page_config(page_title="WebScope | بررسی سایت", page_icon=":material/travel_explore:",
                   layout="centered", initial_sidebar_state="collapsed")
ui.inject_css()

STATUS = {"success": ("کامل", "good"), "partial": ("با چند خطا", "warn"),
          "failed": ("ناموفق", "bad"), "running": ("در حال اجرا", "")}
LINK_STATE = {"ok": "سالم", "broken": "خراب", "restricted": "محدودشده",
              "unreachable": "در دسترس نیست", "redirect_error": "خطای تغییر مسیر"}
TEHRAN = timezone(timedelta(hours=3, minutes=30))


def setting(name):
    value = os.environ.get(name)
    if value:
        return value
    try:
        return str(st.secrets.get(name, ""))
    except FileNotFoundError:
        return ""


PUBLIC = setting("WEBSCOPE_PUBLIC").lower() in ("1", "true", "yes")
PASSWORD = setting("WEBSCOPE_PASSWORD")


def require_password():
    if not PASSWORD or st.session_state.get("authed"):
        return
    with st.form("login"):
        entered = st.text_input("رمز ورود", type="password")
        if st.form_submit_button("ورود", type="primary"):
            if hmac.compare_digest(entered.encode(), PASSWORD.encode()):
                st.session_state["authed"] = True
                st.rerun()
            time.sleep(2)  # کند کردن حدس رمز
            st.error("رمز درست نیست.")
    st.stop()


@st.cache_resource
def startup():
    db.init_db()
    db.close_stale_runs()
    # سقف کارهای سنگین همزمان روی کل سرور
    return threading.BoundedSemaphore(3)


require_password()
SLOTS = startup()
# در حالت عمومی هر بازدیدکننده فقط اجراهای خودش را می‌بیند.
OWNER = st.session_state.setdefault("owner", uuid.uuid4().hex) if PUBLIC else None


def local_time(value):
    try:
        return datetime.fromisoformat(value).astimezone(TEHRAN).strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return "—"


def run_status(run):
    if run.get("status") in STATUS:
        return run["status"]
    if not run.get("finished_at"):
        return "running"
    if not run.get("pages_ok"):
        return "failed"
    return "partial" if run.get("pages_failed") else "success"


def table(rows, **kwargs):
    """ستون‌ها در نمایش از راست به چپ چیده می‌شوند."""
    frame = pd.DataFrame(rows)
    st.dataframe(frame, hide_index=True, width="stretch", column_order=list(frame.columns)[::-1], **kwargs)


def csv_button(label, rows, filename):
    frame = pd.DataFrame([{k: csv_safe(v) for k, v in row.items()} for row in rows])
    st.download_button(label, frame.to_csv(index=False).encode("utf-8-sig"), filename, "text/csv",
                       icon=":material/download:", on_click="ignore")


def run_crawl(url, max_pages, max_depth, delay):
    url = url.strip()
    if not url:
        st.error("آدرس سایت را وارد کنید، مثلاً example.com")
        return
    normalized = normalize_url(url if "://" in url else "https://" + url)
    try:
        if not normalized:
            raise ValueError("آدرس معتبر نیست.")
        validate_public_url(normalized)
    except ValueError as exc:
        st.error(md_escape(exc))
        return
    if not SLOTS.acquire(blocking=False):
        st.warning("سرور مشغول است. چند دقیقه دیگر دوباره امتحان کنید.")
        return

    run_id, finished = None, False
    bar = st.progress(0.0, text="در حال آماده‌سازی…")
    try:
        run_id = db.create_run(normalized, max_pages, max_depth, delay, OWNER)
        result = crawl_site(
            normalized, max_pages=max_pages, max_depth=max_depth, delay_seconds=delay,
            page_callback=lambda page: db.save_page(run_id, page),
            progress_callback=lambda done, total, current: bar.progress(
                min(done / total, 1.0), text=f"صفحه {done} از حداکثر {total}: {md_escape(current)}"),
        )
        if not result["pages_ok"]:
            status = "failed"
        else:
            status = "partial" if result["pages_failed"] else "success"
        message = " ".join(result["warnings"]) or None
        db.finish_run(run_id, status, message)
        finished = True
        st.session_state.update(run_id=run_id, log=(run_id, result["debug_log"]),
                                remaining=(run_id, result["queue_remaining"]))
    except Exception:
        logging.exception("crawl failed")
        st.error("خزیدن به خطای غیرمنتظره خورد. صفحه‌های دریافت‌شده در تاریخچه ذخیره شده‌اند.")
    finally:
        SLOTS.release()
        if run_id is not None and not finished:
            db.finish_run(run_id, "failed", "اجرا پیش از پایان متوقف شد.")
        elif finished:
            st.session_state["view"] = "گزارش"
    if finished:
        bar.empty()


# ---------- پنل فرمان ----------
with st.container(key="command"):
    ui.hero()
    with st.form("crawl_form", border=False):
        with st.container(key="url"):
            url_input = st.text_input("آدرس سایت", placeholder="example.com", max_chars=2000)
        with st.expander("تنظیمات خزیدن"):
            max_pages = st.slider("حداکثر صفحه", 5, 30 if PUBLIC else 100, 20, 5)
            max_depth = st.slider("عمق (چند کلیک از صفحه شروع)", 1, 3 if PUBLIC else 5, 2)
            delay = st.slider("فاصله بین درخواست‌ها (ثانیه)", 1.0, 5.0, 1.0, 0.5)
        submitted = st.form_submit_button("بررسی سایت", type="primary", width="stretch")

# همیشه یک جای ثابت؛ وگرنه زبانه‌های پایین در اجرای بعدی به حالت اول برمی‌گردند.
with st.container():
    if submitted:
        run_crawl(url_input, max_pages, max_depth, delay)

runs = db.get_runs(OWNER) if not PUBLIC or OWNER else []
st.session_state.setdefault("view", "گزارش")
view = st.segmented_control("بخش", ["تاریخچه", "گزارش"], key="view",
                            label_visibility="collapsed") or "گزارش"


# ---------- گزارش ----------
def report(run):
    run_id = run["id"]
    pages, links = db.get_pages(run_id), db.get_links(run_id)
    label, tone = STATUS[run_status(run)]
    ui.run_header(run["start_url"], label, tone)
    if run.get("error_message"):
        st.warning(md_escape(run["error_message"]))
    remaining = st.session_state.get("remaining")
    if remaining and remaining[0] == run_id and remaining[1]:
        st.caption(f"{remaining[1]} آدرس دیگر به‌خاطر سقف صفحه بررسی نشد.")

    good_pages = [p for p in pages if not p["error"]]
    checks = {p["url"]: analyze_seo(p) for p in good_pages}
    score = round(sum(map(seo_score, checks.values())) / len(checks)) if checks else None
    ui.stats([
        ("صفحه سالم", len(good_pages), "good" if good_pages else ""),
        ("صفحه با خطا", len(pages) - len(good_pages), "bad" if len(pages) > len(good_pages) else ""),
        ("لینک یکتا", len({l["url"] for l in links}), ""),
        ("امتیاز سئو از ۱۰۰", "—" if score is None else score,
         "" if score is None else "good" if score >= 80 else "warn" if score >= 50 else "bad"),
    ])
    if not pages:
        ui.empty("صفحه‌ای دریافت نشد", "پیام بالا دلیل را توضیح می‌دهد.")
        return

    summary, t_pages, t_links, t_seo, t_security = st.tabs(["نقشه سایت", "صفحه‌ها", "لینک‌ها", "سئو", "امنیت"])

    with summary:
        st.caption("هر خانه یک صفحه است. مربع سبز سالم و دایره قرمز خطادار است؛ برای باز کردن کلیک کنید.")
        ui.depth_map(pages)
        payload = {"run": {k: v for k, v in run.items() if k != "owner"}, "pages": pages, "links": links}
        st.download_button("دانلود گزارش کامل (JSON)", json.dumps(payload, ensure_ascii=False, indent=2),
                           f"webscope_run_{run_id}.json", "application/json",
                           icon=":material/download:", on_click="ignore")
        log = st.session_state.get("log")
        if log and log[0] == run_id:
            with st.expander("لاگ فنی"):
                st.code("\n".join(log[1]), language="text")

    with t_pages:
        rows = [{"عنوان": p["title"] or "—", "آدرس": p["url"], "عمق": p["depth"], "HTTP": p["status"],
                 "کلمات": p["word_count"], "حجم (KB)": round((p["bytes"] or 0) / 1024, 1),
                 "خطا": p["error"] or ""} for p in pages]
        table(rows, column_config={"آدرس": st.column_config.LinkColumn()})
        csv_button("دانلود صفحه‌ها (CSV)", rows, f"webscope_pages_{run_id}.csv")
        index = st.selectbox("متن استخراج‌شده", range(len(pages)), index=None, placeholder="یک صفحه را انتخاب کنید",
                             format_func=lambda i: pages[i]["title"] or pages[i]["url"], key=f"text_{run_id}")
        if index is not None:
            st.text_area("متن صفحه", pages[index]["text"] or pages[index]["error"] or "", height=220,
                         disabled=True, key=f"body_{run_id}_{index}")

    with t_links:
        link_report(run_id, links)

    with t_seo:
        if not checks:
            ui.empty("صفحه سالمی برای بررسی نیست", "خطاهای بخش صفحه‌ها را ببینید.")
        else:
            rows = [{"صفحه": url, "بررسی": c["check"], "نتیجه": "قبول" if c["passed"] else "اصلاح شود",
                     "اهمیت": c["severity"], "توضیح": c["details"]}
                    for url, items in checks.items() for c in items]
            problems = [r for r in rows if r["نتیجه"] != "قبول"]
            order = {"مهم": 0, "متوسط": 1, "جزئی": 2}
            problems.sort(key=lambda r: order.get(r["اهمیت"], 3))
            if problems:
                grouped = {}
                for row in problems:
                    key = (row["بررسی"], row["اهمیت"])
                    grouped[key] = grouped.get(key, 0) + 1
                st.markdown("**چه چیزی را اصلاح کنید**، مهم‌ترها اول:")
                table([{"مشکل": name, "اهمیت": level, "تعداد صفحه": count}
                       for (name, level), count in grouped.items()])
                with st.expander(f"جزئیات صفحه‌به‌صفحه ({len(problems)} مورد)"):
                    table(problems, column_config={"صفحه": st.column_config.LinkColumn()})
            else:
                st.success("همه بررسی‌ها قبول شدند.")
            csv_button("دانلود گزارش سئو (CSV)", rows, f"webscope_seo_{run_id}.csv")

    with t_security:
        security_report(run)


def link_report(run_id, links):
    urls = list(dict.fromkeys(l["url"] for l in links))
    if not urls:
        ui.empty("لینکی پیدا نشد", "ممکن است سایت لینک‌ها را با JavaScript بسازد.")
        return
    cap = min(len(urls), 100 if PUBLIC else 500)
    count = st.slider("چند لینک بررسی شود؟", 1, cap, min(cap, 100), key=f"limit_{run_id}") if cap > 1 else 1
    key = f"links_{run_id}"
    if st.button("بررسی لینک‌های خراب", type="primary", key=f"check_{run_id}", icon=":material/link_off:"):
        if SLOTS.acquire(blocking=False):
            try:
                bar = st.progress(0.0)
                st.session_state[key] = check_links(
                    urls[:count], lambda done, total: bar.progress(done / total, text=f"{done} از {total}"))
                bar.empty()
            finally:
                SLOTS.release()
        else:
            st.warning("سرور مشغول است. چند دقیقه دیگر دوباره امتحان کنید.")
    checked = st.session_state.get(key)
    if checked:
        broken = sum(x["state"] == "broken" for x in checked)
        ok = sum(x["state"] == "ok" for x in checked)
        ui.stats([("سالم", ok, "good"), ("خراب", broken, "bad" if broken else ""),
                  ("نیازمند بررسی دستی", len(checked) - ok - broken, "warn" if len(checked) > ok + broken else "")])
        source = {}
        for link in links:
            source.setdefault(link["url"], link["source_url"])
        rows = [{"وضعیت": LINK_STATE[x["state"]], "آدرس": x["url"], "HTTP": x["status_code"],
                 "پیدا شده در": source.get(x["url"], ""), "جزئیات": x["details"]}
                for x in sorted(checked, key=lambda x: x["state"] == "ok")]
        table(rows, column_config={"آدرس": st.column_config.LinkColumn()})
        csv_button("دانلود گزارش لینک‌ها (CSV)", rows, f"webscope_links_{run_id}.csv")
    with st.expander(f"همه لینک‌های پیداشده ({len(links)})"):
        rows = [{"صفحه مبدأ": l["source_url"], "متن لینک": l["text"], "مقصد": l["url"],
                 "نوع": "داخلی" if l["internal"] else "خارجی"} for l in links]
        table(rows)
        csv_button("دانلود لینک‌ها (CSV)", rows, f"webscope_all_links_{run_id}.csv")


def security_report(run):
    key = f"security_{run['id']}"
    st.caption("این بررسی فقط هدرهای HTTP را می‌سنجد و جای تست نفوذ را نمی‌گیرد.")
    if st.button("بررسی هدرهای امنیتی", type="primary", key=f"btn_{key}", icon=":material/shield:"):
        try:
            with st.spinner("در حال دریافت هدرها…"):
                st.session_state[key] = check_security_headers(run["start_url"])
        except Exception as exc:
            st.session_state.pop(key, None)
            st.error(md_escape(f"بررسی انجام نشد: {exc}"))
    result = st.session_state.get(key)
    if not result:
        return
    score = result["score"]
    ui.stats([("امتیاز هدرها از ۱۰۰", score, "good" if score >= 80 else "warn" if score >= 50 else "bad"),
              ("HTTPS", "دارد" if result["https"] else "ندارد", "good" if result["https"] else "bad"),
              ("کد پاسخ", result["status_code"], "")])
    ui.header_rows(result["headers"])
    leaked = [x for x in (result["server"], result["powered_by"]) if x]
    if leaked:
        st.caption("سرور نام نرم‌افزار خود را اعلام می‌کند: " + md_escape("، ".join(leaked)))
    csv_button("دانلود گزارش هدرها (CSV)", result["headers"], f"webscope_headers_{run['id']}.csv")


# ---------- تاریخچه ----------
def open_run(run_id):
    st.session_state.update(run_id=run_id, view="گزارش")


def remove_run(run_id):
    db.delete_run(run_id, OWNER)
    st.session_state.pop("run_id", None)


def history():
    if not runs:
        ui.empty("هنوز سایتی بررسی نشده", "آدرس یک سایت را در کادر بالا وارد کنید.")
        return
    rows = [{"شماره": r["id"], "سایت": r["start_url"], "وضعیت": STATUS[run_status(r)][0],
             "زمان (تهران)": local_time(r["started_at"]), "صفحه": r["pages_seen"], "خطا": r["pages_failed"]}
            for r in runs]
    table(rows)
    by_id = {r["id"]: r for r in runs}
    chosen = st.selectbox("انتخاب اجرا", list(by_id), format_func=lambda i: f"#{i}  {by_id[i]['start_url']}")
    col_open, col_delete = st.columns(2)
    col_open.button("باز کردن گزارش", type="primary", width="stretch", on_click=open_run, args=(chosen,))
    with col_delete.popover("حذف اجرا", width="stretch", icon=":material/delete:"):
        st.write(f"اجرای #{chosen} برای همیشه حذف می‌شود.")
        st.button("بله، حذف شود", on_click=remove_run, args=(chosen,))
    csv_button("دانلود تاریخچه (CSV)", rows, "webscope_history.csv")


if view == "تاریخچه":
    history()
elif runs:
    selected = st.session_state.get("run_id")
    report(next((r for r in runs if r["id"] == selected), runs[0]))
else:
    ui.empty("هنوز سایتی بررسی نشده", "آدرس یک سایت را بالا وارد کنید و دکمه «بررسی سایت» را بزنید.")
