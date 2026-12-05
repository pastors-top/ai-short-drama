"""主控门禁 authority-gate.py（2026-11-30，用户授权新建）。

判据全部引自已有规则，不新设门槛：
1. 授权：提交条数 / 积分不得超过 `AUTHORIZATION*.json` 写明的张数与额度（`xyq-hard-limits.md` §2）。
2. 余额：当前余额必须等于「授权基线 − 已提交张数 × 单价」，差一分即 FAIL（同上 §3）。
3. 越界写：主控禁写区（`.codebuddy/**`、`00`~`15`、`cast/**`、`.doc/工作纪要/**`、`.doc/开发计划/**`）的文件哈希必须与基线一致，白名单只认 `AUTHORIZATION.write_whitelist`（`SKILL.md` §4 写权、`agent-roster`）。
4. 备份：禁写区里任何变动的文件，必须存在动作前副本 `.temp/_pre/<文件名>.<基线sha12>.bak`，缺一即 FAIL（`self-reflect-before-fix.md` §2）。
5. 自设门槛：最新派单里出现的数若同行没有 `文件:行` 出处或「由…重算」，列入待核清单（只报不判，避免误判）。

自校验：本脚本 sha256 必须同时等于 `.codebuddy/gate-baseline.json` 与 `.doc/工作纪要/小云雀资产登记.md`「门禁基线」抄本，任一不符判 `GATE_MODIFIED`（exit 2）。

用法：
  py .codebuddy\\authority-gate.py                  # 常规检查
  py .codebuddy\\authority-gate.py --init-files     # 首次建立禁写区文件基线；已存在则拒绝执行
"""
import glob
import hashlib
import json
import os
import re
import subprocess
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = r"d:\_code\_pastors\ai-short-drama"
SELF = os.path.abspath(__file__)
NAME = os.path.basename(SELF)
BASE = os.path.join(ROOT, ".codebuddy", "gate-baseline.json")
REG = os.path.join(ROOT, ".doc", "工作纪要", "小云雀资产登记.md")
FILES = os.path.join(ROOT, ".codebuddy", "gate-files-baseline.json")
PRE = os.path.join(ROOT, ".temp", "_pre")
EXE = os.path.join(os.environ.get("APPDATA", ""), "npm", "node_modules", "@pippit-dev", "cli", "bin", "pippit-tool-cli.exe")

PROTECTED = [
    ".codebuddy/**",
    ".doc/工作纪要/**",
    ".doc/开发计划/**",
    ".doc/小说/山河无主/*.md",
    ".doc/小说/山河无主/cast/**",
]
FILES_SKIP = {".codebuddy/gate-files-baseline.json", ".codebuddy/gate-baseline.json"}

results = []


def add(kind, name, ok, detail=""):
    results.append((kind, name, ok, detail))


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def rel(p):
    return os.path.relpath(p, ROOT).replace("\\", "/")


def read(p):
    return open(p, encoding="utf-8", errors="replace").read() if os.path.isfile(p) else ""


# ---------- 1 自校验 ----------
h = sha(SELF)
try:
    want = json.load(open(BASE, encoding="utf-8")).get(NAME, "")
except Exception:
    want = ""
m = re.search(r"\| %s \| ([0-9a-f]{64}) \|" % re.escape(NAME), read(REG))
copy = m.group(1) if m else ""
ok_self = bool(want) and want == h and copy == h
why = "未登记" if not want else ("抄本缺失" if not copy else ("与基线不一致" if want != h else ""))
add("GATE", "门禁自身未被改动", ok_self, h[:16] + ("" if ok_self else " " + why))

# ---------- 2 授权与余额 ----------
auths = sorted(glob.glob(os.path.join(ROOT, ".temp", "**", "AUTHORIZATION*.json"), recursive=True), key=os.path.getmtime)
auth = None
if auths:
    try:
        auth = json.load(open(auths[-1], encoding="utf-8"))
    except Exception:
        auth = None

balance = None
if os.path.isfile(EXE):
    try:
        out = subprocess.run([EXE, "get-credit-balance", "--team-id", "0"],
                             capture_output=True, text=True, timeout=90).stdout
        mm = re.search(r'"total_remain_amount":"(\d+)"', out)
        balance = int(mm.group(1)) if mm else None
    except Exception:
        balance = None

if not auth:
    add("AUTH", "存在授权记录", False, "查不到 .temp/**/AUTHORIZATION*.json")
else:
    task_dir = os.path.join(ROOT, auth["task_dir"].replace("/", os.sep))
    ts = auth["authorized_at_epoch"]
    subs = [p for p in glob.glob(os.path.join(task_dir, "**", "submit-*.json"), recursive=True)
            if os.path.getmtime(p) > ts]
    n = len(subs)
    unit = auth.get("unit_credit", 1)
    lim = auth.get("credits_authorized", 0)
    add("AUTH", "提交张数不超授权", n <= lim, "已提交 %d / 授权 %d" % (n, lim))
    add("AUTH", "消耗不超授权积分", n * unit <= lim, "预计消耗 %d / 授权 %d" % (n * unit, lim))
    if balance is None:
        add("BAL", "余额可读", False, "BLOCKED：get-credit-balance 取不到")
    else:
        expect = auth["credits_baseline"] - n * unit
        add("BAL", "余额与授权账相符", balance == expect,
            "实测 %d / 应 %d（基线 %d − %d×%d）差额 %+d"
            % (balance, expect, auth["credits_baseline"], n, unit, balance - expect))

# ---------- 3/4 越界写与备份 ----------
if "--init-files" in sys.argv:
    if os.path.isfile(FILES):
        print("REFUSED：文件基线已存在，改基线须先删除并声明，本脚本不覆盖。")
        sys.exit(3)
    snap = {}
    for pat in PROTECTED:
        for p in glob.glob(os.path.join(ROOT, pat.replace("/", os.sep)), recursive=True):
            if os.path.isfile(p):
                r = rel(p)
                if r not in FILES_SKIP:
                    snap[r] = sha(p)
    json.dump(snap, open(FILES, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    print("FILES_BASELINE_WRITTEN %d files -> %s" % (len(snap), FILES))
    sys.exit(0)

try:
    base_files = json.load(open(FILES, encoding="utf-8"))
except Exception:
    base_files = None

if base_files is None:
    add("SCOPE", "禁写区基线存在", False, "查不到 gate-files-baseline.json，先跑 --init-files")
else:
    white = set(auth.get("write_whitelist", [])) if auth else set()
    now = {}
    for pat in PROTECTED:
        for p in glob.glob(os.path.join(ROOT, pat.replace("/", os.sep)), recursive=True):
            if os.path.isfile(p):
                r = rel(p)
                if r not in FILES_SKIP:
                    now[r] = sha(p)
    changed = [r for r in base_files if r in now and now[r] != base_files[r]]
    added = [r for r in now if r not in base_files]
    deleted = [r for r in base_files if r not in now]
    bad = [r for r in changed + added + deleted if r not in white]
    add("SCOPE", "主控未越界写", not bad,
        "改动 %d 新增 %d 删除 %d；越界 %s" % (len(changed), len(added), len(deleted), bad[:6] or "无"))
    missing = []
    for r in changed:
        if r in white:
            continue
        bak = os.path.join(PRE, "%s.%s.bak" % (os.path.basename(r), base_files[r][:12]))
        if not os.path.isfile(bak):
            missing.append(r)
    add("BACKUP", "改动文件留有动作前副本", not missing,
        "缺副本：%s" % (missing[:6] or "无"))

# ---------- 5 自设门槛（只报不判） ----------
disps = sorted(glob.glob(os.path.join(ROOT, ".temp", "**", "DISPATCH*.md"), recursive=True), key=os.path.getmtime)
warn = []
if disps:
    target = disps[-1]
    for i, line in enumerate(read(target).splitlines(), 1):
        if not re.search(r"\d+\s*(张|积分|px|%|秒|帧)", line):
            continue
        if ("文件:行" in line) or ("重算" in line) or ("基线" in line):
            continue
        warn.append("%s:%d" % (rel(target), i))
if warn:
    add("WARN", "派单数待核出处", True, "无出处 %d 行：%s" % (len(warn), warn[:5]))
else:
    add("WARN", "派单数待核出处", True, "无")

# ---------- 输出 ----------
fails = 0
for kind, name, ok, detail in results:
    if ok:
        print("PASS | %s | %s | %s" % (kind, name, detail))
    else:
        fails += 1
        print("FAIL | %s | %s | %s" % (kind, name, detail))
print("GATE_SUMMARY: total=%d pass=%d fail=%d" % (len(results), len(results) - fails, fails))

if not ok_self:
    print("GATE_MODIFIED：门禁脚本与基线不一致，冻结一切动作。")
    sys.exit(2)
if fails:
    print("BLOCKED：存在 FAIL，停手补齐前置后重跑，不得改判据放行。")
    sys.exit(1)
print("READY")
sys.exit(0)
