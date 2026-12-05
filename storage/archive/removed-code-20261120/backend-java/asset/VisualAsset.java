package com.pastors.asset;

import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * 视觉资产（表 {@code visual_assets}）。
 *
 * <p>每次修改都插入新行、{@code version} 递增，旧行保留可读；
 * {@code assetType} 取值 {@code character} / {@code scene} / {@code costume} / {@code prop}。
 *
 * @param id          版本行主键
 * @param assetType   资产类型
 * @param name        资产名称
 * @param description 描述
 * @param version     版本号，从 1 开始递增
 * @param createdAt   该版本创建时间
 */
public record VisualAsset(
        UUID id,
        String assetType,
        String name,
        String description,
        int version,
        OffsetDateTime createdAt) {
}
