package com.pastors.task;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.math.BigDecimal;
import java.security.SecureRandom;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ResponseStatusException;

/** Parameter and result contracts for the canvas task types. */
@Component
public class TaskSpecs {
    public static final List<String> TYPES = List.of("IMAGE_GENERATE", "VIDEO", "FRAME_EXTRACT", "AUDIO_TTS", "AUDIO_SFX", "CANVAS_RENDER");
    static final int H3_MAX_FRAMES = 124;
    static final long H3_MAX_PIXELS = 768L * 1344L;
    static final long H3_MAX_PIXEL_FRAMES = 19329024L;

    private final JdbcTemplate db;
    private final ObjectMapper json;
    private final ProviderCatalog providers;
    private final SecureRandom random = new SecureRandom();

    public TaskSpecs(JdbcTemplate db, ObjectMapper json, ProviderCatalog providers) {
        this.db = db;
        this.json = json;
        this.providers = providers;
    }

    public static class CreditConfirmationRequired extends RuntimeException {
        public final BigDecimal estimated;
        CreditConfirmationRequired(BigDecimal estimated) { super("credit confirmation required"); this.estimated = estimated; }
    }

    public record Normalized(ObjectNode parameters, List<UUID> inputs) {}

    public record Output(int index, String kind, String mediaType, Integer width, Integer height, Integer frames, Long durationMs, ObjectNode metadata) {}

    static ResponseStatusException bad(String message) { return new ResponseStatusException(HttpStatus.BAD_REQUEST, message); }

    public Normalized normalize(UUID project, String type, JsonNode raw) {
        if (raw == null || !raw.isObject()) throw bad("parameters must be an object");
        ObjectNode p = raw.deepCopy();
        return switch (type) {
            case "IMAGE_GENERATE" -> image(project, p);
            case "VIDEO" -> video(project, p);
            case "FRAME_EXTRACT" -> frame(project, p);
            case "AUDIO_TTS" -> tts(p);
            case "AUDIO_SFX" -> sfx(project, p);
            case "CANVAS_RENDER" -> render(project, p);
            default -> throw bad("unsupported task type");
        };
    }

    private static void only(ObjectNode p, String... fields) {
        Set<String> allowed = Set.of(fields);
        p.fieldNames().forEachRemaining(f -> { if (!allowed.contains(f)) throw bad("unsupported parameter: " + f); });
    }

    private static String text(JsonNode p, String field, int max, boolean required) {
        JsonNode v = p.get(field);
        if (v == null || v.isNull()) { if (required) throw bad(field + " required"); return null; }
        if (!v.isTextual() || v.asText().isBlank() || v.asText().length() > max) throw bad("invalid " + field);
        return v.asText();
    }

    private static long integer(JsonNode p, String field, long min, long max) {
        JsonNode v = p.get(field);
        if (v == null || !v.isIntegralNumber() || !v.canConvertToLong() || v.asLong() < min || v.asLong() > max) throw bad("invalid " + field);
        return v.asLong();
    }

    private Map<String, Object> asset(UUID project, JsonNode id, String kind) {
        UUID value;
        try { if (id == null || !id.isTextual()) throw new IllegalArgumentException(); value = UUID.fromString(id.asText()); }
        catch (IllegalArgumentException e) { throw bad("asset id must be a UUID"); }
        var rows = db.queryForList("SELECT id,kind,sha256,width,height,frames,duration_ms FROM project_assets WHERE id=? AND project_id=?", value, project);
        if (rows.isEmpty() || !kind.equals(rows.get(0).get("kind")) && !("VIDEO".equals(kind) && "RENDER".equals(rows.get(0).get("kind"))))
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, kind.toLowerCase() + " asset not found in project: " + value);
        return rows.get(0);
    }

    private Normalized image(UUID project, ObjectNode p) {
        only(p, "provider", "model", "prompt", "ratio", "resolution", "count", "referenceAssetIds", "promptSource", "creditConfirmed");
        String provider = text(p, "provider", 40, true), modelName = text(p, "model", 120, true);
        ProviderCatalog.Model model = providers.model(provider, modelName);
        if (model == null) throw bad("unknown image provider or model");
        text(p, "prompt", 8000, true);
        String ratio = text(p, "ratio", 20, true), resolution = text(p, "resolution", 20, true);
        if (!model.ratios().contains(ratio)) throw bad("ratio not supported by model: " + ratio);
        BigDecimal price = model.prices().get(resolution);
        if (price == null) throw bad("resolution not supported by model: " + resolution);
        if (!p.has("count")) p.put("count", 1);
        long count = integer(p, "count", 1, model.maxCount());
        List<UUID> inputs = new ArrayList<>();
        JsonNode refs = p.path("referenceAssetIds");
        if (p.has("referenceAssetIds")) {
            if (!refs.isArray() || refs.size() > model.maxReferences()) throw bad("too many reference images");
            for (JsonNode ref : refs) inputs.add((UUID) asset(project, ref, "IMAGE").get("id"));
            if (new HashSet<>(inputs).size() != inputs.size()) throw bad("duplicate reference image");
        }
        if (p.has("promptSource")) {
            JsonNode s = p.get("promptSource");
            if (!s.isObject() || s.size() > 3 || text(s, "file", 300, true) == null || text(s, "section", 200, true) == null
                    || !s.path("sha256").asText().matches("[0-9a-f]{64}")) throw bad("invalid promptSource");
        }
        boolean confirmed = p.path("creditConfirmed").asBoolean(false);
        p.remove("creditConfirmed");
        BigDecimal estimated = price.multiply(BigDecimal.valueOf(count));
        if (estimated.compareTo(providers.confirmThreshold()) > 0 && !confirmed) throw new CreditConfirmationRequired(estimated);
        p.put("estimatedCredits", estimated);
        return new Normalized(p, inputs);
    }

    private Normalized video(UUID project, ObjectNode p) {
        only(p, "prompt", "width", "height", "frames", "seed", "firstFrameAssetId", "lastFrameAssetId", "referenceImages");
        text(p, "prompt", 10000, true);
        long width = integer(p, "width", 32, 1344), height = integer(p, "height", 32, 1344), frames = integer(p, "frames", 5, H3_MAX_FRAMES);
        if (width % 32 != 0 || height % 32 != 0 || width * height > H3_MAX_PIXELS) throw bad("width and height must be multiples of 32 within 768x1344");
        if (frames % 17 != 5) throw bad("frames must be 17k+5 (5, 22, 39, 56, 73, 90, 107, 124)");
        if (width * height * frames > H3_MAX_PIXEL_FRAMES) throw bad("width*height*frames exceeds the H3 budget");
        if (!p.has("seed")) p.put("seed", random.nextLong(1L << 40));
        integer(p, "seed", 0, Long.MAX_VALUE);
        List<UUID> inputs = new ArrayList<>();
        for (String field : List.of("firstFrameAssetId", "lastFrameAssetId"))
            if (p.has(field)) inputs.add((UUID) asset(project, p.get(field), "IMAGE").get("id"));
        if (p.has("referenceImages")) {
            JsonNode refs = p.get("referenceImages");
            if (!refs.isArray() || refs.size() > 9) throw bad("at most 9 reference images");
            if (!inputs.isEmpty() && !refs.isEmpty()) throw bad("reference images and first/last frames cannot be combined");
            ArrayNode filled = json.createArrayNode();
            Set<UUID> seen = new HashSet<>();
            for (JsonNode ref : refs) {
                if (!ref.isObject()) throw bad("invalid reference image");
                var row = asset(project, ref.get("assetId"), "IMAGE");
                String role = ref.path("role").asText("object"), label = ref.path("label").asText("");
                if (!Set.of("character", "scene", "object").contains(role) || label.isBlank() || label.length() > 80) throw bad("invalid reference role or label");
                if (!seen.add((UUID) row.get("id"))) throw bad("duplicate reference image");
                filled.addObject().put("assetId", row.get("id").toString()).put("sha256", row.get("sha256").toString()).put("role", role).put("label", label);
                inputs.add((UUID) row.get("id"));
            }
            p.set("referenceImages", filled);
        }
        p.put("fps", 24).put("steps", 8);
        p.set("runtimeSnapshot", runtimeSnapshot());
        return new Normalized(p, inputs);
    }

    private Normalized frame(UUID project, ObjectNode p) {
        only(p, "sourceAssetId", "frameIndex");
        var source = asset(project, p.get("sourceAssetId"), "VIDEO");
        int frames = source.get("frames") == null ? Integer.MAX_VALUE : ((Number) source.get("frames")).intValue();
        if (!p.has("frameIndex")) p.put("frameIndex", -1);
        integer(p, "frameIndex", -1, frames - 1L);
        return new Normalized(p, List.of((UUID) source.get("id")));
    }

    private Normalized tts(ObjectNode p) {
        only(p, "text", "style", "seed");
        text(p, "text", 2000, true);
        text(p, "style", 2000, false);
        if (p.has("seed")) integer(p, "seed", 0, Integer.MAX_VALUE);
        return new Normalized(p, List.of());
    }

    private Normalized sfx(UUID project, ObjectNode p) {
        only(p, "prompt", "seconds", "steps", "variant", "sourceAssetId");
        text(p, "prompt", 500, true);
        integer(p, "seconds", 1, 30);
        if (p.has("steps")) integer(p, "steps", 1, 100); else p.put("steps", 25);
        if (p.has("variant")) {
            String v = text(p, "variant", 32, true);
            if (!Set.of("small_44k", "large_44k_v2").contains(v)) throw bad("invalid variant");
        } else {
            p.put("variant", "large_44k_v2");
        }
        List<UUID> inputs = new ArrayList<>();
        if (p.has("sourceAssetId") && !p.get("sourceAssetId").isNull())
            inputs.add((UUID) asset(project, p.get("sourceAssetId"), "VIDEO").get("id"));
        return new Normalized(p, inputs);
    }

    private Normalized render(UUID project, ObjectNode p) {
        only(p, "width", "height", "clips", "audio", "clipAudio");
        long width = integer(p, "width", 64, 4096), height = integer(p, "height", 64, 4096);
        if (width % 2 != 0 || height % 2 != 0) throw bad("render size must be even");
        if (!p.has("clipAudio")) p.put("clipAudio", true);
        if (!p.get("clipAudio").isBoolean()) throw bad("invalid clipAudio");
        JsonNode clips = p.path("clips");
        if (!clips.isArray() || clips.isEmpty() || clips.size() > 400) throw bad("clips must contain 1-400 entries");
        LinkedHashSet<UUID> inputs = new LinkedHashSet<>();
        for (JsonNode clip : clips) {
            if (!clip.isObject()) throw bad("invalid clip");
            var row = asset(project, clip.get("assetId"), "VIDEO");
            int frames = ((Number) row.get("frames")).intValue();
            long in = clip.has("inFrame") ? integer(clip, "inFrame", 0, frames - 1L) : 0;
            long out = clip.has("outFrame") ? integer(clip, "outFrame", 1, frames) : frames;
            if (out <= in) throw bad("clip outFrame must follow inFrame");
            inputs.add((UUID) row.get("id"));
        }
        JsonNode audio = p.path("audio");
        if (p.has("audio")) {
            if (!audio.isArray() || audio.size() > 800) throw bad("invalid audio list");
            for (JsonNode item : audio) {
                inputs.add((UUID) asset(project, item.get("assetId"), "AUDIO").get("id"));
                integer(item, "startMs", 0, 24L * 3600 * 1000);
            }
        }
        return new Normalized(p, new ArrayList<>(inputs));
    }

    public ObjectNode runtimeSnapshot() {
        ObjectNode runtime = json.createObjectNode();
        runtime.put("engine", "minimax_h3_fl2va_native").put("sampler", "dual_clock_euler").put("scheduler", "native_flow")
               .put("steps", 8).put("shiftVideo", 12).put("shiftAudio", 3);
        ObjectNode weights = runtime.putObject("weightsSha256");
        weights.put("checkpoint", "e889202c41dafb67b10d67b97f0d8541508036a6090af23425a5c2615d03c47a");
        weights.put("textEncoder", "a166c7bbbe66a22065159e478335fee4a633c4a3e3bb34c8e8ac4cc91bf4996f");
        weights.put("videoVae", "9bb2d96f218c76babd85e0611b85ca8fb330a90546c01a0005e8a58a59593410");
        weights.put("audioVae", "8e505d95dd1561d47abd43d4238fd40d9bb1ae9e147ed0a4cba778d76ae4db48");
        return runtime;
    }

    public static String mediaType(String type) {
        return switch (type) {
            case "IMAGE_GENERATE", "FRAME_EXTRACT" -> "image/png";
            case "AUDIO_TTS", "AUDIO_SFX" -> "audio/wav";
            default -> "video/mp4";
        };
    }

    public long maxBytes(String type) {
        return switch (type) {
            case "IMAGE_GENERATE", "FRAME_EXTRACT" -> 64L << 20;
            case "AUDIO_TTS", "AUDIO_SFX" -> 128L << 20;
            case "VIDEO" -> 512L << 20;
            default -> 2048L << 20;
        };
    }

    /** Checks worker-reported metadata against the task and the staged uploads the server hashed itself. */
    public List<Output> outputs(String type, JsonNode params, JsonNode result, Map<Integer, String> stagedTypes) {
        if (result == null || !result.isObject() || !result.path("artifacts").isArray()) throw bad("result.artifacts required");
        JsonNode artifacts = result.get("artifacts");
        int expected = type.equals("IMAGE_GENERATE") ? -1 : 1;
        if (artifacts.isEmpty() || (expected > 0 && artifacts.size() != expected) || artifacts.size() > params.path("count").asInt(1) && type.equals("IMAGE_GENERATE"))
            throw bad("unexpected artifact count");
        String mediaType = mediaType(type);
        String kind = switch (type) {
            case "IMAGE_GENERATE", "FRAME_EXTRACT" -> "IMAGE";
            case "AUDIO_TTS", "AUDIO_SFX" -> "AUDIO";
            case "VIDEO" -> "VIDEO";
            default -> "RENDER";
        };
        List<Output> outputs = new ArrayList<>();
        Set<Integer> seen = new HashSet<>();
        for (JsonNode a : artifacts) {
            int index = (int) integer(a, "index", 0, 15);
            if (!seen.add(index) || !mediaType.equals(stagedTypes.get(index))) throw bad("artifact " + index + " missing or not " + mediaType);
            ObjectNode metadata = a.has("metadata") && a.get("metadata").isObject() ? (ObjectNode) a.get("metadata").deepCopy() : json.createObjectNode();
            if (metadata.toString().length() > 8000) throw bad("artifact metadata too large");
            Integer width = null, height = null, frames = null;
            Long duration = null;
            if (!kind.equals("AUDIO")) {
                width = (int) integer(a, "width", 1, 16384);
                height = (int) integer(a, "height", 1, 16384);
            }
            if (kind.equals("VIDEO") || kind.equals("RENDER")) {
                frames = (int) integer(a, "frames", 1, 24 * 3600 * 24);
                duration = integer(a, "durationMs", 1, 24L * 3600 * 1000);
            }
            if (kind.equals("AUDIO")) {
                duration = integer(a, "durationMs", 1, 3600_000);
                integer(a, "sampleRate", 8000, 48000);
                integer(a, "channels", 1, 2);
                metadata.put("sampleRate", a.get("sampleRate").asInt()).put("channels", a.get("channels").asInt());
                metadata.put("engine", text(a, "engine", 120, true));
            }
            if (type.equals("VIDEO")) {
                if (width != params.path("width").asInt() || height != params.path("height").asInt() || frames != params.path("frames").asInt()
                        || Math.abs(duration - Math.round(frames * 1000.0 / 24)) > 150) throw bad("video does not match requested geometry");
                metadata.put("hasAudio", a.path("hasAudio").asBoolean(false));
            }
            if (type.equals("CANVAS_RENDER") && (width != params.path("width").asInt() || height != params.path("height").asInt()))
                throw bad("render does not match requested size");
            outputs.add(new Output(index, kind, mediaType, width, height, frames, duration, metadata));
        }
        return outputs;
    }
}
