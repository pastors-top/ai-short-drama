package com.pastors.timeline;

import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * 时间线记录（表 {@code timelines}）。
 *
 * <p>一行 = 某剧本下一条不可变时间线版本：每次保存都 {@code INSERT} 新行、
 * {@code version = 该剧本当前最大版本 + 1}，旧版本行不删除、不覆盖，均可读回。
 *
 * @param id        记录主键
 * @param scriptId  所属剧本主键（外键 {@code scripts.id}）
 * @param name      时间线名称
 * @param version   版本号（同一剧本下递增，从 1 起）
 * @param createdAt 创建时间
 */
public record Timeline(
        UUID id,
        UUID scriptId,
        String name,
        int version,
        OffsetDateTime createdAt) {
}
