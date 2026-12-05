---
description: 本项目环境口径：端侧 ini 的 DSN_NAME 必须等于当前库集合前缀；禁为消 IM002 改 DSN 名或指向本机
alwaysApply: true
enabled: true
---

# 本项目环境口径

**通用纪律不在这里重复** —— 口径先报备 / 动前留原值 / 改过打标 / 先改自己再修错 / 用户指出先自查 = 用户级 `~/.codebuddy/rules/self-reflect-before-fix.md`（`alwaysApply`，跨项目生效）。

本项目特有（2026-11-03 踩到）：

- 端侧 `ops/program/script/*.ini` 的 `DSN_NAME_*` 必须等于**当前库集合前缀**（口径：DSN 名 = 库集合前缀 + ini 原名；切库集合 = 只改 ini 这一处）。
- **禁止**为了消 `IM002` 去改 DSN 名或把 DSN 指向本机：`IM002` 只表示「该视图里没有这个 DSN」。正确动作 = 按**当前库集合前缀**在缺的那个视图（7 端 32 位 / 第 8 端 64 位）**补建同名 DSN**，实例与库名照库集合，一个字段都不改；改完用 `CheckDsnAlign` 回读。
- 失败实录：把库集合 `local_` 的端侧 DSN 改成无前缀、指向本机库 → 之后拿改动后的库当事实去反驳用户（改口径 + 拿污染现场当证据，两错叠加）。
- 判据全文 = `.ai/conventions/database.md` §库集合。
