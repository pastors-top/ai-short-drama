#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""小说一致性检查器（通用，不绑定任何一部作品）。

用途：把「字数/禁用词」之外、创作自检最容易漏掉的四类问题变成可复算的清单：
  1. 价目与硬设定对不上（数量级错误、同一物价两套口径）
  2. 同一章内短时距与长时距词打架（「前儿回来」vs「这三个月夜里坐起来」）
  3. 同一让利项被承诺两次（「后脖子不贴」又说「后脖子少贴两张」）
  4. 章末抛出的新专名全卷不再回收（钩子悬空）

它只出清单，不判放行、不改文件。严重度：
  HIGH  数字/口径冲突，概率高，必须人工核并给改法
  MED   内部矛盾候选，需要读上下文确认
  LOW   提示，可能是有意设计

用法：
  python novel_consistency.py --novel <小说目录> --chapter <正文文件>
  python novel_consistency.py --novel <小说目录> --chapter <正文文件> --script <改编稿>
  python novel_consistency.py --novel <小说目录> --all

参数：
  --novel    小说根目录（其下有 01-世界观.md / 14-硬设定*.md / 正文/ 等）
  --chapter  单个正文文件；与 --all 二选一
  --all      扫 正文/ 下全部 .md
  --script   可选的改编稿（剧本/提示词），检查其中「」台词是否为原文字串
  --banned   可选，禁用词文件（每行一个）
  --min-cjk / --max-cjk  字数门禁，默认 2000 / 3600
  --json     可选，把结果写成 JSON
"""

import argparse
import json
import os
import re
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

CJK = re.compile(r"[\u4e00-\u9fff]")

DEFAULT_BANNED = [
    "不禁", "缓缓", "仿佛", "宛如", "似乎", "嘴角勾起", "勾起一抹",
    "瞳孔骤缩", "瞳孔微缩", "空气仿佛凝固", "意味深长", "若有所思",
    "不由得", "总而言之", "这一切",
]

# 数字：阿拉伯 / 中文 / 「半」
NUM = r"(?:[0-9]+(?:\.[0-9]+)?|[零〇一二三四五六七八九十百千万两]+|半)"
# 计量单位（长的在前，避免「个月」被「月」吃掉）
UNITS = [
    "个月", "文", "两", "亩", "石", "斗", "升", "页", "个", "对", "斤", "尺", "寸",
    "步", "天", "年", "月", "日", "岁", "人", "具", "场", "张", "条", "块", "只",
    "副", "口", "座", "份", "里", "指", "遍", "声",
]
UNIT_RE = "|".join(UNITS)
NUM_UNIT = re.compile(r"(%s)\s*(%s)" % (NUM, UNIT_RE))

CN_DIGIT = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
            "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
CN_UNIT = {"十": 10, "百": 100, "千": 1000}


def cn2num(s):
    """中文数字转 float。支持 三两 / 四十七 / 两百 / 一万 / 半。"""
    s = s.strip()
    if s == "半":
        return 0.5
    if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", s):
        return float(s)
    total, section, cur = 0.0, 0.0, 0.0
    for ch in s:
        if ch in CN_DIGIT:
            cur = CN_DIGIT[ch]
        elif ch in CN_UNIT:
            unit = CN_UNIT[ch]
            if cur == 0:
                cur = 1
            section += cur * unit
            cur = 0
        elif ch == "万":
            section = (section + cur) * 10000
            total += section
            section, cur = 0.0, 0.0
        else:
            return None
    return total + section + cur


def read(path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return f.read()


def lines_of(text):
    return text.split("\n")


def cjk_count(text):
    return len(CJK.findall(text))


def split_lines(text):
    return [(i + 1, ln) for i, ln in enumerate(lines_of(text))]


# ---------- 价目表 ----------

def core_name(raw):
    """把表格第一列的物名压成核心词：薄棺一副 -> 薄棺；一亩中田 -> 中田；纸马（接榫款） -> 纸马。"""
    s = re.sub(r"\*\*|`", "", raw).strip()
    s = re.sub(r"[（(].*?[)）]", "", s).strip()
    s = re.sub(r"^(?:[零〇一二三四五六七八九十百千万两]+)", "", s)
    s = re.sub(r"(?:的年俸|一亩|一副|一石|一场|一对|一个|八人|一匹|一口|一座|一份|一具)$", "", s)
    s = re.sub(r"^(?:亩|匹|个|副|座|份|具|场|口|石|对|人|条|张|只|块)", "", s)
    return s.strip()


def parse_prices(doc_paths):
    """从设计文档的 markdown 表格抽价目。返回 [(核心词, 值_文, 原单位, 原行, 源文件, per_mu)]"""
    out = []
    for p in doc_paths:
        text = read(p)
        for ln_no, ln in split_lines(text):
            if not ln.strip().startswith("|"):
                continue
            cells = [c.strip() for c in ln.strip().strip("|").split("|")]
            if len(cells) < 2:
                continue
            name_raw = cells[0]
            value_cell = re.sub(r"(?<=\d),(?=\d)", "", cells[1])
            m = NUM_UNIT.search(value_cell)
            if not m:
                continue
            val = cn2num(m.group(1))
            unit = m.group(2)
            if val is None:
                continue
            if unit == "两":
                val_wen = val * 1000.0
            elif unit == "文":
                val_wen = val
            else:
                continue
            name = core_name(name_raw)
            if not name or len(name) > 8 or re.fullmatch(r"[\d\W_]+", name):
                continue
            per_mu = ("亩" in name_raw)
            out.append({
                "name": name, "value": val_wen, "unit": unit, "raw": ln_no,
                "src": os.path.basename(p), "per_mu": per_mu,
                "raw_name": re.sub(r"\*\*|`", "", name_raw).strip(),
            })
    # 同名取第一条（价目表通常唯一；多档款在 name 上已带说明，压成同核心词后保留最小价）
    best = {}
    for it in out:
        k = it["name"]
        if k not in best or it["value"] < best[k]["value"]:
            best[k] = it
    return list(best.values())


# ---------- 检查 ----------

def check_prices(chapter_text, prices):
    findings = []
    # 规则 1：N 两买/能买 M 亩 → 单价，比亩价（允许一句里隔几十字，如「三两银子……能买一副薄棺，能买九亩旱地」）
    mu_prices = [p for p in prices if p["per_mu"]]
    for m in re.finditer(r"(%s)\s*两[^。！？\n]{0,40}?(?:能买|可买|买|换|置)\s*(%s)\s*亩" % (NUM, NUM), chapter_text):
        total = cn2num(m.group(1))
        mu = cn2num(m.group(2))
        if not total or not mu:
            continue
        unit_price = total * 1000.0 / mu
        for p in mu_prices:
            ref = p["value"]  # 文/亩
            if ref <= 0:
                continue
            ratio = max(unit_price, ref) / max(min(unit_price, ref), 1e-9)
            if ratio >= 3:
                findings.append({
                    "sev": "HIGH", "kind": "价目/地价",
                    "line": m.group(0),
                    "detail": "「{t}两买{mu}亩」折 {u:.0f} 文/亩；价目表「{n}」为 {r:.0f} 文/亩（{src}:{ln}），偏差 {x:.1f} 倍".format(
                        t=m.group(1), mu=m.group(2), u=unit_price, n=p["raw_name"], r=ref,
                        src=p["src"], ln=p["raw"], x=ratio),
                    "advice": "改正文的亩数或改价目表，二者取一；注意别只改一处",
                })
    # 规则 2：价目物名在正文出现 → 取附近 25 字的金额比对
    for p in prices:
        if p["per_mu"] or len(p["name"]) < 2:
            continue
        for m in re.finditer(re.escape(p["name"]), chapter_text):
            s = max(0, m.start() - 12)
            window = chapter_text[s:m.end() + 12]
            # 习语里的「一文」不算价：压下来一文是一文 / 不值一文
            if re.search(r"一文是一文|不值一文|一个钱", window):
                continue
            # 债权/抵账语境不是「这件货的售价」：欠三两 / 借三两 / 抵三两 / 作价
            if re.search(r"欠|借|抵|作价|赊|押", window):
                continue
            amounts = []
            for a in NUM_UNIT.finditer(window):
                v = cn2num(a.group(1))
                if v is None:
                    continue
                if a.group(2) == "两":
                    amounts.append(v * 1000.0)
                elif a.group(2) == "文":
                    amounts.append(v)
            if not amounts:
                continue
            near = min(amounts, key=lambda x: abs(x - p["value"]))
            if near <= 0:
                continue
            ratio = max(near, p["value"]) / max(min(near, p["value"]), 1e-9)
            if ratio >= 3:
                findings.append({
                    "sev": "HIGH", "kind": "价目/" + p["name"],
                    "line": window.replace("\n", " "),
                    "detail": "正文提到「{n}」附近金额 {a:.0f} 文；价目表为 {b:.0f} 文（{src}:{ln}），偏差 {x:.1f} 倍".format(
                        n=p["name"], a=near, b=p["value"], src=p["src"], ln=p["raw"], x=ratio),
                    "advice": "核这一处是笔误、还是价目表该改；同一条物价全书只能一个口径",
                })
    # 去重（同一文本重复命中）
    seen, uniq = set(), []
    for f in findings:
        k = (f["kind"], f["detail"])
        if k in seen:
            continue
        seen.add(k)
        uniq.append(f)
    return uniq


SHORT_TIME = ["前儿", "前天", "昨儿", "昨天", "今儿", "今天", "方才", "刚才"]
# 只认「这N个月」「N个月来」；「四个月的粮」是持续量，不是时距
LONG_TIME = [r"这\s*%s\s*个月" % NUM, r"%s\s*个月来" % NUM]


def check_time(chapter_text, ln_map):
    """短时距 + 长时距共现。实体是否同一，脚本判不准，所以只给 LOW 并列出两处原文，交人工。"""
    findings = []
    shorts = [(w, m.start()) for w in SHORT_TIME for m in re.finditer(w, chapter_text)]
    longs = []
    for pat in LONG_TIME:
        for m in re.finditer(pat, chapter_text):
            longs.append((m.group(0), m.start()))
    if not shorts or not longs:
        return findings

    def ln_of(pos):
        return chapter_text.count("\n", 0, pos) + 1

    # 只报距离最近的一对，避免同一章刷出一堆提示
    w, sp = min(shorts, key=lambda x: abs(x[1] - min(longs, key=lambda y: abs(y[1] - x[1]))[1]))
    wl, lp = min(longs, key=lambda x: abs(x[1] - sp))
    findings.append({
        "sev": "LOW", "kind": "时间口径（需人判）",
        "line": "第 {0} 行「{1}」 / 第 {2} 行「{3}」".format(ln_of(sp), w, ln_of(lp), wl),
        "detail": "同章有短时距「{0}」（相距 {1} 字）与长时距「{2}」。若二者指同一人则为矛盾；指不同实体（如「窝头是昨天的」）可忽略".format(
            w, abs(sp - lp), wl),
        "advice": "读这两处：同一人 → 改一边（「这三个月回来过两趟」或「这三天夜里」）；不同人 → 忽略本行",
    })
    return findings


CONCESSION = ["不贴", "少贴", "少添", "不给", "白送", "送给", "让一文", "让两文",
              "省", "减", "倒贴", "白搭", "不收"]


def check_repeat_concession(chapter_text, ln_map):
    hits = {}
    for verb in CONCESSION:
        for m in re.finditer(re.escape(verb), chapter_text):
            head = chapter_text[max(0, m.start() - 12):m.start()]
            head = head.rstrip("我你他她这那就也还再都把给要")
            head = re.sub(r"(?:那一块|那块|那一段|那一片|这一块|这一|那块)$", "", head)
            head = head.rstrip("我你他她这那就也还再都把给的")
            cands = re.findall(r"([\u4e00-\u9fff]{2,4})$", head)
            if not cands:
                continue
            name = cands[-1]
            name = re.sub(r"^(?:我|你|他|她|这|那|把|给|的|了)", "", name)
            if len(name) < 2:
                continue
            hits.setdefault(name, []).append((verb, m.group(0)))
    findings = []
    for name, items in hits.items():
        if len(items) >= 2:
            lns = []
            for verb, _ in items:
                ln = next((n for n, l in ln_map if verb in l), 0)
                lns.append(str(ln))
            findings.append({
                "sev": "MED", "kind": "让利重复",
                "line": "第 {0} 行".format("/".join(lns)),
                "detail": "「{0}」在让利语境里出现 {1} 次（{2}）；同一项优惠说两遍，等于重复降价".format(
                    name, len(items), "、".join(v for v, _ in items)),
                "advice": "留一处，另一处换成别的让利项；否则读者会算成两次减价",
            })
    return findings


BAD_NAME_HEAD = set("了的他一她我你这那有是个和就都也还很又把被在从对向往让给说叫姓")
BAD_NAME_TAIL = set("了的他她我你这那有是个和就都也还很又把被在从对向往让给说叫姓")

# 常见姓（用于判断「叫X」抽到的是人名还是工艺名/口语）
SURNAMES = set(
    "赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张孔曹严华金魏陶姜"
    "戚谢邹喻柏水窦章云苏潘葛奚范彭郎鲁韦昌马苗凤花方俞任袁柳鲍史唐"
    "费廉岑薛雷贺倪汤滕殷罗毕郝邬安常乐于时傅皮卞齐康伍余元卜顾孟平"
    "黄和穆萧尹姚邵汪祁毛禹狄米贝明臧计伏成戴谈宋茅庞熊纪舒屈项祝董"
    "梁杜阮蓝闵席季麻强贾路娄危江童颜郭梅盛林刁钟徐邱骆高夏蔡田樊胡"
    "凌霍虞万支柯管卢莫房裘解应宗丁宣邓郁单杭洪包诸左石崔吉龚程邢裴"
    "陆荣翁荀羊惠甄封芮储靳段富巫乌焦巴牧山谷车侯全班秋仲伊宫宁仇栾"
    "暴甘厉戎祖武符刘景詹束龙叶幸司韶黎薄印宿白怀蒲从鄂索咸赖卓蔺屠"
    "蒙池乔阴苍双闻党翟谭贡劳姬申扶堵冉宰雍桑桂牛寿通边燕冀浦尚农温"
    "别庄晏柴瞿阎慕连茹习宦艾鱼容向古易慎戈廖庾终居衡步都耿满弘匡国"
    "文寇广禄东欧沃利蔚越隆师巩聂晁勾敖融冷辛阚简饶曾沙养鞠须丰巢关"
    "查荆红游权盖益桓阿"
)


def check_orphan_names(full_corpus, chapter_text, ln_map):
    """章内新出现的「叫X」专名，若全卷只出现一次 → 钩子悬空。"""
    findings = []
    for m in re.finditer(r"叫([\u4e00-\u9fff]{2,3})", chapter_text):
        name = m.group(1)
        if name[0] in BAD_NAME_HEAD or name[-1] in BAD_NAME_TAIL:
            continue
        if name[0] not in SURNAMES:
            continue
        if full_corpus.count(name) == 1:
            ln = next((n for n, l in ln_map if m.group(0) in l), 0)
            findings.append({
                "sev": "MED", "kind": "钩子回收",
                "line": "第 {0} 行「{1}」".format(ln, m.group(0)),
                "detail": "「{0}」全卷仅出现 1 次（就这一处），章末抛出后没有任何回收".format(name),
                "advice": "要么在后面某章补一次回收（哪怕是别人提一句），要么这一处不点名",
            })
    return findings


def check_dialogue(script_text, source_text):
    """只扫剧本的表格行（台词列在表格里）；正文段落里的引文不算台词。"""
    findings = []
    table_text = "\n".join(ln for ln in script_text.split("\n") if ln.startswith("|"))
    for m in re.finditer(r"「([^」]*)」", table_text):
        seg = m.group(1).strip()
        if len(CJK.findall(seg)) < 4:
            continue
        if seg not in source_text:
            findings.append({
                "sev": "HIGH", "kind": "台词逐字",
                "line": seg[:40],
                "detail": "改编稿台词不是原文的子串（改字或漏字）",
                "advice": "逐字回改，或明确标注为「摘要/画外心声」",
            })
    return findings


def run(args):
    novel = args.novel
    if not os.path.isdir(novel):
        print("小说目录不存在：%s" % novel)
        return 2

    design_docs = []
    for fn in sorted(os.listdir(novel)):
        if fn.endswith(".md") and re.match(r"^(01|07|09|14)-", fn):
            design_docs.append(os.path.join(novel, fn))
    prices = parse_prices(design_docs)

    # 全卷正文始终加载：钩子回收必须按全卷判，只查一章时也不能只看这一章
    all_chapters = []
    for root, _, files in os.walk(os.path.join(novel, "正文")):
        for fn in sorted(files):
            if fn.endswith(".md"):
                all_chapters.append(os.path.join(root, fn))
    if not all_chapters:
        print("没有找到正文文件")
        return 2

    chapters = [args.chapter] if args.chapter else all_chapters
    full_corpus = "\n".join(read(c) for c in all_chapters)
    banned = DEFAULT_BANNED
    if args.banned and os.path.isfile(args.banned):
        banned = [w.strip() for w in read(args.banned).split("\n") if w.strip()]

    all_findings = []
    print("== 价目表 ==")
    for p in prices:
        print("  {0:<10} {1:>8.0f} 文 {2}".format(p["name"], p["value"], "(按亩)" if p["per_mu"] else ""))
    if not prices:
        print("  （未在设计文档中找到价目表，价目检查跳过）")

    for ch in chapters:
        text = read(ch)
        ln_map = split_lines(text)
        print("\n== %s ==" % os.path.basename(ch))
        print("  CJK=%d  行数=%d" % (cjk_count(text), len(ln_map)))
        n_cjk = cjk_count(text)
        if n_cjk < args.min_cjk or n_cjk > args.max_cjk:
            all_findings.append({
                "sev": "HIGH", "kind": "字数", "line": os.path.basename(ch),
                "detail": "CJK %d 不在 %d-%d" % (n_cjk, args.min_cjk, args.max_cjk),
                "advice": "按门禁处理：补写或拆章，不得改标点凑数",
            })
        for w in banned:
            c = text.count(w)
            if c:
                all_findings.append({
                    "sev": "MED", "kind": "禁用词", "line": os.path.basename(ch),
                    "detail": "「%s」出现 %d 次" % (w, c),
                    "advice": "按反 AI 味规范改写为具体动作",
                })
        all_findings += check_prices(text, prices)
        all_findings += check_time(text, ln_map)
        all_findings += check_repeat_concession(text, ln_map)
        all_findings += check_orphan_names(full_corpus, text, ln_map)

    if args.script and os.path.isfile(args.script):
        print("\n== 改编稿台词核对 ==")
        script_text = read(args.script)
        src = read(args.chapter) if args.chapter else full_corpus
        all_findings += check_dialogue(script_text, src)

    print("\n== FINDINGS ==")
    if not all_findings:
        print("  （无）")
    for f in all_findings:
        print("  [{0}] {1} | {2}\n        {3}\n        → {4}".format(
            f["sev"], f["kind"], f["line"], f["detail"], f["advice"]))

    high = sum(1 for f in all_findings if f["sev"] == "HIGH")
    med = sum(1 for f in all_findings if f["sev"] == "MED")
    low = sum(1 for f in all_findings if f["sev"] == "LOW")
    print("\nSUMMARY high=%d med=%d low=%d total=%d" % (high, med, low, len(all_findings)))
    print("说明：本工具只出清单，不判放行；HIGH 必须逐条人工核并给改法，MED 需读上下文确认。")

    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(all_findings, f, ensure_ascii=False, indent=2)
        print("JSON 已写：%s" % args.json)
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--novel", required=True)
    ap.add_argument("--chapter")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--script")
    ap.add_argument("--banned")
    ap.add_argument("--min-cjk", type=int, default=2000)
    ap.add_argument("--max-cjk", type=int, default=3600)
    ap.add_argument("--json")
    args = ap.parse_args()
    if not args.chapter and not args.all:
        args.all = True
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
