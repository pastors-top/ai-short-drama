package com.pastors.integration;

import java.time.OffsetDateTime;
import java.util.List;
import java.util.UUID;

import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

/**
 * 开放集成 REST 端点（{@code /api/v1/integrations}）：API Key 管理 + Webhook 订阅 / 投递。
 *
 * <p>只做参数装配与状态码映射，业务全部在 {@link IntegrationService}。
 * 明文 API Key / secret 只在创建接口的响应体里出现一次，列表接口只返回摘要。
 */
@RestController
@RequestMapping("/api/v1/integrations")
public class IntegrationController {

    private final IntegrationService service;

    public IntegrationController(IntegrationService service) {
        this.service = service;
    }

    /** 创建 API Key → 201 + 记录 + 一次性明文 key。 */
    @PostMapping("/api-keys")
    public ResponseEntity<CreateApiKeyResponse> createApiKey(@RequestBody CreateApiKeyBody body) {
        if (body == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "请求体不能为空");
        }
        try {
            IntegrationService.CreatedApiKey created = service.createApiKey(body.name());
            return ResponseEntity.status(HttpStatus.CREATED).body(new CreateApiKeyResponse(
                    created.apiKey().id(),
                    created.apiKey().name(),
                    created.plaintextKey(),
                    created.apiKey().createdAt()));
        } catch (IllegalArgumentException ex) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, ex.getMessage());
        }
    }

    /** API Key 列表（只含摘要，无明文） → 200。 */
    @GetMapping("/api-keys")
    public List<ApiKey> listApiKeys() {
        return service.listApiKeys();
    }

    /** 吊销 API Key → 200 + 记录（不存在 404）。 */
    @PostMapping("/api-keys/{id}/revoke")
    public ApiKey revokeApiKey(@PathVariable("id") UUID id) {
        try {
            return service.revokeApiKey(id);
        } catch (IllegalStateException ex) {
            throw notFound(ex.getMessage());
        }
    }

    /** 创建 Webhook 订阅（body 含 eventType / targetUrl） → 201 + 记录 + 一次性明文 secret。 */
    @PostMapping("/webhook-subscriptions")
    public ResponseEntity<CreateSubscriptionResponse> createSubscription(
            @RequestBody CreateSubscriptionBody body) {
        if (body == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "请求体不能为空");
        }
        try {
            IntegrationService.CreatedSubscription created =
                    service.createSubscription(body.eventType(), body.targetUrl());
            return ResponseEntity.status(HttpStatus.CREATED).body(new CreateSubscriptionResponse(
                    created.subscription().id(),
                    created.subscription().eventType(),
                    created.subscription().targetUrl(),
                    created.plaintextSecret(),
                    created.subscription().createdAt()));
        } catch (IllegalArgumentException ex) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, ex.getMessage());
        }
    }

    /** Webhook 订阅列表（只含摘要，无明文 secret） → 200。 */
    @GetMapping("/webhook-subscriptions")
    public List<WebhookSubscription> listSubscriptions() {
        return service.listSubscriptions();
    }

    /** 投递一次（body 含 payload） → 201 + WebhookDelivery（订阅不存在 404）。 */
    @PostMapping("/webhook-subscriptions/{id}/deliver")
    public ResponseEntity<WebhookDelivery> deliver(
            @PathVariable("id") UUID id, @RequestBody DeliverBody body, @org.springframework.web.bind.annotation.RequestHeader(name="Idempotency-Key", required=false) String key) {
        if (body == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "请求体不能为空");
        }
        try {
            WebhookDelivery created = service.deliver(id, body.payload(), key);
            return ResponseEntity.status(HttpStatus.CREATED).body(created);
        } catch (IllegalStateException ex) {
            throw notFound(ex.getMessage());
        } catch (IllegalArgumentException ex) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, ex.getMessage());
        }
    }

    /** 投递记录列表（{@code ?subscriptionId=}） → 200。 */
    @GetMapping("/webhook-deliveries")
    public List<WebhookDelivery> listDeliveries(@RequestParam(name = "subscriptionId") UUID subscriptionId) {
        try {
            return service.listDeliveries(subscriptionId);
        } catch (IllegalArgumentException ex) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, ex.getMessage());
        }
    }

    private static ResponseStatusException notFound(String message) {
        return new ResponseStatusException(HttpStatus.NOT_FOUND, message);
    }

    /** 创建 API Key 请求体。 */
    public record CreateApiKeyBody(String name) {
    }

    /** 创建 API Key 响应体（{@code key} 为一次性明文，仅此响应出现）。 */
    public record CreateApiKeyResponse(UUID id, String name, String key, OffsetDateTime createdAt) {
    }

    /** 创建订阅请求体。 */
    public record CreateSubscriptionBody(String eventType, String targetUrl) {
    }

    /** 创建订阅响应体（{@code secret} 为一次性明文，仅此响应出现）。 */
    public record CreateSubscriptionResponse(
            UUID id, String eventType, String targetUrl, String secret, OffsetDateTime createdAt) {
    }

    /** 投递请求体（{@code payload} 为 JSON 文本）。 */
    public record DeliverBody(String payload) {
    }
}


