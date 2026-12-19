"""Extra probe: compare Go's deepseek-v4.1-flash vs deepseek-v4.1-flash-fast vs direct,
measuring streaming speed and billing metadata for the new 1214 build."""
import json
import os
import sys
import time
import urllib.request
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

KEY_ENV = {
    "go": "OPENCODE_GO_API_KEY",
    "go-fast": "OPENCODE_GO_API_KEY",
    "direct": "DEEPSEEK_API_KEY",
}
BASE = {
    "go": "https://opencode.ai/zen/go/v1",
    "go-fast": "https://opencode.ai/zen/go/v1",
    "direct": "https://api.deepseek.com/v1",
}
MODEL = {
    "go": "deepseek-v4.1-flash",
    "go-fast": "deepseek-v4.1-flash-fast",
    "direct": "deepseek-flash",
}


def _load_env():
    path = os.environ.get("BENCH_ENV_FILE", ".env")
    for line in open(path):
        line = line.strip()
        if line and "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env()
PROMPT = [{"role": "user", "content": "Escribe un texto de unas 300 palabras explicando cómo funciona "
                                       "una cadena de frío industrial, en español."}]


def one(prov, rep):
    body = {"model": MODEL[prov], "messages": PROMPT, "temperature": 0, "max_tokens": 900,
            "stream": True, "stream_options": {"include_usage": True}}
    headers = {"Authorization": f"Bearer {os.environ[KEY_ENV[prov]]}", "Content-Type": "application/json",
               "User-Agent": "bench-harness/1.0"}
    if prov.startswith("go"):
        headers["x-opencode-session"] = "fast-" + uuid.uuid4().hex[:12]
    req = urllib.request.Request(BASE[prov] + "/chat/completions", data=json.dumps(body).encode(), headers=headers)
    t0 = time.time()
    ttfb = None
    chunks = 0
    usage = {}
    with urllib.request.urlopen(req, timeout=180) as r:
        for line in r:
            if not line.startswith(b"data: "):
                continue
            payload = line[6:].strip()
            if payload == b"[DONE]":
                break
            if ttfb is None:
                ttfb = time.time() - t0
            chunks += 1
            try:
                d = json.loads(payload)
            except Exception:
                continue
            if d.get("usage"):
                usage = d["usage"]
    total = time.time() - t0
    out_tok = usage.get("completion_tokens", 0)
    row = dict(provider=prov, model=MODEL[prov], rep=rep, ttfb=round(ttfb or 0, 3), total=round(total, 3),
               chunks=chunks, out_tokens=out_tok,
               tok_s=round(out_tok / (total - (ttfb or 0)), 1) if total > (ttfb or 0) else None,
               usage=usage)
    print(json.dumps(row, ensure_ascii=False)[:500], flush=True)
    return row


if __name__ == "__main__":
    rows = []
    for rep in range(3):
        for prov in ("direct", "go", "go-fast"):
            rows.append(one(prov, rep))
    json.dump(rows, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "results", "fast.json"), "w"),
              indent=2)
