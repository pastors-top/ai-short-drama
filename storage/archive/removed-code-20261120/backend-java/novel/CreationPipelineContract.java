package com.pastors.novel;

import com.fasterxml.jackson.databind.JsonNode;
import java.util.*;

/** Shape and dependency gates shared by completion and contract checks. Semantic review is separate. */
final class CreationPipelineContract {
    static final List<String> STAGES=List.of("CORE_ELEMENTS","STORY_BLUEPRINT","CHAPTER_PLAN");
    private CreationPipelineContract() {}
    private static void require(boolean ok,String message){if(!ok)throw new IllegalArgumentException(message);}
    static boolean stage(JsonNode snapshot){return STAGES.contains(snapshot.path("creationStage").asText());}
    static boolean creative(JsonNode snapshot){return snapshot.path("creativeDraft").asBoolean()
        ||snapshot.path("creativePlanDraft").asBoolean()||snapshot.path("creativeStageDraft").asBoolean();}
    static void validateContent(String stage,JsonNode content){
        require(content.isObject(),"Creation stage needs object content");
        require(content.toString().length()<=30000,"Creation stage content exceeds 30000 characters");
        if("CHAPTER_PLAN".equals(stage)){
            require(content.size()==1,"Chapter plan only accepts chapters");
            JsonNode chapters=content.path("chapters");
            require(chapters.isArray()&&!chapters.isEmpty()&&chapters.size()<=100,"Plan must contain 1 to 100 chapters");
            for(JsonNode chapter:chapters){
                require(chapter.isObject()&&chapter.size()==2,"Chapter requires title and brief");
                text(chapter,"title",300);text(chapter,"brief",3000);
                require(!chapter.path("title").asText().contains("\n")&&!chapter.path("title").asText().contains("\r"),"Chapter title must be one line");
            }
        }else{
            List<String> fields="CORE_ELEMENTS".equals(stage)?List.of("summary","themes","characters","world","conflicts","structure")
                :List.of("title","premise","world","characters","conflict","masterOutline","ending","immutableRules");
            require(STAGES.contains(stage)&&content.size()==fields.size(),"Unknown creation stage or unexpected fields");
            for(String field:fields)text(content,field,"title".equals(field)?300:12000);
        }
    }
    private static void text(JsonNode value,String field,int max){JsonNode item=value.path(field);require(item.isTextual()&&!item.asText().isBlank()&&item.asText().length()<=max,"Invalid creation field: "+field);}
    static void validateSnapshot(JsonNode snapshot){
        require(snapshot.path("creationPipelineVersion").isIntegralNumber()&&snapshot.path("creationPipelineVersion").asInt()==1,"Creation pipeline v1 required");
        String stage=snapshot.path("creationStage").asText();
        require(STAGES.contains(stage)||"CHAPTER_DRAFT".equals(stage),"Invalid creation stage");
        require("CREATION".equals(snapshot.path("mode").asText())&&("CHAPTER_DRAFT".equals(stage)?"REFERENCE_NOVEL_GENERATE":"REFERENCE_"+stage).equals(snapshot.path("type").asText()),"Creation stage type or mode mismatch");
        require(!snapshot.path("creativePlanDraft").asBoolean(),"Legacy creative plan flag cannot bypass pipeline stages");
        if("CORE_ELEMENTS".equals(stage))require("CREATION_CORE".equals(snapshot.path("analysisPurpose").asText())&&"creation-core-v1".equals(snapshot.path("analysisGeneration").asText()),"Core elements require complete creation analysis protocol");
        JsonNode analysis=snapshot.path("analysisVersion"),root=snapshot.path("rootSummary");
        text(root,"content",1000);
        for(String key:List.of("id","referenceId","rootTaskId"))text(analysis,key,100);
        for(String key:List.of("textSha256","manifestSha256","coverageHash"))require(analysis.path(key).asText().matches("[a-f0-9]{64}"),"Invalid analysis digest");
        require(analysis.path("referenceId").equals(snapshot.path("referenceId"))&&analysis.path("rootTaskId").equals(root.path("id"))
            &&analysis.path("coverageHash").equals(root.path("coverageHash")),"Analysis dependency mismatch");
        int total=analysis.path("totalSegments").asInt();
        require(analysis.path("totalSegments").isIntegralNumber()&&total>0&&root.path("coverage").isArray()&&root.path("coverage").size()==total,"Complete book coverage required");
        Set<String> covered=new HashSet<>();for(JsonNode id:root.path("coverage"))require(id.isTextual()&&!id.asText().isBlank()&&covered.add(id.asText()),"Duplicate or empty book coverage identity");
        require(CreationBookAnalysis.coverageHash(root.path("coverage")).equals(analysis.path("coverageHash").asText()),"Book coverage digest mismatch");
        if(!"CORE_ELEMENTS".equals(stage))dependency(snapshot,"coreElements",analysis.path("id").asText(),null);
        if(Set.of("CHAPTER_PLAN","CHAPTER_DRAFT").contains(stage))dependency(snapshot,"storyBlueprint",analysis.path("id").asText(),"coreElements");
        if("CHAPTER_DRAFT".equals(stage)){
            dependency(snapshot,"chapterPlan",analysis.path("id").asText(),"storyBlueprint");
            require(snapshot.path("chapterPlan").path("coreElementsVersionId").equals(snapshot.path("coreElements").path("id")),"Chapter plan core elements mismatch");
            JsonNode episode=snapshot.path("episode"),chapters=snapshot.path("chapterPlan").path("content").path("chapters");int number=episode.path("number").asInt();
            require(episode.path("number").isIntegralNumber()&&number>0&&number<=chapters.size()&&episode.path("title").equals(chapters.path(number-1).path("title"))&&episode.path("summary").equals(chapters.path(number-1).path("brief")),"Selected chapter differs from reviewed plan");
            require(!snapshot.has("sourceText")&&!snapshot.has("qualitySources")&&!snapshot.path("episode").has("ranges"),"Creation chapter must use new story canon, not source excerpts");
            require(snapshot.path("creativeDraft").asBoolean()&&!snapshot.path("creativeStageDraft").asBoolean(),"Creative chapter policy required");
        }else require(!snapshot.path("creativeDraft").asBoolean()&&snapshot.path("creativeStageDraft").asBoolean()==!"CORE_ELEMENTS".equals(stage),"Creation stage policy mismatch");
    }
    private static void dependency(JsonNode snapshot,String field,String analysis,String parent){
        JsonNode node=snapshot.path(field);text(node,"id",100);
        require(analysis.equals(node.path("analysisVersionId").asText())&&node.path("content").isObject(),"Stage analysis version mismatch");
        validateContent("coreElements".equals(field)?"CORE_ELEMENTS":"storyBlueprint".equals(field)?"STORY_BLUEPRINT":"CHAPTER_PLAN",node.path("content"));
        if(parent!=null)require(node.path(parent+"VersionId").equals(snapshot.path(parent).path("id")),"Stage parent version mismatch");
    }
}
