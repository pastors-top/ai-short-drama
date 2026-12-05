package com.pastors.script;
import java.util.*;
import com.fasterxml.jackson.databind.*;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

public final class ScriptGenerationValidation {
    private static void fail(String s){throw new ResponseStatusException(HttpStatus.BAD_REQUEST,s);}
    private static void object(JsonNode n,String... keys){if(n==null||!n.isObject()||n.size()!=keys.length)fail("Invalid result structure");for(String k:keys)if(!n.has(k))fail("Missing result field "+k);}
    private static String text(JsonNode n,String field,int max){JsonNode v=n.path(field);if(!v.isTextual()||v.asText().isBlank()||v.asText().length()>max)fail("Invalid "+field);return v.asText();}
    private static void array(JsonNode n,int min,int max){if(!n.isArray()||n.size()<min||n.size()>max)fail("Invalid result array");}
    public static void validate(JsonNode result,JsonNode snapshot){
        if(!snapshot.isObject())fail("Invalid snapshot");
        com.fasterxml.jackson.databind.node.ObjectNode base=((com.fasterxml.jackson.databind.node.ObjectNode)snapshot).deepCopy();
        String expected=base.path("snapshot_sha256").asText();base.remove("snapshot_sha256");
        if(!expected.matches("[a-f0-9]{64}") || !expected.equals(ScriptGenerationController.digest(base)))fail("Snapshot digest mismatch");
        object(result,"status","input_snapshot","model","prompt","raw_response","validated_script"); if(!"pending_review".equals(text(result,"status",30))||!snapshot.equals(result.path("input_snapshot")))fail("Snapshot mismatch");text(result,"model",200);text(result,"prompt",100000);String raw=text(result,"raw_response",2000000);JsonNode tree=result.path("validated_script");try{if(!new ObjectMapper().readTree(raw).equals(tree))fail("Raw response mismatch");}catch(java.io.IOException e){fail("Invalid response JSON");}
        object(tree,"title","episodes");text(tree,"title",500);Map<String,String> sources=new HashMap<>();for(JsonNode c:snapshot.path("chapters"))sources.put(c.path("id").asText(),c.path("content").asText());Set<String> chars=new HashSet<>();for(JsonNode c:snapshot.path("characters"))chars.add(c.path("id").asText());JsonNode episodes=tree.path("episodes");array(episodes,1,20);
        for(JsonNode ep:episodes){object(ep,"title","scenes");text(ep,"title",500);JsonNode scenes=ep.path("scenes");array(scenes,1,50);for(JsonNode sc:scenes){object(sc,"title","content","chapter_id","source_quote","dialogues","shots");text(sc,"title",500);text(sc,"content",10000);String id=text(sc,"chapter_id",36),quote=text(sc,"source_quote",2000);if(!sources.containsKey(id)||!sources.get(id).contains(quote))fail("Invalid source reference");JsonNode ds=sc.path("dialogues");array(ds,0,100);for(JsonNode d:ds){object(d,"character_id","line");if(!chars.contains(text(d,"character_id",36)))fail("Invalid character reference");text(d,"line",5000);}JsonNode shots=sc.path("shots");array(shots,1,100);for(JsonNode h:shots){object(h,"shot_type","camera","action","duration_ms");for(String k:List.of("shot_type","camera","action"))text(h,k,5000);JsonNode duration=h.path("duration_ms");if(!duration.isIntegralNumber()||!duration.canConvertToInt()||duration.asInt()<100||duration.asInt()>120000)fail("Invalid duration");}}}
    }
}
