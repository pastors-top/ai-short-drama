# 本地存储 Adapter（LocalFilesystemStorageAdapter）

## 契约来源

- 冻结决策：`.temp/agents-20261110/freeze-decisions.md` F-2
- 规范：`.doc/AI短剧平台_开发实施计划与工程规范_V1.0.md:427-433`
- 语义约束：ADR-011，`.doc/开发计划/平台底座与算力-说明.md:84-88`

## 五方法签名（F-2 冻结，逐字）

```java
public interface ObjectStorageAdapter {
    MultipartSession createMultipartUpload(ObjectRef objectRef);
    SignedPart       signUploadPart(MultipartSession session, int partNo);
    ObjectMeta       completeMultipartUpload(MultipartSession session);
    SignedUrl        signDownload(ObjectRef objectRef, Duration ttl);
    ObjectMeta       head(ObjectRef objectRef);
}
```

## Python 函数映射

| Java 方法 | Python 函数 |
|---|---|
| `createMultipartUpload` | `create_multipart_upload` |
| `signUploadPart` | `sign_upload_part` |
| `completeMultipartUpload` | `complete_multipart_upload` |
| `signDownload` | `sign_download` |
| `head` | `head` |

## 语义约束（ADR-011 逐字）

- 业务只依赖统一 Adapter 契约；`object_key` / `size_bytes` / `sha256` 仍由统一层生成。
- 大文件由 Worker 直写本地路径、Java 只授权与记元数据（架构 §3.1，不中转大文件）。
- compose 不含 MinIO 服务、也不挂存储卷；本地 `signDownload` 退化为受控本地路径 + 一次性令牌。
- 迁移到 S3 / MinIO 时只换 Adapter 实现，不重写内容生产业务（架构验收底线 5）。
- 落点 `d:\_code\_pastors\ai-short-drama\storage\`，按架构 §10.1 分 `models/` / `cache/` / `assets/` / `tmp/`。

## 状态

本段为本地实现与本地小文件自测；正式 Provider Contract Test 未执行、未连厂商 / 未部署 / 未联网 / 未验收。

（第一段原状态：本段只做纯函数契约骨架，未连文件系统、未上传、未算 SHA256、未启服务、未跑 Contract Test。）
