package com.pastors.ops;

import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;

import org.springframework.stereotype.Service;

/**
 * 生产化与优化业务编排（M9 骨架）：成本记账（估算 / 实际分开）+ 预算 + 审计日志。
 *
 * <p><b>不接真实账单</b>：本类不调任何云账单 / 支付 / 计费接口，
 * 金额一律由调用方传入整数分，落库即止。
 *
 * <p><b>估算与实际分开记</b>：{@link #KIND_ESTIMATED} 在任务开始前落账，
 * {@link #KIND_ACTUAL} 在任务结束后落账，两种 kind 各自成行、互不覆盖；
 * {@link #reconcileCost} 按 kind 分组求和，调用方拿估算与实际的差做对账。
 */
@Service
public class OpsService {

    /** 记账类型：估算（任务开始前）。 */
    public static final String KIND_ESTIMATED = "ESTIMATED";

    /** 记账类型：实际（任务结束后）。 */
    public static final String KIND_ACTUAL = "ACTUAL";

    /** 记账类型：重试额外开销。 */
    public static final String KIND_RETRY = "RETRY";

    /** 记账类型：失败任务已发生的开销。 */
    public static final String KIND_FAILED = "FAILED";

    /** 全部 4 个合法 kind。 */
    public static final Set<String> COST_KINDS = Set.of(
            KIND_ESTIMATED, KIND_ACTUAL, KIND_RETRY, KIND_FAILED);

    private final CostRecordRepository costRecordRepository;
    private final BudgetRepository budgetRepository;
    private final AuditLogRepository auditLogRepository;

    public OpsService(
            CostRecordRepository costRecordRepository,
            BudgetRepository budgetRepository,
            AuditLogRepository auditLogRepository) {
        this.costRecordRepository = costRecordRepository;
        this.budgetRepository = budgetRepository;
        this.auditLogRepository = auditLogRepository;
    }

    /**
     * 记一笔成本。
     *
     * @param projectId   所属项目（可为 {@code null}）
     * @param kind        记账类型，必须在 {@link #COST_KINDS} 内
     * @param amountCents 金额，单位「分」，不可为负
     * @param taskRef     关联任务引用（可为 {@code null}）
     * @throws IllegalArgumentException kind 非法或金额为负
     */
    public CostRecord recordCost(UUID projectId, String kind, int amountCents, String taskRef) {
        String normalized = normalizeKind(kind);
        if (amountCents < 0) {
            throw new IllegalArgumentException("金额（分）不能为负: " + amountCents);
        }
        return costRecordRepository.insert(projectId, normalized, amountCents,
                taskRef == null || taskRef.isBlank() ? null : taskRef.trim());
    }

    /**
     * 成本记录列表。
     *
     * @param kind 可按 kind 过滤；{@code null} / 空白表示不过滤
     * @throws IllegalArgumentException projectId 为空或 kind 非法
     */
    public List<CostRecord> listCosts(UUID projectId, String kind) {
        if (projectId == null) {
            throw new IllegalArgumentException("项目主键不能为空");
        }
        if (kind == null || kind.isBlank()) {
            return costRecordRepository.findByProjectId(projectId);
        }
        return costRecordRepository.findByProjectIdAndKind(projectId, normalizeKind(kind));
    }

    /**
     * 估算 vs 实际对账：<b>按 kind 分组 sum</b>，返回 kind -> 总额（分）。
     *
     * <p>调用方取 {@code ESTIMATED} 与 {@code ACTUAL} 两项相减即得估算偏差。
     * 没出现过的 kind 不在 Map 中（不补 0，避免把「未记账」误当成「记账为 0」）。
     *
     * @throws IllegalArgumentException projectId 为空
     */
    public Map<String, Integer> reconcileCost(UUID projectId) {
        if (projectId == null) {
            throw new IllegalArgumentException("项目主键不能为空");
        }
        return costRecordRepository.sumByKind(projectId);
    }

    /**
     * 设预算：每次落新行，不覆盖旧行（{@code findLatest} 取最新即生效）。
     *
     * @param limitCents 预算上限，单位「分」，不可为负
     * @throws IllegalArgumentException projectId 为空或预算为负
     */
    public Budget setBudget(UUID projectId, int limitCents) {
        if (projectId == null) {
            throw new IllegalArgumentException("项目主键不能为空");
        }
        if (limitCents < 0) {
            throw new IllegalArgumentException("预算（分）不能为负: " + limitCents);
        }
        return budgetRepository.insert(projectId, limitCents);
    }

    /** 预算列表（{@code created_at} 降序）。 */
    public List<Budget> listBudgets(UUID projectId) {
        if (projectId == null) {
            throw new IllegalArgumentException("项目主键不能为空");
        }
        return budgetRepository.findByProjectId(projectId);
    }

    /**
     * 追加一条审计日志。
     *
     * <p><b>调用方负责脱敏</b>：{@code detail} 原样入 JSONB 列，
     * 不得放口令 / 密钥 / 凭据。
     *
     * @throws IllegalArgumentException entityType 或 action 为空
     */
    public AuditLog writeAuditLog(String entityType, UUID entityId, String action, String detail) {
        if (entityType == null || entityType.isBlank()) {
            throw new IllegalArgumentException("实体类型不能为空");
        }
        if (action == null || action.isBlank()) {
            throw new IllegalArgumentException("动作名不能为空");
        }
        return auditLogRepository.insert(entityType.trim(), entityId, action.trim(),
                detail == null || detail.isBlank() ? null : detail);
    }

    /** 审计日志列表（按 {@code ?entityType=}，{@code created_at} 降序）。 */
    public List<AuditLog> listAuditLogs(String entityType) {
        if (entityType == null || entityType.isBlank()) {
            throw new IllegalArgumentException("实体类型不能为空");
        }
        return auditLogRepository.findByEntityType(entityType.trim());
    }

    /** kind 归一：去空白 + 大写，并校验在 {@link #COST_KINDS} 内。 */
    private static String normalizeKind(String kind) {
        String normalized = kind == null ? null : kind.trim().toUpperCase();
        if (normalized == null || !COST_KINDS.contains(normalized)) {
            throw new IllegalArgumentException("记账类型不在允许集合内: " + kind);
        }
        return normalized;
    }
}
