package com.pastors.novel;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.*;
import java.util.*;

/** Reviews analysis of reviewed summaries without relabelling it as primary-source factual proof. */
final class DerivedAnalysisQuality {
    private DerivedAnalysisQuality() {}
    static boolean required(JsonNode snapshot){return "CREATION_CORE".equals(snapshot.path("analysisPurpose").asText())
        &&Set.of("REFERENCE_REDUCE","REFERENCE_CORE_ELEMENTS").contains(snapshot.path("type").asText());}
    private static void require(boolean ok,String message){if(!ok)throw new IllegalArgumentException(message);}
    static ArrayNode sources(JsonNode snapshot){
        ArrayNode expected=JsonNodeFactory.instance.arrayNode();List<JsonNode> inputs=new ArrayList<>();
        if("REFERENCE_CORE_ELEMENTS".equals(snapshot.path("type").asText()))inputs.add(snapshot.path("rootSummary"));else snapshot.path("children").forEach(inputs::add);
        require(!inputs.isEmpty()&&inputs.size()<=8,"Derived analysis needs all bounded child summaries");Set<String> ids=new HashSet<>();
        for(JsonNode input:inputs){String id=input.path("id").asText();JsonNode content=input.path("content");require(!id.isBlank()&&ids.add(id)&&content.isTextual()&&!content.asText().isBlank(),"Invalid derived summary input");expected.addObject().put("id","derived:"+id).put("kind","REVIEWED_SUMMARY").put("contentSha256",ReferenceAdaptationTrace.digest(content)).set("content",content.deepCopy());}
        return expected;
    }
    static void validate(JsonNode snapshot,JsonNode content,JsonNode quality){
        require("DERIVED_ANALYSIS".equals(quality.path("policy").asText())&&"creation-core-v1".equals(snapshot.path("analysisGeneration").asText()),"Derived analysis policy required");
        require(quality.path("evidence").isArray()&&quality.path("evidence").isEmpty(),"Derived analysis cannot claim primary-source evidence");
        ArrayNode expected=sources(snapshot);require(expected.equals(quality.path("derivedSources")),"Derived sources differ from complete pinned summaries");
        JsonNode review=quality.path("review"),checks=review.path("checks"),claims=review.path("claims");
        require(review.isObject()&&review.size()==4&&checks.isObject()&&checks.size()==4,"Invalid derived analysis review");
        for(String field:List.of("facts","attribution","continuity","plan"))require("PASS".equals(checks.path(field).asText()),"Derived analysis review failed: "+field);
        require(review.path("findings").isArray()&&review.path("findings").isEmpty()&&review.path("states").isArray()&&review.path("states").isEmpty()
            &&quality.path("stateMemory").isArray()&&quality.path("stateMemory").isEmpty(),"Derived analysis cannot establish story states");
        Map<String,String> units=ReferenceQuality.units(content);Set<String> ids=new HashSet<>();expected.forEach(source->ids.add(source.path("id").asText()));Set<String> covered=new HashSet<>();
        require(claims.isArray()&&!claims.isEmpty()&&claims.size()<=units.size()*4,"Missing derived candidate review");
        for(JsonNode claim:claims){String path=claim.path("path").asText();require(claim.isObject()&&claim.size()==5&&units.containsKey(path)&&"SUPPORTED".equals(claim.path("support").asText())
            &&"INFERENCE".equals(claim.path("kind").asText())&&claim.path("speaker").isTextual()&&claim.path("speaker").asText().isEmpty(),"Derived claim must remain secondary analysis");JsonNode references=claim.path("evidenceIds");require(references.isArray()&&!references.isEmpty(),"Derived claim needs a reviewed summary source");Set<String> seen=new HashSet<>();for(JsonNode id:references)require(id.isTextual()&&ids.contains(id.asText())&&seen.add(id.asText()),"Unknown derived summary source");covered.add(path);}
        require(covered.equals(units.keySet()),"Derived analysis review omitted candidate units");
    }
}
