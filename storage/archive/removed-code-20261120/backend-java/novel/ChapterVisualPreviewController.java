package com.pastors.novel;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.pastors.generation.GenerationTaskService;
import java.util.Map;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/v1/projects/{projectId}/novel-workbench/references/{referenceId}/chapters/{index}/visual-previews")
public class ChapterVisualPreviewController {
    private final ReferenceWorkbenchService workbench;
    private final GenerationTaskService tasks;
    private final JdbcTemplate db;
    private final ObjectMapper json;
    public ChapterVisualPreviewController(ReferenceWorkbenchService workbench, GenerationTaskService tasks, JdbcTemplate db, ObjectMapper json) {
        this.workbench=workbench; this.tasks=tasks; this.db=db; this.json=json;
    }
    @PostMapping @Transactional
    public Map<String,Object> create(@PathVariable UUID projectId, @PathVariable UUID referenceId, @PathVariable int index,
            @RequestHeader(name="Idempotency-Key",required=false) String key, @RequestBody JsonNode body) {
        if (!body.isObject() || body.size()<5 || body.size()>7 || !body.path("offset").isIntegralNumber() || !body.path("offset").canConvertToInt()
            || !body.path("quote").isTextual() || !body.path("design").isTextual() || !body.path("expectedStyleVersion").isIntegralNumber()
            || !body.path("expectedStyleVersion").canConvertToLong() || !body.path("length").isIntegralNumber() || !body.path("length").canConvertToInt())
            throw bad("无效的原文依据或设计");
        var allowed=java.util.Set.of("offset","length","quote","design","expectedStyleVersion","seed","negativePrompt");
        body.fieldNames().forEachRemaining(field->{if(!allowed.contains(field))throw bad("无效的预览参数");});
        if(body.has("seed") && (!body.path("seed").isIntegralNumber() || !body.path("seed").canConvertToLong() || body.path("seed").asLong()<0))throw bad("无效的随机种子");
        if(body.has("negativePrompt") && (!body.path("negativePrompt").isTextual() || body.path("negativePrompt").asText().length()>2000))throw bad("无效的负面提示词");
        int offset=body.path("offset").asInt(), length=body.path("length").asInt();
        String quote=body.path("quote").asText(), design=body.path("design").asText().trim();
        if(offset<0 || length<1 || length>2000 || quote.codePointCount(0,quote.length())!=length || design.isBlank() || design.length()>2000) throw bad("原文依据或设计长度无效");
        var project=db.queryForList("SELECT visual_style_version FROM projects WHERE id=? FOR UPDATE",projectId);
        if(project.isEmpty())throw new ResponseStatusException(HttpStatus.NOT_FOUND,"项目不存在");
        if(((Number)project.get(0).get("visual_style_version")).longValue()!=body.path("expectedStyleVersion").asLong())throw new ResponseStatusException(HttpStatus.CONFLICT,"视觉风格版本已变更，请重新读取");
        Map<String,Object> chapter=workbench.chapterText(projectId,referenceId,index,offset,length);
        if(!quote.equals(chapter.get("text")))throw bad("原文依据与章节指定范围不一致");
        ObjectNode params=json.createObjectNode().put("prompt",design);
        if(body.has("seed"))params.set("seed",body.path("seed"));
        if(body.has("negativePrompt"))params.set("negativePrompt",body.path("negativePrompt"));
        ObjectNode source=params.putObject("sourceGrounding");
        source.put("referenceId",referenceId.toString()).put("chapterIndex",index).put("chapterTitle",chapter.get("title").toString())
            .put("chapterStart",((Number)chapter.get("start")).intValue()).put("chapterEnd",((Number)chapter.get("end")).intValue())
            .put("offset",offset).put("length",length).put("quote",quote).put("selectedSourceText",quote).put("design",design);
        return tasks.create(key,new GenerationTaskService.CreateTask(projectId,"CONCEPT_IMAGE",params)).task();
    }
    private ResponseStatusException bad(String message){return new ResponseStatusException(HttpStatus.BAD_REQUEST,message);}
}
