package com.pastors.asset;

import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.time.Instant;
import java.util.*;
import javax.crypto.Cipher;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

/** Issues encrypted one-use Worker credentials for local rendered video assets; bytes never pass through Java. */
@RestController
@RequestMapping("/api/v1/projects/{projectId}/render-assets")
public class RenderAssetAccessController {
    private final JdbcTemplate db;
    private final ObjectMapper json;
    private final String workers;
    public RenderAssetAccessController(JdbcTemplate db, ObjectMapper json, @Value("${PREVIEW_WORKERS:}") String workers) {
        this.db=db; this.json=json; this.workers=workers;
    }
    @PostMapping("/{assetId}/access")
    public ResponseEntity<Map<String,Object>> access(@PathVariable UUID projectId, @PathVariable UUID assetId, @RequestBody AccessBody body) {
        if(body==null || body.purpose()==null || !Set.of("preview","download").contains(body.purpose())) throw fail(HttpStatus.BAD_REQUEST);
        var rows=db.queryForList("SELECT m.object_key,m.sha256,m.size_bytes,m.media_type,g.worker_id FROM media_assets m JOIN generation_tasks g ON g.id=m.task_id WHERE m.project_id=? AND m.id=? AND m.media_type='video/mp4' AND m.verification_source='WORKER_REPORTED'",projectId,assetId);
        if(rows.size()!=1) throw fail(HttpStatus.NOT_FOUND);
        var row=rows.get(0); String worker=(String)row.get("worker_id"), key=(String)row.get("object_key"), hash=(String)row.get("sha256"), mime=(String)row.get("media_type");
        long size=((Number)row.get("size_bytes")).longValue();
        java.util.regex.Matcher m=java.util.regex.Pattern.compile("(renders|videos)/"+java.util.regex.Pattern.quote(projectId.toString())+"/([0-9a-f-]{36})/([1-9][0-9]*)\\.mp4").matcher(key);
        if(worker==null || !m.matches() || hash==null || !hash.matches("[a-f0-9]{64}") || size<=0 || size>104857600L || !"video/mp4".equals(mime)) throw fail(HttpStatus.SERVICE_UNAVAILABLE);
        try {
            JsonNode cfg=json.readTree(workers).path(worker); String base=cfg.path("baseUrl").asText(), secret=cfg.path("secret").asText(); URI u=URI.create(base);
            String host=u.getHost(); boolean loop=host!=null && Set.of("localhost","127.0.0.1","[::1]","::1").contains(host);
            if(secret.getBytes(StandardCharsets.UTF_8).length<32 || host==null || u.getUserInfo()!=null || u.getQuery()!=null || u.getFragment()!=null || (u.getPath()!=null && !u.getPath().isEmpty()) || !("https".equals(u.getScheme()) || (loop && "http".equals(u.getScheme())))) throw fail(HttpStatus.SERVICE_UNAVAILABLE);
            SecureRandom random=new SecureRandom(); byte[] iv=new byte[12], nonce=new byte[24]; random.nextBytes(iv); random.nextBytes(nonce);
            long now=Instant.now().getEpochSecond(); Map<String,Object> claims=new LinkedHashMap<>(); claims.put("workerId",worker); claims.put("projectId",projectId.toString()); claims.put("assetId",assetId.toString()); claims.put("objectKey",key); claims.put("sha256",hash); claims.put("sizeBytes",size); claims.put("mediaType",mime); claims.put("purpose",body.purpose()); claims.put("method","GET"); claims.put("iat",now); claims.put("exp",now+60); claims.put("nonce",Base64.getUrlEncoder().withoutPadding().encodeToString(nonce));
            byte[] derived=MessageDigest.getInstance("SHA-256").digest(secret.getBytes(StandardCharsets.UTF_8)); Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding"); cipher.init(Cipher.ENCRYPT_MODE,new SecretKeySpec(derived,"AES"),new GCMParameterSpec(128,iv)); cipher.updateAAD("asset-preview-v1".getBytes(StandardCharsets.US_ASCII)); byte[] sealed=cipher.doFinal(json.writeValueAsBytes(claims)); byte[] token=new byte[iv.length+sealed.length]; System.arraycopy(iv,0,token,0,iv.length); System.arraycopy(sealed,0,token,iv.length,sealed.length);
            return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(Map.of("url",base+"/v1/assets/"+assetId,"token",Base64.getUrlEncoder().withoutPadding().encodeToString(token),"expiresIn",60));
        } catch(ResponseStatusException e) { throw e; } catch(Exception e) { throw fail(HttpStatus.SERVICE_UNAVAILABLE); }
    }
    public record AccessBody(String purpose) {}
    private static ResponseStatusException fail(HttpStatus status) { return new ResponseStatusException(status); }
}
