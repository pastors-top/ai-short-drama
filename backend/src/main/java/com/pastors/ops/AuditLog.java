package com.pastors.ops;

import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * 审计日志（表 {@code audit_logs}）。
 *
 * <p><b>只追加不修改</b>：审计行一旦写入即视为不可变，不提供 update / delete 访问路径。
 *
 * <p><b>明文秘密不入 detail</b>：{@code detail} 是 JSON 文本列，调用方须自行脱敏；
 * 本模块的 {@link OpsService#writeAuditLog} 不写任何口令 / 密钥 / 凭据。
 *
 * @param id         日志主键
 * @param entityType 被操作实体类型（如 {@code project} / {@code task}）
 * @param entityId   被操作实体主键（弱引用，不建外键，可为 {@code null}）
 * @param action     动作名（如 {@code create} / {@code update} / {@code delete}）
 * @param detail     明细 JSON 文本（库列 JSONB），可为 {@code null}
 * @param createdAt  创建时间
 */
public record AuditLog(
        UUID id,
        String entityType,
        UUID entityId,
        String action,
        String detail,
        OffsetDateTime createdAt) {
}
