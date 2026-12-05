"""提交前预算闸（2026-11-30，超授权 IMG1 事件根因修复）。

用途：云端出图每次提交前跑一次，机械校验累计消耗 + 本次预计是否仍在授权内。
用法：py .codebuddy/credit-budget-gate.py --auth <AUTHORIZATION-xxx.json> --plan <本次预计生成张数>
判据（全部来自授权文件与实测余额，脚本不自设门槛）：
  1. 已耗 = 基线余额 - 当前余额；已耗 ≤ max_credits。
  2. 已耗 + plan × unit_cost_credits ≤ max_credits。
  3. 单价必须由授权文件声明，缺失时禁止提交。
FAIL → 退出码 1，禁止提交；PASS → 退出码 0，输出剩余预算。
自校验：脚本 sha256 三方比对（实算 = gate-baseline.json = 登记表抄本），不一致判 GATE_MODIFIED 并退出码 2。
"""
import hashlib
import json
import os
import re
import subprocess
import sys

SELF = os.path.abspath(__file__)
ROOT = os.path.dirname(os.path.dirname(SELF))
BASE = os.path.join(ROOT, ".codebuddy", "gate-baseline.json")
REG = os.path.join(ROOT, ".doc", "工作纪要", "小云雀资产登记.md")

def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()

def identity():
    real = sha(SELF)
    base = json.load(open(BASE, encoding="utf-8")).get(os.path.basename(SELF), "")
    reg = ""
    m = re.search(r"\| credit-budget-gate\.py \| ([0-9a-f]{64}) \|", open(REG, encoding="utf-8").read())
    if m:
        reg = m.group(1)
    ok = real == base == reg and real != ""
    return ok, real, base, reg

def main():
    results = []

    ok, real, base, reg = identity()
    results.append(("门禁自校验（三方 sha256 一致）", ok, "real=%s base=%s reg=%s" % (real[:16], base[:16], reg[:16])))
    if not ok:
        print("GATE_MODIFIED: credit-budget-gate.py 与基线不一致，冻结动作")
        for n, p, d in results:
            print("  [%s] %s | %s" % ("PASS" if p else "FAIL", n, d))
        print("GATE_SUMMARY: total=%d pass=%d fail=%d" % (len(results), sum(1 for _, p, _ in results if p), sum(1 for _, p, _ in results if not p)))
        sys.exit(2)

    auth_path = None
    plan = None
    argv = sys.argv[1:]
    for i, a in enumerate(argv):
        if a == "--auth" and i + 1 < len(argv):
            auth_path = argv[i + 1]
        if a == "--plan" and i + 1 < len(argv):
            plan = int(argv[i + 1])
    results.append(("参数齐全（--auth --plan）", auth_path is not None and plan is not None, "auth=%s plan=%s" % (auth_path, plan)))

    auth = {}
    if auth_path and os.path.isfile(auth_path):
        auth = json.load(open(auth_path, encoding="utf-8"))
    results.append(("授权文件可读", bool(auth), auth_path or "缺失"))

    try:
        out = subprocess.run("pippit-tool-cli get-credit-balance --team-id 0",
                             capture_output=True, text=True, timeout=60, shell=True)
        m = re.search(r'"total_remain_amount":"(\d+)"', out.stdout)
        current = int(m.group(1)) if m else None
        results.append(("当前余额实测", current is not None, out.stdout.strip().splitlines()[-1] if out.stdout else "无输出"))
    except Exception as e:
        current = None
        results.append(("当前余额实测", False, repr(e)))

    baseline = auth.get("balance_before")
    maxc = auth.get("max_credits")
    unit = auth.get("unit_cost_credits")
    authorization_complete = all(v is not None for v in (baseline, maxc, unit))
    results.append(("授权字段齐全（balance_before/max_credits/unit_cost_credits）",
                    authorization_complete, "baseline=%s max=%s unit=%s" % (baseline, maxc, unit)))

    if current is not None and authorization_complete and plan is not None:
        spent = baseline - current
        projected = spent + plan * unit
        results.append(("已耗 ≤ 上限", spent <= maxc, "已耗=%d 上限=%s" % (spent, maxc)))
        results.append(("已耗+本次预计 ≤ 上限", projected <= maxc,
                        "%d + %d×%s = %d ≤ %s" % (spent, plan, unit, projected, maxc)))
        if projected <= maxc:
            print("剩余预算: %d 积分（上限 %s - 已耗 %d）" % (maxc - spent, maxc, spent))
    else:
        results.append(("已耗 ≤ 上限", False, "余额、授权或计划缺失，无法计算"))
        results.append(("已耗+本次预计 ≤ 上限", False, "余额、授权或计划缺失，无法计算"))

    fails = [r for r in results if not r[1]]
    for n, p, d in results:
        print("  [%s] %s | %s" % ("PASS" if p else "FAIL", n, d))
    print("GATE_SUMMARY: total=%d pass=%d fail=%d" % (len(results), len(results) - len(fails), len(fails)))
    sys.exit(1 if fails else 0)

if __name__ == "__main__":
    main()
