package com.pastors.ops;

import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * 项目预算（表 {@code budgets}）。
 *
 * <p><b>同一项目可有多行</b>：每次「设预算」落一行新记录，不覆盖旧行，
 * 取最新一行即为当前生效预算（见 {@link BudgetRepository#findLatest}）。
 *
 * <p><b>金额以「分」存整数</b>：{@code limitCents} 是整数分。
 *
 * @param id         预算主键
 * @param projectId  所属项目（弱引用，不建外键，可为 {@code null}）
 * @param limitCents 预算上限，单位「分」
 * @param currency   币种，库默认 {@code CNY}
 * @param createdAt  创建时间
 */
public record Budget(
        UUID id,
        UUID projectId,
        int limitCents,
        String currency,
        OffsetDateTime createdAt) {
}
