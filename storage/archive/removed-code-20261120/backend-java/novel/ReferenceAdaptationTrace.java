package com.pastors.novel;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.*;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.*;

/** Replays provenance for the reviewed candidate; does not certify semantic truth. */
final class ReferenceAdaptationTrace {
    private static final JsonNodeFactory JSON = JsonNodeFactory.instance;
    private static final String HASH_ALGORITHM = "sha256-canonical-json-exact-numbers-v1";
    private ReferenceAdaptationTrace() {}
    private static void require(boolean ok, String message) {
        if (!ok) throw new IllegalArgumentException(message);
    }
    private static boolean hash(JsonNode value) {
        return value.isTextual() && value.asText().matches("[a-f0-9]{64}");
    }
    static int compareKeys(String left, String right) {
        int a=0,b=0;
        while(a<left.length() && b<right.length()) {
            int x=left.codePointAt(a),y=right.codePointAt(b);
            if(x!=y)return Integer.compare(x,y);
            a+=java.lang.Character.charCount(x);b+=java.lang.Character.charCount(y);
        }
        return Integer.compare(left.length()-a,right.length()-b);
    }
    private static List<String> keys(JsonNode node) {
        List<String> keys=new ArrayList<>();node.fieldNames().forEachRemaining(keys::add);
        keys.sort(ReferenceAdaptationTrace::compareKeys);return keys;
    }
    private static String quoted(String value) {
        StringBuilder out=new StringBuilder("\"");
        for(int i=0;i<value.length();i++) {
            char c=value.charAt(i);
            switch(c) {
                case '"' -> out.append("\\\"");
                case '\\' -> out.append("\\\\");
                case '\b' -> out.append("\\b");
                case '\f' -> out.append("\\f");
                case '\n' -> out.append("\\n");
                case '\r' -> out.append("\\r");
                case '\t' -> out.append("\\t");
                default -> {
                    if(c<32)out.append(String.format(Locale.ROOT,"\\u%04x",(int)c));
                    else if(java.lang.Character.isHighSurrogate(c)) {
                        require(i+1<value.length() && java.lang.Character.isLowSurrogate(value.charAt(i+1)),"Unpaired trace surrogate");
                        out.append(c).append(value.charAt(++i));
                    } else {
                        require(!java.lang.Character.isLowSurrogate(c),"Unpaired trace surrogate");out.append(c);
                    }
                }
            }
        }
        return out.append('"').toString();
    }
    /** Exact binary64 decimal form avoids differing Java/Python shortest-double renderers. */
    static String canonical(JsonNode node) {
        if(node.isNull())return "null";
        if(node.isBoolean())return node.asBoolean()?"true":"false";
        if(node.isIntegralNumber())return node.bigIntegerValue().toString();
        if(node.isFloatingPointNumber()) {
            double value=node.doubleValue();require(Double.isFinite(value),"Non-finite trace dependency");
            return value==0?"0":new BigDecimal(value).stripTrailingZeros().toPlainString();
        }
        if(node.isTextual())return quoted(node.asText());
        if(node.isArray()) {
            List<String> parts=new ArrayList<>();node.forEach(n->parts.add(canonical(n)));
            return "["+String.join(",",parts)+"]";
        }
        if(node.isObject()) {
            List<String> parts=new ArrayList<>();
            for(String key:keys(node))parts.add(quoted(key)+":"+canonical(node.get(key)));
            return "{"+String.join(",",parts)+"}";
        }
        throw new IllegalArgumentException("Non-JSON trace dependency");
    }
    private static String textDigest(String text) {
        try{return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(text.getBytes(StandardCharsets.UTF_8)));}
        catch(java.security.NoSuchAlgorithmException e){throw new IllegalStateException(e);}
    }
    static String digest(JsonNode value) { return textDigest(canonical(value)); }

    static void validate(JsonNode snapshot, JsonNode content, JsonNode quality) {
        if(!snapshot.has("adaptationTraceVersion")) {
            require(!quality.has("adaptationTrace"),"Unversioned adaptation trace");return;
        }
        JsonNode version=snapshot.path("adaptationTraceVersion");
        require(version.isIntegralNumber() && version.canConvertToInt() && version.asInt()==1,"Unsupported adaptation trace version");
        if("WHITESPACE".equals(quality.path("policy").asText())) {
            require(!quality.has("adaptationTrace"),"Whitespace has no model-reviewed candidate trace");return;
        }
        require(quality.path("adaptationTrace").isObject(),"Missing adaptation trace for pinned task");
        require(build(snapshot,content,quality).equals(quality.path("adaptationTrace")),"Adaptation trace is modified or stale");
    }

    private static ObjectNode build(JsonNode snapshot, JsonNode content, JsonNode quality) {
        boolean creative=CreationPipelineContract.creative(snapshot);
        boolean derived=DerivedAnalysisQuality.required(snapshot);
        require((derived?"DERIVED_ANALYSIS":creative?"CREATIVE":"FAITHFUL").equals(quality.path("policy").asText()),"Trace policy differs from task");
        JsonNode review=quality.path("review"),proof=quality.path("reviewProof"),evidence=quality.path("evidence");
        require(review.isObject()&&proof.isObject()&&evidence.isArray(),"Missing reviewed trace inputs");
        require(review.path("checks").isObject()&&review.path("checks").size()==4&&review.path("findings").isArray()
            &&review.path("findings").isEmpty(),"Trace needs a passed candidate review");
        for(String check:List.of("facts","attribution","continuity","plan"))
            require("PASS".equals(review.path("checks").path(check).asText()),"Trace needs a passed candidate review");
        require("PASSED".equals(proof.path("status").asText())&&proof.path("distinctDigests").isBoolean()
            &&proof.path("distinctDigests").asBoolean()&&hash(proof.path("snapshotSha256"))&&hash(quality.path("contentSha256"))
            &&proof.path("contentSha256").equals(quality.path("contentSha256")),"Trace needs bound independent review proof");
        require(proof.path("generator").equals(snapshot.path("reviewPolicy").path("generator"))
            &&proof.path("reviewer").equals(snapshot.path("reviewPolicy").path("reviewer")),"Trace review identity differs from pinned policy");
        JsonNode claims=review.path("claims"),states=review.path("states");
        require(claims.isArray()&&states.isArray(),"Invalid reviewed trace records");
        ObjectNode result=JSON.objectNode();
        result.put("version",1).put("scope","reviewed-candidate-only").put("basis",derived?"derived-analysis":creative?"creative-context":"source-evidence")
            .put("hashAlgorithm",HASH_ALGORITHM).put("snapshotSha256",proof.path("snapshotSha256").asText())
            .put("snapshotBindingSha256",digest(snapshot)).put("contentSha256",quality.path("contentSha256").asText())
            .put("candidateSha256",digest(content)).put("reviewSha256",digest(review)).put("reviewProofSha256",digest(proof))
            .put("evidenceSha256",digest(evidence));
        ObjectNode qualityBody=((ObjectNode)quality).deepCopy();qualityBody.remove("adaptationTrace");
        result.put("qualitySha256",digest(qualityBody));
        ArrayNode dependencies=result.putArray("dependencies");
        for(String key:keys(snapshot))dependencies.addObject().put("path",key).put("sha256",digest(snapshot.get(key)));
        ArrayNode sources=result.putArray("sources");Set<String> evidenceIds=new HashSet<>();
        for(JsonNode item:evidence) {
            require(item.isObject()&&item.path("id").isTextual()&&evidenceIds.add(item.path("id").asText()),"Invalid trace evidence identity");
            JsonNode start=item.path("start"),end=item.path("end"),quote=item.path("quote");
            require(quote.isTextual()&&start.isIntegralNumber()&&start.canConvertToInt()&&end.isIntegralNumber()
                &&end.canConvertToInt()&&start.asInt()>=0&&(long)end.asInt()==(long)start.asInt()+quote.asText().codePointCount(0,quote.asText().length())
                &&item.path("sourceId").isTextual(),"Invalid trace source coordinates");
            sources.addObject().put("evidenceId",item.path("id").asText()).put("sourceId",item.path("sourceId").asText())
                .put("start",start.asInt()).put("end",end.asInt()).put("quoteSha256",textDigest(quote.asText()));
        }
        if(derived){ArrayNode derivedSources=result.putArray("derivedSources");for(JsonNode source:quality.path("derivedSources")){
            require(source.path("id").isTextual()&&evidenceIds.add(source.path("id").asText()),"Duplicate derived trace identity");
            derivedSources.addObject().put("id",source.path("id").asText()).put("kind",source.path("kind").asText()).put("contentSha256",source.path("contentSha256").asText());
        }}
        Map<String,String> unitMap=ReferenceQuality.units(content);ArrayNode units=result.putArray("units");
        unitMap.forEach((path,text)->units.addObject().put("path",path).put("sha256",textDigest(text)));
        ArrayNode assertions=result.putArray("assertions");Set<String> covered=new HashSet<>();int index=0;
        for(JsonNode claim:claims) {
            String path=claim.path("path").asText();JsonNode ids=claim.path("evidenceIds");
            require(claim.isObject()&&claim.path("path").isTextual()&&unitMap.containsKey(path)
                &&"SUPPORTED".equals(claim.path("support").asText())&&ids.isArray(),"Trace assertion does not belong to a supported candidate unit");
            Set<String> seen=new HashSet<>();
            for(JsonNode id:ids)require(id.isTextual()&&evidenceIds.contains(id.asText())&&seen.add(id.asText()),"Trace assertion references unknown evidence");
            if(creative)require(Set.of("FICTION","PRESENTATION").contains(claim.path("kind").asText())&&ids.isEmpty(),"Creative candidate cannot claim original-book fact support");
            covered.add(path);assertions.addObject().put("reviewIndex",index++).put("unitPath",path).set("evidenceIds",ids.deepCopy());
        }
        require(covered.equals(unitMap.keySet()),"Trace omitted reviewed candidate units");
        Map<String,Integer> positions=new HashMap<>();Map<String,List<String>> paths=new HashMap<>();index=0;
        for(var unit:unitMap.entrySet()) {
            positions.put(unit.getKey(),index++);paths.computeIfAbsent(unit.getValue(),unused->new ArrayList<>()).add(unit.getKey());
        }
        ArrayNode transitions=result.putArray("stateTransitions");index=0;
        for(JsonNode state:states) {
            require(state.isObject()&&state.path("quote").isTextual()&&state.path("causeQuote").isTextual(),"Invalid trace state quotation");
            String quote=state.path("quote").asText(),cause=state.path("causeQuote").asText();
            List<String> matches=paths.getOrDefault(quote,List.of()),causes=cause.isEmpty()?List.of():paths.getOrDefault(cause,List.of());
            require(matches.size()==1&&(cause.isEmpty()||causes.size()==1),"Trace state must identify a unique complete candidate unit");
            String path=matches.get(0),causalPath=causes.isEmpty()?"":causes.get(0);
            require(causalPath.isEmpty()||positions.get(causalPath)<=positions.get(path),"Trace causal unit occurs after its state");
            transitions.addObject().put("reviewIndex",index++).put("unitPath",path).put("causalPath",causalPath);
        }
        return result;
    }
}
