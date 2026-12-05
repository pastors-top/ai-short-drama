package com.pastors.novel;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;
import java.util.*;

/** Literal retrieval over immutable decoded references. Offsets are Unicode code points. */
@Service
public class ReferenceRetrievalService {
    private final JdbcTemplate db;
    private final ObjectMapper json;
    public ReferenceRetrievalService(JdbcTemplate db, ObjectMapper json) { this.db=db; this.json=json; }
    private ResponseStatusException bad(String message) { return new ResponseStatusException(HttpStatus.BAD_REQUEST,message); }
    private Map<String,Object> reference(UUID project,UUID ref) {
        var rows=db.queryForList("SELECT decoded,code_points,text_sha256 FROM rw_references WHERE project_id=? AND id=?",project,ref);
        if(rows.isEmpty()) throw new ResponseStatusException(HttpStatus.NOT_FOUND,"Reference not found in project");
        return rows.get(0);
    }
    public Map<String,Object> search(UUID project,UUID ref,String query,Integer start,Integer end,int page,int size) {
        Map<String,Object> row=reference(project,ref);
        String text=(String)row.get("decoded"); int length=(int)row.get("code_points");
        int from=start==null?0:start, to=end==null?length:end;
        if(query==null||query.isBlank()||query.codePointCount(0,query.length())>200||from<0||to<=from||to>length||page<0||page>1000000||size<1||size>100) throw bad("Invalid query, range or pagination");
        List<Map<String,Object>> chapters=db.queryForList("SELECT chapter_index,title,start_offset,end_offset FROM rw_chapters WHERE reference_id=? ORDER BY chapter_index",ref);
        List<Map<String,Object>> matches=new ArrayList<>(); long total=0, skip=(long)page*size;
        int charFrom=text.offsetByCodePoints(0,from), charTo=text.offsetByCodePoints(0,to);
        int at=charFrom, countedChar=charFrom, countedCodePoint=from;
        while((at=text.indexOf(query,at))>=0 && at+query.length()<=charTo) {
            countedCodePoint+=text.codePointCount(countedChar,at); countedChar=at; int cp=countedCodePoint, cpEnd=cp+query.codePointCount(0,query.length());
            if(total>=skip && matches.size()<size) {
                Map<String,Object> item=new LinkedHashMap<>(); item.put("sourceId",ref); item.put("start",cp); item.put("end",cpEnd); item.put("quote",query); int contextStart=Math.max(from,cp-70),contextEnd=Math.min(to,cpEnd+70); item.put("contextStart",contextStart); item.put("contextEnd",contextEnd); item.put("context",text.substring(text.offsetByCodePoints(0,contextStart),text.offsetByCodePoints(0,contextEnd)));
                for(var chapter:chapters) if((int)chapter.get("start_offset")<=cp && cp<(int)chapter.get("end_offset")) { item.put("chapterIndex",chapter.get("chapter_index")); item.put("title",chapter.get("title")); break; }
                matches.add(item);
            }
            total++; at+=java.lang.Character.charCount(text.codePointAt(at));
        }
        return Map.of("items",matches,"total",total,"page",page,"size",size);
    }
    public ObjectNode context(UUID project,UUID ref,String query,int start,int end) { return context(project,ref,query,start,end,4000); }
    private ObjectNode context(UUID project,UUID ref,String query,int start,int end,int budget) {
        Map<String,Object> row=reference(project,ref); String text=(String)row.get("decoded");
        int length=(int)row.get("code_points"); if(start<0||end<=start||end>length) throw bad("Invalid retrieval range");
        ObjectNode result=json.createObjectNode(); result.put("version",1); result.put("query",query==null?"":query);
        ArrayNode sources=result.putArray("sources"); result.putArray("evidence"); result.putArray("state");
        ObjectNode provenance=result.putObject("provenance"); provenance.put("referenceId",ref.toString()); provenance.put("textSha256",(String)row.get("text_sha256"));
        String strategy="keyword-and-distributed-windows";
        List<Integer> centers=new ArrayList<>(); boolean wholeRange=end-start<=budget; int maxWindows=Math.min(4,budget),window=Math.max(1,budget/maxWindows);
        if(!wholeRange&&query!=null&&!query.isBlank()) {
            String clipped=query.substring(0,Math.min(query.length(),2000));
            int charStart=text.offsetByCodePoints(0,start), charEnd=text.offsetByCodePoints(0,end);
            for(String part:clipped.split("[\\s，。！？；：、,.!?;:（）()\\[\\]【】{}\"\\\\]+")) {
                if(part.codePointCount(0,part.length())<2)continue;
                int limit=Math.min(part.length(),12); String term=part.substring(0,limit);
                int found=text.indexOf(term,charStart);
                if(found>=0&&found+term.length()<=charEnd){int center=start+text.codePointCount(charStart,found);if(centers.stream().noneMatch(x->Math.abs(x-center)<window))centers.add(center);}
                if(centers.size()>=maxWindows)break;
            }
        }
        for(int i=0;!wholeRange&&i<maxWindows&&centers.size()<maxWindows;i++){int center=start+(int)(((long)(end-start)*(2*i+1))/8);if(centers.stream().noneMatch(x->Math.abs(x-center)<window))centers.add(center);}
        if(wholeRange){centers.clear();centers.add(start);strategy="complete-bounded-range";} else if(centers.isEmpty())centers.add(start);
        Collections.sort(centers); int covered=0; int previousEnd=start;
        ArrayNode evidence=(ArrayNode)result.path("evidence"); Set<String> seen=new HashSet<>();
        for(int center:centers) {
            int left=wholeRange?start:Math.max(previousEnd,Math.max(start,center-window/2)), right=wholeRange?end:Math.min(end,left+window);
            if(right<=left)continue;
            ObjectNode source=sources.addObject();source.put("sourceId",ref.toString());source.put("start",left);source.put("end",right);source.put("text",text.substring(text.offsetByCodePoints(0,left),text.offsetByCodePoints(0,right)));covered+=right-left;previousEnd=right;
            var rows=db.queryForList("SELECT * FROM (SELECT DISTINCT ON (evidence_id) evidence_id,start_offset,end_offset,quote,claim,kind,speaker FROM rw_reference_evidence WHERE project_id=? AND reference_id=? AND start_offset>=? AND end_offset<=? ORDER BY evidence_id,task_id) distinct_evidence ORDER BY start_offset,end_offset,evidence_id LIMIT 16",project,ref,left,right);
            for(var item:rows) {String id=(String)item.get("evidence_id");if(evidence.size()>=16||!seen.add(id))continue;ObjectNode e=evidence.addObject();e.put("id",id);e.put("sourceId",ref.toString());e.put("start",(int)item.get("start_offset"));e.put("end",(int)item.get("end_offset"));e.put("quote",(String)item.get("quote"));e.put("claim",(String)item.get("claim"));e.put("kind",(String)item.get("kind"));e.put("speaker",(String)item.get("speaker"));}
        }
        Long totalEvidence=db.queryForObject("SELECT count(DISTINCT evidence_id) FROM rw_reference_evidence WHERE project_id=? AND reference_id=? AND start_offset>=? AND end_offset<=?",Long.class,project,ref,start,end);
        provenance.put("totalEvidence",totalEvidence);provenance.put("selectedEvidence",evidence.size());provenance.put("omittedEvidence",totalEvidence-evidence.size());
        provenance.put("strategy",strategy);provenance.put("requestedStart",start);provenance.put("requestedEnd",end);provenance.put("selectedCodePoints",covered);provenance.put("omittedCodePoints",end-start-covered);
        return result;
    }
    /** Preserve source-range order. A bounded long selection reserves space for each range. */
    public ObjectNode contextRanges(UUID project,UUID ref,String query,JsonNode ranges) {
        return contextRanges(project,ref,query,ranges,false);
    }
    /** Faithful scene generation must never silently replace the selected text with search samples. */
    public ObjectNode contextRanges(UUID project,UUID ref,String query,JsonNode ranges,boolean complete) {
        if(!ranges.isArray()||ranges.isEmpty()||ranges.size()>100)throw bad("Invalid retrieval ranges");
        Map<String,Object> source=reference(project,ref); int length=(int)source.get("code_points");
        List<int[]> requested=new ArrayList<>(); long totalPoints=0;
        for(JsonNode range:ranges) {
            if(!ref.toString().equals(range.path("sourceId").asText()))throw bad("Source range reference differs from task reference");
            int start=range.path("start").asInt(-1); String text=range.path("text").asText(); int end=start+text.codePointCount(0,text.length());
            if(start<0||end<=start||end>length)throw bad("Invalid retrieval source range");
            requested.add(new int[]{start,end}); totalPoints+=end-start;
        }
        if(complete && totalPoints>8000)throw bad("Selected scene exceeds 8000 code points; select a smaller source range");
        ObjectNode result=json.createObjectNode();result.put("version",1);result.put("query",query==null?"":query);
        ArrayNode sources=result.putArray("sources"),evidence=result.putArray("evidence");result.putArray("state");
        ObjectNode provenance=result.putObject("provenance");provenance.put("referenceId",ref.toString());provenance.put("textSha256",(String)source.get("text_sha256"));
        ArrayNode rangeInfo=provenance.putArray("ranges"); Set<String> seen=new HashSet<>();int remaining=4000,selected=0;
        for(int i=0;i<requested.size();i++) {
            int[] range=requested.get(i);int quota=complete||totalPoints<=4000?range[1]-range[0]:Math.min(range[1]-range[0],remaining/(requested.size()-i));
            ObjectNode part=context(project,ref,query,range[0],range[1],quota);remaining-=part.path("provenance").path("selectedCodePoints").asInt();
            int chosen=part.path("provenance").path("selectedCodePoints").asInt();selected+=chosen;
            ObjectNode info=rangeInfo.addObject();info.put("start",range[0]);info.put("end",range[1]);info.put("selectedCodePoints",chosen);info.put("omittedCodePoints",range[1]-range[0]-chosen);
            part.path("sources").forEach(sources::add);
            for(JsonNode item:part.path("evidence"))if(seen.add(item.path("id").asText())&&evidence.size()<16)evidence.add(item);
        }
        StringBuilder sql=new StringBuilder("SELECT count(DISTINCT evidence_id) FROM rw_reference_evidence WHERE project_id=? AND reference_id=? AND (");List<Object> args=new ArrayList<>();args.add(project);args.add(ref);
        for(int i=0;i<requested.size();i++){if(i>0)sql.append(" OR ");sql.append("(start_offset>=? AND end_offset<=?)");args.add(requested.get(i)[0]);args.add(requested.get(i)[1]);}sql.append(")");
        long totalEvidence=db.queryForObject(sql.toString(),Long.class,args.toArray());
        provenance.put("strategy",complete?"ordered-complete-ranges":"ordered-ranges-bounded-windows");provenance.put("selectedCodePoints",selected);provenance.put("omittedCodePoints",totalPoints-selected);provenance.put("totalEvidence",totalEvidence);provenance.put("selectedEvidence",evidence.size());provenance.put("omittedEvidence",totalEvidence-evidence.size());
        return result;
    }
    public Map<String,Object> evidence(UUID project,UUID ref,Integer start,Integer end,int page,int size) {
        Map<String,Object> row=reference(project,ref); int length=(int)row.get("code_points"),from=start==null?0:start,to=end==null?length:end;
        if(from<0||to<=from||to>length||page<0||page>1000000||size<1||size>100) throw bad("Invalid range or pagination");
        String where=" FROM rw_reference_evidence WHERE project_id=? AND reference_id=? AND end_offset>? AND start_offset<?";
        Long total=db.queryForObject("SELECT count(*)"+where,Long.class,project,ref,from,to);
        var items=db.queryForList("SELECT evidence_id AS id,task_id AS \"taskId\",source_version AS \"sourceVersion\",start_offset AS start,end_offset AS end,quote,claim,kind,speaker"+where+" ORDER BY start_offset,end_offset,task_id,evidence_id LIMIT ? OFFSET ?",project,ref,from,to,size,(long)page*size);
        return Map.of("items",items,"total",total,"page",page,"size",size);
    }
    public void persistEvidence(UUID project,UUID ref,UUID task,JsonNode quality) {
        for(JsonNode e:quality.path("evidence")) db.update("INSERT INTO rw_reference_evidence(project_id,reference_id,task_id,evidence_id,source_version,start_offset,end_offset,quote,claim,kind,speaker) VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",project,ref,task,e.path("id").asText(),quality.path("version").asInt(),e.path("start").asInt(),e.path("end").asInt(),e.path("quote").asText(),e.path("claim").asText(),e.path("kind").asText(),e.path("speaker").isNull()?null:e.path("speaker").asText());
    }
}
