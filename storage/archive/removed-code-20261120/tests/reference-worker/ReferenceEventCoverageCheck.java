package com.pastors.novel;

import com.fasterxml.jackson.databind.*;
import com.fasterxml.jackson.databind.node.*;
import java.nio.file.*;
import java.util.function.Consumer;

/** Run against a real Python-worker fixture to check Java/Python protocol parity. */
public final class ReferenceEventCoverageCheck {
    static int rejected;
    static void validate(JsonNode fixture) {
        ReferenceQuality.validate(fixture.path("params").path("snapshot"), fixture.path("result").path("content"), fixture.path("result").path("metadata").path("quality"));
    }
    static ObjectNode coverage(ObjectNode f) { return (ObjectNode) f.path("result").path("metadata").path("quality").path("eventCoverage"); }
    static ObjectNode window(ObjectNode f) { return (ObjectNode)coverage(f).path("windows").get(0); }
    static void reject(ObjectNode good, Consumer<ObjectNode> mutate) {
        ObjectNode bad=good.deepCopy(); mutate.accept(bad);
        try { validate(bad); } catch (IllegalArgumentException expected) { rejected++; return; }
        throw new AssertionError("Accepted corrupt event coverage fixture");
    }
    public static void main(String[] args) throws Exception {
        ObjectNode good=(ObjectNode)new ObjectMapper().readTree(Files.readString(Path.of(args[0])));
        validate(good);
        reject(good, f->((ObjectNode)f.path("result").path("metadata").path("quality")).remove("eventCoverage"));
        reject(good, f->((ObjectNode)f.path("params").path("snapshot")).remove("eventCoverageVersion"));
        reject(good, f->coverage(f).put("contentSha256","stale"));
        reject(good, f->window(f).put("start",1));
        reject(good, f->window(f).put("end",window(f).path("end").asInt()-1));
        reject(good, f->window(f).put("contextEnd",window(f).path("contextEnd").asInt()-1));
        reject(good, f->((ArrayNode)coverage(f).path("checks")).removeAll());
        reject(good, f->((ObjectNode)coverage(f).path("checks").get(0)).put("status","MISSING"));
        reject(good, f->((ObjectNode)coverage(f).path("checks").get(0)).putArray("paths").add("content/999"));
        reject(good, f->((ObjectNode)window(f).path("events").get(0).path("anchors").get(0)).put("quote","伪造原文"));
        reject(good, f->((ObjectNode)window(f).path("events").get(0).path("anchors").get(0)).put("sourceId","another-book"));
        reject(good, f->((ObjectNode)window(f).path("events").get(0)).put("id","unknown-event"));
        reject(good, f->((ObjectNode)window(f).path("events").get(0)).put("obligation","必须保留的事件关系"));
        reject(good, f->{ArrayNode events=(ArrayNode)window(f).path("events");events.remove(events.size()-1);});
        reject(good, f->{JsonNode events=window(f).path("events");((ObjectNode)events.get(events.size()-1)).remove("origin");});
        reject(good, f->{JsonNode events=window(f).path("events");((ObjectNode)events.get(events.size()-1)).put("obligation","编造的结局");});
        ObjectNode script=good.deepCopy(), snap=(ObjectNode)script.path("params").path("snapshot");
        ObjectNode source=snap.path("segment").deepCopy(); source.put("sourceId",snap.path("referenceId").asText());
        snap.put("type","REFERENCE_SCRIPT");snap.putArray("qualitySources").add(source);
        ObjectNode retrieval=snap.putObject("retrievalContext");retrieval.putArray("sources").add(source.deepCopy());retrieval.putObject("provenance").put("omittedCodePoints",0);
        validate(script);
        reject(script,f->((ObjectNode)f.path("params").path("snapshot").path("retrievalContext").path("provenance")).put("omittedCodePoints",1));
        reject(script,f->((ObjectNode)f.path("params").path("snapshot").path("qualitySources").get(0)).put("text","另一段原文"));
        System.out.println("Java/Python coverage parity: valid fixture accepted; "+rejected+" corrupt fixtures rejected");
    }
}
