package com.pastors.novel;

import com.fasterxml.jackson.databind.JsonNode;
import java.util.*;

/** Structural/provenance gate, not a claim that model judgments are ground truth. */
final class ReferenceQuality {
    private ReferenceQuality() {}
    private static void require(boolean ok, String error) { if (!ok) throw new IllegalArgumentException(error); }
    private static boolean text(JsonNode n) { return n.isTextual() && !n.asText().isBlank(); }
    static Map<String,String> fields(JsonNode content) {
        Map<String,String> result = new LinkedHashMap<>();
        if (content.isTextual()) result.put("content", content.asText());
        else if (content.has("chapters")) {
            int i=0; for(JsonNode chapter:content.path("chapters")) {
                for(String key:List.of("title","brief"))result.put("chapters/"+i+"/"+key,chapter.path(key).asText());
                i++;
            }
        } else if (content.has("episodes")) {
            int i=0; for (JsonNode ep:content.path("episodes")) {
                for (String k:List.of("title","summary")) result.put("episodes/"+i+"/"+k,ep.path(k).asText());
                i++;
            }
        } else {
            List<String> keys=new ArrayList<>();content.fieldNames().forEachRemaining(keys::add);
            keys.sort(ReferenceAdaptationTrace::compareKeys);
            for(String key:keys)if(content.get(key).isTextual())result.put(key,content.get(key).asText());
        }
        return result;
    }
    static Map<String,String> units(JsonNode content) {
        Map<String,String> result=new LinkedHashMap<>();
        // Consume adjacent line endings: Java Matcher skips a character after a zero-width match.
        fields(content).forEach((key,value)->{int n=0;for(String line:value.split("(?<=[。！？；])(?:\\r?\\n)*|\\r?\\n",-1)){int start=0;while(start<line.length()){int end=line.offsetByCodePoints(start,Math.min(400,line.codePointCount(start,line.length())));String part=line.substring(start,end);if(!part.isBlank())result.put(key+"/"+(n++),part);start=end;}}});return result;
    }
    static void validate(JsonNode snapshot, JsonNode content, JsonNode quality) {
        require(snapshot.path("qualityProtocol").asInt()==2 && quality.path("version").asInt()==2,"Legacy task/result requires new source analysis (quality v2)");
        if ("WHITESPACE".equals(quality.path("policy").asText())) {
            require("REFERENCE_SUMMARY".equals(snapshot.path("type").asText()) && snapshot.path("segment").path("text").asText().isBlank()
                && "该片段仅含空白字符".equals(content.asText()) && quality.path("evidence").isArray() && quality.path("evidence").isEmpty(),"Invalid deterministic whitespace result");
            ReferenceAdaptationTrace.validate(snapshot,content,quality);
            return;
        }
        boolean creative=CreationPipelineContract.creative(snapshot);
        if(snapshot.has("creationPipelineVersion"))CreationPipelineContract.validateSnapshot(snapshot);
        if("CHAPTER_DRAFT".equals(snapshot.path("creationStage").asText())) {
            JsonNode review=quality.path("creationReview");
            require(review.path("version").asInt()==1&&review.path("contentSha256").equals(quality.path("contentSha256"))
                &&review.path("checks").size()==3&&review.path("findings").isArray()&&review.path("findings").isEmpty(),"Missing whole-chapter creation review");
            for(String check:List.of("canon","plan","continuity"))require("PASS".equals(review.path("checks").path(check).asText()),"Creation review failed: "+check);
        }
        if("CREATION_CORE".equals(snapshot.path("analysisPurpose").asText())&&"REFERENCE_SUMMARY".equals(snapshot.path("type").asText())) {
            JsonNode coverage=quality.path("readingCoverage"),segment=snapshot.path("segment");
            require(coverage.path("version").asInt()==1&&"read-all-input-not-exhaustive-facts".equals(coverage.path("scope").asText())
                &&coverage.path("sourceSha256").equals(segment.path("sha256"))&&coverage.path("start").equals(segment.path("start"))
                &&coverage.path("end").equals(segment.path("end")),"Complete source reading coverage required");
        }
        if(DerivedAnalysisQuality.required(snapshot)){
            DerivedAnalysisQuality.validate(snapshot,content,quality);
            ReferenceAdaptationTrace.validate(snapshot,content,quality);return;
        }
        ReferenceEventCoverage.validate(snapshot, content, quality);
        require((creative?"CREATIVE":"FAITHFUL").equals(quality.path("policy").asText()),"Quality policy differs from task");
        JsonNode evidence=quality.path("evidence");
        require(evidence.isArray()&&evidence.size()<=64&&(creative||!evidence.isEmpty()),"Invalid source evidence");
        Map<String,JsonNode> ledger=new HashMap<>();
        for(JsonNode e:evidence){
            require(e.isObject()&&text(e.path("id"))&&text(e.path("sourceId"))&&text(e.path("claim"))&&text(e.path("quote")),"Invalid evidence record");
            require(Set.of("FACT","STATEMENT","INFERENCE").contains(e.path("kind").asText()),"Invalid evidence kind");
            require(e.path("speaker").isTextual()&&("STATEMENT".equals(e.path("kind").asText())==!e.path("speaker").asText().isBlank()),"Evidence speaker/type mismatch");
            String q=e.path("quote").asText();
            require(q.codePointCount(0,q.length())<=1200&&e.path("start").isIntegralNumber()&&e.path("start").canConvertToInt()&&e.path("start").asInt()>=0&&e.path("end").isIntegralNumber()&&e.path("end").canConvertToInt()&&e.path("end").asInt()-e.path("start").asInt()==q.codePointCount(0,q.length()),"Invalid evidence code point range");
            require(ledger.put(e.path("id").asText(),e)==null,"Duplicate evidence identity");
        }
        JsonNode review=quality.path("review"),checks=review.path("checks");
        require(review.isObject()&&review.size()==4&&checks.isObject()&&checks.size()==4,"Invalid quality review shape");
        for(String k:List.of("facts","attribution","continuity","plan"))require("PASS".equals(checks.path(k).asText()),"Quality check failed: "+k);
        require(review.path("findings").isArray()&&review.path("findings").isEmpty(),"Unresolved quality findings");
        Map<String,String> fields=units(content);Set<String> covered=new HashSet<>();
        JsonNode claims=review.path("claims");require(claims.isArray()&&!claims.isEmpty()&&claims.size()<=fields.size()*4,"Missing or excessive claim review");
        for(JsonNode claim:claims){
            require(claim.isObject()&&claim.size()==5&&"SUPPORTED".equals(claim.path("support").asText()),"Invalid or unsupported candidate assertion");String path=claim.path("path").asText(),kind=claim.path("kind").asText();
            require(fields.containsKey(path),"Unknown generated text unit");covered.add(path);
            JsonNode ids=claim.path("evidenceIds");require(ids.isArray()&&claim.path("speaker").isTextual(),"Invalid claim support");
            if("PRESENTATION".equals(kind)){require(ids.isEmpty()&&claim.path("speaker").asText().isEmpty()&&fields.get(path).matches("(?:第[零〇一二三四五六七八九十百千万0-9]+[章集幕场]|场景[一二三四五六七八九十0-9]*|时间|地点|人物|内景|外景|动作|对白|旁白|[\\s:：\\-—【】\\[\\]（）()])+"),"Presentation exemption only applies to structural labels");continue;}
            if(creative)require("FICTION".equals(kind)&&ids.isEmpty(),"Creative work must use its own canon");
            else{
                require(Set.of("FACT","STATEMENT","INFERENCE").contains(kind)&&!ids.isEmpty(),"Faithful claim needs evidence");Set<String> seen=new HashSet<>();
                if("STATEMENT".equals(kind)){String unit=fields.get(path),speaker=claim.path("speaker").asText();require(!speaker.isBlank()&&java.util.regex.Pattern.compile(java.util.regex.Pattern.quote(speaker)+"\\s*(?:(?:低声|高声|大声|轻声|悄声|小声|开口|接着|继续|又|便|却|仍|曾|只|则|笑着|哭着|冷冷地|坚定地|向众人|向大家|对众人|对大家|对外|公开)\\s*){0,3}(?:说|道|问|声称|宣称|称|喊|表示|认为|回应|回答|告诉|写|：|:)").matcher(unit).find(),"Candidate unit lacks claimed speaker attribution");}
                if("INFERENCE".equals(kind))require(java.util.regex.Pattern.compile("可能|或许|也许|推测|猜测|似乎|未必|尚不|不明|不能确定|无法确定|没有证据|未能确认|不一定|不确定").matcher(fields.get(path)).find(),"Candidate states uncertainty as a certain fact");
                for(JsonNode id:ids){JsonNode e=ledger.get(id.asText());require(id.isTextual()&&seen.add(id.asText())&&e!=null,"Unknown or repeated evidence");
                    if("FACT".equals(kind))require("FACT".equals(e.path("kind").asText()),"Character statement or inference promoted to fact");
                    if("STATEMENT".equals(kind))require("STATEMENT".equals(e.path("kind").asText())&&text(claim.path("speaker"))&&e.path("speaker").equals(claim.path("speaker")),"Statement speaker mismatch");
                }
            }
        }
        require(covered.equals(fields.keySet()),"Review omitted generated text units");
        JsonNode states=review.path("states");require(states.isArray()&&states.size()<=Math.max(100,fields.size()*2),"Invalid continuity states");
        require(!creative||snapshot.path("creativePlanDraft").asBoolean()||snapshot.path("creativeStageDraft").asBoolean()||!states.isEmpty(),"Creative chapter requires state memory");
        Map<String,JsonNode> memory=new LinkedHashMap<>();
        for(JsonNode s:snapshot.path("creativeContext").path("stateMemory"))memory.put(s.path("entity").asText()+"\u0000"+s.path("attribute").asText(),s);
        Map<String,Integer> unitOrder=new HashMap<>(); Set<String> ambiguousUnits=new HashSet<>(); int unitIndex=0;
        for(String unit:fields.values()){if(unitOrder.putIfAbsent(unit,unitIndex)!=null)ambiguousUnits.add(unit);unitIndex++;}
        Map<String,Integer> previousStateOrder=new HashMap<>();
        for(JsonNode s:states){
            require(s.isObject()&&s.size()==6,"Invalid state transition shape");for(String k:List.of("entity","attribute","before","after","quote"))require(text(s.path(k)),"Invalid state transition text");
            require(Set.of("location","possession","knowledge","openConflict","time","condition").contains(s.path("attribute").asText()),"Invalid state attribute");
            String quote=s.path("quote").asText(),cause=s.path("causeQuote").asText();
            require(unitOrder.containsKey(quote)&&!ambiguousUnits.contains(quote)&&s.path("causeQuote").isTextual()&&(cause.isEmpty()||(unitOrder.containsKey(cause)&&!ambiguousUnits.contains(cause))),"State quotes must uniquely match candidate units");
            int position=unitOrder.get(quote);require(cause.isEmpty()||unitOrder.get(cause)<=position,"State cause occurs after state");
            if(creative&&Set.of("location","possession").contains(s.path("attribute").asText()))require(!java.util.regex.Pattern.compile("[：:\"'“”‘’「」『』]|声称|宣称|说道|说|表示|回应|告诉|回答|喊道|问道").matcher(quote).find(),"Creative physical state requires a non-dialogue candidate unit");
            if(!creative&&!"knowledge".equals(s.path("attribute").asText())) {
                boolean supported=false;
                for(JsonNode claim:claims)if(quote.equals(fields.get(claim.path("path").asText()))) {
                    require(!Set.of("STATEMENT","INFERENCE").contains(claim.path("kind").asText()),"Statement or inference cannot establish objective state");
                    supported=true;
                }
                require(supported,"Objective state lacks candidate claim review");
            }
            String key=s.path("entity").asText()+"\u0000"+s.path("attribute").asText();JsonNode prior=memory.get(key);
            require(!previousStateOrder.containsKey(key)||previousStateOrder.get(key)<=position,"State transitions are out of candidate order");previousStateOrder.put(key,position);
            require(prior==null||prior.path("after").equals(s.path("before")),"Continuity state chain mismatch");
            require("UNKNOWN".equals(s.path("before").asText())||s.path("before").equals(s.path("after"))||text(s.path("causeQuote")),"State change needs causal passage");memory.put(key,s);
        }
        require(quality.path("stateMemory").isArray()&&quality.path("stateMemory").size()==memory.size(),"Invalid cumulative state memory");
        int i=0;for(JsonNode s:memory.values())require(s.equals(quality.path("stateMemory").get(i++)),"State memory differs from reviewed transitions");
        ReferenceAdaptationTrace.validate(snapshot,content,quality);
    }
}
