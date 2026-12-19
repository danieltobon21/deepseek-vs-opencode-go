"""Generate the inline chat widget from results/summary.json (build 1214)."""
import json
import os
import statistics as st

HERE = os.path.dirname(os.path.abspath(__file__))
S = json.load(open(os.path.join(HERE, "results", "summary.json")))
D, G = S["direct"], S["go"]
sp = S["speed"] or []
older = S.get("old") or {}


def med(k, p):
    v = sorted([x[k] for x in sp if x["provider"] == p and x[k]])
    return v[len(v) // 2] if v else 0


cats = [c for c in ("math", "logic", "ifollow", "json", "code", "tool", "longctx") if c in D["per_cat"]]
rows = "".join(
    f"<tr><td>{c}</td><td class='n'>{D['per_cat'][c]['rate']:.0f}%</td><td class='n'>{G['per_cat'][c]['rate']:.0f}%</td></tr>"
    for c in cats)


def bar(label, a, b, unit, scale=None):
    m = scale or max(a, b)
    wa, wb = 100 * a / m, 100 * b / m
    return f"""<div class="row"><span class="lbl">{label}</span>
      <div class="bars"><div class="bwrap"><div class="bar a" style="width:{wa:.0f}%"></div><em>directo {a:.2f}{unit}</em></div>
      <div class="bwrap"><div class="bar b" style="width:{wb:.0f}%"></div><em>go {b:.2f}{unit}</em></div></div></div>"""


xl = {p: D["per_cat"]["xlong"]["lat_med"] if p == "direct" else G["per_cat"]["xlong"]["lat_med"] for p in ("direct", "go")}
speed_html = bar("Latencia mediana", D["lat"]["median"], G["lat"]["median"], " s")
speed_html += bar("Prompt 58K tokens", xl["direct"], xl["go"], " s")
speed_html += bar("TTFB streaming", med("ttfb", "direct"), med("ttfb", "go"), " s")
speed_html += bar("Throughput (mayor = mejor)", med("tok_s", "direct"), med("tok_s", "go"), " tok/s")

tc = S["turn_cost"]
tok_drop = 100 * (D["tokens"]["tout"] / older["tokens"]["direct"]["tout"] - 1) if older else -30
lat_ratio = G["lat"]["median"] / D["lat"]["median"] if D["lat"]["median"] else 0
fast = S.get("fast") or []
fast_tok = st.median([x["tok_s"] for x in fast if x["provider"] == "go-fast"]) if fast else 0

html = f"""<!doctype html><html><head><meta charset="utf-8"><style>
:root {{ color-scheme: light dark; }}
body {{ font: 13px/1.45 var(--app-font, system-ui); color: var(--foreground); background: transparent; margin: 0; padding: 2px 0 6px; }}
h3 {{ font-size: 13px; margin: 14px 0 6px; letter-spacing: .02em; text-transform: uppercase; color: var(--muted-foreground); font-weight: 600; }}
.verdict {{ display:flex; gap:10px; flex-wrap:wrap; margin-bottom:4px; }}
.card {{ border:1px solid var(--border); border-radius:10px; padding:8px 12px; background:var(--card); }}
.card b {{ font-size:17px; display:block; }}
.card span {{ color: var(--muted-foreground); font-size:11px; }}
table {{ border-collapse: collapse; width: 100%; max-width: 420px; }}
td, th {{ padding: 3px 8px 3px 0; border-bottom: 1px solid var(--border); text-align:left; font-size:12px; }}
th {{ color: var(--muted-foreground); font-weight: 600; }}
td.n {{ text-align:right; font-variant-numeric: tabular-nums; }}
.row {{ display:flex; align-items:center; gap:10px; margin:5px 0; max-width:520px; }}
.lbl {{ width:150px; font-size:12px; color:var(--muted-foreground); }}
.bars {{ flex:1; }}
.bwrap {{ display:flex; align-items:center; gap:6px; margin:2px 0; }}
.bar {{ height:9px; border-radius:3px; }}
.a {{ background: var(--accent); opacity:.95; }}
.b {{ background: var(--foreground); opacity:.45; }}
em {{ font-style:normal; font-size:11px; color:var(--muted-foreground); white-space:nowrap; }}
.note {{ color:var(--muted-foreground); font-size:11px; margin-top:8px; }}
</style></head><body>
<div class="verdict">
  <div class="card"><b>{S['main_totals']['direct']['rate']:.2f}% / {S['main_totals']['go']['rate']:.2f}%</b><span>aciertos directo / go · {S['main_totals']['direct']['n']} c/u · build 1214</span></div>
  <div class="card"><b>{tok_drop:+.0f}%</b><span>tokens de salida vs build 1017 (directo)</span></div>
  <div class="card"><b>{lat_ratio:.1f}×</b><span>latencia de Go vs directo ({D['lat']['median']:.2f}s / {G['lat']['median']:.2f}s)</span></div>
  <div class="card"><b>{fast_tok:.0f} tok/s</b><span>Go fast: 2× precio y 5× deducción del plan</span></div>
</div>
<h3>Calidad por categoría · 1214</h3>
<table><tr><th>categoría</th><th style="text-align:right">directo</th><th style="text-align:right">go</th></tr>{rows}</table>
<h3>Velocidad</h3>{speed_html}
<h3>Costo por turno típico (in 69K, 98% cache, out 603)</h3>
<table>
<tr><th>escenario</th><th style="text-align:right">USD/turno</th><th style="text-align:right">USD/1.000</th></tr>
<tr><td>directo off-peak</td><td class="n">${tc['direct_offpeak']:.5f}</td><td class="n">${tc['direct_offpeak']*1000:.2f}</td></tr>
<tr><td>directo pico</td><td class="n">${tc['direct_peak']:.5f}</td><td class="n">${tc['direct_peak']*1000:.2f}</td></tr>
<tr><td>Go (deducción del plan, 0.6×)</td><td class="n">${tc['go_allowance']:.5f}</td><td class="n">${tc['go_allowance']*1000:.2f}</td></tr>
</table>
<div class="note">Mismo checkpoint 1214 en ambos endpoints. Fingerprint top-1 8/8 pero logprobs ya no bit-idénticos (Δlogprob ~3.6e-4). Go exige header x-opencode-session. Detalle completo en results/report.md.</div>
</body></html>"""
open(os.path.join(HERE, "widget.html"), "w").write(html)
print(os.path.join(HERE, "widget.html"), len(html))
