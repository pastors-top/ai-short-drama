package com.pastors.novel;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;
import java.net.URI;
import java.net.http.*;
import java.time.Duration;
import java.util.*;

@Service
public class ReferenceReviewPolicy {
    private final String base, generator, reviewer;
    private final ObjectMapper json;
    private final HttpClient client=HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(3)).build();
    public ReferenceReviewPolicy(ObjectMapper json,@Value("${app.ollama.base-url:http://127.0.0.1:11434}") String base,
        @Value("${app.ollama.model:qwen3-4b}") String generator,
        @Value("${app.reference.review-model:${REFERENCE_REVIEW_MODEL:}}") String reviewer) {
        this.json=json; this.base=base; this.generator=generator; this.reviewer=reviewer;
    }
    public ObjectNode policy() {
        if(reviewer.isBlank()) throw unavailable("Independent review model is not configured");
        try {
            HttpRequest request=HttpRequest.newBuilder(URI.create(base.replaceAll("/+$","")+"/api/tags")).timeout(Duration.ofSeconds(5)).GET().build();
            HttpResponse<String> response=client.send(request,HttpResponse.BodyHandlers.ofString());
            if(response.statusCode()!=200) throw unavailable("Ollama model inventory unavailable");
            JsonNode models=json.readTree(response.body()).path("models");
            String a=digest(models,generator), b=digest(models,reviewer);
            if(a.isBlank()||b.isBlank()) throw unavailable("Configured generation or review model is unavailable");
            if(a.equals(b)) throw unavailable("Generation and review models have the same digest");
            ObjectNode policy=json.createObjectNode(); policy.putObject("generator").put("name",generator).put("digest",a); policy.putObject("reviewer").put("name",reviewer).put("digest",b); return policy;
        } catch(ResponseStatusException ex) { throw ex; }
        catch(Exception ex) { if(ex instanceof InterruptedException) Thread.currentThread().interrupt(); throw unavailable("Ollama model inventory unavailable"); }
    }
    private String digest(JsonNode models,String name) {
        String canonical=normalize(name); for(JsonNode m:models) if(canonical.equals(normalize(m.path("name").asText()))||canonical.equals(normalize(m.path("model").asText()))) return m.path("digest").asText();
        return "";
    }
    private String normalize(String name) { if(name==null||name.isBlank())return ""; int slash=name.lastIndexOf('/'); return name.lastIndexOf(':')>slash?name:name+":latest"; }
    private ResponseStatusException unavailable(String reason) { return new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE,reason); }
    public Map<String,Object> readiness() { try { policy(); return Map.of("ready",true,"reason",""); } catch(ResponseStatusException ex) { return Map.of("ready",false,"reason",ex.getReason()); } }
    public void validate(JsonNode snapshot,JsonNode result,String snapshotHash) {
        if("WHITESPACE".equals(result.path("metadata").path("quality").path("policy").asText())) return;
        JsonNode expected=snapshot.path("reviewPolicy"), proof=result.path("metadata").path("quality").path("reviewProof");
        if(!expected.isObject()||!expected.equals(policy())||!expected.path("generator").equals(proof.path("generator"))||!expected.path("reviewer").equals(proof.path("reviewer"))||proof.path("version").asInt()!=1||!"PASSED".equals(proof.path("status").asText())||!"worker-observed-local-ollama".equals(proof.path("attestation").asText())||!proof.path("distinctDigests").asBoolean()||!snapshotHash.equals(proof.path("snapshotSha256").asText())||!result.path("metadata").path("quality").path("contentSha256").asText().equals(proof.path("contentSha256").asText())) throw new ResponseStatusException(HttpStatus.BAD_REQUEST,"Independent review model identity or proof mismatch");
    }
}
