package com.pastors.production;

import com.fasterxml.jackson.databind.JsonNode;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

/** Shared validation at both the worker-report and human-review boundaries. */
public final class ProductionPlan {
    private ProductionPlan() {}
    public static void validate(JsonNode plan) {
        text(plan, "title", 100); text(plan, "summary", 2000);
        JsonNode shots = plan.path("shots");
        if (!shots.isArray() || shots.isEmpty() || shots.size() > 12) bad("分镜必须为 1–12 个");
        for (JsonNode shot : shots) {
            text(shot, "title", 100); text(shot, "narration", 300); text(shot, "prompt", 2000);
            for(String field:java.util.List.of("firstFrameAssetId","lastFrameAssetId"))if(shot.has(field)) {
                try { if(!shot.path(field).isTextual())throw new IllegalArgumentException(); java.util.UUID.fromString(shot.path(field).asText()); }
                catch(IllegalArgumentException e){bad("无效的关键帧资产 ID");}
            }
        }
    }
    private static void text(JsonNode node, String key, int max) {
        if (node == null || !node.path(key).isTextual() || node.path(key).asText().isBlank() || node.path(key).asText().length() > max)
            bad("无效的分镜字段：" + key);
    }
    private static void bad(String message) { throw new ResponseStatusException(HttpStatus.BAD_REQUEST, message); }
}
