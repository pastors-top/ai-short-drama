---
description: 口径权威链：配置与代码 > 文档 > 产物；H3 视频派单前由主控跑 video-baseline 体检，四层取证缺一层即视为调查未完成
alwaysApply: true
enabled: true
updatedAt: 2026-11-20T00:00:00.000Z
---

# 口径权威链与取证面（本项目）

## 1. 权威顺序（高 → 低）

1. **代码**：`workers/native-h3/native_h3/runtime.py` 的 `WEIGHTS` / `engine` / 硬约束断言；`workers/local-worker/worker.py` 的能力声明条件。代码是最终事实。
2. **配置**：`config/model-selection.json`（`video.family / checkpoint / runtime / runtime_status / runtime_limits`）。
3. **文档**：`.doc/开发计划/**`、`docs/contracts/**`、各 `README.md`。文档只用于定位，**不能作为口径结论**。
4. **产物**：`.temp/**` 下的 mp4 / result.json / approved_shots.json。产物只证明「当时跑过什么」，**不证明现在是什么口径**。

配置与代码冲突时以代码为准；文档与代码冲突时以代码为准；产物与任何一层冲突时，**产物出局**。

## 2. 四层取证（缺一层即调查未完成）

任何涉及「当前用什么模型 / 什么参数 / 什么链路」的判断，必须同时取到：

| 层 | 取什么 | 取证方式 |
| --- | --- | --- |
| 代码 | 权重文件名 + sha256 + engine + 硬约束 | 读 `runtime.py` 的 `WEIGHTS` 与断言 |
| 配置 | checkpoint / family / runtime_status / limits | 读 `config/model-selection.json` |
| 文档 | 计划里怎么写的、是否与代码一致 | 读 `.doc/开发计划/**` 与 `docs/contracts/**` |
| 产物 | 最近一次真实产物的 `modelVersion` 与耗显存 | 读 `.temp/**/shot*-result.json` |

四层一致 → 可推进；任一层不一致 → **先停**，按第 1 条排序取高者，并把低者的落后处修正（文档要改、产物要标记为历史）。

## 3. 硬规则

1. **禁止用产物反推当前口径**。看到 `.temp` 里的 `modelVersion` / `approved_shots.json` 就当作「现在用这个」，一律违规。
2. **禁止只读文档不读代码**。`RUNTIME.md` / `*-说明.md` 里的一句「已撤下 / 尚未适配 / 只锁定某档」不能作为结论，必须回到 `runtime.py` / `config` 复核。
3. **H3 派单前体检**：主控运行 `py .codebuddy\video-baseline.py`。退出码非 0 或出现 `MISMATCH` 时不派单。视频线凭有效的原始输出开工；缺输出或基线变更时退回主控重跑。
4. **体检输出原样随派单留存**（含结论行）；执行回报引用该记录。
5. 写进派单的每个参数（权重名、步数、帧数、分辨率）都必须标注它来自哪一层，例：`权重=fl2va（runtime.py:21）`。

## 4. 为什么

2026-11-20 一天之内两次栽在同一处：先拿过期记忆说「H3 RESTRICTED 要恢复 Wan」，再拿 `.temp/20261116…/shot01-result.json` 的 `modelVersion` 当现行口径，把执行器早已切好的 `fl2va` 写成 `TURBO ref2va`。两次都不是知识不足，是**取证面只覆盖了一层**：第一次只看记忆与一句 README，第二次只看了 config 一眼又回头信产物。

## 5. 自查三问（派单前、写结论前）

1. 这个结论来自代码还是文档还是产物？（来自文档/产物 → 不算结论）
2. 四层我都取到了吗？缺哪层？
3. 我在派单里给每个参数标了出处吗？
