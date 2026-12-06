import json
import time
from datetime import datetime
from urllib.parse import urlparse

import pandas as pd
import streamlit as st

from crawler import crawl_site
from link_checker import check_link
from site_analyzer import analyze_seo, check_security_headers
from database import (
    init_db, create_run, save_page, save_links, finish_run,
    get_runs, get_pages, get_links, get_page_details,
)

st.set_page_config(
    page_title="WebScope | Website Intelligence",
    page_icon="🌐",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Vazirmatn:wght@400;500;600;700;800&display=swap');
:root{--bg:#080d18;--panel:#111a2b;--panel2:#0d1524;--line:rgba(148,163,184,.15);--muted:#91a2bd;--text:#edf4ff;--mint:#5eead4;--blue:#60a5fa}
html,body,[class*="css"],.stMarkdown,.stButton,button,input,textarea{font-family:'Vazirmatn',sans-serif}
.stApp{background:radial-gradient(ellipse at 12% 0%,rgba(37,99,235,.13),transparent 34%),radial-gradient(ellipse at 92% 6%,rgba(20,184,166,.09),transparent 28%),var(--bg);color:var(--text)}
.block-container{max-width:1550px;padding-top:1.3rem;padding-bottom:3rem}
section[data-testid="stSidebar"]{background:#0b1322;border-right:1px solid var(--line)}
section[data-testid="stSidebar"]>div{padding-top:1.6rem}
[data-testid="stMetric"]{background:linear-gradient(145deg,rgba(19,30,49,.98),rgba(13,21,36,.98));border:1px solid var(--line);border-radius:15px;padding:15px 18px}
[data-testid="stMetricLabel"]{color:var(--muted)!important}
[data-testid="stMetricValue"]{color:var(--text)!important;font-weight:800}
[data-testid="stDataFrame"]{border:1px solid var(--line);border-radius:13px;overflow:hidden}
.stButton button,.stDownloadButton button,.stFormSubmitButton button{border-radius:10px;font-weight:700;min-height:2.6rem}
.stButton button[kind="primary"],.stFormSubmitButton button[kind="primary"]{background:linear-gradient(100deg,#14b8a6,#3b82f6);border:0;color:#06111d}
.stTabs [data-baseweb="tab-list"]{gap:8px;border-bottom:1px solid var(--line)}
.stTabs button[aria-selected="true"]{color:var(--mint)!important}
.stTabs [data-baseweb="tab-highlight"]{background:var(--mint)!important}
.ws-hero{border:1px solid rgba(96,165,250,.22);border-radius:22px;padding:26px 30px;background:linear-gradient(115deg,rgba(19,34,61,.98),rgba(12,27,45,.84));margin-bottom:22px}
.ws-hero .eyebrow{color:var(--mint);letter-spacing:.12em;font-size:.72rem;font-weight:800}
.ws-hero h1{font-size:2.15rem;margin:.25rem 0;color:#f2f7ff}
.ws-hero p{color:#9eb0cb;margin:0}
.ws-section{font-weight:800;font-size:1.12rem;margin:.35rem 0 .8rem}
.ws-note{color:var(--muted);font-size:.88rem}
div[data-testid="stExpander"]{border:1px solid var(--line);border-radius:12px}
</style>
""", unsafe_allow_html=True)

init_db()

def status_for_run(run):
    status = run.get("status")
    if status:
        return status
    if not run.get("finished_at"):
        return "running"
    if run.get("pages_failed", 0) and not run.get("pages_ok", 0):
        return "failed"
    if run.get("pages_failed", 0):
        return "partial"
    return "success"

STATUS_FA = {
    "success": "موفق",
    "partial": "ناتمام / دارای خطا",
    "failed": "ناموفق",
    "running": "در حال اجرا",
}

runs = get_runs()
runs_total = len(runs)
runs_success = sum(status_for_run(r) == "success" for r in runs)
pages_total = sum(int(r.get("pages_seen") or 0) for r in runs)
errors_total = sum(int(r.get("pages_failed") or 0) for r in runs)

st.markdown("""
<div class="ws-hero">
  <div class="eyebrow">WEBSITE INTELLIGENCE WORKSPACE</div>
  <h1>WebScope</h1>
  <p>پایش سایت، بررسی صفحات و لینک‌ها، تحلیل SEO و گزارش وضعیت اجراها در یک فضای کاری یکپارچه.</p>
</div>
""", unsafe_allow_html=True)

with st.sidebar:
    st.markdown("### 🌐 WebScope")
    st.caption("خزنده و تحلیل‌گر وب")
    st.divider()
    st.markdown("#### تنظیمات خزیدن")
    max_pages = st.slider("حداکثر صفحات", 5, 100, 20, 5)
    max_depth = st.slider("عمق خزیدن", 1, 5, 2, 1)
    delay_seconds = st.select_slider(
        "فاصله درخواست‌ها",
        options=[1.0, 2.0, 3.0],
        value=1.0,
        format_func=lambda x: f"{x:g} ثانیه",
    )
    st.caption("خزنده فقط hostname شروع را بررسی می‌کند و robots.txt را رعایت می‌کند.")
    st.divider()
    st.markdown("#### شروع بررسی")
    with st.form("crawl_form", clear_on_submit=False):
        start_url = st.text_input("آدرس سایت", placeholder="https://example.com")
        submitted = st.form_submit_button("🚀 شروع خزیدن", type="primary", use_container_width=True)

if submitted:
    if not start_url.strip():
        st.error("ابتدا آدرس سایت را وارد کن.")
    else:
        normalized_input = start_url.strip()
        if "://" not in normalized_input:
            normalized_input = "https://" + normalized_input

        run_id = None
        progress = st.progress(0)
        status_area = st.empty()
        started = time.perf_counter()
        pages_saved = set()
        run_error = None
        result = None

        try:
            run_id = create_run(normalized_input, max_pages, max_depth, delay_seconds)

            def on_progress(done, total, current_url):
                progress.progress(min(done / max(total, 1), 1.0))
                status_area.caption(f"در حال بررسی: {current_url} — {done} از حداکثر {total}")

            def on_page(page):
                # Persist pages as they arrive, so a later interruption won't lose all crawl results.
                if page.get("url") and page["url"] not in pages_saved:
                    save_page(run_id, page)
                    pages_saved.add(page["url"])
                page_links = page.get("links") or []
                if page_links:
                    save_links(run_id, page.get("requested_url") or page["url"], page_links)

            result = crawl_site(
                normalized_input,
                max_pages=max_pages,
                max_depth=max_depth,
                delay_seconds=delay_seconds,
                progress_callback=on_progress,
                page_callback=on_page,
            )

            # Compatibility fallback for pages if callback was not called.
            for page in result["pages"]:
                if page.get("url") and page["url"] not in pages_saved:
                    save_page(run_id, page)
                    pages_saved.add(page["url"])

            finish_run(
                run_id,
                result["pages_seen"],
                result["pages_ok"],
                result["pages_failed"],
                status=("success" if result["pages_failed"] == 0 and result.get("crawl_completed") else
                        "partial" if result["pages_ok"] else "failed"),
                error_message=None,
            )

            result["run_id"] = run_id
            result["elapsed_seconds"] = round(time.perf_counter() - started, 2)
            st.session_state["last_crawl"] = result
            st.session_state["last_run_id"] = run_id
            progress.progress(1.0)
            status_area.success("خزیدن به پایان رسید.")
            if result.get("robots_warning"):
                st.warning(result["robots_warning"])
            if not result.get("crawl_completed"):
                st.warning(f"خزیدن با صف باقی‌مانده متوقف شد. تعداد URL در صف: {result.get('queue_remaining', 0)}")
        except Exception as exc:
            run_error = str(exc)
            st.error(f"خطا در اجرای خزنده: {run_error}")
        finally:
            if run_id is not None:
                # Ensure every created run is finalized, even if the UI/crawler raises.
                if result is None:
                    finish_run(run_id, len(pages_saved), 0, 1, status="failed", error_message=run_error)
                # In normal flow finish_run already set the result; this keeps the record recoverable.
            st.rerun()

last = st.session_state.get("last_crawl")

# Top-level KPI row
k1, k2, k3, k4 = st.columns(4)
k1.metric("کل اجراها", f"{runs_total:,}")
k2.metric("اجراهای موفق", f"{runs_success:,}")
k3.metric("صفحات ثبت‌شده", f"{pages_total:,}")
k4.metric("خطاهای ثبت‌شده", f"{errors_total:,}")

tab_dash, tab_crawl, tab_history, tab_tools = st.tabs(
    ["نمای کلی", "نتایج خزیدن", "تاریخچه اجراها", "ابزارهای تحلیل"]
)

with tab_dash:
    st.markdown('<div class="ws-section">نمای کلی فعالیت</div>', unsafe_allow_html=True)
    if not runs:
        st.info("هنوز اجرایی ذخیره نشده است. از پنل سمت راست اولین خزیدن را شروع کن.")
    else:
        df_runs = pd.DataFrame(runs)
        df_runs["status_label"] = df_runs.apply(lambda r: STATUS_FA.get(status_for_run(r), status_for_run(r)), axis=1)
        df_runs["started_at"] = pd.to_datetime(df_runs["started_at"], errors="coerce")
        df_runs = df_runs.sort_values("started_at")
        chart_col1, chart_col2 = st.columns(2)
        with chart_col1:
            st.markdown("**صفحات بررسی‌شده در هر اجرا**")
            chart_pages = df_runs.set_index("id")[["pages_seen"]].rename(columns={"pages_seen":"صفحات"})
            st.bar_chart(chart_pages, height=280)
        with chart_col2:
            st.markdown("**وضعیت اجراها**")
            status_counts = df_runs["status_label"].value_counts()
            st.bar_chart(status_counts, height=280)
        st.markdown("**آخرین اجراها**")
        recent = sorted(runs, key=lambda r: r["id"], reverse=True)[:5]
        st.dataframe(pd.DataFrame([{
            "شناسه": r["id"],
            "سایت": r["start_url"],
            "وضعیت": STATUS_FA.get(status_for_run(r), status_for_run(r)),
            "صفحات": r["pages_seen"],
            "موفق": r["pages_ok"],
            "خطا": r["pages_failed"],
            "شروع": r["started_at"],
        } for r in recent]), use_container_width=True, hide_index=True)

with tab_crawl:
    if not last:
        st.info("برای مشاهده نتایج، یک خزیدن جدید شروع کن.")
    else:
        st.markdown(f'<div class="ws-section">نتایج خزیدن — اجرای #{last["run_id"]}</div>', unsafe_allow_html=True)
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("صفحات بررسی‌شده", last["pages_seen"])
        c2.metric("موفق", last["pages_ok"])
        c3.metric("دارای خطا", last["pages_failed"])
        c4.metric("زمان اجرا", f'{last.get("elapsed_seconds", 0):.2f} ثانیه')

        pages_df = pd.DataFrame([{
            "آدرس": p["url"], "عمق": p["depth"],
            "وضعیت HTTP": p["status"] if p["status"] is not None else "—",
            "عنوان": p["title"] or "—", "تعداد کلمات": p["word_count"],
            "حجم (بایت)": p["bytes"], "خطا": p["error"] or "",
        } for p in last["pages"]])
        st.markdown("**صفحات**")
        st.dataframe(pages_df, use_container_width=True, hide_index=True)
        st.download_button("دانلود CSV صفحات", data=pages_df.to_csv(index=False).encode("utf-8-sig"),
                          file_name=f"webscope_pages_run_{last['run_id']}.csv", mime="text/csv")

        if last["links"]:
            links_df = pd.DataFrame([{
                "صفحه مبدأ": x["source_url"], "متن لینک": x["text"],
                "آدرس مقصد": x["url"], "داخلی": x["internal"],
            } for x in last["links"]])
            st.markdown("**لینک‌های پیدا‌شده**")
            st.dataframe(links_df, use_container_width=True, hide_index=True)

        with st.expander("مشاهده لاگ فنی خزنده"):
            st.code("\n".join(last.get("debug_log", [])) or "لاگی ثبت نشده است.", language="text")
        with st.expander("متن استخراج‌شده از صفحات"):
            for i, page in enumerate(last["pages"], start=1):
                with st.expander(f"{i}. {page.get('title') or page['url']}"):
                    st.write("**آدرس:**", page["url"])
                    if page.get("error"):
                        st.error(page["error"])
                    else:
                        st.text_area("متن صفحه", value=page.get("text", ""), height=180,
                                    key=f"page_text_{last['run_id']}_{i}")

with tab_history:
    st.markdown('<div class="ws-section">تاریخچه اجرای خزنده</div>', unsafe_allow_html=True)
    st.caption("وضعیت اجرا از روی پایان ثبت‌شده و نتایج واقعی تعیین می‌شود. اجراهای قدیمی بدون ستون وضعیت نیز سازگار نمایش داده می‌شوند.")
    if not runs:
        st.info("تاریخچه‌ای وجود ندارد.")
    else:
        history_rows = []
        for r in runs:
            history_rows.append({
                "شناسه": r["id"],
                "آدرس شروع": r["start_url"],
                "وضعیت": STATUS_FA.get(status_for_run(r), status_for_run(r)),
                "شروع": r["started_at"],
                "پایان": r.get("finished_at") or "—",
                "صفحات": r["pages_seen"],
                "موفق": r["pages_ok"],
                "خطا": r["pages_failed"],
                "خطای اجرا": r.get("error_message") or "",
            })
        history_df = pd.DataFrame(history_rows)
        st.dataframe(history_df, use_container_width=True, hide_index=True)
        st.download_button("دانلود تاریخچه CSV", data=history_df.to_csv(index=False).encode("utf-8-sig"),
                          file_name="webscope_history.csv", mime="text/csv")
        selected_run = st.selectbox(
            "جزئیات اجرای قبلی",
            options=[r["id"] for r in runs],
            format_func=lambda rid: f"اجرای #{rid} — {next(r['start_url'] for r in runs if r['id'] == rid)}",
        )
        selected = next(r for r in runs if r["id"] == selected_run)
        a, b, c = st.columns(3)
        a.metric("وضعیت", STATUS_FA.get(status_for_run(selected), status_for_run(selected)))
        b.metric("صفحات موفق", selected.get("pages_ok", 0))
        c.metric("صفحات ناموفق", selected.get("pages_failed", 0))
        previous_pages = get_pages(selected_run)
        if previous_pages:
            st.markdown("**صفحات این اجرا**")
            st.dataframe(pd.DataFrame(previous_pages), use_container_width=True, hide_index=True)
        previous_links = get_links(selected_run)
        if previous_links:
            with st.expander(f"لینک‌های ذخیره‌شده ({len(previous_links)})"):
                st.dataframe(pd.DataFrame(previous_links), use_container_width=True, hide_index=True)
        if selected.get("error_message"):
            st.error(selected["error_message"])

with tab_tools:
    st.markdown('<div class="ws-section">ابزارهای تحلیل</div>', unsafe_allow_html=True)
    if not last:
        st.info("ابتدا یک خزیدن انجام بده تا ابزارهای تحلیل در دسترس باشند.")
    else:
        st.markdown("**بررسی لینک‌های خراب**")
        unique_urls = list(dict.fromkeys(x["url"] for x in last["links"] if x.get("url")))
        if unique_urls:
            limit = st.slider("حداکثر لینک برای بررسی", 10, max(10, min(500, len(unique_urls))),
                             min(100, max(10, len(unique_urls))), 10, key=f"limit_{last['run_id']}")
            if st.button("🧪 بررسی لینک‌ها", key=f"check_{last['run_id']}"):
                bar = st.progress(0)
                results = []
                for idx, link_url in enumerate(unique_urls[:limit], start=1):
                    results.append(check_link(link_url))
                    bar.progress(idx / len(unique_urls[:limit]))
                st.session_state[f"link_results_{last['run_id']}"] = results
            checked = st.session_state.get(f"link_results_{last['run_id']}", [])
            if checked:
                link_df = pd.DataFrame([{
                    "وضعیت": {"ok":"سالم","broken":"خراب","unreachable":"غیرقابل دسترسی",
                              "redirect_error":"خطای تغییر مسیر"}.get(x["state"], x["state"]),
                    "HTTP": x["status_code"] or "—", "آدرس": x["url"],
                    "آدرس نهایی": x["final_url"], "جزئیات": x["details"],
                } for x in checked])
                x1, x2, x3 = st.columns(3)
                x1.metric("سالم", sum(x["state"] == "ok" for x in checked))
                x2.metric("خراب", sum(x["state"] == "broken" for x in checked))
                x3.metric("غیرقابل بررسی", sum(x["state"] in ("unreachable","redirect_error") for x in checked))
                st.dataframe(link_df, use_container_width=True, hide_index=True)
                st.download_button("دانلود گزارش لینک‌ها", data=link_df.to_csv(index=False).encode("utf-8-sig"),
                                  file_name=f"webscope_links_{last['run_id']}.csv", mime="text/csv")
        else:
            st.caption("لینکی برای بررسی وجود ندارد.")

        st.divider()
        st.markdown("**تحلیل SEO صفحات**")
        seo_rows = []
        for page in last["pages"]:
            if not page.get("error"):
                for check in analyze_seo(page):
                    seo_rows.append({
                        "صفحه": page.get("url", ""), "بررسی": check["check"],
                        "نتیجه": "قبول" if check["passed"] else "نیازمند بررسی",
                        "شدت": check["severity"], "توضیحات": check["details"],
                    })
        if seo_rows:
            seo_df = pd.DataFrame(seo_rows)
            s1, s2, s3 = st.columns(3)
            s1.metric("بررسی‌ها", len(seo_rows))
            s2.metric("قبول", sum(x["نتیجه"] == "قبول" for x in seo_rows))
            s3.metric("نیازمند بررسی", sum(x["نتیجه"] != "قبول" for x in seo_rows))
            st.dataframe(seo_df, use_container_width=True, hide_index=True)
            st.download_button("دانلود گزارش SEO", data=seo_df.to_csv(index=False).encode("utf-8-sig"),
                              file_name=f"webscope_seo_{last['run_id']}.csv", mime="text/csv")
        else:
            st.info("صفحه‌ای برای تحلیل SEO در دسترس نیست.")

        st.divider()
        st.markdown("**هدرهای امنیتی**")
        security_key = f"security_{last['run_id']}"
        if st.button("بررسی هدرهای امنیتی سایت", key=f"security_btn_{last['run_id']}"):
            try:
                st.session_state[security_key] = check_security_headers(last["start_url"])
                st.session_state.pop(f"{security_key}_error", None)
            except Exception as exc:
                st.session_state[f"{security_key}_error"] = str(exc)
        if st.session_state.get(f"{security_key}_error"):
            st.error(st.session_state[f"{security_key}_error"])
        security_result = st.session_state.get(security_key)
        if security_result:
            st.write(f"**HTTP:** {security_result['status_code']} | **URL نهایی:** {security_result['final_url']}")
            sec_df = pd.DataFrame([{
                "هدر": x["header"], "وضعیت": "موجود" if x["present"] else "مفقود",
                "مقدار": x["value"], "کاربرد": x["details"],
            } for x in security_result["headers"]])
            st.dataframe(sec_df, use_container_width=True, hide_index=True)
            st.download_button("دانلود گزارش هدرها", data=sec_df.to_csv(index=False).encode("utf-8-sig"),
                              file_name=f"webscope_security_{last['run_id']}.csv", mime="text/csv")

        st.divider()
        st.markdown("**خروجی JSON**")
        export_payload = {
            "run_id": last["run_id"], "start_url": last["start_url"],
            "pages": last["pages"], "links": last["links"], "errors": last["errors"],
        }
        st.download_button("دانلود JSON کامل", data=json.dumps(export_payload, ensure_ascii=False, indent=2),
                          file_name=f"webscope_run_{last['run_id']}.json", mime="application/json")
