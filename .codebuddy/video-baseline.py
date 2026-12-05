#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""视频口径体检：把「代码 / 配置 / 文档 / 产物」四层摆在一起比对。

用法: py .codebuddy\\video-baseline.py [--quiet]
退出码: 0 = 四层一致(可开工)  1 = MISMATCH(停手)  2 = 取证缺失
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CFG = ROOT / "config" / "model-selection.json"
RUNTIME = ROOT / "workers" / "native-h3" / "native_h3" / "runtime.py"
DOCS = [
    ROOT / ".doc" / "开发计划" / "内容生产与开放集成-说明.md",
    ROOT / "workers" / "video-worker" / "H3_ADAPTER.md",
    ROOT / "workers" / "local-worker" / "RUNTIME.md",
]
TMP = ROOT / ".temp"

rows = []
fails = []
missing = []


def add(layer, item, value, source):
    rows.append((layer, item, str(value), source))


# ---------- 配置层 ----------
cfg_video = {}
if not CFG.exists():
    missing.append("config/model-selection.json")
else:
    data = json.loads(CFG.read_text(encoding="utf-8"))
    cfg_video = data.get("video", {})
    add("配置", "family", cfg_video.get("family"), "config:video.family")
    add("配置", "runtime", cfg_video.get("runtime"), "config:video.runtime")
    add("配置", "runtime_status", cfg_video.get("runtime_status"), "config:video.runtime_status")
    add("配置", "checkpoint", cfg_video.get("checkpoint"), "config:video.checkpoint")
    limits = cfg_video.get("runtime_limits") or {}
    add("配置", "max_frames", limits.get("max_frames"), "config:video.runtime_limits")

# ---------- 代码层 ----------
code_name = code_sha = code_engine = None
if not RUNTIME.exists():
    missing.append("workers/native-h3/native_h3/runtime.py")
else:
    text = RUNTIME.read_text(encoding="utf-8", errors="replace")
    m = re.search(
        r"'model_path'\s*:\s*\(\s*'([^']+)'\s*,\s*'([0-9a-f]{64})'\s*\)", text
    )
    if m:
        code_name, code_sha = m.group(1), m.group(2)
    e = re.search(r"'engine'\s*:\s*'([^']+)'", text)
    code_engine = e.group(1) if e else None
    add("代码", "WEIGHTS.model_path", code_name, "runtime.py:WEIGHTS")
    add("代码", "WEIGHTS.sha256", code_sha, "runtime.py:WEIGHTS")
    add("代码", "engine", code_engine, "runtime.py:engine")

# ---------- 一致性判定 ----------
if cfg_video.get("checkpoint") and code_name:
    cfg_base = Path(cfg_video["checkpoint"]).name
    if cfg_base != code_name:
        fails.append(
            "配置 checkpoint(%s) != 代码 WEIGHTS(%s)" % (cfg_base, code_name)
        )
    model_root = Path(ROOT / ".models")
    ckpt_path = model_root / cfg_video["checkpoint"]
    add(
        "配置",
        "checkpoint 落盘",
        "存在" if ckpt_path.exists() else "缺失",
        str(ckpt_path.relative_to(ROOT)),
    )
    if not ckpt_path.exists():
        fails.append("配置指向的 checkpoint 文件不存在: %s" % ckpt_path)

# ---------- 文档层（只报写法，不判对错） ----------
doc_hits = []
for doc in DOCS:
    if not doc.exists():
        continue
    t = doc.read_text(encoding="utf-8", errors="replace")
    for key in ("turbo_ref2va", "TURBO ref2va", "fl2va", "FL2VA", "已撤下", "尚未适配"):
        n = t.count(key)
        if n:
            doc_hits.append("%s: %s×%d" % (doc.name, key, n))
add("文档", "关键词命中", " | ".join(doc_hits) if doc_hits else "无", ".doc/开发计划 + workers/*.md")

# ---------- 产物层（历史证据，只标注不采信） ----------
prod = []
if TMP.exists():
    for p in TMP.rglob("*result*.json"):
        if p.stat().st_size > 8 * 1024 * 1024:
            continue
        try:
            j = json.loads(p.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            continue
        if not isinstance(j, dict):
            continue
        w = j.get("weights")
        if not isinstance(w, dict):
            w = {}
        mp = w.get("model_path")
        if not isinstance(mp, dict):
            mp = {}
        mv = j.get("modelVersion") or mp.get("name")
        if mv:
            prod.append((mv, str(p.relative_to(ROOT))))
uniq = sorted({mv for mv, _ in prod})
add("产物", "历史 modelVersion", " | ".join(uniq) if uniq else "无", ".temp/**/*result*.json")

# ---------- 输出 ----------
width = max(len(r[0]) for r in rows) + 2
for layer, item, value, source in rows:
    print("%-*s %-22s %-58s %s" % (width, layer, item, (value or "")[:58], source))

print("-" * 96)
if uniq and code_name and code_name not in " ".join(uniq):
    print("NOTE  历史产物与当前档不同（属正常，产物只作历史证据，不作口径）：%s" % " | ".join(uniq))
if missing:
    print("MISSING  " + ", ".join(missing))
if fails:
    for f in fails:
        print("MISMATCH " + f)
    print("GATE_SUMMARY: baseline=FAIL fail=%d missing=%d" % (len(fails), len(missing)))
    print("STOP：口径不一致，不得派单、不得开工。先按 .codebuddy/rules/authority-chain.md 取权威层。")
    sys.exit(1)
if missing:
    print("GATE_SUMMARY: baseline=INCOMPLETE missing=%d" % len(missing))
    print("STOP：取证不全（四层未取齐），不得派单。")
    sys.exit(2)

print("BASELINE %s  sha256=%s" % (code_name, (code_sha or "")[:16]))
print("GATE_SUMMARY: baseline=PASS fail=0 missing=0")
print("可开工：派单里每个参数都要标注它来自哪一层。")
