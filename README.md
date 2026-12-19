# DeepSeek direct API vs OpenCode Go — a measured comparison

A reproducible A/B test of `api.deepseek.com/v1` (`deepseek-flash`) against the
OpenCode Go relay `opencode.ai/zen/go/v1` (`deepseek-v4.1-flash`), covering quality,
latency and cost. This version measures the **DeepSeek-V4.1-Flash-1214** checkpoint
(published 14 December 2026) and compares it against the October 1017 run on the
same task set and seed.

**Site:** https://deepseek-vs-opencode-go.pages.dev

## Result (build 1214, 18 Dec 2026)

| | Direct API | OpenCode Go |
|---|---|---|
| Accuracy (72 tasks × 8 runs) | 99.0% (570/576) | 99.3% (572/576) |
| Previous build 1017 | 98.6% | 98.8% |
| Median latency | 0.80 s | 2.00 s (2.5×) |
| p90 latency | 1.34 s | 4.21 s |
| First token (stream) | 0.40 s | 1.62 s |
| Throughput (stream) | 235 tok/s | 65 tok/s* |
| 58K-token prompt | 1.38 s | 2.48 s (1.8×) |
| Output tokens, whole suite (588 calls/side) | 79,551 (−30%) | 83,645 (−28%) |
| Billed rate (internal) | $0.15 / $0.60 per 1M | same |

\* Go's streaming throughput varied widely across runs (61–145 tok/s).

- **Quality: no measurable difference.** Every category's 95% CI overlaps, and both
  endpoints are close to the suite's ceiling.
- **Build 1214 vs 1017:** slightly better accuracy (direct 98.61→98.96%, Go 98.78→99.31%)
  and **~30% fewer output/reasoning tokens** for the same answers.
- **Same checkpoint, no longer bit-identical.** One-token logprob fingerprint: identical
  top-1 token on 8 of 8 prompts where both answered, but median |Δlogprob| 3.6e-4
  (was ~1e-5 on 1017) and 4 of 5 top tokens shared. Same checkpoint; the difference
  points to a different serving backend/precision (1214 was trained on Nvidia + Ascend).
  Four of 12 Go probes failed (cell-router 400 or stripped logprobs).
- **The difference is still the wire.** The relay adds ~2.5× median latency and 1.8×
  on 58K-token prompts in this run.
- **Go's new `deepseek-v4.1-flash-fast`:** 477 tok/s vs 128 tok/s for standard Go in
  the same probe, at 2× list price ($0.30/$1.20), but the relay deducts it from the
  plan at 3× list_cost (vs 0.6× standard) — 5× faster quota burn.
- **Relay changes:** `x-opencode-session` is now mandatory (`400 MissingSessionID`
  without it); the "cell router" still intermittently rejects `logprobs`.

## Method

- 72 deterministic tasks in seven categories (arithmetic, logic, instruction following,
  JSON schema, code generation, tool calling, ~17K-token context).
- Same prompt, same `max_tokens`, `temperature=0`, 8 repetitions per task → 1,152 graded
  calls, plus probes (1,176 requests in the suite).
- Grading is programmatic: numeric equality, parsed JSON, generated code executed against
  test cases, tool-call arguments inspected. No LLM judge.
- Extra probes: 58K-token needle-in-a-haystack, 20-tool selection, logprob fingerprint,
  streaming TTFB/throughput, `reasoning_effort` matrix, and Go's fast variant.

## Layout

```
site/            static site (generated) — index.html, og.png, favicon.svg, data/
build.py         regenerates site/ from the raw results
assets/          4:5 social card generator
harness/         benchmark scripts (task generation, runner, probes, report)
  tasks.py       task definitions + deterministic graders
  run.py         runner (threaded, JSONL output)
  hard.py        long-context and 20-tool probes
  fingerprint.py logprob comparison
  extra_fast.py  Go fast-variant streaming/cost probe
  final.py       aggregates → report.md / summary.json
  widget.py      summary widget
```

## Reproduce

```bash
cp .env.example .env    # add DEEPSEEK_API_KEY and OPENCODE_GO_API_KEY
python3 harness/tasks.py
python3 harness/run.py --pilot
python3 harness/run.py --tag main_r1     # repeat up to main_r8
python3 harness/hard.py
python3 harness/fingerprint.py
python3 harness/run.py --speed
python3 -c "import sys; sys.path.insert(0,'harness'); import run; run.effort_probe()"
python3 harness/extra_fast.py
python3 harness/final.py
BENCH_RESULTS=~/benchmarks/ds-go-vs-direct-20261218/results python3 build.py
```

Raw per-call data for the 1,152 graded calls is published in `site/data/results.jsonl`, and every graded
figure on the site is recomputed from it. The remaining measurements — the streaming speed test
(`run.py --speed`), the 58K and 20-tool probes (`hard.py`), the logprob fingerprint (`fingerprint.py`)
and the fast-variant probe (`extra_fast.py`) — are not in that file; rerun those scripts to reproduce
them. All requests carry the neutral `User-Agent: bench-harness/1.0`.

## Deploy

Static site, no build step at runtime:

```bash
npx wrangler pages deploy site --project-name=deepseek-vs-opencode-go
```

Live at https://deepseek-vs-opencode-go.pages.dev.

## Caveats

- No long agentic runs (50+ tool calls, 150K+ context) — that is a reliability question and
  needs its own test.
- No subjective long-form writing: the suite is deterministic on purpose.
- Neither endpoint is deterministic at `temperature=0`: 39% (direct) and 44% (Go) of tasks
  varied across the eight repetitions, so single-sample comparisons are meaningless.
- Latency is measured over one time window; run-to-run network load varies. The direct-vs-Go
  comparison inside a single run is the meaningful one.

## Privacy check

`scripts/secret-scan.py` walks every blob in the repository history and flags credentials,
account identifiers, local paths and personal data:

```bash
python3 scripts/secret-scan.py .
```

The only matches it reports are the synthetic fixtures used by the tasks (`ana@ejemplo.co`,
`jorge@ejemplo.co`).

## License

Code MIT. Data and report CC BY 4.0 — reuse with attribution to Tobon Digital.

`harness/final.py` emits the full internal report (metrics tables in Markdown); the public page is generated by `build.py`.
