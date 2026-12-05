package com.pastors.generation;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.server.ResponseStatusException;

/** Builds frame manifests from project-owned records, never client filesystem paths. */
public final class H3TaskInputs {
    private static final Set<String> FIELDS = Set.of("prompt", "width", "height", "frames", "fps", "steps", "seed", "firstFrameAssetId", "lastFrameAssetId", "grounding", "referenceImages");
    private static final long MAX_PIXEL_FRAMES = 19329024L;
    private static ResponseStatusException bad(String message) { return new ResponseStatusException(HttpStatus.BAD_REQUEST, message); }

    public static void validate(JdbcTemplate db, UUID project, ObjectNode p) {
        p.fieldNames().forEachRemaining(name -> { if (!FIELDS.contains(name)) throw bad("Unsupported H3 parameter: " + name); });
        if (!p.path("prompt").isTextual() || p.path("prompt").asText().isBlank() || p.path("prompt").asText().length() > 10000) throw bad("Invalid H3 prompt");
        if (p.has("grounding") && (!p.path("grounding").isObject() || p.path("grounding").toString().length()>12000)) throw bad("Invalid H3 grounding");
        Map.of("width", 256, "height", 256, "frames", 22, "fps", 24, "steps", 8, "seed", 42).forEach((key, value) -> { if (!p.has(key)) p.put(key, value); });
        for (String key : Set.of("width", "height", "frames", "fps", "steps", "seed")) if (!p.path(key).isIntegralNumber() || !p.path(key).canConvertToLong()) throw bad("Invalid H3 " + key);
        long width=p.path("width").asLong(), height=p.path("height").asLong(), frames=p.path("frames").asLong();
        if (width<32 || width>1344 || height<32 || height>1344 || width%32!=0 || height%32!=0 || width*height>768*1344 || frames<5 || frames>124 || frames%17!=5 || width*height*frames>MAX_PIXEL_FRAMES || p.path("fps").asLong()!=24 || p.path("steps").asLong()!=8 || p.path("seed").asLong()<0) throw bad("Invalid H3 dimensions, frames or sampling settings");
        if (p.has("referenceImages")) {
            JsonNode refs=p.path("referenceImages");
            if (!refs.isArray() || refs.size()>9) throw bad("Invalid H3 referenceImages");
            var seen=new java.util.HashSet<String>(); String referenceOwner=null;
            for (JsonNode ref:refs) {
                if (!ref.isObject() || ref.size()!=4 || !ref.path("assetId").isTextual() || !ref.path("sha256").isTextual() || !ref.path("sha256").asText().matches("[0-9a-f]{64}") || !Set.of("character","scene","object").contains(ref.path("role").asText()) || !ref.path("label").isTextual() || ref.path("label").asText().isBlank() || ref.path("label").asText().length()>80 || !seen.add(ref.path("assetId").asText())) throw bad("Invalid H3 reference image");
                var row=frame(db,project,ref.path("assetId"));
                if (!row.get("sha256").toString().equals(ref.path("sha256").asText()) || !Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM h3_reference_confirmations WHERE project_id=? AND asset_id=? AND sha256=?)",Boolean.class,project,row.get("id"),ref.path("sha256").asText()))) throw bad("H3 reference image must be confirmed and match its SHA-256");
                String next=row.get("worker_id").toString(); if(referenceOwner!=null&&!referenceOwner.equals(next))throw bad("H3 reference images must belong to the same local worker"); referenceOwner=next;
            }
        }
        String owner=null;
        for (String field : Set.of("firstFrameAssetId", "lastFrameAssetId")) if (p.has(field)) {
            String next=frame(db, project, p.path(field)).get("worker_id").toString();
            if(owner!=null&&!owner.equals(next))throw bad("H3 first and last frames must belong to the same local worker");
            owner=next;
        }
    }

    /** Frames are extracted from a project-owned, already verified video asset. */
    public static ObjectNode frameSourceManifest(JdbcTemplate db, ObjectMapper json, UUID project, JsonNode p, String workerId) {
        UUID asset;
        try { asset=UUID.fromString(p.path("sourceAssetId").asText()); }
        catch (IllegalArgumentException e) { throw bad("FRAME_EXTRACT source asset ID must be a UUID"); }
        var rows=db.queryForList("SELECT a.object_key,a.sha256,a.size_bytes,a.media_type,t.worker_id FROM media_assets a JOIN task_attempts t ON t.task_id=a.task_id AND t.attempt=a.attempt WHERE a.id=? AND a.project_id=? AND a.media_type='video/mp4' AND t.state='SUCCEEDED'", asset, project);
        if (rows.size()!=1) throw new ResponseStatusException(HttpStatus.NOT_FOUND, "FRAME_EXTRACT source is not a verified video in this project");
        var row=rows.get(0);
        if (!workerId.equals(row.get("worker_id").toString())) throw new ResponseStatusException(HttpStatus.CONFLICT, "FRAME_EXTRACT source belongs to another local worker");
        ObjectNode manifest=json.createObjectNode(); manifest.put("projectId", project.toString());
        ObjectNode entry=manifest.putObject("assets").putObject(asset.toString());
        entry.put("objectKey", row.get("object_key").toString());
        entry.put("sha256", row.get("sha256").toString());
        entry.put("sizeBytes", ((Number)row.get("size_bytes")).longValue());
        entry.put("mediaType", row.get("media_type").toString());
        return manifest;
    }
    /** Server-owned expected runtime identity; worker verifies actual files before execution. */
    public static ObjectNode runtimeSnapshot(ObjectMapper json) {
        ObjectNode runtime=json.createObjectNode();
        runtime.put("engine", "minimax_h3_fl2va_native").put("sampler", "dual_clock_euler").put("scheduler", "native_flow").put("steps", 8).put("shiftVideo", 12).put("shiftAudio", 3);
        ObjectNode weights=runtime.putObject("weightsSha256");
        weights.put("checkpoint", "e889202c41dafb67b10d67b97f0d8541508036a6090af23425a5c2615d03c47a");
        weights.put("textEncoder", "a166c7bbbe66a22065159e478335fee4a633c4a3e3bb34c8e8ac4cc91bf4996f");
        weights.put("videoVae", "9bb2d96f218c76babd85e0611b85ca8fb330a90546c01a0005e8a58a59593410");
        weights.put("audioVae", "8e505d95dd1561d47abd43d4238fd40d9bb1ae9e147ed0a4cba778d76ae4db48");
        return runtime;
    }
    /** Source and visual direction are copied from the image generation task, not supplied paths. */
    public static com.fasterxml.jackson.databind.node.ArrayNode referenceSources(JdbcTemplate db, ObjectMapper json, UUID project, JsonNode refs) {
        var sources=json.createArrayNode();
        for(JsonNode ref:refs) {
            var row=frame(db,project,ref.path("assetId"));
            String data=db.queryForObject("SELECT t.parameters::text FROM slice_assets a JOIN generation_tasks t ON t.id=a.task_id WHERE a.id=? AND a.project_id=?",String.class,row.get("id"),project);
            try { JsonNode params=json.readTree(data); ObjectNode entry=sources.addObject();entry.put("assetId",ref.path("assetId").asText());entry.set("sourceGrounding",params.path("sourceGrounding").deepCopy());entry.set("visualStyle",params.path("visualStyle").deepCopy()); }
            catch(Exception e){throw new IllegalStateException("Invalid reference provenance",e);}
        }
        return sources;
    }

    static Map<String,Object> frame(JdbcTemplate db, UUID project, JsonNode value) {
        UUID id;
        try { if (!value.isTextual()) throw new IllegalArgumentException(); id=UUID.fromString(value.asText()); }
        catch (IllegalArgumentException e) { throw bad("H3 frame asset ID must be a UUID"); }
        var rows=db.queryForList("SELECT a.id,a.object_key,a.sha256,a.size_bytes,a.media_type,t.worker_id FROM slice_assets a JOIN task_attempts t ON t.task_id=a.task_id AND t.attempt=a.attempt WHERE a.id=? AND a.project_id=? AND a.media_type='image/png' AND a.verification_source='WORKER_REPORTED' AND t.state='SUCCEEDED'", id, project);
        if (rows.size()!=1) throw new ResponseStatusException(HttpStatus.NOT_FOUND, "H3 frame is not a verified image in this project");
        return rows.get(0);
    }

    static ObjectNode manifest(JdbcTemplate db, ObjectMapper json, UUID project, JsonNode p, String workerId) {
        ObjectNode manifest=json.createObjectNode(); manifest.put("projectId", project.toString());
        ObjectNode assets=manifest.putObject("assets");
        for (String field : Set.of("firstFrameAssetId", "lastFrameAssetId")) if (p.has(field)) {
            var row=frame(db, project, p.path(field));
            if (!workerId.equals(row.get("worker_id"))) throw new ResponseStatusException(HttpStatus.CONFLICT, "H3 frame belongs to another local worker");
            ObjectNode asset=assets.putObject(p.path(field).asText());
            asset.put("objectKey", row.get("object_key").toString());
            asset.put("sha256", row.get("sha256").toString());
            asset.put("sizeBytes", ((Number)row.get("size_bytes")).longValue());
            asset.put("mediaType", row.get("media_type").toString());
        }
        for (JsonNode ref:p.path("referenceImages")) {
            var row=frame(db,project,ref.path("assetId"));
            if (!workerId.equals(row.get("worker_id")) || !row.get("sha256").toString().equals(ref.path("sha256").asText())) throw new ResponseStatusException(HttpStatus.CONFLICT, "H3 reference image is unavailable on this worker");
            ObjectNode asset=assets.putObject(ref.path("assetId").asText());
            asset.put("objectKey",row.get("object_key").toString()).put("sha256",row.get("sha256").toString()).put("sizeBytes",((Number)row.get("size_bytes")).longValue()).put("mediaType",row.get("media_type").toString());
        }
        return manifest;
    }
}
