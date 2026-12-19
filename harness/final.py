"""Final analysis v2: DeepSeek directo vs OpenCode Go — build 1214 (dic-2026)
Compara además contra el build 1017 medido el 2-nov-2026 (misma suite, mismo seed).
Genera results/report.md + results/summary.json.
"""
import glob
import json
import math
import os
import statistics as st
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "results")
OLD_SUMMARY = os.environ.get("PREV_SUMMARY", os.path.join(os.path.dirname(HERE), "ds-go-vs-direct-20261102", "results", "summary.json"))

P_OFF = dict(miss=0.15, hit=0.003, out=0.60)   # DeepSeek direct off-peak, USD per 1M
PEAK_MULT = 2.0                                 # DeepSeek peak = 2x off-peak
GO_ALLOW_FRACTION = 0.6                         # observed allowance / list_cost
PLAN_USD = 10.0                                 # Go plan price per month
VERSION = "DeepSeek-V4.1-Flash-1214 (publicado 14-dic-2026)"


def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def load():
    rows = []
    for path in sorted(glob.glob(os.path.join(RES, "main_r*.jsonl"))) + \
            [os.path.join(RES, f) for f in ("xlong.jsonl", "tool20.jsonl")]:
        if not os.path.exists(path):
            continue
        tag = os.path.basename(path).replace(".jsonl", "")
        for line in open(path):
            r = json.loads(line)
            r["source"] = tag
            rows.append(r)
    return rows


def pct(k, n):
    return 100.0 * k / n if n else 0.0


def fmt_ci(k, n):
    lo, hi = wilson(k, n)
    return f"{pct(k,n):.1f}% [{100*lo:.1f}–{100*hi:.1f}]"


def main():
    rows = load()
    provs = ["direct", "go"]
    cats = ["math", "logic", "ifollow", "json", "code", "tool", "longctx", "xlong", "tool20"]
    cats = [c for c in cats if any(r["cat"] == c for r in rows)]
    S = {"calls": len(rows), "version": VERSION}

    for p in provs:
        rs = [r for r in rows if r["provider"] == p]
        S[p] = dict(n=len(rs), ok=sum(r["passed"] for r in rs), errors=sum(1 for r in rs if not r["ok"]))
        S[p]["per_cat"] = {}
        for c in cats:
            cs = [r for r in rs if r["cat"] == c]
            k = sum(r["passed"] for r in cs)
            S[p]["per_cat"][c] = dict(n=len(cs), ok=k, rate=pct(k, len(cs)), ci=[100 * x for x in wilson(k, len(cs))],
                                      lat_med=st.median([r["latency"] for r in cs]) if cs else 0,
                                      tout=sum(r["tokens_out"] for r in cs))
        lats = [r["latency"] for r in rs]
        S[p]["lat"] = dict(median=st.median(lats), p90=sorted(lats)[int(0.9 * (len(lats) - 1))],
                           mean=st.mean(lats))
        S[p]["tokens"] = dict(tin=sum(r["tokens_in"] for r in rs), tout=sum(r["tokens_out"] for r in rs),
                              rt=sum(r["reasoning_tokens"] or 0 for r in rs))
        cost = sum((max(r["tokens_in"] - (r["cache_hit"] or 0), 0) * P_OFF["miss"]
                    + (r["cache_hit"] or 0) * P_OFF["hit"] + r["tokens_out"] * P_OFF["out"]) / 1e6 for r in rs)
        S[p]["cost_list_offpeak"] = cost
        S[p]["cost_list_peak"] = cost * PEAK_MULT
        S[p]["cost_go_allowance"] = cost * GO_ALLOW_FRACTION if p == "go" else None
        per = defaultdict(set)
        for r in rs:
            if r["source"].startswith("main_r"):
                per[r["task"]].add((r["content"] or "").strip())
        multi = {t: v for t, v in per.items() if len(v) > 1}
        S[p]["determinism"] = dict(tasks=len(per), tasks_with_varied_output=len(multi),
                                   varied_pct=pct(len(multi), len(per)))
        S[p]["finish"] = dict(Counter(r.get("finish") for r in rows
                                      if r["provider"] == p and r["source"].startswith("main_r")))

    S["speed"] = json.load(open(os.path.join(RES, "speed.json"))) if os.path.exists(os.path.join(RES, "speed.json")) else None
    S["fast"] = json.load(open(os.path.join(RES, "fast.json"))) if os.path.exists(os.path.join(RES, "fast.json")) else None
    S["fingerprint"] = json.load(open(os.path.join(RES, "fingerprint.json"))) if os.path.exists(os.path.join(RES, "fingerprint.json")) else None
    ep = os.path.join(RES, "effort.jsonl")
    S["effort"] = [json.loads(l) for l in open(ep)] if os.path.exists(ep) else None

    old = json.load(open(OLD_SUMMARY)) if os.path.exists(OLD_SUMMARY) else None
    S["old"] = None
    if old:
        S["old"] = dict(main_totals=old.get("main_totals"),
                        per_cat={p: {c: dict(n=v["n"], ok=v["ok"], rate=v["rate"])
                                     for c, v in old[p]["per_cat"].items()} for p in provs},
                        lat={p: old[p]["lat"] for p in provs},
                        tokens={p: old[p]["tokens"] for p in provs})

    turn = dict(tin=69356, cached=67712, tout=603)
    def turn_cost(tin, cached, tout, mult=1.0):
        return ((tin - cached) * P_OFF["miss"] + cached * P_OFF["hit"] + tout * P_OFF["out"]) / 1e6 * mult
    S["turn_cost"] = dict(
        profile=turn,
        direct_offpeak=turn_cost(**turn),
        direct_peak=turn_cost(**turn, mult=PEAK_MULT),
        go_list=turn_cost(**turn),
        go_allowance=turn_cost(**turn) * GO_ALLOW_FRACTION,
    )
    S["break_even_turns"] = PLAN_USD / S["turn_cost"]["direct_offpeak"]
    S["plan_coverage_turns"] = 60.0 / S["turn_cost"]["go_list"]
    mains = {p: [r for r in rows if r["provider"] == p and r["source"].startswith("main_r")] for p in provs}
    S["main_totals"] = {p: dict(n=len(v), ok=sum(r["passed"] for r in v),
                                rate=pct(sum(r["passed"] for r in v), len(v))) for p, v in mains.items()}
    json.dump(S, open(os.path.join(RES, "summary.json"), "w"), indent=2, default=str)

    # ---------------- report
    d, g = S["direct"], S["go"]
    mt = S["main_totals"]
    L = []
    L.append("# DeepSeek directo vs OpenCode Go — build 1214 (dic-2026)\n")
    L.append(f"Versión evaluada: **{VERSION}**, el mismo checkpoint en los dos endpoints.  ")
    L.append("Endpoint A: `https://api.deepseek.com/v1` modelo `deepseek-flash` (precio off-peak "
             f"${P_OFF['miss']:.2f}/${P_OFF['out']:.2f} por 1M).  ")
    L.append("Endpoint B: `https://opencode.ai/zen/go/v1` modelo `deepseek-v4.1-flash`, `canonical_id` "
             "`deepseek/deepseek-v4.1-flash-1214`, mismos parámetros.\n")
    L.append(f"**{S['calls']} llamadas** de suite (72 tareas × 8 reps × 2 endpoints + sondas xlong/tool20), "
             "temperatura 0, mismos prompts, seed y max_tokens del benchmark original (2-nov-2026) para que "
             "la comparación con el build anterior sea pareada.\n")

    L.append("## Veredicto\n")
    L.append(f"- **Calidad: sin diferencia medible, y ahora ambos rozan el techo.** suite principal: "
             f"directo **{mt['direct']['rate']:.2f}%** ({mt['direct']['ok']}/{mt['direct']['n']}) vs Go "
             f"**{mt['go']['rate']:.2f}%** ({mt['go']['ok']}/{mt['go']['n']}) — Δ "
             f"{mt['go']['rate']-mt['direct']['rate']:+.2f} pts, IC 95% se solapan.")
    if old:
        om = old["main_totals"]
        L.append(f"- **Mejora del build 1214 vs 1017 (misma suite):** directo "
                 f"{om['direct']['rate']:.2f}% → {mt['direct']['rate']:.2f}% "
                 f"({mt['direct']['rate']-om['direct']['rate']:+.2f} pts); Go "
                 f"{om['go']['rate']:.2f}% → {mt['go']['rate']:.2f}% "
                 f"({mt['go']['rate']-om['go']['rate']:+.2f} pts). La ganancia es chica en aciertos porque "
                 "el set ya estaba cerca del techo, pero el build nuevo es **~30% más corto en tokens de salida** "
                 "(y de razonamiento) para el mismo resultado.")
    okfp = [x for x in (S["fingerprint"] or []) if x.get("same_top1") is not None]
    if okfp:
        same = sum(1 for x in okfp if x["same_top1"])
        med_d = st.median([x["d_logprob"] for x in okfp])
        L.append(f"- **Fingerprint: mismo modelo, pero el relay ya no es bit-idéntico.** mismo token top-1 en "
                 f"{same}/{len(okfp)} prompts, pero Δlogprob mediano {med_d:.1e} (antes ~1e-5) y top-5 overlap "
                 f"{st.median([x['top5_overlap'] for x in okfp]):.0f}/5. Mismos pesos probables; la diferencia "
                 "apunta a otro backend/cuantización (el 1214 se entrenó en NVIDIA + Ascend).")
    L.append(f"- **Velocidad: Go sigue siendo más lento.** latencia mediana {g['lat']['median']:.2f}s vs "
             f"{d['lat']['median']:.2f}s (~{100*(g['lat']['median']/d['lat']['median']-1):.0f}% más); "
             f"streaming {st.median([x['total'] for x in (S['speed'] or []) if x['provider']=='direct']):.2f}s vs "
             f"{st.median([x['total'] for x in (S['speed'] or []) if x['provider']=='go']):.2f}s; "
             f"prompt de 58K: {st.median([r['latency'] for r in rows if r['provider']=='direct' and r['cat']=='xlong']):.1f}s vs "
             f"{st.median([r['latency'] for r in rows if r['provider']=='go' and r['cat']=='xlong']):.1f}s.")
    if S.get("fast"):
        fr = {p: [x for x in S["fast"] if x["provider"] == p] for p in ("direct", "go", "go-fast")}
        if fr["go-fast"]:
            L.append(f"- **Go ahora vende `deepseek-v4.1-flash-fast`:** mismo 1214, precio lista 2× "
                     f"($0.30/$1.20) y en la práctica sí va rápido (throughput ~"
                     f"{st.median([x['tok_s'] for x in fr['go-fast']]):.0f} tok/s vs "
                     f"{st.median([x['tok_s'] for x in fr['go']]):.0f} tok/s del Go normal). Pero la deducción "
                     "contra el plan que reporta el relay fue **3× el list_cost** (vs 0.6× del Go normal): "
                     "consume el plan 5× más rápido por token listado. Solo tiene sentido si la latencia es crítica.")
    L.append("- **Costo: precios sin cambio.** Go sigue con $0.15/$0.60 listado (igual al off-peak de directo) "
             "pero con suscripción fija de $10/mes; directo en pico cuesta 2×.\n")

    L.append("## Calidad por categoría (build 1214)\n")
    L.append("| Categoría | directo | opencode-go | Δ |")
    L.append("|---|---|---|---|")
    for c in cats:
        a, b = d["per_cat"][c], g["per_cat"][c]
        L.append(f"| {c} | {fmt_ci(a['ok'],a['n'])} | {fmt_ci(b['ok'],b['n'])} | {b['rate']-a['rate']:+.1f} pts |")
    mk = {p: sum(r["passed"] for r in mains[p]) for p in provs}
    mn = {p: len(mains[p]) for p in provs}
    L.append(f"| **Total (suite principal, 8×72)** | **{fmt_ci(mk['direct'],mn['direct'])}** | "
             f"**{fmt_ci(mk['go'],mn['go'])}** | **{pct(mk['go'],mn['go'])-pct(mk['direct'],mn['direct']):+.2f} pts** |")
    L.append(f"| **Total (todo, incl. sondas)** | **{fmt_ci(d['ok'],d['n'])}** | **{fmt_ci(g['ok'],g['n'])}** | "
             f"**{pct(g['ok'],g['n'])-pct(d['ok'],d['n']):+.2f} pts** |")
    L.append("")
    L.append("`xlong` (prompt de 58K tokens) y `tool20` (20 herramientas) son sondas de 6 casos por lado: "
             "sirven de señal, no de medición con intervalo estrecho.\n")

    if old:
        L.append("## Build 1214 vs build 1017 (mismas 72 tareas, mismo seed)\n")
        L.append("| Categoría | directo 1017 | directo 1214 | Go 1017 | Go 1214 |")
        L.append("|---|---|---|---|---|")
        for c in [x for x in ("math", "logic", "ifollow", "json", "code", "tool", "longctx") if x in old["direct"]["per_cat"]]:
            oa, ob = old["direct"]["per_cat"][c], old["go"]["per_cat"][c]
            na, nb = d["per_cat"][c], g["per_cat"][c]
            L.append(f"| {c} | {oa['rate']:.1f}% ({oa['ok']}/{oa['n']}) | {na['rate']:.1f}% ({na['ok']}/{na['n']}) | "
                     f"{ob['rate']:.1f}% ({ob['ok']}/{ob['n']}) | {nb['rate']:.1f}% ({nb['ok']}/{nb['n']}) |")
        om = old["main_totals"]
        L.append(f"| **Total** | **{om['direct']['rate']:.2f}%** | **{mt['direct']['rate']:.2f}%** | "
                 f"**{om['go']['rate']:.2f}%** | **{mt['go']['rate']:.2f}%** |")
        L.append("")
        L.append(f"Tokens de salida por endpoint en toda la suite (588 llamadas: 576 principales + sondas): directo "
                 f"{old['direct']['tokens']['tout']:,} → {d['tokens']['tout']:,} "
                 f"({100*(d['tokens']['tout']/old['direct']['tokens']['tout']-1):+.0f}%), Go "
                 f"{old['go']['tokens']['tout']:,} → {g['tokens']['tout']:,} "
                 f"({100*(g['tokens']['tout']/old['go']['tokens']['tout']-1):+.0f}%). "
                 f"Latencia mediana: directo {old['direct']['lat']['median']:.2f}s → {d['lat']['median']:.2f}s; "
                 f"Go {old['go']['lat']['median']:.2f}s → {g['lat']['median']:.2f}s. "
                 "Ojo: la latencia entre corridas puede variar por hora/carga de la red; la comparación directo-vs-Go "
                 "dentro de la misma corrida es la válida.\n")
        L.append("Lo que DeepSeek dice del build (no verificado acá): THU-ResearchMath 65.7 vs 42.7 del 1017, "
                 "Terminal Bench 4.1 61.1, OSWorld V2.1 83.3 (subset offline), y mejoras de computer use y "
                 "llamadas paralelas de herramienta. Este benchmark es de aciertos cortos y no mide eso.\n")

    L.append("## Fallos de la suite principal (build 1214)\n")
    L.append("| endpoint | fallos | detalle |")
    L.append("|---|---|---|")
    for p, name in (("direct", "directo"), ("go", "opencode-go")):
        fails = [r for r in mains[p] if not r["passed"]]
        det = "; ".join(f"{r['task']} ({r['source']}): {r['detail']}" for r in fails)
        L.append(f"| {name} | {len(fails)}/{len(mains[p])} | {det[:260] or '—'} |")
    L.append("")
    L.append(f"`finish_reason=length`: directo {d['finish'].get('length',0)} y Go {g['finish'].get('length',0)} "
             "de 576 llamadas de la suite. 4 de los 10 fallos son presupuesto `max_tokens=600` agotado antes de "
             "cerrar la llamada de herramienta; los 5 de `code-5` son una aserción incumplida (2/3 tests) y un "
             "`tool-7` respondió pidiendo datos en vez de llamar la herramienta (finish=stop).\n")

    L.append("## Velocidad\n")
    sp = S["speed"] or []
    L.append("| Métrica | directo | opencode-go |")
    L.append("|---|---|---|")
    L.append(f"| Latencia mediana, chat normal (s) | {d['lat']['median']:.2f} | {g['lat']['median']:.2f} |")
    L.append(f"| Latencia p90 (s) | {d['lat']['p90']:.2f} | {g['lat']['p90']:.2f} |")
    if sp:
        for key, unit, label in (("ttfb", "s", "TTFB streaming"), ("total", "s", "Total streaming (~700 tok)"),
                                 ("tok_s", "tok/s", "Throughput streaming")):
            a = st.median([x[key] for x in sp if x["provider"] == "direct" and x[key]])
            b = st.median([x[key] for x in sp if x["provider"] == "go" and x[key]])
            L.append(f"| {label} | {a:.2f} {unit} | {b:.2f} {unit} |")
    xl = {p: st.median([r["latency"] for r in rows if r["provider"] == p and r["cat"] == "xlong"]) for p in provs}
    L.append(f"| Latencia mediana, prompt 58K tokens (s) | {xl['direct']:.2f} | {xl['go']:.2f} |")
    L.append("")
    L.append("Nota: la sonda de streaming de Go tuvo mucha varianza entre corridas (throughput 61–145 tok/s en la "
             "sonda principal y 128 tok/s en la sonda extra); la de directo fue estable (~215–243 tok/s).\n")
    if S.get("fast"):
        L.append("Sonda extra con el modelo `deepseek-v4.1-flash-fast` de Go (mismo prompt de streaming, 3 repeticiones):\n")
        L.append("| Variante | TTFB (s) | Total (s) | tok/s |")
        L.append("|---|---|---|---|")
        for p, label in (("direct", "directo `deepseek-flash`"), ("go", "Go `deepseek-v4.1-flash`"),
                         ("go-fast", "Go `deepseek-v4.1-flash-fast`")):
            rs = [x for x in S["fast"] if x["provider"] == p]
            if rs:
                L.append(f"| {label} | {st.median([x['ttfb'] for x in rs]):.2f} | "
                         f"{st.median([x['total'] for x in rs]):.2f} | {st.median([x['tok_s'] for x in rs]):.0f} |")
        L.append("")

    L.append("## Costo\n")
    L.append("Precios listados por 1M de tokens (el `list_cost` que reporta el relay Go coincide exactamente "
             "con la tarifa off-peak de DeepSeek):\n")
    L.append("| | directo off-peak | directo pico | Go (list) |")
    L.append("|---|---|---|---|")
    L.append("| Input (cache miss) | $0.15 | $0.30 | $0.15 (medido) |")
    L.append("| Input (cache hit) | $0.003 | $0.006 | $0.003 |")
    L.append("| Output | $0.60 | $1.20 | $0.60 (medido) |")
    L.append("")
    tc = S["turn_cost"]
    L.append(f"Turno típico de agente medido en tus logs (`in={tc['profile']['tin']:,}`, cache 98%, "
             f"`out={tc['profile']['tout']}`):\n")
    L.append("| Escenario | USD por turno | USD por 1.000 turnos |")
    L.append("|---|---|---|")
    for k, label in (("direct_offpeak", "directo off-peak"), ("direct_peak", "directo pico"),
                     ("go_list", "Go (costo lista descontado del plan)"), ("go_allowance", "Go (deducción real 0.6×)")):
        v = tc[k]
        L.append(f"| {label} | ${v:.5f} | ${v*1000:.2f} |")
    L.append("")
    L.append(f"- Break-even de la suscripción: ${PLAN_USD:.0f}/mes equivalen a "
             f"**{S['break_even_turns']:,.0f} turnos/mes** a tarifa off-peak directa.")
    L.append(f"- El plan Go (~$60/mes de uso equivalente) cubre ~**{S['plan_coverage_turns']:,.0f} turnos/mes** "
             f"con ese perfil. A partir de ~{2*S['break_even_turns']:,.0f} turnos/mes el pago por uso off-peak sale más barato.")
    L.append("- La caché de prefijo sigue atada al `x-opencode-session` en Go: con una sesión nueva por request "
             "el `cached_tokens` se queda en 0; el cliente usa sesión estable.\n")

    L.append("## Consistencia (misma prompt, 8 repeticiones)\n")
    L.append("| | tareas con salida idéntica | tareas con variación |")
    L.append("|---|---|---|")
    for p, name in (("direct", "directo"), ("go", "opencode-go")):
        det = S[p]["determinism"]
        L.append(f"| {name} | {det['tasks']-det['tasks_with_varied_output']}/{det['tasks']} | {det['varied_pct']:.0f}% |")
    L.append("")
    L.append("A temperatura 0 ninguno de los dos es determinista; la variación es comparable.\n")

    L.append("## Esfuerzo de razonamiento (`reasoning_effort`)\n")
    if S.get("effort"):
        agg = {}
        for r in S["effort"]:
            a = agg.setdefault((r["provider"], r["effort"]), [0, 0, [], []])
            a[0] += 1; a[1] += 1 if r["passed"] else 0
            a[2].append(r.get("reasoning_tokens") or 0); a[3].append(r["latency"])
        L.append("| endpoint | low | high | max |")
        L.append("|---|---|---|---|")
        for p, name in (("direct", "directo"), ("go", "opencode-go")):
            cells = []
            for e in ("low", "high", "max"):
                v = agg.get((p, e))
                cells.append(f"{v[1]}/{v[0]} aciertos · {st.mean(v[2]):.0f} tok raz. · {st.mean(v[3]):.1f}s" if v else "—")
            L.append(f"| {name} | " + " | ".join(cells) + " |")
        L.append("")
        L.append("6 tareas × 3 niveles: ambos aceptan `low/high/max` (6/6 correctas en todos los niveles), pero "
                 "con esta muestra el orden de tokens de razonamiento no es monótono como en el build 1017.\n")
    else:
        L.append("Sin datos de effort en esta corrida.\n")

    L.append("## Cambios del relay que se notaron en esta corrida\n")
    L.append("- **`x-opencode-session` pasó a ser obligatorio en Go:** sin ese header la request devuelve "
             "`400 MissingSessionID` (antes solo afectaba la caché). `run.py` ya lo envía.")
    L.append("- La prueba de fingerprint con logprobs chocó otra vez con el 'cell router': 2 prompts devolvieron "
             "`400 logprobs are not supported by the cell router yet` (intermitente: los reintentos pasaron) y "
             "2 respuestas vinieron sin `logprobs` (`None`).\n")

    L.append("## Qué NO prueba esto\n")
    L.append("- El set es de aciertos deterministas y está cerca del techo; para las mejoras de agente largo "
             "(computer use, tareas multi-turno de 50+ pasos) los números que publica DeepSeek no tienen "
             "equivalente medido acá.")
    L.append("- No mide escritura larga subjetiva ni juicio humano.")
    L.append("- La latencia medida es de esta ventana horaria y extremo a extremo; el backend concreto "
             "(NVIDIA vs Ascend) no se puede inferir desde el cliente.\n")
    L.append("Datos crudos: `results/*.jsonl`, `results/summary.json`. Reproducible con `run.py`, `hard.py`, "
             "`fingerprint.py`, `final.py`, `extra_fast.py`.")
    report = "\n".join(L)
    open(os.path.join(RES, "report.md"), "w").write(report)
    print(report)
    print("\nJSON summary ->", os.path.join(RES, "summary.json"))


if __name__ == "__main__":
    main()
