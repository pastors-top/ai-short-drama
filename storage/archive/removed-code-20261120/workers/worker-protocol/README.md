# worker-protocol · 契约冻结

## 契约来源

- 任务状态机：规范 §8.1
- 统一 AI 任务外壳：规范 §7.2
- Worker 结构：规范 §5.2；Worker 消息字段：规范 §8.2 / §8.3

## 本段交付的文件清单

| 文件 | 用途 |
| --- | --- |
| `task_state.py` | 任务状态机契约：`State` / `TERMINAL_STATES` / `TRANSITIONS` / `can_transition()` |
| `schemas/task_envelope.schema.json` | 平台统一 AI 任务外壳的 JSON Schema（请求体字段校验） |
| `schemas/worker_messages.schema.json` | Worker 与平台之间 5 类消息的字段契约 |
| `README.md` | 本说明文件 |

## 用途一句话

- `State` / `TRANSITIONS`：约束任务在 11 个状态间的合法转移，终态无出边，重新执行产生新 attempt 或新任务。
- `task_envelope.schema.json`：约束 `POST /api/v1/ai/tasks` 的统一任务外壳字段，模型专属参数不在其中。
- `worker_messages.schema.json`：约束 registration / heartbeat / lease / progress / result 五类消息的字段名。

## 状态声明

本段只冻结契约，未实现 Worker、未连数据库、未注册、未跑模型。
