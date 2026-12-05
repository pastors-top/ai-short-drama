package com.pastors.timeline;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.Iterator;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

/** Stores complete, immutable snapshots; never reads the mutable V7 draft tables. */
@Service
public class TimelineVersionService {
    private final JdbcTemplate jdbc;
    private final ObjectMapper mapper;
    public TimelineVersionService(JdbcTemplate jdbc, ObjectMapper mapper) {
        this.jdbc = jdbc;
        this.mapper = mapper;
    }
    public record Version(UUID id, UUID projectId, UUID scriptId, int version, UUID parentId, JsonNode snapshot) {}
    private record Asset(UUID id, String key, String sha256, String mediaType) {}

    @Transactional
    public Version create(UUID projectId, UUID scriptId, UUID parentId, JsonNode input) {
        if (projectId == null || scriptId == null) throw bad("projectId and scriptId are required");
        List<UUID> owners = jdbc.query("SELECT project_id FROM scripts WHERE id = ? FOR UPDATE",
                (rs, n) -> rs.getObject(1, UUID.class), scriptId);
        if (owners.isEmpty() || !projectId.equals(owners.get(0))) throw missing("script not found in project");
        List<Version> heads = jdbc.query("SELECT id, project_id, script_id, version, parent_id, snapshot::text FROM timeline_versions WHERE script_id = ? ORDER BY version DESC LIMIT 1",
                (rs, n) -> mapVersion(rs.getObject(1, UUID.class), rs.getObject(2, UUID.class), rs.getObject(3, UUID.class), rs.getInt(4), rs.getObject(5, UUID.class), rs.getString(6)), scriptId);
        Version head = heads.isEmpty() ? null : heads.get(0);
        if (head == null ? parentId != null : !head.id().equals(parentId)) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "base version is stale");
        }
        requireFields(input, Set.of("width", "height", "fps", "sample_rate", "clips"));
        int width = number(input, "width", 16, 1920), height = number(input, "height", 16, 1080);
        if (width % 2 != 0 || height % 2 != 0) throw bad("dimensions must be even");
        number(input, "fps", 1, 60);
        number(input, "sample_rate", 8000, 48000);
        JsonNode clips = input.get("clips");
        if (clips == null || !clips.isArray() || clips.isEmpty() || clips.size() > 100) throw bad("invalid clips");
        Map<UUID, Asset> assets = new HashMap<>();
        for (JsonNode clip : clips) {
            requireFields(clip, Set.of("asset_id", "kind", "source_in_ms", "source_out_ms", "timeline_start_ms"));
            UUID assetId;
            try { assetId = UUID.fromString(clip.path("asset_id").asText()); }
            catch (IllegalArgumentException ex) { throw bad("invalid asset_id"); }
            String kind = clip.path("kind").asText();
            if (!Set.of("VIDEO", "AUDIO", "SUBTITLE").contains(kind)) throw bad("invalid track kind");
            int start = number(clip, "source_in_ms", 0, 86400000);
            int end = number(clip, "source_out_ms", 1, 86400000);
            number(clip, "timeline_start_ms", 0, 86400000);
            if (end <= start) throw bad("empty source interval");
            Asset asset = assets.get(assetId);
            if (asset == null) {
                List<Asset> rows = jdbc.query("SELECT id, object_key, sha256, media_type FROM media_assets WHERE id = ? AND project_id = ? FOR SHARE",
                        (rs, n) -> new Asset(rs.getObject(1, UUID.class), rs.getString(2), rs.getString(3), rs.getString(4)), assetId, projectId);
                if (rows.isEmpty()) throw bad("asset not found in project: " + assetId);
                asset = rows.get(0);
                if (asset.sha256() == null || !asset.sha256().matches("[0-9a-f]{64}") || asset.key() == null || asset.key().isBlank()) throw bad("asset has incomplete metadata");
                assets.put(assetId, asset);
            }
            String media = asset.mediaType() == null ? "" : asset.mediaType();
            if (!(kind.equals("VIDEO") && media.startsWith("video/") || kind.equals("AUDIO") && media.startsWith("audio/") || kind.equals("SUBTITLE") && (media.equals("text/vtt") || media.equals("application/x-subrip")))) throw bad("asset media type does not match track");
        }
        UUID id = UUID.randomUUID();
        ObjectNode snapshot = ((ObjectNode) input).deepCopy();
        snapshot.put("project_id", projectId.toString());
        snapshot.put("timeline_version_id", id.toString());
        int next = head == null ? 1 : Math.addExact(head.version(), 1);
        jdbc.update("INSERT INTO timeline_versions (id,project_id,script_id,version,parent_id,snapshot) VALUES (?,?,?,?,?,CAST(? AS jsonb))", id, projectId, scriptId, next, parentId, snapshot.toString());
        for (Asset asset : assets.values()) jdbc.update("INSERT INTO timeline_version_assets (timeline_version_id,project_id,asset_id,object_key,sha256,media_type) VALUES (?,?,?,?,?,?)", id, projectId, asset.id(), asset.key(), asset.sha256(), asset.mediaType());
        return new Version(id, projectId, scriptId, next, parentId, snapshot);
    }
    public List<Version> list(UUID projectId, UUID scriptId) {
        if (Boolean.FALSE.equals(jdbc.queryForObject("SELECT EXISTS(SELECT 1 FROM scripts WHERE id=? AND project_id=?)", Boolean.class, scriptId, projectId))) throw missing("script not found in project");
        return jdbc.query("SELECT id, project_id, script_id, version, parent_id, snapshot::text FROM timeline_versions WHERE project_id=? AND script_id=? ORDER BY version DESC",
                (rs, n) -> mapVersion(rs.getObject(1, UUID.class), rs.getObject(2, UUID.class), rs.getObject(3, UUID.class), rs.getInt(4), rs.getObject(5, UUID.class), rs.getString(6)), projectId, scriptId);
    }
    public Version get(UUID projectId, UUID id) {
        List<Version> rows = jdbc.query("SELECT id, project_id, script_id, version, parent_id, snapshot::text FROM timeline_versions WHERE id = ? AND project_id = ?",
                (rs, n) -> mapVersion(rs.getObject(1, UUID.class), rs.getObject(2, UUID.class), rs.getObject(3, UUID.class), rs.getInt(4), rs.getObject(5, UUID.class), rs.getString(6)), id, projectId);
        if (rows.isEmpty()) throw missing("timeline version not found in project");
        return rows.get(0);
    }
    private Version mapVersion(UUID id, UUID project, UUID script, int version, UUID parent, String json) {
        try { return new Version(id, project, script, version, parent, mapper.readTree(json)); }
        catch (Exception ex) { throw new IllegalStateException("invalid stored snapshot", ex); }
    }
    private static void requireFields(JsonNode node, Set<String> expected) {
        if (node == null || !node.isObject()) throw bad("expected object");
        List<String> fields = new ArrayList<>();
        Iterator<String> names = node.fieldNames();
        names.forEachRemaining(fields::add);
        if (!Set.copyOf(fields).equals(expected)) throw bad("missing or unsupported fields");
    }
    private static int number(JsonNode node, String name, int min, int max) {
        JsonNode value = node.get(name);
        if (value == null || !value.isIntegralNumber() || !value.canConvertToInt() || value.intValue() < min || value.intValue() > max) throw bad("invalid " + name);
        return value.intValue();
    }
    private static ResponseStatusException bad(String text) { return new ResponseStatusException(HttpStatus.BAD_REQUEST, text); }
    private static ResponseStatusException missing(String text) { return new ResponseStatusException(HttpStatus.NOT_FOUND, text); }
}

