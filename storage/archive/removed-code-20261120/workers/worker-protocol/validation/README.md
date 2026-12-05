# worker-protocol / validation

契约来源：规范 §8.2（Worker 注册与心跳消息字段）、§8.3（lease / progress / result 消息字段与上传登记约束）、`.temp/agents-20261110/dispatch-W1-R2-contract.md`（R2 冻结基准）。

## 函数用途

`registration.py` 只用标准库实现两个纯函数，供消息入口做字段级校验：

- `validate_registration(payload) -> (ok, errors)`：校验 `registration` 消息。
- `validate_heartbeat(payload) -> (ok, errors)`：校验 `heartbeat` 消息。

`messages.py` 只用标准库实现三个字段校验纯函数与两个约束校验纯函数：

- `validate_lease(payload) -> (ok, errors)`：校验 `lease` 消息。
- `validate_progress(payload) -> (ok, errors)`：校验 `progress` 消息。
- `validate_result(payload) -> (ok, errors)`：校验 `result` 消息。
- `validate_result_uniqueness(results) -> (ok, errors)`：按 `(task_id, attempt)` 判重，重复则 `False` 并列出重复键；空列表为 `True`。
- `validate_publish_order(events) -> (ok, errors)`：`events` 须同时含 `upload_temp` 与 `register`，且 `upload_temp` 下标严格小于 `register` 下标。

判据：缺任一必填字段 / 出现未列字段 / 字段值不是 `str | int | float | bool | dict | list`（`None` 视为非法）⇒ 返回 `(False, errors)`，`errors` 逐条写明字段名与原因；全合法 ⇒ 返回 `(True, [])`。

## 1.1 字段清单

`registration`（9 个，顺序一致）：

```text
worker_version, os, cpu, ram, gpu, vram, driver, runtime, capabilities
```

`heartbeat`（5 个，顺序一致）：

```text
status, load, vram_used, current_task, disk_free
```

`lease`（5 个，顺序一致）：

```text
task_id, attempt, lease_expiry, execution_policy, cancel_token
```

`progress`（4 个，顺序一致）：

```text
stage, percent, log_ref, eta
```

`result`（7 个，顺序一致）：

```text
object_key, sha256, size_bytes, media_props, model_version, params, actual_cost
```

## 约束口径

`同一 task_id + attempt 不得产生多个正式结果；上传先临时对象后登记。`

`Worker 只能读取被分配任务和输入资产，不持有平台数据库凭证。`

`任务真相保存在数据库，Redis / RabbitMQ 只做缓存与异步。`

## 状态声明

本段只做纯函数校验，未实现 Worker、未连数据库、未注册、未跑模型。
