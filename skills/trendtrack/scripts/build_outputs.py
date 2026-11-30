#!/usr/bin/env python3
"""Build gallery.html and media_index.xlsx from <out>/air_records/*.json.

Usage: python3 build_outputs.py <out_dir>
"""
import html
import json
import sys
from collections import Counter
from pathlib import Path


def load_records(out: Path):
    recs, bad = [], []
    for p in sorted((out / "air_records").glob("*.json")):
        try:
            recs.append(json.loads(p.read_text(encoding="utf-8")))
        except Exception as e:  # keep going; report at the end
            bad.append(f"{p.name}: {e}")
    return recs, bad


def g(d, *path, default=None):
    for k in path:
        if not isinstance(d, dict):
            return default
        d = d.get(k)
        if d is None:
            return default
    return d


def row(r):
    s, i, m = r.get("source", {}), r.get("intelligence", {}), g(r, "source", "metrics", default={}) or {}
    v = r.get("visual") or {}
    errs = g(r, "extraction_meta", "soft_errors", default=[]) or []
    return {
        "ad_id": s.get("ad_id"),
        "platform": s.get("platform"),
        "brand": g(s, "brand", "name") or g(s, "brand", "domain"),
        "status": s.get("status"),
        "media_type": s.get("media_type"),
        "format": v.get("format") if v else ("video" if r.get("video_storyboard") else None),
        "creative_locus": i.get("creative_locus"),
        "hook": i.get("hook"),
        "hook_source": i.get("hook_source"),
        "hook_pattern": i.get("hook_pattern"),
        "angle": i.get("angle"),
        "awareness_stage": i.get("awareness_stage"),
        "voice": g(i, "persona", "voice"),
        "proof_types": ", ".join(sorted({p.get("type", "") for p in i.get("proof_elements") or []})),
        "claims": " | ".join(i.get("claims") or []),
        "offer": i.get("offer"),
        "template_leak": bool(i.get("is_dynamic_template_leak")),
        "reach": m.get("reach"),
        "reach_delta_7d": m.get("reach_delta_7d"),
        "est_spend_usd": m.get("est_spend_usd"),
        "days_running": m.get("days_running"),
        "current_rank": m.get("current_rank"),
        "rank_delta": m.get("rank_delta"),
        "duplicates": s.get("duplicate_count"),
        "scaling_verdict": m.get("scaling_verdict"),
        "duration_sec": s.get("video_duration_sec_actual"),
        "first_seen": s.get("first_seen"),
        "landing_page": s.get("landing_page_url"),
        "media_url": s.get("media_url") or s.get("thumbnail_url"),
        "ad_library_url": s.get("ad_library_url"),
        "extraction_status": "error" if errs else "ok",
    }


# ---------------------------------------------------------------- gallery
def build_gallery(out: Path, recs):
    cards = []
    for r in recs:
        x = row(r)
        thumb = g(r, "source", "thumbnail_url") or ""
        local = next((p for p in g(r, "source", "media_paths", default=[]) or []
                      if p.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".gif"))), None)
        img = local or thumb or (x["media_url"] if x["media_type"] == "image" else "")
        search_blob = " ".join(str(v) for v in (x["hook"], x["angle"], x["claims"], g(r, "intelligence", "persona", "audience"),
                                               x["brand"], x["proof_types"], g(r, "copy", "primary_text")) if v)
        data_attrs = {
            "locus": x["creative_locus"] or "", "angle": x["angle"] or "", "platform": x["platform"] or "",
            "reach": x["reach"] or 0, "spend": x["est_spend_usd"] or 0, "days": x["days_running"] or 0,
            "rank": x["rank_delta"] or 0, "search": search_blob.lower(),
        }
        attrs = " ".join(f'data-{k}="{html.escape(str(v))}"' for k, v in data_attrs.items())
        metrics = " · ".join(f"{k} {v:,}" if isinstance(v, (int, float)) else f"{k} {v}"
                             for k, v in (("reach", x["reach"]), ("Δ7d", x["reach_delta_7d"]), ("est $", x["est_spend_usd"]),
                                          ("days", x["days_running"]), ("rank", x["current_rank"]), ("dupes", x["duplicates"]))
                             if v is not None)
        links = " ".join(f'<a href="{html.escape(u)}" target="_blank" rel="noopener">{t}</a>'
                         for t, u in (("media", x["media_url"]), ("library", x["ad_library_url"]), ("landing", x["landing_page"])) if u)
        cards.append(f"""
<article class="card" {attrs}>
  <div class="thumb">{f'<img loading="lazy" src="{html.escape(img)}" alt="">' if img else '<div class="noimg">no preview</div>'}</div>
  <div class="body">
    <div class="tags"><span class="tag locus-{html.escape(x['creative_locus'] or 'na')}">{html.escape(x['creative_locus'] or '—')}</span>
      <span class="tag">{html.escape(x['platform'] or '')}</span><span class="tag">{html.escape(x['hook_pattern'] or '')}</span>
      {'<span class="tag warn">template leak</span>' if x['template_leak'] else ''}</div>
    <h3>“{html.escape(x['hook'] or '')}”</h3>
    <p class="angle">{html.escape(x['angle'] or '')}</p>
    <p class="metrics">{html.escape(metrics)}</p>
    <p class="links">{links}</p>
    <details><summary>Full AIR</summary><pre>{html.escape(json.dumps(r, indent=2, ensure_ascii=False))}</pre></details>
  </div>
</article>""")

    loci = sorted({row(r)["creative_locus"] for r in recs if row(r)["creative_locus"]})
    angles = Counter(row(r)["angle"] for r in recs if row(r)["angle"])
    brand = next((row(r)["brand"] for r in recs if row(r)["brand"]), "ads")
    opt = lambda vals: "".join(f'<option value="{html.escape(v)}">{html.escape(v)}</option>' for v in vals)
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(brand)} — AIR gallery</title>
<style>
:root{{--bg:#f7f7f8;--card:#fff;--ink:#16161a;--mute:#6b6b76;--line:#e4e4ea;--acc:#3b5bdb;--warn:#c92a2a}}
@media (prefers-color-scheme:dark){{:root{{--bg:#111114;--card:#1b1b20;--ink:#ececf1;--mute:#9a9aa6;--line:#2c2c34;--acc:#748ffc;--warn:#ff8787}}}}
*{{box-sizing:border-box}}body{{margin:0;font:14px/1.45 system-ui,sans-serif;background:var(--bg);color:var(--ink)}}
header{{position:sticky;top:0;z-index:2;background:var(--bg);padding:16px;border-bottom:1px solid var(--line);display:flex;flex-wrap:wrap;gap:8px;align-items:center}}
header h1{{font-size:18px;margin:0 12px 0 0}}input,select{{padding:7px 9px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--ink)}}
input{{flex:1;min-width:180px}}#count{{color:var(--mute)}}
main{{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:16px;padding:16px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:12px;overflow:hidden;display:flex;flex-direction:column}}
.thumb{{aspect-ratio:4/5;background:var(--line);display:flex;align-items:center;justify-content:center}}.thumb img{{width:100%;height:100%;object-fit:cover}}
.noimg{{color:var(--mute)}}.body{{padding:12px}}h3{{font-size:15px;margin:8px 0}}.angle{{color:var(--mute);margin:0 0 6px}}
.metrics{{font-variant-numeric:tabular-nums;font-size:12px;color:var(--mute);margin:0 0 6px}}.links a{{margin-right:10px;color:var(--acc)}}
.tags{{display:flex;flex-wrap:wrap;gap:4px}}.tag{{font-size:11px;padding:2px 7px;border-radius:99px;border:1px solid var(--line)}}.warn{{color:var(--warn);border-color:var(--warn)}}
pre{{white-space:pre-wrap;font-size:11px;max-height:400px;overflow:auto}}summary{{cursor:pointer;color:var(--acc);margin-top:6px}}
</style></head><body>
<header><h1>{html.escape(brand)} · {len(recs)} ads</h1>
<input id="q" placeholder="Search hooks, claims, persona…">
<select id="locus"><option value="">All loci</option>{opt(loci)}</select>
<select id="angle"><option value="">All angles</option>{opt([a for a, _ in angles.most_common()])}</select>
<select id="sort"><option value="reach">Sort: reach</option><option value="spend">est. spend</option><option value="days">days running</option><option value="rank">rank Δ</option></select>
<span id="count"></span></header>
<main id="grid">{''.join(cards)}</main>
<script>
const grid=document.getElementById('grid'),cards=[...grid.children],q=document.getElementById('q'),lo=document.getElementById('locus'),an=document.getElementById('angle'),so=document.getElementById('sort'),ct=document.getElementById('count');
function apply(){{const t=q.value.toLowerCase().trim();let n=0;
cards.sort((a,b)=>(+b.dataset[so.value])-(+a.dataset[so.value])).forEach(c=>{{const ok=(!t||c.dataset.search.includes(t))&&(!lo.value||c.dataset.locus===lo.value)&&(!an.value||c.dataset.angle===an.value);c.style.display=ok?'':'none';if(ok)n++;grid.appendChild(c)}});ct.textContent=n+' shown'}}
[q,lo,an,so].forEach(e=>e.addEventListener('input',apply));apply();
</script></body></html>"""
    (out / "gallery.html").write_text(page, encoding="utf-8")


# ---------------------------------------------------------------- excel
def build_xlsx(out: Path, recs):
    try:
        from openpyxl import Workbook
        from openpyxl.formatting.rule import ColorScaleRule
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter
    except ImportError:
        print("openpyxl is not installed: run `pip install openpyxl` and re-run. gallery.html was still built.")
        return False

    rows = [row(r) for r in recs]
    cols = list(rows[0].keys()) if rows else list(row({}).keys())
    wb = Workbook()
    ws = wb.active
    ws.title = "Ads"
    ws.append(cols)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="343A40")
    for x in rows:
        ws.append([x[c] for c in cols])
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = ws.dimensions

    locus_fill = {"image_first": "D0EBFF", "copy_first": "FFF3BF", "hybrid": "E5DBFF", "video_first": "D3F9D8"}
    status_fill = {"ok": "D3F9D8", "error": "FFE3E3"}
    ci = {c: i + 1 for i, c in enumerate(cols)}
    for r_i in range(2, len(rows) + 2):
        lv = ws.cell(r_i, ci["creative_locus"]).value
        if lv in locus_fill:
            ws.cell(r_i, ci["creative_locus"]).fill = PatternFill("solid", fgColor=locus_fill[lv])
        sv = ws.cell(r_i, ci["extraction_status"]).value
        if sv in status_fill:
            ws.cell(r_i, ci["extraction_status"]).fill = PatternFill("solid", fgColor=status_fill[sv])
        if ws.cell(r_i, ci["template_leak"]).value:
            ws.cell(r_i, ci["template_leak"]).fill = PatternFill("solid", fgColor="FFE3E3")
        for k in ("media_url", "ad_library_url", "landing_page"):
            cell = ws.cell(r_i, ci[k])
            if cell.value:
                cell.hyperlink = cell.value
                cell.font = Font(color="1C7ED6", underline="single")
    if rows:
        last = len(rows) + 1
        for k in ("reach", "reach_delta_7d", "est_spend_usd", "days_running", "rank_delta"):
            L = get_column_letter(ci[k])
            ws.conditional_formatting.add(f"{L}2:{L}{last}", ColorScaleRule(
                start_type="min", start_color="FFFFFF", mid_type="percentile", mid_value=50,
                mid_color="FFE066", end_type="max", end_color="51CF66"))
    widths = {"hook": 60, "angle": 40, "claims": 60, "proof_types": 30, "landing_page": 40, "media_url": 30, "ad_library_url": 30}
    for c, i in ci.items():
        ws.column_dimensions[get_column_letter(i)].width = widths.get(c, 14)
        if c in ("hook", "angle", "claims"):
            for r_i in range(2, len(rows) + 2):
                ws.cell(r_i, i).alignment = Alignment(wrap_text=True, vertical="top")

    sm = wb.create_sheet("Summary")
    sm["A1"] = f"{len(rows)} ads"
    sm["A1"].font = Font(bold=True, size=13)
    r_i = 3
    for title, key in (("Angle", "angle"), ("Awareness stage", "awareness_stage"), ("Format", "format"),
                       ("Voice", "voice"), ("Hook pattern", "hook_pattern"), ("Creative locus", "creative_locus"),
                       ("Platform", "platform")):
        sm.cell(r_i, 1, title).font = Font(bold=True)
        sm.cell(r_i, 2, "count").font = Font(bold=True)
        sm.cell(r_i, 3, "share").font = Font(bold=True)
        r_i += 1
        cnt = Counter(x[key] or "—" for x in rows)
        for val, n in cnt.most_common():
            sm.cell(r_i, 1, val)
            sm.cell(r_i, 2, n)
            sm.cell(r_i, 3, round(n / len(rows), 3) if rows else 0).number_format = "0%"
            r_i += 1
        r_i += 1
    proof = Counter(p for x in rows for p in (x["proof_types"] or "").split(", ") if p)
    sm.cell(r_i, 1, "Proof type").font = Font(bold=True)
    sm.cell(r_i, 2, "ads using it").font = Font(bold=True)
    r_i += 1
    for val, n in proof.most_common():
        sm.cell(r_i, 1, val)
        sm.cell(r_i, 2, n)
        r_i += 1
    sm.column_dimensions["A"].width = 45
    wb.save(out / "media_index.xlsx")
    return True


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    out = Path(sys.argv[1]).expanduser().resolve()
    if not (out / "air_records").is_dir():
        sys.exit(f"No air_records/ folder in {out}")
    recs, bad = load_records(out)
    if not recs:
        sys.exit("No valid AIR records found.")
    build_gallery(out, recs)
    xlsx = build_xlsx(out, recs)
    print(f"gallery.html  -> {out / 'gallery.html'}")
    if xlsx:
        print(f"media_index.xlsx -> {out / 'media_index.xlsx'}")
    print(f"{len(recs)} records")
    if bad:
        print("Unreadable records:\n  " + "\n  ".join(bad))


if __name__ == "__main__":
    main()
