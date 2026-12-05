package com.pastors.task;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.math.BigDecimal;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

/** Image platform catalogue shared with image workers: models, ratios, resolutions and unit prices. */
@Component
public class ProviderCatalog {
    private final ObjectMapper json;
    private final Path file;

    public ProviderCatalog(ObjectMapper json, @Value("${IMAGE_PROVIDERS_FILE:../config/image-providers.json}") String file) {
        this.json = json;
        this.file = Path.of(file);
    }

    public record Model(String provider, String model, int maxCount, int maxReferences, List<String> ratios, Map<String, BigDecimal> prices) {}

    private JsonNode load() {
        try {
            JsonNode root = json.readTree(Files.readString(file));
            if (root.path("schema_version").asInt() != 1) throw new IllegalStateException("unsupported image provider catalogue");
            return root;
        } catch (java.io.IOException e) {
            throw new IllegalStateException("image provider catalogue unavailable: " + file, e);
        }
    }

    public BigDecimal confirmThreshold() {
        return load().path("credit_confirm_threshold").decimalValue();
    }

    public Model model(String provider, String model) {
        JsonNode node = load().path("providers").path(provider).path("models").path(model);
        if (!node.isObject()) return null;
        List<String> ratios = new ArrayList<>();
        node.path("ratios").fieldNames().forEachRemaining(ratios::add);
        Map<String, BigDecimal> prices = new LinkedHashMap<>();
        node.path("resolutions").fields().forEachRemaining(e -> prices.put(e.getKey(), e.getValue().decimalValue()));
        return new Model(provider, model, node.path("max_count").asInt(1), node.path("max_references").asInt(0), ratios, prices);
    }

    /** Public view for the canvas: no executable paths or account identifiers. */
    public List<Map<String, Object>> describe() {
        List<Map<String, Object>> result = new ArrayList<>();
        load().path("providers").fields().forEachRemaining(p -> p.getValue().path("models").fields().forEachRemaining(m -> {
            Model model = model(p.getKey(), m.getKey());
            Map<String, Object> view = new LinkedHashMap<>();
            view.put("provider", p.getKey());
            view.put("providerLabel", p.getValue().path("label").asText(p.getKey()));
            view.put("model", m.getKey());
            view.put("modelLabel", m.getValue().path("label").asText(m.getKey()));
            view.put("maxCount", model.maxCount());
            view.put("maxReferences", model.maxReferences());
            view.put("ratios", model.ratios());
            view.put("prices", model.prices());
            result.add(view);
        }));
        return result;
    }
}
