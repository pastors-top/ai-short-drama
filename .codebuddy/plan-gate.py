"""开发计划门禁（D7）。固化为可复跑工具：改完 .doc 后直接跑，不要先重建索引。"""
import os, re, sys

ROOT = r"d:\_code\_pastors\ai-short-drama"
DOC = os.path.join(ROOT, ".doc")
AI = os.path.join(ROOT, ".codebuddy")
WL = {"待填", "计划中", "进行中", "完成", "唤醒观察", "搁置", "已作废"}
results = []


def chk(name, ok, detail=""):
    results.append((name, bool(ok), detail))


def rb(p):
    return open(p, "rb").read()


def strip_fences(t):
    out, infence = [], False
    for line in t.splitlines():
        if line.strip().startswith("```"):
            infence = not infence
            continue
        if not infence:
            out.append(line)
    return "\n".join(out)


def slug(h):
    s = h.strip().lower()
    s = re.sub(r"[^\w\u4e00-\u9fff\- ]", "", s)
    return re.sub(r"\s+", "-", s)


files = []
for base, _, fs in os.walk(DOC):
    for f in fs:
        if f.endswith(".md"):
            files.append(os.path.join(base, f))
texts = {p: rb(p).decode("utf-8") for p in files}
main_path = os.path.join(DOC, "开发计划.md")

enc_bad = []
for p in files:
    b = rb(p)
    if b.startswith(b"\xef\xbb\xbf") or b.count(b"\r\n"):
        enc_bad.append(os.path.basename(p))
chk("编码 UTF-8 无 BOM + 纯 LF", not enc_bad, "; ".join(enc_bad) or "%d 个文件均符合" % len(files))

defs = {}
for p, t in texts.items():
    for m in re.finditer(r"(?m)^#{2,4}\s+(P-[0-9A-Za-z-]+)", strip_fences(t)):
        defs.setdefault(m.group(1), []).append(p)
real = {k: v for k, v in defs.items() if re.match(r"^P-(\d{12}|\d{8}-\d{2,})$", k)}
bad_fmt = [k for k in defs if k not in real]
dup = {k: v for k, v in real.items() if len(v) > 1}
chk("编号唯一", not dup, str(dup) or "%d 个真实编号各 1 个定义位" % len(real))
chk("编号格式", not bad_fmt, str(bad_fmt) or "占位符在代码块内，已排除")

main = texts[main_path]
table = {}
for m in re.finditer(r"^\|\s*\[(P-\d{12})\]\([^)]*\)\s*\|\s*P\d\s*\|[^|]*\|\s*([^|]+?)\s*\|", main, re.M):
    table[m.group(1)] = m.group(2).strip()
item, ledger = {}, []
for p, t in texts.items():
    st = strip_fences(t)
    for m in re.finditer(r"(?m)^### (P-\d{12})[^\n]*\n(.*?)(?=^### |\Z)", st, re.S):
        pid, body = m.group(1), m.group(2)
        sm = re.search(r"(?m)^- 状态:\s*(.+)$", body)
        if sm:
            item[pid] = sm.group(1).strip()
        if "【执行台账】" in body:
            ledger.append(pid)
bad_val = {k: v for k, v in item.items() if v not in WL}
mismatch = ["%s 总表=%s 正文=%s" % (k, table.get(k), v) for k, v in item.items() if table.get(k) not in (None, v)]
chk("状态一致 ★", not mismatch and set(item) == set(table), "; ".join(mismatch) or "总表 %d 行 = 正文 %d 条" % (len(table), len(item)))
chk("状态值合法", not bad_val, str(bad_val) or "全部为白名单裸值")
chk("台账滞留 ★", not ledger, str(ledger) or "无台账段")
chk("完成滞留", not [k for k, v in item.items() if v == "完成"], "活动侧无 完成 条目")
chk("独立文件残留", not [f for f in os.listdir(DOC) if "唤醒观察" in f], "无 开发计划-唤醒观察.md")

link_re = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
bad_links = []
for p, t in texts.items():
    for m in link_re.finditer(strip_fences(t)):
        target = m.group(1)
        if target.startswith(("http://", "https://")):
            continue
        path, _, anchor = target.partition("#")
        full = os.path.normpath(os.path.join(os.path.dirname(p), path))
        if not os.path.exists(full):
            bad_links.append("%s -> %s (文件不存在)" % (os.path.basename(p), target))
        elif anchor and anchor not in {slug(h) for h in re.findall(r"(?m)^#{1,6}\s+(.+)$", strip_fences(rb(full).decode("utf-8")))}:
            bad_links.append("%s -> %s (锚点不命中)" % (os.path.basename(p), target))
chk("链接与锚点", not bad_links, "; ".join(bad_links) or "全部相对链接与 #锚点 命中")

idx_path = os.path.join(AI, "plan-index.md")
idx = rb(idx_path).decode("utf-8")
idx_bad = []
for m in re.finditer(r"^\|\s*(P-\d{12})\s*\|[^|]*\|[^|]*\|\s*([^|]+?)\s*\|", idx, re.M):
    pid, loc = m.group(1), m.group(2).strip()
    path, _, anchor = loc.partition("#")
    full = os.path.normpath(os.path.join(ROOT, path))
    if not os.path.exists(full):
        idx_bad.append("%s 文件不存在" % loc)
    elif anchor not in {slug(h) for h in re.findall(r"(?m)^#{1,6}\s+(.+)$", strip_fences(rb(full).decode("utf-8")))}:
        idx_bad.append("%s 锚点不命中" % loc)
    if pid not in real:
        idx_bad.append("%s 无定义位" % pid)
chk("索引有效", not idx_bad, "; ".join(idx_bad) or "位置列全部命中标题锚")
chk("索引体量", len(rb(idx_path)) <= 32 * 1024, "%d B" % len(rb(idx_path)))

mentioned = set()
for p, t in texts.items():
    mentioned |= set(re.findall(r"P-\d{12}", strip_fences(t)))
mentioned |= set(re.findall(r"P-\d{12}", idx))
chk("孤儿编号", not (mentioned - set(real)), str(sorted(mentioned - set(real))) or "提到的编号都有定义位")
plan_files = [p for p in files if not os.path.basename(p).startswith("AI短剧平台_")]
big = {os.path.basename(p): len(rb(p)) for p in plan_files if len(rb(p)) > 32 * 1024}
chk("体量", not big and len(rb(main_path)) <= 256 * 1024, str(big) or "计划体系单册均 <32 KB；总纲 %d B" % len(rb(main_path)))

fails = [n for n, ok, _ in results if not ok]
for n, ok, d in results:
    print("%s | %s | %s" % ("PASS" if ok else "FAIL", n, d))
print("GATE_SUMMARY: total=%d pass=%d fail=%d" % (len(results), len(results) - len(fails), len(fails)))
sys.exit(1 if fails else 0)
