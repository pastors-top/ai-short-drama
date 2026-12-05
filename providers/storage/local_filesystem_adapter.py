"""本地文件系统存储 Adapter · LocalFilesystemStorageAdapter。

- 来源: 规范 §9.1 / ADR-011 / freeze-decisions.md F-2
- 实现规格: dispatch-W10-storage-impl.md §1.2（五函数逐一照做，未自造接口）
"""

import hashlib
import os
import uuid

ONETIME_TOKEN = "${ONETIME_TOKEN}"

_STORAGE_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, os.pardir, "storage")
_UPLOADS_ROOT = os.path.join(_STORAGE_ROOT, "tmp", "uploads")
_ASSETS_ROOT = os.path.join(_STORAGE_ROOT, "assets")

_CHUNK = 1024 * 1024


def _safe_object_key(object_key):
    """object_key 安全化：拒绝含 '..' 或绝对路径。通过则返回 None，否则返回错误 dict。"""
    if not isinstance(object_key, str) or object_key == "":
        return {"error": "INVALID_OBJECT_KEY", "object_key": object_key}
    if ".." in object_key:
        return {"error": "INVALID_OBJECT_KEY", "object_key": object_key}
    if os.path.isabs(object_key):
        return {"error": "INVALID_OBJECT_KEY", "object_key": object_key}
    return None


def _object_path(object_key):
    return os.path.join(_ASSETS_ROOT, object_key.replace("/", os.sep))


def _session_dir(upload_id):
    return os.path.join(_UPLOADS_ROOT, upload_id)


def _sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            block = f.read(_CHUNK)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def create_multipart_upload(object_ref):
    """发起分片上传会话。object_ref 为 ObjectRef（object_key 字符串）。"""
    invalid = _safe_object_key(object_ref)
    if invalid is not None:
        return invalid
    upload_id = uuid.uuid4().hex
    os.makedirs(_session_dir(upload_id), exist_ok=True)
    return {
        "object_key": object_ref,
        "upload_id": upload_id,
        "parts": [],
    }


def sign_upload_part(session, part_no):
    """签发单个分片的写入授权。只返回路径，不创建文件（由 Worker 直写）。"""
    if not isinstance(session, dict):
        return {"error": "PART_MISSING", "object_key": session, "part_no": part_no}
    object_key = session.get("object_key")
    invalid = _safe_object_key(object_key)
    if invalid is not None:
        return invalid
    parts = session.get("parts")
    if not isinstance(parts, list):
        parts = []
        session["parts"] = parts
    if part_no not in parts:
        parts.append(part_no)
    return {
        "object_key": object_key,
        "upload_id": session.get("upload_id"),
        "part_no": part_no,
        "token": ONETIME_TOKEN,
        "local_path": os.path.join(_session_dir(session.get("upload_id")), "part-%s" % part_no),
    }


def complete_multipart_upload(session):
    """按 parts 升序合并分片到 storage/assets/<object_key>，返回 size_bytes 与 sha256。"""
    if not isinstance(session, dict):
        return {"error": "PART_MISSING", "object_key": session}
    object_key = session.get("object_key")
    invalid = _safe_object_key(object_key)
    if invalid is not None:
        return invalid
    upload_id = session.get("upload_id")
    parts = sorted(session.get("parts") or [])
    if not parts:
        return {"error": "PART_MISSING", "object_key": object_key, "upload_id": upload_id}

    session_dir = _session_dir(upload_id)
    part_paths = [os.path.join(session_dir, "part-%s" % p) for p in parts]
    for p in part_paths:
        if not os.path.isfile(p):
            return {"error": "PART_MISSING", "object_key": object_key, "upload_id": upload_id}

    target = _object_path(object_key)
    parent = os.path.dirname(target)
    if parent:
        os.makedirs(parent, exist_ok=True)

    with open(target, "wb") as out:
        for p in part_paths:
            with open(p, "rb") as src:
                while True:
                    block = src.read(_CHUNK)
                    if not block:
                        break
                    out.write(block)

    size_bytes = os.stat(target).st_size
    sha256 = _sha256_of(target)

    for p in part_paths:
        os.remove(p)
    try:
        os.rmdir(session_dir)
    except OSError:
        pass

    return {
        "object_key": object_key,
        "size_bytes": size_bytes,
        "sha256": sha256,
    }


def sign_download(object_ref, ttl):
    """签发下载授权。本地实现退化为受控本地路径 + 一次性令牌。"""
    invalid = _safe_object_key(object_ref)
    if invalid is not None:
        return invalid
    target = _object_path(object_ref)
    if not os.path.isfile(target):
        return {"error": "OBJECT_NOT_FOUND", "object_key": object_ref}
    return {
        "object_key": object_ref,
        "local_path": target,
        "token": ONETIME_TOKEN,
        "ttl": ttl,
    }


def head(object_ref):
    """查询对象元数据：os.stat 取 size_bytes，hashlib 流式算 sha256。"""
    invalid = _safe_object_key(object_ref)
    if invalid is not None:
        return invalid
    target = _object_path(object_ref)
    if not os.path.isfile(target):
        return {"error": "OBJECT_NOT_FOUND", "object_key": object_ref}
    return {
        "object_key": object_ref,
        "size_bytes": os.stat(target).st_size,
        "sha256": _sha256_of(target),
    }
