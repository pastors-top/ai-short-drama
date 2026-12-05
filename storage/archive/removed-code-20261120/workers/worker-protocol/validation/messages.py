"""Worker 消息纯函数校验：lease / progress / result。

- 来源: 规范 §8.2/§8.3

本模块只用标准库，模块级不发网络请求、不读环境变量、不连数据库、不读任何文件。
"""

from __future__ import annotations

REQUIRED_LEASE = (
    "task_id",
    "attempt",
    "lease_expiry",
    "execution_policy",
    "cancel_token",
)

REQUIRED_PROGRESS = (
    "stage",
    "percent",
    "log_ref",
    "eta",
)

REQUIRED_RESULT = (
    "object_key",
    "sha256",
    "size_bytes",
    "media_props",
    "model_version",
    "params",
    "actual_cost",
)

# 规范 §8.2 允许的字段值类型（None 视为非法）。
_ALLOWED_VALUE_TYPES = (str, int, float, bool, dict, list)


def _validate(payload, required, message_name):
    """按 required 校验 payload，返回 (ok, errors)。语义与 registration.py 一致。"""
    errors = []
    if not isinstance(payload, dict):
        errors.append(
            "%s: payload 必须是 dict，实际类型 %s" % (message_name, type(payload).__name__)
        )
        return False, errors

    for field in required:
        if field not in payload:
            errors.append("%s: 缺少必填字段 %r" % (message_name, field))

    for field in payload:
        if field not in required:
            errors.append("%s: 出现未列字段 %r" % (message_name, field))

    for field in required:
        if field not in payload:
            continue
        value = payload[field]
        if value is None:
            errors.append("%s: 字段 %r 的值不得为 None" % (message_name, field))
        elif not isinstance(value, _ALLOWED_VALUE_TYPES):
            errors.append(
                "%s: 字段 %r 的值类型非法 %s" % (message_name, field, type(value).__name__)
            )

    if errors:
        return False, errors
    return True, []


def validate_lease(payload: dict) -> tuple[bool, list[str]]:
    """校验 lease 消息：五个必填字段、无穷余字段、值类型合法。"""
    return _validate(payload, REQUIRED_LEASE, "lease")


def validate_progress(payload: dict) -> tuple[bool, list[str]]:
    """校验 progress 消息：四个必填字段、无穷余字段、值类型合法。"""
    return _validate(payload, REQUIRED_PROGRESS, "progress")


def validate_result(payload: dict) -> tuple[bool, list[str]]:
    """校验 result 消息：七个必填字段、无穷余字段、值类型合法。"""
    return _validate(payload, REQUIRED_RESULT, "result")


def validate_result_uniqueness(results: list[dict]) -> tuple[bool, list[str]]:
    """校验结果唯一性：同一 (task_id, attempt) 不得出现多条正式结果。"""
    errors = []
    if not isinstance(results, list):
        errors.append("results: 必须是 list，实际类型 %s" % type(results).__name__)
        return False, errors

    seen = {}
    for index, item in enumerate(results):
        if not isinstance(item, dict):
            errors.append("results[%d]: 必须是 dict，实际类型 %s" % (index, type(item).__name__))
            continue
        key = (item.get("task_id"), item.get("attempt"))
        if key in seen:
            errors.append(
                "重复的正式结果键 (task_id=%r, attempt=%r): 下标 %d 与 %d"
                % (key[0], key[1], seen[key], index)
            )
        else:
            seen[key] = index

    if errors:
        return False, errors
    return True, []


def validate_publish_order(events: list[str]) -> tuple[bool, list[str]]:
    """校验发布顺序：先 upload_temp 后 register，且两者都在。"""
    errors = []
    if not isinstance(events, list):
        errors.append("events: 必须是 list，实际类型 %s" % type(events).__name__)
        return False, errors

    for index, event in enumerate(events):
        if not isinstance(event, str):
            errors.append("events[%d]: 必须是 str，实际类型 %s" % (index, type(event).__name__))

    if "upload_temp" not in events:
        errors.append("events: 缺少 upload_temp")
    if "register" not in events:
        errors.append("events: 缺少 register")

    if "upload_temp" in events and "register" in events:
        temp_index = events.index("upload_temp")
        register_index = events.index("register")
        if not temp_index < register_index:
            errors.append(
                "events: 顺序非法，upload_temp 下标 %d 必须严格小于 register 下标 %d"
                % (temp_index, register_index)
            )

    if errors:
        return False, errors
    return True, []
