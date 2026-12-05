package com.pastors.timeline;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;
/** Registers project-owned local media metadata; bytes are verified by the rendering worker. */
@RestController @RequestMapping("/api/v1/projects/{projectId}/media-assets")
public class MediaAssetController {
    private final JdbcTemplate db;
    public MediaAssetController(JdbcTemplate db) { this.db=db; }
    public record Body(String objectKey,String sha256,Long sizeBytes,String mediaType) {}
    @GetMapping public List<Map<String,Object>> list(@PathVariable UUID projectId) {
        if (Boolean.FALSE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM projects WHERE id=?)",Boolean.class,projectId))) throw new ResponseStatusException(HttpStatus.NOT_FOUND,"Project not found");
        return db.queryForList("SELECT id,project_id AS \"projectId\",object_key AS \"objectKey\",sha256,size_bytes AS \"sizeBytes\",media_type AS \"mediaType\",verification_source AS \"verificationSource\",task_id AS \"taskId\" FROM media_assets WHERE project_id=? ORDER BY created_at",projectId);
    }
    @PostMapping @ResponseStatus(HttpStatus.CREATED)
    public Map<String,Object> create(@PathVariable UUID projectId,@RequestBody Body body) {
        if (Boolean.FALSE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM projects WHERE id=?)",Boolean.class,projectId))) throw new ResponseStatusException(HttpStatus.NOT_FOUND,"Project not found");
        if(body==null || body.objectKey()==null || !body.objectKey().matches("media/"+projectId+"/[a-zA-Z0-9_-]+\\.(mp4|mov|mkv|wav|mp3|m4a)") || body.sha256()==null || !body.sha256().matches("[a-f0-9]{64}") || body.sizeBytes()==null || body.sizeBytes()<=0 || body.mediaType()==null || !Set.of("video/mp4","video/quicktime","video/x-matroska","audio/wav","audio/mpeg","audio/mp4").contains(body.mediaType())) throw new ResponseStatusException(HttpStatus.BAD_REQUEST,"Invalid media metadata");
        UUID id=UUID.randomUUID(); db.update("INSERT INTO media_assets(id,project_id,object_key,sha256,size_bytes,media_type,verification_source) VALUES (?,?,?,?,?,?,'USER_REPORTED')",id,projectId,body.objectKey(),body.sha256(),body.sizeBytes(),body.mediaType());
        return Map.of("id",id,"projectId",projectId,"objectKey",body.objectKey(),"sha256",body.sha256(),"sizeBytes",body.sizeBytes(),"mediaType",body.mediaType(),"verificationSource","USER_REPORTED");
    }
}

