package com.pastors.task;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.springframework.core.io.FileSystemResource;
import org.springframework.core.io.Resource;
import org.springframework.http.CacheControl;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.server.ResponseStatusException;

/** Generated project assets; bytes are served by the control plane with range support. */
@RestController
@RequestMapping("/api/v1/projects/{projectId}/assets")
public class AssetController {
    private final JdbcTemplate db;
    private final ObjectMapper json;
    private final ArtifactStore store;

    public AssetController(JdbcTemplate db, ObjectMapper json, ArtifactStore store) {
        this.db = db;
        this.json = json;
        this.store = store;
    }

    static List<Map<String, Object>> list(JdbcTemplate db, ObjectMapper json, String where, Object... args) {
        List<Map<String, Object>> result = new ArrayList<>();
        for (var row : db.queryForList("SELECT a.id,a.project_id,a.task_id,a.idx,a.kind,a.object_key,a.sha256,a.size_bytes,a.media_type,a.width,a.height,a.frames,a.duration_ms,a.metadata::text AS metadata,a.created_at FROM project_assets a WHERE " + where + " ORDER BY a.created_at,a.idx", args)) {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("id", row.get("id"));
            m.put("taskId", row.get("task_id"));
            m.put("index", row.get("idx"));
            m.put("kind", row.get("kind"));
            m.put("sha256", row.get("sha256"));
            m.put("sizeBytes", row.get("size_bytes"));
            m.put("mediaType", row.get("media_type"));
            m.put("width", row.get("width"));
            m.put("height", row.get("height"));
            m.put("frames", row.get("frames"));
            m.put("durationMs", row.get("duration_ms"));
            try { m.put("metadata", json.readTree(row.get("metadata").toString())); } catch (Exception e) { throw new IllegalStateException(e); }
            m.put("createdAt", row.get("created_at"));
            m.put("url", "/api/v1/projects/" + row.get("project_id") + "/assets/" + row.get("id") + "/content");
            result.add(m);
        }
        return result;
    }

    @GetMapping
    public List<Map<String, Object>> assets(@PathVariable UUID projectId, @RequestParam(required = false) String kind) {
        if (kind == null) return list(db, json, "a.project_id=?", projectId);
        return list(db, json, "a.project_id=? AND a.kind=?", projectId, kind);
    }

    static final long MAX_IMPORT_BYTES = 20L << 20;
    static final int MAX_IMPORT_SIDE = 8192;

    /** Imports a finished image from disk; stored re-encoded as PNG so every worker input has one format. */
    @PostMapping(consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    public ResponseEntity<Map<String, Object>> importImage(@PathVariable UUID projectId, @RequestParam("file") MultipartFile file) throws java.io.IOException {
        if (!Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM projects WHERE id=?)", Boolean.class, projectId)))
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Project not found");
        if (file.isEmpty() || file.getSize() > MAX_IMPORT_BYTES)
            throw new ResponseStatusException(HttpStatus.PAYLOAD_TOO_LARGE, "image must be 1 byte to 20 MB");
        byte[] original = file.getBytes();
        String originalType = original.length > 3 && (original[0] & 0xff) == 0xff && (original[1] & 0xff) == 0xd8 ? "image/jpeg"
                : ArtifactStore.sniff(original, Math.min(16, original.length));
        if (!"image/jpeg".equals(originalType) && !"image/png".equals(originalType))
            throw new ResponseStatusException(HttpStatus.UNSUPPORTED_MEDIA_TYPE, "only PNG or JPEG images can be imported");
        String originalSha = java.util.HexFormat.of().formatHex(sha256(original));
        var existing = list(db, json, "a.project_id=? AND a.task_id IS NULL AND a.metadata->>'originalSha256'=?", projectId, originalSha);
        if (!existing.isEmpty()) return ResponseEntity.ok(existing.get(0));
        java.awt.image.BufferedImage image = decode(original);
        var rgb = new java.awt.image.BufferedImage(image.getWidth(), image.getHeight(), java.awt.image.BufferedImage.TYPE_INT_RGB);
        var g = rgb.createGraphics();
        g.drawImage(image, 0, 0, java.awt.Color.WHITE, null);
        g.dispose();
        var png = new java.io.ByteArrayOutputStream();
        javax.imageio.ImageIO.write(rgb, "png", png);
        UUID asset = UUID.randomUUID();
        String key = "assets/" + projectId + "/" + asset + "/1.png";
        String sha = store.write(key, png.toByteArray());
        String name = file.getOriginalFilename() == null ? "" : file.getOriginalFilename().replaceAll("[\\p{Cntrl}/\\\\]", "");
        Map<String, Object> metadata = new LinkedHashMap<>();
        metadata.put("source", "import");
        metadata.put("fileName", name.length() > 200 ? name.substring(0, 200) : name);
        metadata.put("originalSha256", originalSha);
        metadata.put("originalMediaType", originalType);
        db.update("INSERT INTO project_assets(id,project_id,idx,kind,object_key,sha256,size_bytes,media_type,width,height,metadata) VALUES (?,?,0,'IMAGE',?,?,?,'image/png',?,?,CAST(? AS jsonb))",
                asset, projectId, key, sha, (long) png.size(), rgb.getWidth(), rgb.getHeight(), json.writeValueAsString(metadata));
        return ResponseEntity.status(HttpStatus.CREATED).body(list(db, json, "a.id=?", asset).get(0));
    }

    private static java.awt.image.BufferedImage decode(byte[] bytes) throws java.io.IOException {
        try (var input = javax.imageio.ImageIO.createImageInputStream(new java.io.ByteArrayInputStream(bytes))) {
            var readers = javax.imageio.ImageIO.getImageReaders(input);
            if (!readers.hasNext()) throw new ResponseStatusException(HttpStatus.UNSUPPORTED_MEDIA_TYPE, "image cannot be decoded");
            var reader = readers.next();
            try {
                reader.setInput(input, true, true);
                if (reader.getWidth(0) > MAX_IMPORT_SIDE || reader.getHeight(0) > MAX_IMPORT_SIDE)
                    throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY, "image sides must be at most " + MAX_IMPORT_SIDE + " px");
                return reader.read(0);
            } catch (javax.imageio.IIOException e) {
                throw new ResponseStatusException(HttpStatus.UNSUPPORTED_MEDIA_TYPE, "image cannot be decoded");
            } finally {
                reader.dispose();
            }
        }
    }

    private static byte[] sha256(byte[] bytes) {
        try { return java.security.MessageDigest.getInstance("SHA-256").digest(bytes); }
        catch (java.security.NoSuchAlgorithmException e) { throw new IllegalStateException(e); }
    }

    @GetMapping("/{assetId}/content")
    public ResponseEntity<Resource> content(@PathVariable UUID projectId, @PathVariable UUID assetId) {
        var rows = db.queryForList("SELECT object_key,media_type FROM project_assets WHERE id=? AND project_id=?", assetId, projectId);
        if (rows.isEmpty()) throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Asset not found");
        var file = store.resolve((String) rows.get(0).get("object_key"));
        if (!java.nio.file.Files.isRegularFile(file)) throw new ResponseStatusException(HttpStatus.GONE, "Asset file missing");
        return ResponseEntity.ok()
                .cacheControl(CacheControl.maxAge(java.time.Duration.ofDays(30)).cachePrivate().immutable())
                .contentType(MediaType.parseMediaType((String) rows.get(0).get("media_type")))
                .body(new FileSystemResource(file));
    }
}
