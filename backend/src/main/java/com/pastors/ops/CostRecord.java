package com.pastors.ops;

import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * 成本记账记录（表 {@code cost_records}）。
 *
 * <p><b>金额以「分」存整数</b>：{@code amountCents} 是整数分，不用浮点，
 * 避免对账时出现四舍五入误差。
 *
 * <p><b>kind 区分估算与实际</b>：取值见 {@link OpsService#KIND_ESTIMATED} /
 * {@link OpsService#KIND_ACTUAL} / {@link OpsService#KIND_RETRY} / {@link OpsService#KIND_FAILED}。
 * 估算（ESTIMATED）在任务开始前落账，实际（ACTUAL）在任务结束后落账，
 * 两者按 kind 分组各自求和（见 {@link OpsService#reconcileCost}）。
 *
 * @param id          记录主键
 * @param projectId   所属项目（弱引用，不建外键，可为 {@code null}）
 * @param kind        记账类型（ESTIMATED / ACTUAL / RETRY / FAILED）
 * @param amountCents 金额，单位「分」
 * @param currency    币种，库默认 {@code CNY}
 * @param taskRef     关联任务引用（可空）
 * @param createdAt   创建时间
 */
public record CostRecord(
        UUID id,
        UUID projectId,
        String kind,
        int amountCents,
        String currency,
        String taskRef,
        OffsetDateTime createdAt) {
}
