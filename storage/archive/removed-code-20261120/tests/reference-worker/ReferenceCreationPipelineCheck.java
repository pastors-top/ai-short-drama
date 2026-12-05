package com.pastors.novel;

import com.fasterxml.jackson.databind.*;
import com.fasterxml.jackson.databind.node.*;
import java.nio.file.*;
import java.util.List;
import java.util.function.Consumer;

/** Replays actual Python serialization; mocked verdicts are not semantic acceptance. */
public final class ReferenceCreationPipelineCheck {
    static int accepted,rejected;
    static ObjectNode snapshot(ObjectNode f){return (ObjectNode)f.path("params").path("snapshot");}
    static ObjectNode quality(ObjectNode f){return (ObjectNode)f.path("result").path("metadata").path("quality");}
    static void validate(ObjectNode f){
        JsonNode s=snapshot(f),content=f.path("result").path("content");
        if(CreationPipelineContract.stage(s))CreationPipelineContract.validateContent(s.path("creationStage").asText(),content);
        ReferenceQuality.validate(s,content,quality(f));
    }
    static void reject(ObjectNode good,Consumer<ObjectNode> mutate){
        ObjectNode bad=good.deepCopy();mutate.accept(bad);
        try{validate(bad);}catch(IllegalArgumentException expected){rejected++;return;}
        throw new AssertionError("Accepted corrupt creation/long-review fixture");
    }
    static void rejectSnapshot(ObjectNode good,Consumer<ObjectNode> mutate){
        ObjectNode bad=snapshot(good).deepCopy();mutate.accept(bad);
        try{CreationPipelineContract.validateSnapshot(bad);}catch(IllegalArgumentException expected){rejected++;return;}
        throw new AssertionError("Creation snapshot contract accepted corrupt dependencies without a trace");
    }
    public static void main(String[] args)throws Exception{
        JsonNode fixtures=new ObjectMapper().readTree(Files.readString(Path.of(args[0])));
        for(String stage:List.of("CORE_ELEMENTS","STORY_BLUEPRINT","CHAPTER_PLAN","CHAPTER_DRAFT","DERIVED_REDUCE","READING","SUPPLEMENTED_READING","LONG_SCRIPT")){
            ObjectNode f=(ObjectNode)fixtures.path(stage);validate(f);accepted++;
        }
        ObjectNode core=(ObjectNode)fixtures.path("CORE_ELEMENTS");
        reject(core,f->quality(f).put("policy","FAITHFUL"));
        reject(core,f->((ObjectNode)quality(f).path("derivedSources").get(0)).put("content","伪造摘要"));
        reject(core,f->((ObjectNode)quality(f).path("derivedSources").get(0)).put("contentSha256","0".repeat(64)));
        reject(core,f->((ObjectNode)quality(f).path("review").path("claims").get(0)).put("kind","FACT"));
        reject(core,f->((ObjectNode)quality(f).path("adaptationTrace")).put("basis","source-evidence"));
        reject(core,f->((ObjectNode)snapshot(f).path("analysisVersion")).put("totalSegments",2));
        reject(core,f->((ObjectNode)snapshot(f).path("rootSummary")).put("id","stale-root"));
        ObjectNode blueprint=(ObjectNode)fixtures.path("STORY_BLUEPRINT");
        reject(blueprint,f->((ObjectNode)f.path("result").path("content")).remove("ending"));
        reject(blueprint,f->((ObjectNode)f.path("result").path("content")).remove("immutableRules"));
        reject(blueprint,f->((ObjectNode)snapshot(f).path("coreElements")).put("analysisVersionId","old-analysis"));
        ObjectNode chapter=(ObjectNode)fixtures.path("CHAPTER_DRAFT");
        reject(chapter,f->quality(f).remove("creationReview"));
        reject(chapter,f->((ObjectNode)quality(f).path("creationReview").path("checks")).put("plan","FAIL"));
        reject(chapter,f->((ObjectNode)snapshot(f).path("chapterPlan")).put("storyBlueprintVersionId","old-blueprint"));
        reject(chapter,f->snapshot(f).put("sourceText","用原著片段覆盖创作任务"));
        reject(chapter,f->((ObjectNode)snapshot(f).path("episode")).put("summary","改变章计划"));
        rejectSnapshot(chapter,s->s.put("type","REFERENCE_SUMMARY"));
        rejectSnapshot(chapter,s->s.put("mode","ORIGINAL"));
        rejectSnapshot(chapter,s->s.put("creativePlanDraft",true));
        rejectSnapshot(chapter,s->((ObjectNode)s.path("rootSummary")).put("content",""));
        rejectSnapshot(chapter,s->((ObjectNode)s.path("chapterPlan")).put("coreElementsVersionId","other-core"));
        rejectSnapshot(chapter,s->((ObjectNode)s.path("episode")).put("number",99));
        rejectSnapshot(chapter,s->((ObjectNode)s.path("episode")).put("title","different-title"));
        rejectSnapshot(chapter,s->((ObjectNode)s.path("episode")).put("summary","different-plan"));
        rejectSnapshot(chapter,s->((ObjectNode)s.path("storyBlueprint").path("content")).remove("immutableRules"));
        ObjectNode reading=(ObjectNode)fixtures.path("READING");
        reject(reading,f->quality(f).remove("readingCoverage"));
        reject(reading,f->((ObjectNode)quality(f).path("readingCoverage")).put("end",1));
        ObjectNode supplemented=(ObjectNode)fixtures.path("SUPPLEMENTED_READING");
        if(quality(supplemented).path("evidence").size()!=9||!quality(supplemented).path("review").path("states").isEmpty())
            throw new AssertionError("Supplemented reading must retain ninth source record without story states");
        String inferredId=quality(supplemented).path("evidence").get(7).path("id").asText();
        reject(supplemented,f->((ObjectNode)quality(f).path("review").path("claims").get(0)).putArray("evidenceIds").add(inferredId));
        reject(supplemented,f->((ObjectNode)quality(f).path("evidence").get(8)).put("quote","伪造原文"));
        reject(supplemented,f->((ObjectNode)quality(f).path("review").path("claims").get(0)).put("support","UNKNOWN"));
        reject(supplemented,f->((ObjectNode)quality(f).path("evidenceSupplements").path("source")).put("end",1));
        ObjectNode longScript=(ObjectNode)fixtures.path("LONG_SCRIPT");
        if(quality(longScript).path("review").path("claims").size()!=254)throw new AssertionError("Long review must cover all 254 units");
        reject(longScript,f->((ArrayNode)quality(f).path("review").path("claims")).remove(253));
        reject(longScript,f->((ObjectNode)quality(f).path("review").path("claims").get(253)).put("path","content/0"));
        System.out.println("Java/Python creation protocol parity: "+accepted+" valid fixtures; "+rejected+" corrupt fixtures rejected; 254-unit script fully reviewed");
    }
}
