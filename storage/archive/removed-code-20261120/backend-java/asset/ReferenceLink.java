package com.pastors.asset;

import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * 参考图关联（表 {@code reference_links}）：资产行指向另一条作为参考的资产版本行。
 *
 * @param id               关联主键
 * @param assetId          被关联的资产版本行
 * @param referenceAssetId 作为参考的资产版本行
 * @param createdAt        创建时间
 */
public record ReferenceLink(
        UUID id,
        UUID assetId,
        UUID referenceAssetId,
        OffsetDateTime createdAt) {
}
