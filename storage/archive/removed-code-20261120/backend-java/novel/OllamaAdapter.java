package com.pastors.novel;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import org.springframework.stereotype.Component;
import org.springframework.beans.factory.annotation.Value;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.pastors.generation.AsyncRequest;
import com.pastors.generation.Capabilities;
import com.pastors.generation.InvokeRequest;
import com.pastors.generation.InvokeResponse;
import com.pastors.generation.ModelApiAdapter;
import com.pastors.generation.ModelInfo;
import com.pastors.generation.SubmitResponse;
import com.pastors.generation.TaskStatus;

/**
 * 真实 LLM 适配器：本机 Ollama（同步 {@code /api/generate}）。
 *
 * <p>只实现同步 {@link #invoke}；异步三方法（submit / query / cancel）本段不接，
 * 一律抛 {@link UnsupportedOperationException}。HTTP 客户端用 JDK 自带
 * {@link HttpClient}，不引入任何新依赖。
 */
@Component
public class OllamaAdapter implements ModelApiAdapter {

    /** Ollama 同步生成端点。 */
    private final String generateUrl;

    /** Ollama 模型清单端点。 */
    private final String tagsUrl;
    private final String configuredModel;

    /** 默认模型键（本机已拉取 qwen3-4b）。 */
    static final String DEFAULT_MODEL_KEY = "qwen3-4b";

    /** 写入响应元数据的模型版本标识。 */
    static final String MODEL_VERSION = "qwen3-4b-ollama";

    /** 同步生成超时（本机 4B 模型冷启动较慢）。 */
    private static final Duration GENERATE_TIMEOUT = Duration.ofSeconds(120);

    /** 模型清单查询超时。 */
    private static final Duration TAGS_TIMEOUT = Duration.ofSeconds(10);

    private final HttpClient httpClient;

    private final ObjectMapper objectMapper;

    public OllamaAdapter(@Value("${app.ollama.base-url:http://127.0.0.1:11434}") String baseUrl, @Value("${app.ollama.model:qwen3-4b}") String configuredModel) {
        this.generateUrl = baseUrl.replaceAll("/+$", "") + "/api/generate";
        this.tagsUrl = baseUrl.replaceAll("/+$", "") + "/api/tags";
        this.configuredModel = configuredModel;
        this.httpClient = HttpClient.newBuilder()
                .connectTimeout(Duration.ofSeconds(5))
                .build();
        this.objectMapper = new ObjectMapper();
    }

    @Override
    public Capabilities describeCapabilities() {
        return new Capabilities("LLM", 40960, Map.of());
    }

    @Override
    public List<ModelInfo> listModels() {
        try {
            HttpRequest request = HttpRequest.newBuilder(URI.create(tagsUrl))
                    .timeout(TAGS_TIMEOUT)
                    .GET()
                    .build();
            HttpResponse<String> response = httpClient.send(request,
                    HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));
            if (response.statusCode() != 200) {
                return new ArrayList<>();
            }
            JsonNode root = objectMapper.readTree(response.body());
            JsonNode models = root.path("models");
            List<ModelInfo> result = new ArrayList<>();
            if (models.isArray()) {
                for (JsonNode node : models) {
                    String name = node.path("name").asText("");
                    if (name.isEmpty()) {
                        continue;
                    }
                    result.add(new ModelInfo(name, MODEL_VERSION, "", "LLM", describeCapabilities()));
                }
            }
            return result;
        } catch (InterruptedException ex) {
            Thread.currentThread().interrupt();
            return new ArrayList<>();
        } catch (Exception ex) {
            return new ArrayList<>();
        }
    }

    @Override
    public InvokeResponse invoke(InvokeRequest request) {
        String modelKey = request.modelKey();
        if (modelKey == null || modelKey.isBlank()) {
            modelKey = configuredModel;
        }
        Map<String, Object> body = Map.of(
                "model", modelKey,
                "prompt", request.prompt() == null ? "" : request.prompt(),
                "stream", false);
        try {
            String json = objectMapper.writeValueAsString(body);
            HttpRequest httpRequest = HttpRequest.newBuilder(URI.create(generateUrl))
                    .timeout(GENERATE_TIMEOUT)
                    .header("Content-Type", "application/json; charset=utf-8")
                    .POST(HttpRequest.BodyPublishers.ofString(json, StandardCharsets.UTF_8))
                    .build();
            HttpResponse<String> response = httpClient.send(httpRequest,
                    HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));
            if (response.statusCode() != 200) {
                throw new IllegalStateException(
                        "ollama /api/generate returned HTTP " + response.statusCode() + ": " + response.body());
            }
            JsonNode root = objectMapper.readTree(response.body());
            String content = root.path("response").asText("");
            return new InvokeResponse(content, Map.of("model_version", modelKey));
        } catch (InterruptedException ex) {
            Thread.currentThread().interrupt();
            throw new IllegalStateException("ollama invoke interrupted", ex);
        } catch (java.io.IOException ex) {
            throw new IllegalStateException("ollama invoke failed: " + ex.getMessage(), ex);
        }
    }

    @Override
    public SubmitResponse submit(AsyncRequest request) {
        throw new UnsupportedOperationException("OllamaAdapter 本段只支持同步 invoke，不支持异步 submit");
    }

    @Override
    public TaskStatus query(String providerTaskId) {
        throw new UnsupportedOperationException("OllamaAdapter 本段只支持同步 invoke，不支持异步 query");
    }

    @Override
    public void cancel(String providerTaskId) {
        throw new UnsupportedOperationException("OllamaAdapter 本段只支持同步 invoke，不支持异步 cancel");
    }

    /** 默认模型键，供 Service 组 invoke 入参。 */
    public String modelKey() {
        return configuredModel;
    }
}
