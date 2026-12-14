"""ظاهر WebScope: استایل و اجزای HTML. همه متن‌های بیرونی escape می‌شوند."""
from html import escape

import streamlit as st

CSS = """
<style>
:root{--ink:#121C3A;--deep:#111C4E;--blue:#2B45D4;--line:#DCE1EE;--muted:#5D6785;
      --good:#0B8F6F;--warn:#B56A00;--bad:#C4314F}
[data-testid="stMainBlockContainer"]{direction:rtl;max-width:1080px;padding-top:2.2rem;padding-bottom:4rem}
[data-testid="stHeader"]{background:transparent}
[data-testid="stMainBlockContainer"] :is(p,li,h1,h2,h3,h4,label){text-align:right}
/* جدول‌ها، اسلایدرها و ورودی آدرس چپ‌به‌راست می‌مانند */
[data-testid="stDataFrame"],[data-testid="stSlider"],[data-testid="stCode"],[data-testid="stButtonGroup"]{direction:ltr}
[data-testid="stButtonGroup"]>div{justify-content:flex-end;margin-left:auto}
.st-key-view{align-items:flex-end}
[data-testid="stSlider"] label{direction:rtl;width:100%}
.st-key-url input{direction:ltr;text-align:left;font-size:1.05rem}

/* پنل فرمان: حلقه‌های دوربین، امضای بصری برنامه */
.st-key-command{background:
  repeating-radial-gradient(circle at 8% 0%,transparent 0 46px,rgba(150,170,255,.13) 46px 47px),
  var(--deep);border-radius:24px;padding:34px 36px 26px}
.st-key-command :is(p,label,h1,summary,span){color:#fff}
.st-key-command [data-testid="stForm"]{border:0;padding:0}
.st-key-command [data-testid="stExpander"] details{border-color:rgba(255,255,255,.2)}
.st-key-command [data-testid="stExpander"] summary:hover span{color:#B9C5FF}
.st-key-command input{color:var(--ink)}
.st-key-command [data-testid="stBaseButton-primaryFormSubmit"]{background:#fff;border-color:#fff;min-height:2.9rem}
.st-key-command [data-testid="stBaseButton-primaryFormSubmit"] p{color:var(--deep);font-weight:800}
.st-key-command [data-testid="stSlider"] [data-testid="stSliderThumbValue"]{color:#fff}
.ws-title{font-size:2.5rem;font-weight:900;line-height:1.3;color:#fff}
.ws-sub{color:#C5CEF5;margin:.2rem 0 1rem;line-height:1.9}

/* نوار آمار: یک سطح با جداکننده، نه چند کارت */
.ws-stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:1px;
  background:var(--line);border:1px solid var(--line);border-radius:16px;overflow:hidden;direction:rtl}
.ws-stats>div{background:#fff;padding:14px 18px}
.ws-stats b{display:block;font-size:1.65rem;font-weight:850;color:var(--ink);line-height:1.5}
.ws-stats span{color:var(--muted);font-size:.85rem}
.ws-good b{color:var(--good)!important}.ws-warn b{color:var(--warn)!important}.ws-bad b{color:var(--bad)!important}

.ws-head{direction:rtl;display:flex;flex-wrap:wrap;align-items:center;gap:10px 16px;margin-top:.6rem}
.ws-head h2{margin:0;padding:0;font-size:1.45rem;direction:ltr;word-break:break-all;color:var(--ink)}
.ws-badge{font-size:.8rem;font-weight:700;padding:3px 12px;border-radius:99px;background:#EAEDF6;color:var(--muted)}
.ws-badge.ws-good{background:#E0F4EE;color:var(--good)}
.ws-badge.ws-warn{background:#FCF0DC;color:var(--warn)}
.ws-badge.ws-bad{background:#FBE5EA;color:var(--bad)}

/* نقشه عمق سایت */
.ws-map{direction:rtl;background:#fff;border:1px solid var(--line);border-radius:16px;padding:8px 18px}
.ws-level{display:flex;gap:14px;align-items:flex-start;padding:10px 0}
.ws-level+.ws-level{border-top:1px solid var(--line)}
.ws-level>span{width:92px;flex:none;color:var(--muted);font-size:.85rem;line-height:22px}
.ws-cells{display:flex;flex-wrap:wrap;gap:6px}
.ws-cells a{width:22px;height:22px;border-radius:6px;background:var(--good);display:block}
.ws-cells a.ws-err{background:var(--bad);border-radius:50%}
.ws-cells a:hover,.ws-cells a:focus-visible{outline:3px solid var(--blue);outline-offset:1px}

.ws-rows{direction:rtl;background:#fff;border:1px solid var(--line);border-radius:16px;padding:4px 18px}
.ws-row{padding:12px 0;display:grid;grid-template-columns:190px 80px 1fr;gap:6px 14px;align-items:start}
.ws-row+.ws-row{border-top:1px solid var(--line)}
.ws-row strong{direction:ltr;text-align:right}
.ws-row code{direction:ltr;text-align:left;unicode-bidi:isolate;display:block;word-break:break-all;
  background:none;color:var(--muted);font-size:.8rem;padding:0}
.ws-row .ws-badge{justify-self:start}.ws-row small{display:block;color:var(--muted)}
.ws-empty{direction:rtl;text-align:center;border:1.5px dashed #C3CADF;border-radius:18px;padding:38px 20px;color:var(--muted)}
.ws-empty strong{display:block;color:var(--ink);font-size:1.15rem;margin-bottom:4px}

@media (max-width:640px){
  .st-key-command{padding:24px 18px}
  .ws-title{font-size:1.9rem}
  .ws-row{grid-template-columns:1fr auto}.ws-row>div{grid-column:1/-1}
  .ws-level{flex-direction:column;gap:4px}
}
</style>
"""


def inject_css():
    st.html(CSS)


def hero():
    st.html('<div class="ws-title">WebScope</div>'
            '<div class="ws-sub">آدرس یک سایت را بدهید تا صفحه‌ها، لینک‌های خراب، وضعیت سئو و امنیت آن را ببینید.</div>')


def stats(items):
    """items: (برچسب، مقدار، tone) و tone یکی از '' / good / warn / bad."""
    cells = "".join(f'<div class="ws-{tone}"><b>{escape(str(value))}</b><span>{escape(label)}</span></div>'
                    for label, value, tone in items)
    st.html(f'<div class="ws-stats">{cells}</div>')


def run_header(url, label, tone):
    st.html(f'<div class="ws-head"><h2>{escape(url)}</h2><span class="ws-badge ws-{tone}">{escape(label)}</span></div>')


def depth_map(pages):
    levels = {}
    for page in pages:
        levels.setdefault(page["depth"], []).append(page)
    rows = []
    for depth in sorted(levels):
        cells = []
        for page in levels[depth]:
            error = page.get("error")
            tip = f'{page.get("title") or page["url"]} — {error or "سالم"}'
            cells.append(f'<a class="{"ws-err" if error else ""}" href="{escape(page["url"], quote=True)}" '
                         f'target="_blank" rel="noopener noreferrer" title="{escape(tip, quote=True)}" '
                         f'aria-label="{escape(tip, quote=True)}"></a>')
        name = "صفحه شروع" if depth == 0 else f"{depth} کلیک"
        rows.append(f'<div class="ws-level"><span>{name}</span><div class="ws-cells">{"".join(cells)}</div></div>')
    st.html(f'<div class="ws-map">{"".join(rows)}</div>')


def header_rows(results):
    labels = {"good": ("خوب", "good"), "weak": ("ضعیف", "warn"), "missing": ("ندارد", "bad")}
    rows = []
    for item in results:
        text, tone = labels[item["state"]]
        good = item["state"] == "good"
        prefix = "" if good else "<small>پیشنهاد</small>"
        detail = item["value"] if good else item["advice"]
        rows.append(f'<div class="ws-row"><strong>{escape(item["header"])}</strong>'
                    f'<span class="ws-badge ws-{tone}">{text}</span><div>{prefix}<code dir="ltr">{escape(detail)}</code></div></div>')
    st.html(f'<div class="ws-rows">{"".join(rows)}</div>')


def empty(title, hint):
    st.html(f'<div class="ws-empty"><strong>{escape(title)}</strong>{escape(hint)}</div>')
