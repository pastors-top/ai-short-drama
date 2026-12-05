# 存储 Contract Test（ObjectStorageAdapter）

Contract Test 七类（规范 `:443` 逐字）：`认证 / 提交 / 查询 / 取消 / 异常 / 存储 / 账单`

## 本地映射与待验证断言

| 类别 | 本地映射 | 待验证断言 |
|---|---|---|
| 认证 | 一次性令牌校验（不引账号体系） | 待验证：`sign_download` / `sign_upload_part` 返回的令牌 `${ONETIME_TOKEN}` 为一次性，二次使用应被拒绝。 |
| 提交 | `createMultipartUpload` → `signUploadPart` → `completeMultipartUpload` 完整链路 | 待验证：分片提交顺序与 `parts` 列表在 `completeMultipartUpload` 后与上传的分片集合一致。 |
| 查询 | `head` 返回对象元数据 | 待验证：`head` 返回的 `size_bytes` / `sha256` 与统一层生成值一致。 |
| 取消 | 放弃未完成的 `MultipartSession` | 待验证：取消未完成会话后，`upload_id` 不再可用且不残留临时分片。 |
| 异常 | 非法 `object_key` / 越界 `part_no` / 过期令牌 | 待验证：非法输入返回明确错误而非静默成功。 |
| 存储 | 落点 `storage/` 下 `models/` / `cache/` / `assets/` / `tmp/` | 待验证：对象按架构 §10.1 分区落到对应子目录，不越出 `storage/`。 |
| 账单 | 磁盘水位与保留策略计数（不产生真实费用） | 待验证：磁盘水位与保留策略计数可被读出，且不产生任何费用记录。 |

未执行

本地自测记录：本段为本地实现与本地小文件自测；正式 Provider Contract Test 未执行、未连厂商 / 未部署 / 未联网 / 未验收。
