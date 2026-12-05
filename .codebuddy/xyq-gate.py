"""小云雀门禁（2026-11-20 画布链路版，含自校验）。启动 image 角色 Worker 或调试出图前先跑。

判据：
1. 门禁自身未被改动（脚本 sha256 同时匹配 `.codebuddy/gate-baseline.json` 与
   `.doc/工作纪要/小云雀资产登记.md` 的「门禁基线」抄本）—— 任一不匹配即 `GATE_MODIFIED`，exit 2。
2. 出图配置 `config/image-providers.json` 完整：确认阈值 0 < x ≤ 2；每个模型有比例代码、单价、张数上限。
3. 原生 `pippit-tool-cli.exe` 存在（.cmd 包装会弄坏中文参数）。
4. 小云雀适配层与出图任务代码不含任何视频接口。
5. 后端积分闸门在位：超阈值且无确认标记的出图任务被拒（409）。
6. 积分台账在位：Worker 记动作前后余额，后端写 `credit_ledger`。

任一 FAIL → `BLOCKED`，不得启动 image 角色 Worker、不得提交出图任务。
"""
import hashlib
import json
import os
import re
import sys
from decimal import Decimal

ROOT = r"d:\_code\_pastors\ai-short-drama"
REG = os.path.join(ROOT, ".doc", "工作纪要", "小云雀资产登记.md")
BASE = os.path.join(ROOT, ".codebuddy", "gate-baseline.json")
CONFIG = os.path.join(ROOT, "config", "image-providers.json")
WORKER = os.path.join(ROOT, "workers", "pipeline-worker")
TASK = os.path.join(ROOT, "backend", "src", "main", "java", "com", "pastors", "task")
MIGRATIONS = os.path.join(ROOT, "backend", "src", "main", "resources", "db", "migration")
VIDEO_WORDS = ("generate-video", "submit-run", "short-drama", "biz/video", "video")
results = []


def rb(p):
    return open(p, encoding="utf-8", errors="replace").read() if os.path.isfile(p) else ""


def gate_identity():
    self_path = os.path.abspath(__file__)
    name = os.path.basename(self_path)
    h = hashlib.sha256(open(self_path, "rb").read()).hexdigest()
    want = ""
    if os.path.isfile(BASE):
        try:
            want = json.load(open(BASE, encoding="utf-8")).get(name, "")
        except Exception:
            want = ""
    copy = ""
    if os.path.isfile(REG):
        m = re.search(r"\| %s \| ([0-9a-f]{64}) \|" % re.escape(name), rb(REG))
        copy = m.group(1) if m else ""
    ok = bool(want) and want == h and copy == h
    why = "未登记" if not want else ("抄本缺失" if not copy else ("与基线不一致" if want != h else ""))
    return ok, h, why


ok_self, sha, why = gate_identity()
results.append(("门禁自身未被改动", ok_self, sha[:16] + ("" if ok_self else " " + why)))

try:
    catalogue = json.loads(rb(CONFIG))
except ValueError:
    catalogue = {}
threshold = Decimal(str(catalogue.get("credit_confirm_threshold", "0")))
results.append(("积分确认阈值 0 < x ≤ 2", Decimal(0) < threshold <= 2, str(threshold)))
xyq = (catalogue.get("providers") or {}).get("xyq") or {}
models = xyq.get("models") or {}
bad = [name for name, m in models.items()
       if not m.get("ratios") or not m.get("resolutions") or not all(Decimal(str(v)) > 0 for v in m["resolutions"].values())
       or not 1 <= int(m.get("max_count", 0)) <= 4]
results.append(("小云雀模型配置完整（比例代码 / 单价 / 张数）", models and not bad, ", ".join(bad) or "%d 个模型" % len(models)))
ratios = sorted({r for m in models.values() for r in (m.get("ratios") or {})})

cli = os.path.expandvars(xyq.get("cli", ""))
results.append(("原生 pippit-tool-cli.exe 存在", cli.lower().endswith(".exe") and os.path.isfile(cli), cli or "未配置"))

sources = {p: rb(os.path.join(WORKER, p)).lower() for p in ("providers/xyq.py", "providers/base.py", "image.py")}
hits = ["%s:%s" % (p, w) for p, t in sources.items() for w in VIDEO_WORDS if w in t]
results.append(("小云雀适配层不含视频接口", all(sources.values()) and not hits, ", ".join(hits) or "无"))

specs = rb(os.path.join(TASK, "TaskSpecs.java"))
advice = rb(os.path.join(TASK, "CreditAdvice.java"))
gate_ok = "providers.confirmThreshold()) > 0 && !confirmed" in specs and "CREDIT_CONFIRMATION_REQUIRED" in advice
results.append(("后端积分闸门在位（超阈值无确认 → 409）", gate_ok, "TaskSpecs + CreditAdvice" if gate_ok else "缺失"))

ledger_table = any("create table credit_ledger" in rb(os.path.join(MIGRATIONS, f)).lower()
                   for f in (os.listdir(MIGRATIONS) if os.path.isdir(MIGRATIONS) else []))
image_src = sources["image.py"]
service = rb(os.path.join(TASK, "TaskService.java"))
ledger_ok = ledger_table and "balancebefore" in image_src and "balanceafter" in image_src and "credit_ledger" in service
results.append(("积分台账在位（前后余额 → credit_ledger）", ledger_ok, "迁移 + image.py + TaskService" if ledger_ok else "缺失"))

fails = [n for n, ok, _ in results if not ok]
for n, ok, d in results:
    print("%s | %s | %s" % ("PASS" if ok else "FAIL", n, d))
print("NOTE | 已配置比例 | %s（未列出的比例在画布上不可提交）" % " ".join(ratios))
print("GATE_SUMMARY: total=%d pass=%d fail=%d" % (len(results), len(results) - len(fails), len(fails)))

if not ok_self:
    print("GATE_MODIFIED：门禁脚本与登记基线不一致，判据已失效。")
    print("改门禁必须先在回复里声明原因并等用户确认，再由 gate-sign 重签基线；当前禁止一切出图。")
    sys.exit(2)
if fails:
    print("BLOCKED：不得启动 image 角色 Worker、不得提交出图任务。补齐 FAIL 项后重跑。")
    sys.exit(1)
print("READY：可启动 image 角色 Worker；每次出图仍经画布提交，超阈值逐次弹窗确认。")
sys.exit(0)
