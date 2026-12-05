package com.pastors.novel;

import com.fasterxml.jackson.databind.*;
import com.fasterxml.jackson.databind.node.*;
import java.nio.file.*;
import java.util.List;
import java.util.function.Consumer;

/** Uses pinned Python-generated results; simulated model verdicts are not truth evidence. */
public final class ReferenceAdaptationTraceCheck {
    static int accepted,rejected,vectors;
    static ObjectNode quality(ObjectNode fixture) { return (ObjectNode)fixture.path("result").path("metadata").path("quality"); }
    static ObjectNode snapshot(ObjectNode fixture) { return (ObjectNode)fixture.path("params").path("snapshot"); }
    static ObjectNode trace(ObjectNode fixture) { return (ObjectNode)quality(fixture).path("adaptationTrace"); }
    static void validate(ObjectNode fixture) {
        ReferenceQuality.validate(snapshot(fixture),fixture.path("result").path("content"),quality(fixture));
    }
    static void reject(ObjectNode good,Consumer<ObjectNode> mutate) {
        ObjectNode bad=good.deepCopy();mutate.accept(bad);
        try { validate(bad); } catch(IllegalArgumentException expected) { rejected++;return; }
        throw new AssertionError("Accepted corrupt adaptation trace fixture");
    }
    public static void main(String[] args) throws Exception {
        JsonNode fixtures=new ObjectMapper().readTree(Files.readString(Path.of(args[0])));
        for(String name:List.of("summary","object","creative","crlf","whitespace","multi")) {
            ObjectNode fixture=(ObjectNode)fixtures.path(name);
            if(snapshot(fixture).path("adaptationTraceVersion").asInt()!=1||!fixture.path("params").path("snapshotCanonical").isTextual())
                throw new AssertionError("Fixture did not exercise a pinned signed task");
            validate(fixture);accepted++;
        }
        ObjectNode good=(ObjectNode)fixtures.path("summary");
        reject(good,f->quality(f).remove("adaptationTrace"));
        reject(good,f->snapshot(f).remove("adaptationTraceVersion"));
        reject(good,f->snapshot(f).put("adaptationTraceVersion",2));
        reject(good,f->snapshot(f).put("adaptationTraceVersion",true));
        reject(good,f->trace(f).put("scope","full-book-facts"));
        reject(good,f->trace(f).put("version",1.0));
        reject(good,f->trace(f).put("snapshotSha256","stale"));
        reject(good,f->trace(f).put("candidateSha256","stale"));
        reject(good,f->trace(f).put("reviewSha256","stale"));
        reject(good,f->trace(f).put("extra",true));
        reject(good,f->((ArrayNode)trace(f).path("dependencies")).removeAll());
        reject(good,f->((ArrayNode)trace(f).path("units")).removeAll());
        reject(good,f->((ObjectNode)trace(f).path("units").get(0)).put("sha256","stale"));
        reject(good,f->((ObjectNode)trace(f).path("sources").get(0)).put("quoteSha256","stale"));
        reject(good,f->((ObjectNode)trace(f).path("sources").get(0)).put("sourceId","another-book"));
        reject(good,f->((ObjectNode)trace(f).path("assertions").get(0)).put("reviewIndex",1));
        reject(good,f->((ObjectNode)trace(f).path("assertions").get(0)).put("unitPath","content/999"));
        reject(good,f->((ObjectNode)f.path("result")).put("content","过期候选。"));
        reject(good,f->((ObjectNode)quality(f).path("review").path("claims").get(0)).put("speaker","未审核修改"));
        reject(good,f->((ObjectNode)quality(f).path("evidence").get(0)).put("claim","被替换的抽取提示"));
        reject(good,f->((ObjectNode)quality(f).path("reviewProof").path("reviewer")).put("digest","c".repeat(64)));
        reject(good,f->quality(f).putArray("repairContracts").addObject().put("modified",true));
        reject(good,f->((ObjectNode)quality(f).path("reviewHistory").get(0)).put("contentSha256","stale"));
        for(String dependency:List.of("settings","outline","episode","novel","rootSummary","children","sourceGroups","creativeContext","futureDependency"))
            reject(good,f->snapshot(f).putObject(dependency).put("id","unchanged-id").put("content","changed"));
        ObjectNode creative=(ObjectNode)fixtures.path("creative");
        reject(creative,f->trace(f).put("basis","source-evidence"));
        reject(creative,f->((ObjectNode)trace(f).path("stateTransitions").get(1)).put("causalPath","content/0"));
        reject(creative,f->((ObjectNode)trace(f).path("stateTransitions").get(0)).put("causalPath","content/1"));
        reject(creative,f->((ArrayNode)trace(f).path("stateTransitions")).remove(0));
        reject(creative,f->((ObjectNode)quality(f).path("review").path("states").get(0)).put("causeQuote","沈青走入庭院。"));
        reject((ObjectNode)fixtures.path("whitespace"),f->quality(f).putObject("adaptationTrace"));
        ObjectNode legacy=good.deepCopy();snapshot(legacy).remove("adaptationTraceVersion");quality(legacy).remove("adaptationTrace");
        validate(legacy);accepted++;
        for(JsonNode vector:fixtures.path("canonicalVectors")) {
            if(!ReferenceAdaptationTrace.digest(vector.path("value")).equals(vector.path("sha256").asText()))
                throw new AssertionError("Java/Python canonical trace hash differs: "+vector.path("value"));
            vectors++;
        }
        System.out.println("Java/Python adaptation trace parity: "+accepted+" valid fixtures, "+rejected+" corrupt fixtures rejected, "+vectors+" canonical vectors");
    }
}
