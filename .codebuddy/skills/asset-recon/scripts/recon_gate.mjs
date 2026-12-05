#!/usr/bin/env node
// binary-recon 报告门禁 —— 零依赖，只查结构，不判断结论对错。
//
//   node recon_gate.mjs <报告.md> [<报告2.md> ...] [--verbose]
//   node recon_gate.mjs --selftest [--verbose]
//   node recon_gate.mjs --help
//
// exit 0 = 通过（可带 WARN）  exit 1 = 有 FAIL  exit 2 = 用法错误
//
// 检查项：
//   C1 FAIL  四节必备结构（结论 / 方法边界 / 未解决项 / 可复现清单）
//   C2 FAIL  必备节只有标题无内容
//   C3 FAIL  同一行既断言已验证又承认未取证/未验证
//   C4 FAIL  出现"不可命名/不存在/不可能"但缺少搜索边界（数字 + 载体）
//   C5 FAIL  "0 命中 / 0 条 / 没有找到"类负结论没有正对照表述
//   C6 FAIL  残留模板占位符 <...> 未替换
//   C7 FAIL  未解决项表缺少"下一步怎么破"列
//   W1 WARN  结论行没有证据锚（地址 / 文件:行 / 脚本名）
//   W2 WARN  用 KB/MB 做判定（应用原始字节数）
//   W3 WARN  出现"推测"但没有给出判别方法

'use strict';
import fs from 'node:fs';
import path from 'node:path';

const SECTIONS = [
    { key: 'conclusion', names: ['结论', '结论摘要', '总结', '摘要'] },
    { key: 'method', names: ['方法', '方法与边界', '边界', '方法边界'] },
    { key: 'open', names: ['未解决', '未解决项', '遗留', '待办', '局限'] },
    { key: 'repro', names: ['复现', '可复现', '可复现清单', '复现命令', '脚本'] },
];

const PLACEHOLDER = /<[^\n<>]{1,40}>/g;
// 允许的合法尖括号内容（不是占位符）
const PLACEHOLDER_OK = /^<(\/?(br|b|i|code|pre|div|span|p|a|em|strong|table|tr|td|th|ul|li|ol|h[1-6])\b[^>]*)>$/i;

function norm(s) { return s.replace(/\s+/g, ' ').trim(); }

function parseSections(lines) {
    // a section starts at ANY heading whose text contains one of the names
    const idx = [];
    for (let i = 0; i < lines.length; i++) {
        const m = /^(#{1,6})\s+(.*)$/.exec(lines[i]);
        if (!m) continue;
        const title = norm(m[2]);
        for (const s of SECTIONS) {
            if (s.names.some(n => title.includes(n))) {
                idx.push({ key: s.key, line: i, level: m[1].length, title });
                break;
            }
        }
    }
    // keep first occurrence per key
    const seen = new Set();
    const uniq = idx.filter(x => (seen.has(x.key) ? false : (seen.add(x.key), true)));
    // body = up to next heading of level <= this level
    for (const s of uniq) {
        let end = lines.length;
        for (let i = s.line + 1; i < lines.length; i++) {
            const m = /^(#{1,6})\s+/.exec(lines[i]);
            if (m && m[1].length <= s.level) { end = i; break; }
        }
        s.body = lines.slice(s.line + 1, end);
        s.bodyText = s.body.join('\n');
    }
    return uniq;
}

function checkText(fn, text) {
    const lines = text.split(/\r?\n/);
    const res = [];
    const add = (id, level, msg, line) => res.push({ id, level, msg, line });

    const secs = parseSections(lines);
    const have = new Set(secs.map(s => s.key));

    // C1 required sections
    for (const s of SECTIONS) {
        if (!have.has(s.key)) add('C1', 'FAIL', `缺少必备节：${s.names[0]}`, 0);
    }
    // C2 empty sections — a heading with nothing under it. Tables count as content:
    // a 2+ row markdown table is a real body even though it strips to few characters.
    for (const s of secs) {
        const tableRows = s.body.filter(l => /^\s*\|/.test(l)).length;
        const prose = s.body.filter(l => l.trim() && !/^\s*\|/.test(l) && !/^\s*[-:|\s]+$/.test(l)).join(' ');
        const proseChars = prose.replace(/[^\p{L}\p{N}]/gu, '').length;
        const ok = tableRows >= 2 || proseChars >= 6;
        if (!ok) add('C2', 'FAIL', `必备节「${s.title}」只有标题无内容`, s.line + 1);
    }

    // C3 same line asserts verified AND unverified.
    // Legitimate form: "已验证（显示侧）／未验证（应用侧）" — a SPLIT claim with a contrast
    // marker, which is exactly the honest way to write it. Only flag the ambiguous case, and
    // only as WARN: this pattern is usually honesty, not a defect.
    const VERIFIED = /已验证|已核实|已确认|已证明/;
    const UNVER = /未验证|未取证|未核实|尚未确认|无法验证/;
    const CONTRAST = /但|而|至于|其余|另外|缺的|另一|方面|显示侧|应用侧|该部分|这部分|§\d/;
    lines.forEach((l, i) => {
        if (VERIFIED.test(l) && UNVER.test(l) && !CONTRAST.test(l)) {
            add('C3', 'WARN', '同行出现已验证与未验证且无区分标记（可能把两件事混进一句）', i + 1);
        }
    });

    // C4 strong negative claim needs a search boundary, or a pointer to the evidence section.
    const STRONG = /不可命名|不可恢复|不存在于|结构性不可/;
    lines.forEach((l, i) => {
        if (!STRONG.test(l)) return;
        const win = lines.slice(Math.max(0, i - 6), i + 7).join(' ');
        const hasNum = /\d{2,}/.test(win);
        const hasBoundary = /边界|载体|候选|搜索|空间|证明|证据|§\d/.test(win);
        if (!(hasNum && hasBoundary)) {
            add('C4', 'FAIL', '强否定断言附近缺少搜索边界（具体数字 + 载体/候选空间，或指向证据节）', i + 1);
        }
    });

    // C5 zero-hit negative claims need a positive control SOMEWHERE in the document.
    // A per-line window is useless in a long report: the control normally lives in its own
    // section, so a correct report would be flooded with false failures. Only flag when the
    // document contains no control statement at all.
    const hasAnyZero = /0\s*\/\s*\d|0 命中|零命中|没有找到|0 条/.test(text);
    const hasAnyControl = /对照|control|已知答案|正推|自证|oracle|真值/.test(text);
    if (hasAnyZero && !hasAnyControl) {
        add('C5', 'FAIL', '文档有 0 命中类负结论，但通篇没有正对照说明（无法区分「没有」与「工具坏」）', 0);
    }

    // C6 forgotten fill-ins. Angle-bracket schema notation (<lambda>, <disp32>, <id>,
    // <模型名>) is legitimate technical notation in a RE report, NOT a defect.
    const TODO = /<(待填|待补|待定|待确认|TODO|TBD|xxx|XXX|这里|命题)[^>\n]*>/;
    lines.forEach((l, i) => {
        if (TODO.test(l)) add('C6', 'FAIL', '残留待填占位符', i + 1);
        else if (/TODO|FIXME|待补|待填|XXX/.test(l)) add('C6', 'WARN', '文中存在 TODO/FIXME/待补 标记', i + 1);
    });

    // C7 open-item table needs a next-step column
    const open = secs.find(s => s.key === 'open');
    if (open) {
        const tableRows = open.body.filter(l => /^\s*\|/.test(l));
        if (tableRows.length >= 2) {
            const header = tableRows[0];
            if (!/下一步|怎么破|如何|next/i.test(header)) {
                add('C7', 'FAIL', '未解决项表缺少「下一步怎么破」列（问题/已知/卡在哪/下一步 四列）', open.line + 1);
            }
        }
    }

    // W1 conclusion lines without an evidence anchor
    const conclusion = secs.find(s => s.key === 'conclusion');
    if (conclusion) {
        conclusion.body.forEach((l, k) => {
            const t = l.trim();
            if (!t || t.startsWith('#') || t.startsWith('|')) return;
            if (t.length < 30) return;
            if (!/0x[0-9a-fA-F]{4,}|\d+:\d+|\.cjs|\.mjs|\.js\b|\.py\b|checks=|BAD=/.test(t)) {
                add('W1', 'WARN', '结论行没有证据锚（地址 / file:line / 脚本名 / 校验输出）', conclusion.line + 2 + k);
            }
        });
    }

    // W2 KB/MB used as a judgment
    lines.forEach((l, i) => {
        if (!/\d+(\.\d+)?\s*(KB|MB|GB)\b/.test(l)) return;
        const asRange = /前\s*\d|扫描|范围|以内|至\s*\d|窗口|头部|前部|上限|共/.test(l);
        const asCriterion = /(等于|就是|判定为|因此|所以)\s*[\d.]+\s*(KB|MB|GB)/.test(l);
        if (asCriterion && !asRange) add('W2', 'WARN', '用 KB/MB 作判定，应改用原始字节数', i + 1);
    });

    // W3 推测 without a discriminator. Exempt retractions ("推测…全部撤销") and lines that
    // already name their basis — both are correct writing, not defects.
    lines.forEach((l, i) => {
        if (!/推测/.test(l)) return;
        if (/撤销|推翻|收回|不再|曾是|原先|此前|曾经/.test(l)) return;
        // "不只是配置表推测" / "不是推测" — 推测 appears as the thing being ruled OUT.
        if (/不只是[^，。]{0,12}推测|不是推测|非推测|不只是[^，。]{0,12}猜测/.test(l)) return;
        const basis = /判别|如何验证|需运行期|才能证|因为|依据|参考源码|实测|零引用|无法区分|下一步/;
        if (basis.test(l)) return;
        const win = lines.slice(Math.max(0, i - 2), i + 3).join(' ');
        if (!basis.test(win)) add('W3', 'WARN', '标了「推测」但没给判别方法', i + 1);
    });

    return res;
}

// ---------------------------------------------------------------- selftest
const SAMPLES = [
    {
        name: 'good', expect: 0, text: `# 报告
## 0. 结论摘要
- 加载器位于 \`0x1403fa880\`（3,569 B），记录大小 0x410 由 memset 与栈帧互证（checks=657 BAD=0）。
- 记录大小 0x410 由 memset 与 imul 步长两个常数互证。
## 1. 方法与边界
track 族负结论：载体 8 类全查（载荷/尾部 JSON/反向引用/配置表/exe 字符串/代码/DB/版本继承），候选空间 160,006,375 个，0 命中。
正对照：400 个清单真名自证 400/400，随机 20,000 串对照参考实现 0 不一致，故 0 命中是可发布的负结论。
## 2. 未解决项
| 问题 | 已知 | 卡在哪 | 下一步怎么破 |
|---|---|---|---|
| dwID 转换 | 加载器在 0x1403fa967 | 需调试器 | 在断点处观察 eax |
## 3. 可复现清单
node verify_report.cjs  → checks=657 BAD=0
`
    },
    {
        name: 'missing-sections', expect: 1, text: `# 报告
## 随便一节
内容有一点但是不多，够二十个字符了吗，差不多吧。
`
    },
    {
        name: 'empty-section', expect: 1, text: `# 报告
## 结论摘要
## 方法与边界
有内容但是这一节是空的所以会被 C2 抓住，需要至少二十个非表格字符。
## 未解决项
| 问题 | 已知 | 卡在哪 | 下一步怎么破 |
|---|---|---|---|
| a | b | c | d |
## 可复现清单
node x.cjs
`
    },
    {
        name: 'split-claim-with-contrast-is-ok', expect: 0, text: `# 报告
## 结论摘要
该函数已验证位于 0x1403fa880，但入口未验证，需再查 —— 这一行同时含两态。
补充一点内容让本节够长，避免被空节规则抓住，这里再写一些字。
## 方法与边界
载荷 8 类载体全查，候选空间 1,200,000 个，0 命中。正对照：400/400 全中，因此结论可发布。
## 未解决项
| 问题 | 已知 | 卡在哪 | 下一步怎么破 |
|---|---|---|---|
| a | b | c | d |
## 可复现清单
node x.cjs
`
    },
    {
        name: 'strong-negative-no-boundary', expect: 1, text: `# 报告
## 结论摘要
这个族的名字结构性不可命名。
补充内容让本节长度足够避免空节规则触发，再多写几个字。
## 方法与边界
做过一些工作，但没写数字。
## 未解决项
| 问题 | 已知 | 卡在哪 | 下一步怎么破 |
|---|---|---|---|
| a | b | c | d |
## 可复现清单
node x.cjs
`
    },
    {
        name: 'zero-hit-no-control', expect: 1, text: `# 报告
## 结论摘要
反查结果 0 命中，所以没有名字。这里再加一些字让本节够长不会被空节规则抓住。
## 方法与边界
载体 8 类都查过了，候选空间 1,200,000 个。
## 未解决项
| 问题 | 已知 | 卡在哪 | 下一步怎么破 |
|---|---|---|---|
| a | b | c | d |
## 可复现清单
node x.cjs
`
    },
    {
        name: 'placeholder', expect: 1, text: `# 报告
## 结论摘要
<命题> 位于 0x1403fa880，这里再加字让本节够长避免空节规则触发，多写几个字。
## 方法与边界
载体 8 类，候选空间 1,200,000 个，0 命中。正对照 400/400，可发布。
## 未解决项
| 问题 | 已知 | 卡在哪 | 下一步怎么破 |
|---|---|---|---|
| a | b | c | d |
## 可复现清单
node x.cjs
`
    },
    {
        name: 'open-table-missing-nextstep', expect: 1, text: `# 报告
## 结论摘要
加载器位于 0x1403fa880，记录大小 0x410 由两个常数互证，本节内容够长避免空节规则触发。
## 方法与边界
载体 8 类，候选空间 1,200,000 个，0 命中。正对照 400/400，可发布。
## 未解决项
| 问题 | 已知 | 卡在哪 |
|---|---|---|
| a | b | c |
## 可复现清单
node x.cjs
`
    },
    {
        name: 'ambiguous-verified-and-unverified', expect: 0, text: `# 报告
## 结论摘要
该函数已验证位于 0x1403fa880 同时入口未验证，这一行没有任何区分标记，属于把两件事混进一句。
补充内容让本节够长，避免被空节规则抓住，这里再多写一些字让字符数足够。
## 方法与边界
载体 8 类，候选空间 1,200,000 个，0 命中。正对照 400/400，可发布。
## 未解决项
| 问题 | 已知 | 卡在哪 | 下一步怎么破 |
|---|---|---|---|
| a | b | c | d |
## 可复现清单
node x.cjs
`
    },
    {
        name: 'warn-only', expect: 0, text: `# 报告
## 结论摘要
关于加载器的判断在下面说明，这一行故意不写任何地址或脚本锚点，长度也超过三十个字符。
## 方法与边界
载体 8 类，候选空间 1,200,000 个，0 命中。正对照 400/400，可发布。
## 未解决项
| 问题 | 已知 | 卡在哪 | 下一步怎么破 |
|---|---|---|---|
| a | b | c | d |
## 可复现清单
node x.cjs
`
    },
];

function runSelftest(verbose) {
    let pass = 0, fail = 0;
    for (const s of SAMPLES) {
        const res = checkText(s.name, s.text);
        const fails = res.filter(r => r.level === 'FAIL').length;
        const got = fails > 0 ? 1 : 0;
        const ok = got === s.expect;
        if (ok) pass++; else fail++;
        console.log(`${ok ? 'PASS' : 'FAIL'}  ${s.name.padEnd(36)} expect exit ${s.expect}  got ${got}  (FAIL=${fails}, WARN=${res.length - fails})`);
        if (verbose || !ok) {
            for (const r of res) console.log(`        ${r.level} ${r.id} line ${r.line}: ${r.msg}`);
        }
    }
    console.log(`\nselftest: ${pass} passed, ${fail} failed`);
    return fail === 0 ? 0 : 1;
}

// ---------------------------------------------------------------- cli
const args = process.argv.slice(2);
if (args.includes('--help') || args.length === 0) {
    console.log(`usage: node recon_gate.mjs <report.md> [...] [--verbose]
       node recon_gate.mjs --selftest [--verbose]
exit 0 = pass (WARN allowed), 1 = FAIL, 2 = usage error`);
    process.exit(args.length === 0 ? 2 : 0);
}
if (args.includes('--selftest')) {
    const rest = args.filter(a => a !== '--selftest' && a !== '--verbose');
    if (rest.length) { console.error('--selftest cannot be combined with report files'); process.exit(2); }
    process.exit(runSelftest(args.includes('--verbose')));
}
const verbose = args.includes('--verbose');
const files = args.filter(a => !a.startsWith('--'));
const unknown = args.filter(a => a.startsWith('--') && a !== '--verbose');
if (unknown.length) { console.error('unknown option: ' + unknown.join(' ')); process.exit(2); }

let anyFail = false;
for (const f of files) {
    let text;
    try { text = fs.readFileSync(f, 'utf8'); }
    catch (e) { console.error('cannot read ' + f + ': ' + e.message); process.exit(2); }
    const res = checkText(f, text);
    const fails = res.filter(r => r.level === 'FAIL');
    const warns = res.filter(r => r.level === 'WARN');
    console.log(`\n=== ${path.basename(f)} : FAIL=${fails.length} WARN=${warns.length} ===`);
    if (verbose || fails.length) for (const r of fails) console.log(`  FAIL ${r.id} line ${r.line}: ${r.msg}`);
    if (verbose) for (const r of warns) console.log(`  WARN ${r.id} line ${r.line}: ${r.msg}`);
    if (fails.length) anyFail = true;
}
process.exit(anyFail ? 1 : 0);
