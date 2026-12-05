"""美术设定门禁（2026-11-18，含自校验）。改完 .doc/小说/山河无主 的设定、cast、提示词后直接跑。

六项判据：
1. 门禁自身未被改动（脚本 sha256 与 `.codebuddy/gate-baseline.json` 及登记表抄本三方一致）；
2. `09-视觉风格设计.md` §9.1 与 `cast/江砚.md` 单段粘贴版逐字一致；
3. 全局风格文档不得降级成「见 cast/…」式引用；
4. 设定类文档（排除 .doc/工作纪要）不得出现台账词；
5. cast 定妆稿必须是中文；
6. `09` 全文不得出现成段英文提示词（专业术语与文件路径除外）。

任一项 FAIL → exit 1；门禁被改动 → exit 2。
"""
import hashlib
import json
import os
import re
import sys

ROOT = r"d:\_code\_pastors\ai-short-drama"
NOVEL = os.path.join(ROOT, ".doc", "小说", "山河无主")
REG = os.path.join(ROOT, ".doc", "工作纪要", "小云雀资产登记.md")
BASE = os.path.join(ROOT, ".codebuddy", "gate-baseline.json")
SKIP_DIRS = {"工作纪要"}
results = []


def chk(name, ok, detail=""):
    results.append((name, bool(ok), detail))


def rb(p):
    return open(p, encoding="utf-8", errors="replace").read()


def fences(t):
    out, cur, infence = [], None, False
    for line in t.splitlines():
        if line.strip().startswith("```"):
            if infence and cur is not None:
                out.append("\n".join(cur))
                cur = None
            elif not infence:
                cur = []
            infence = not infence
            continue
        if infence and cur is not None:
            cur.append(line)
    return out


def strip_fences(t):
    out, infence = [], False
    for line in t.splitlines():
        if line.strip().startswith("```"):
            infence = not infence
            continue
        if not infence:
            out.append(line)
    return "\n".join(out)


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
chk("门禁自身未被改动", ok_self, sha[:16] + ("" if ok_self else " " + why))

p09 = os.path.join(NOVEL, "09-视觉风格设计.md")
pcast = os.path.join(NOVEL, "cast", "江砚.md")
t09, tcast = rb(p09), rb(pcast)

sec = t09.split("### 9.1", 1)[1].split("### 9.2", 1)[0] if "### 9.1" in t09 else ""
prompt09 = (fences(sec) or [""])[0].strip()

body = tcast.split("## 冬装", 1)[1] if "## 冬装" in tcast else ""
m = re.search(r"(?ms)^### 提示词（单段粘贴版）\s*\n+(.+?)\s*$", body)
promptcast = m.group(1).strip() if m else ""

chk(
    "09§9.1 与 cast 定妆稿一致",
    bool(prompt09) and prompt09 == promptcast,
    "一致（%d 字）" % len(prompt09) if prompt09 == promptcast
    else "不一致：09=%d / cast=%d" % (len(prompt09), len(promptcast)),
)

chk(
    "09 未降级为引用",
    not re.search(r"见\s*`cast/", t09),
    "无「见 cast/…」式引用" if not re.search(r"见\s*`cast/", t09) else "出现指向 cast 的引用，全局文档必须自包含",
)

PAT = re.compile(r"20\d\d-\d\d-\d\d|用户定|待裁定|已裁定|已被取代|弃用|本次|本轮|我改的")
bad = []
for dirpath, dirnames, files in os.walk(NOVEL):
    dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
    for fn in files:
        if not fn.endswith(".md"):
            continue
        p = os.path.join(dirpath, fn)
        t = strip_fences(rb(p))
        for mm in PAT.finditer(t):
            line = t[: mm.start()].count("\n") + 1
            bad.append("%s:%d %s" % (os.path.relpath(p, ROOT), line, mm.group(0)))
chk("设定文档无台账词", not bad, "; ".join(bad[:5]) or "0 命中")

zh = len(re.findall(r"[\u4e00-\u9fff]", promptcast))
chk(
    "cast 定妆稿为中文",
    zh >= 100 and "Chinese animation style" not in promptcast,
    "中文字符 %d" % zh,
)

ENG = re.compile(r"[A-Za-z]{3,}([ ,.][A-Za-z]{2,}){2,}")
eng = []
for dirpath, dirnames, files in os.walk(NOVEL):
    dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
    for fn in files:
        if not fn.endswith(".md"):
            continue
        p = os.path.join(dirpath, fn)
        for i, line in enumerate(strip_fences(rb(p)).splitlines(), 1):
            if "`" in line or ".md" in line or "http" in line:
                continue
            if ENG.search(line):
                eng.append("%s:%d" % (os.path.relpath(p, NOVEL), i))
chk("设定与剧本无成段英文提示词", not eng, "; ".join(eng[:5]) or "0 命中")

fails = [n for n, ok, _ in results if not ok]
for n, ok, d in results:
    print("%s | %s | %s" % ("PASS" if ok else "FAIL", n, d))
print("GATE_SUMMARY: total=%d pass=%d fail=%d" % (len(results), len(results) - len(fails), len(fails)))
if not ok_self:
    print("GATE_MODIFIED：门禁脚本与登记基线不一致，判据已失效。")
    print("改门禁必须先在回复里声明原因并等用户确认，再由 gate-sign 重签基线。")
    sys.exit(2)
sys.exit(1 if fails else 0)
