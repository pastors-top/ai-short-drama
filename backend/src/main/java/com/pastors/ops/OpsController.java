package com.pastors.ops;

import java.util.List;
import java.util.Map;
import java.util.UUID;

import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

/**
 * 生产化与优化 REST 端点（{@code /api/v1/ops}）：成本记账 + 预算 + 审计日志。
 *
 * <p>只做参数装配与状态码映射，业务全部在 {@link OpsService}。
 * <b>不接真实账单</b>：本控制器不调任何云账单接口，金额由请求体传入整数分。
 */
@RestController
@RequestMapping("/api/v1/ops")
public class OpsController {

    private final OpsService service;

    public OpsController(OpsService service) {
        this.service = service;
    }

    /** 记一笔成本（body 含 projectId / kind / amountCents / taskRef） → 201 + 记录。 */
    @PostMapping("/cost-records")
    public ResponseEntity<CostRecord> recordCost(@RequestBody RecordCostBody body) {
        if (body == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "请求体不能为空");
        }
        if (body.amountCents() == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "amountCents 不能为空");
        }
        try {
            CostRecord created = service.recordCost(
                    body.projectId(), body.kind(), body.amountCents(), body.taskRef());
            return ResponseEntity.status(HttpStatus.CREATED).body(created);
        } catch (IllegalArgumentException ex) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, ex.getMessage());
        }
    }

    /** 成本记录列表（{@code ?projectId=&kind=}，kind 可省） → 200。 */
    @GetMapping("/cost-records")
    public List<CostRecord> listCosts(
            @RequestParam(name = "projectId") UUID projectId,
            @RequestParam(name = "kind", required = false) String kind) {
        try {
            return service.listCosts(projectId, kind);
        } catch (IllegalArgumentException ex) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, ex.getMessage());
        }
    }

    /** 估算 vs 实际对账（{@code ?projectId=}） → 200 + Map&lt;kind, 总额（分）&gt;。 */
    @GetMapping("/cost-records/reconcile")
    public Map<String, Integer> reconcileCost(@RequestParam(name = "projectId") UUID projectId) {
        try {
            return service.reconcileCost(projectId);
        } catch (IllegalArgumentException ex) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, ex.getMessage());
        }
    }

    /** 设预算（body 含 projectId / limitCents） → 201 + 记录（不覆盖旧行）。 */
    @PostMapping("/budgets")
    public ResponseEntity<Budget> setBudget(@RequestBody SetBudgetBody body) {
        if (body == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "请求体不能为空");
        }
        if (body.limitCents() == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "limitCents 不能为空");
        }
        try {
            Budget created = service.setBudget(body.projectId(), body.limitCents());
            return ResponseEntity.status(HttpStatus.CREATED).body(created);
        } catch (IllegalArgumentException ex) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, ex.getMessage());
        }
    }

    /** 预算列表（{@code ?projectId=}，最新在前） → 200。 */
    @GetMapping("/budgets")
    public List<Budget> listBudgets(@RequestParam(name = "projectId") UUID projectId) {
        try {
            return service.listBudgets(projectId);
        } catch (IllegalArgumentException ex) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, ex.getMessage());
        }
    }

    /** 写一条审计日志（body 含 entityType / entityId / action / detail） → 201 + 记录。 */
    @PostMapping("/audit-logs")
    public ResponseEntity<AuditLog> writeAuditLog(@RequestBody WriteAuditLogBody body) {
        if (body == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "请求体不能为空");
        }
        try {
            AuditLog created = service.writeAuditLog(
                    body.entityType(), body.entityId(), body.action(), body.detail());
            return ResponseEntity.status(HttpStatus.CREATED).body(created);
        } catch (IllegalArgumentException ex) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, ex.getMessage());
        }
    }

    /** 审计日志列表（{@code ?entityType=}，最新在前） → 200。 */
    @GetMapping("/audit-logs")
    public List<AuditLog> listAuditLogs(@RequestParam(name = "entityType") String entityType) {
        try {
            return service.listAuditLogs(entityType);
        } catch (IllegalArgumentException ex) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, ex.getMessage());
        }
    }

    /** 记账请求体（{@code amountCents} 单位「分」）。 */
    public record RecordCostBody(UUID projectId, String kind, Integer amountCents, String taskRef) {
    }

    /** 设预算请求体（{@code limitCents} 单位「分」）。 */
    public record SetBudgetBody(UUID projectId, Integer limitCents) {
    }

    /** 审计日志请求体（{@code detail} 为 JSON 文本，调用方负责脱敏）。 */
    public record WriteAuditLogBody(String entityType, UUID entityId, String action, String detail) {
    }
}
