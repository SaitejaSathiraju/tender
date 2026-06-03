"""Generate a self-contained HTML compliance report."""

from datetime import datetime
from collections import defaultdict
from jinja2 import Template

TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Tender Compliance Report</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:'Segoe UI',system-ui,sans-serif;background:#f1f5f9;color:#1e293b;font-size:14px}
.header{background:linear-gradient(135deg,#0f2557,#1d4ed8);color:#fff;padding:2rem 3rem;print-color-adjust:exact;-webkit-print-color-adjust:exact}
.header h1{font-size:1.7rem;font-weight:700;letter-spacing:-.5px}
.header .sub{margin-top:.4rem;opacity:.8;font-size:.85rem}
.container{max-width:1100px;margin:0 auto;padding:2rem 3rem}

/* Summary */
.cards{display:grid;grid-template-columns:repeat(4,1fr);gap:1rem;margin:1.5rem 0}
.card{background:#fff;border-radius:12px;padding:1.25rem 1rem;text-align:center;box-shadow:0 1px 4px rgba(0,0,0,.08)}
.card .num{font-size:2.4rem;font-weight:800;line-height:1}
.card .lbl{font-size:.78rem;color:#64748b;margin-top:.3rem;text-transform:uppercase;letter-spacing:.05em}
.c-total .num{color:#2563eb}.c-met .num{color:#16a34a}
.c-partial .num{color:#d97706}.c-notmet .num{color:#dc2626}

/* Compliance bar */
.bar-wrap{background:#fff;border-radius:12px;padding:1.25rem 1.5rem;margin-bottom:1.5rem;box-shadow:0 1px 4px rgba(0,0,0,.08)}
.bar-label{font-size:.85rem;color:#475569;margin-bottom:.5rem;font-weight:500}
.bar{height:22px;border-radius:999px;overflow:hidden;display:flex;background:#e2e8f0}
.b-met{background:#16a34a}.b-partial{background:#f59e0b}.b-notmet{background:#dc2626}
.legend{display:flex;gap:1.5rem;margin-top:.6rem;flex-wrap:wrap}
.leg{font-size:.78rem;color:#475569;display:flex;align-items:center;gap:.3rem}
.dot{width:9px;height:9px;border-radius:50%;display:inline-block;flex-shrink:0}

/* Sections */
.section-title{font-size:1rem;font-weight:700;color:#1e40af;margin:2rem 0 .75rem;
  padding:.4rem .9rem;background:#eff6ff;border-left:4px solid #2563eb;border-radius:0 6px 6px 0}

/* Criterion cards */
.crit{background:#fff;border-radius:10px;padding:1rem 1.25rem;margin-bottom:.6rem;
  box-shadow:0 1px 3px rgba(0,0,0,.07);border-left:4px solid transparent}
.crit-met{border-left-color:#16a34a}.crit-partial{border-left-color:#f59e0b}.crit-notmet{border-left-color:#dc2626}
.crit-head{display:flex;justify-content:space-between;align-items:flex-start;gap:1rem}
.crit-text{font-size:.88rem;font-weight:500;flex:1;line-height:1.5}
.badges{display:flex;gap:.4rem;flex-shrink:0;align-items:center;flex-wrap:wrap}
.badge{font-size:.7rem;font-weight:700;padding:.2rem .6rem;border-radius:999px;text-transform:uppercase;letter-spacing:.04em;white-space:nowrap}
.badge-met{background:#dcfce7;color:#15803d}.badge-partial{background:#fef3c7;color:#92400e}
.badge-notmet{background:#fee2e2;color:#b91c1c}
.badge-mandatory{background:#dbeafe;color:#1e40af}.badge-preferred{background:#f0fdf4;color:#166534}
.badge-conditional{background:#faf5ff;color:#6b21a8}
.reason{margin-top:.6rem;font-size:.82rem;color:#475569;line-height:1.6}
.evidence{margin-top:.5rem;font-size:.78rem;color:#64748b;background:#f8fafc;
  border-left:3px solid #cbd5e1;padding:.4rem .7rem;border-radius:0 4px 4px 0;font-style:italic;line-height:1.5}
.conf-bar{height:3px;background:#e2e8f0;border-radius:2px;margin-top:.6rem;overflow:hidden}
.conf-fill{height:100%;border-radius:2px}
.conf-h{background:#16a34a}.conf-m{background:#f59e0b}.conf-l{background:#dc2626}

/* Print */
.print-btn{position:fixed;bottom:1.5rem;right:1.5rem;background:#2563eb;color:#fff;border:0;
  padding:.65rem 1.25rem;border-radius:8px;font-size:.85rem;font-weight:600;cursor:pointer;
  box-shadow:0 4px 12px rgba(37,99,235,.35)}
.print-btn:hover{background:#1d4ed8}
@media print{.print-btn{display:none}body{background:#fff}.header{-webkit-print-color-adjust:exact}}
</style>
</head>
<body>
<div class="header">
  <h1>Tender Compliance Report</h1>
  <div class="sub">
    Company: <strong>{{ company_filename }}</strong> &nbsp;|&nbsp;
    Tender: <strong>{{ tender_filename }}</strong> &nbsp;|&nbsp;
    {{ generated_at }}
  </div>
</div>

<div class="container">
  <div class="cards">
    <div class="card c-total"><div class="num">{{ s.total }}</div><div class="lbl">Total Requirements</div></div>
    <div class="card c-met"><div class="num">{{ s.met }}</div><div class="lbl">Met ✓</div></div>
    <div class="card c-partial"><div class="num">{{ s.partial }}</div><div class="lbl">Partial ~</div></div>
    <div class="card c-notmet"><div class="num">{{ s.not_met }}</div><div class="lbl">Not Met ✗</div></div>
  </div>

  <div class="bar-wrap">
    <div class="bar-label">Overall Compliance Score: <strong>{{ s.score }}%</strong></div>
    <div class="bar">
      <div class="b-met" style="width:{{ s.met_pct }}%"></div>
      <div class="b-partial" style="width:{{ s.partial_pct }}%"></div>
      <div class="b-notmet" style="width:{{ s.notmet_pct }}%"></div>
    </div>
    <div class="legend">
      <span class="leg"><span class="dot" style="background:#16a34a"></span>Met ({{ s.met_pct }}%)</span>
      <span class="leg"><span class="dot" style="background:#f59e0b"></span>Partial ({{ s.partial_pct }}%)</span>
      <span class="leg"><span class="dot" style="background:#dc2626"></span>Not Met ({{ s.notmet_pct }}%)</span>
    </div>
  </div>

  {% for section_name, items in sections.items() %}
  <div class="section-title">{{ section_name }}</div>
  {% for item in items %}
  {% set st = item.status | replace("not_met","notmet") %}
  <div class="crit crit-{{ st }}">
    <div class="crit-head">
      <div class="crit-text">{{ item.requirement }}</div>
      <div class="badges">
        <span class="badge badge-{{ item.type }}">{{ item.type }}</span>
        {% if item.status == "met" %}
        <span class="badge badge-met">✓ Met</span>
        {% elif item.status == "partial" %}
        <span class="badge badge-partial">~ Partial</span>
        {% else %}
        <span class="badge badge-notmet">✗ Not Met</span>
        {% endif %}
      </div>
    </div>
    <div class="reason">{{ item.reason }}</div>
    {% if item.evidence %}
    <div class="evidence">"{{ item.evidence[:350] }}"</div>
    {% endif %}
    {% set cc = "conf-h" if item.confidence >= 70 else ("conf-m" if item.confidence >= 40 else "conf-l") %}
    <div class="conf-bar"><div class="conf-fill {{ cc }}" style="width:{{ item.confidence }}%"></div></div>
  </div>
  {% endfor %}
  {% endfor %}
</div>

<button class="print-btn" onclick="window.print()">⬇ Save as PDF</button>
</body>
</html>"""


def generate_report(results: list, company_filename: str, tender_filename: str) -> str:
    total = len(results)
    met = sum(1 for r in results if r.get("status") == "met")
    partial = sum(1 for r in results if r.get("status") == "partial")
    not_met = total - met - partial
    score = round((met + partial * 0.5) / max(total, 1) * 100, 1)

    def pct(n):
        return round(n / max(total, 1) * 100, 1)

    s = {
        "total": total, "met": met, "partial": partial, "not_met": not_met,
        "score": score,
        "met_pct": pct(met), "partial_pct": pct(partial), "notmet_pct": pct(not_met),
    }

    # Sort: not_met first, then partial, then met within each section
    order = {"not_met": 0, "partial": 1, "met": 2}
    sorted_results = sorted(results, key=lambda r: (r.get("section", ""), order.get(r.get("status"), 3)))

    sections = defaultdict(list)
    for item in sorted_results:
        sections[item.get("section", "General Requirements")].append(item)

    return Template(TEMPLATE).render(
        s=s,
        sections=dict(sections),
        company_filename=company_filename,
        tender_filename=tender_filename,
        generated_at=datetime.now().strftime("%Y-%m-%d %H:%M"),
    )
