"""门禁重签（2026-11-18）。仅在用户确认「改门禁」后运行。

做两件事：
1. 把 `art-gate.py` / `xyq-gate.py` 的 sha256 写进 `.codebuddy/gate-baseline.json`；
2. 把同一份哈希写进 `.doc/工作纪要/小云雀资产登记.md` 的「门禁基线」抄本。

两个门禁都会三方比对（脚本实算 vs json vs 登记表抄本），任一处不一致即判 `GATE_MODIFIED`。
运行本脚本等同于声明「我改了门禁」，必须在回复里写明改了什么、为什么。
"""
import hashlib
import json
import os
import re

ROOT = r"d:\_code\_pastors\ai-short-drama"
BASE = os.path.join(ROOT, ".codebuddy", "gate-baseline.json")
REG = os.path.join(ROOT, ".doc", "工作纪要", "小云雀资产登记.md")
GATES = ["art-gate.py", "xyq-gate.py", "authority-gate.py", "credit-budget-gate.py"]

digests = {}
for g in GATES:
    p = os.path.join(ROOT, ".codebuddy", g)
    digests[g] = hashlib.sha256(open(p, "rb").read()).hexdigest() if os.path.isfile(p) else ""

json.dump(digests, open(BASE, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

block = [
    "",
    "## 门禁基线",
    "",
    "> 脚本 sha256。三方比对：脚本实算 = `gate-baseline.json` = 本节抄本。改门禁必须先声明原因并得用户确认，再跑 `py .codebuddy\\gate-sign.py` 重签。",
    "",
    "| 门禁 | sha256 |",
    "| --- | --- |",
]
for g in GATES:
    block.append("| %s | %s |" % (g, digests[g]))
block.append("")

text = open(REG, encoding="utf-8").read()
text = re.sub(r"(?ms)^## 门禁基线.*?(?=^## |\Z)", "", text).rstrip() + "\n" + "\n".join(block)
open(REG, "w", encoding="utf-8", newline="\n").write(text)

print("SIGNED")
for g in GATES:
    print("%s | %s" % (g, digests[g]))
print("written: %s" % BASE)
print("written: %s (门禁基线节)" % REG)
