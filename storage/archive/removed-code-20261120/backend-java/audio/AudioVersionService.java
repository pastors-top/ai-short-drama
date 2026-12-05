package com.pastors.audio;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.List;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

/** Project-scoped immutable voice bindings and manually editable subtitle snapshots. */
@Service
public class AudioVersionService {
    private final JdbcTemplate jdbc;
    private final ObjectMapper mapper;
    public AudioVersionService(JdbcTemplate jdbc, ObjectMapper mapper) { this.jdbc = jdbc; this.mapper = mapper; }
    public record VoiceVersion(UUID id, UUID projectId, UUID characterId, int version, UUID parentId, String voiceId, JsonNode settings) {}
    public record SubtitleVersion(UUID id, UUID projectId, UUID sceneId, int version, UUID parentId, JsonNode cues) {}
    private record Head(UUID id, int version) {}

    @Transactional
    public VoiceVersion createVoice(UUID project, UUID character, UUID base, String voiceId, JsonNode settings) {
        require(project != null && character != null, "project and character are required");
        characterOwned(project, character, true);
        require(voiceId != null && !voiceId.isBlank() && voiceId.length() <= 256, "invalid voiceId");
        require(settings != null && settings.isObject() && settings.size() == 0, "unsupported settings");
        Head head = head("project_voice_versions", "character_id", character);
        checkBase(head, base);
        UUID id = UUID.randomUUID(); int next = head == null ? 1 : head.version() + 1;
        jdbc.update("INSERT INTO project_voice_versions (id,project_id,character_id,version,parent_id,voice_id,settings) VALUES (?,?,?,?,?,?,CAST(? AS jsonb))", id, project, character, next, base, voiceId, settings.toString());
        return new VoiceVersion(id, project, character, next, base, voiceId, settings.deepCopy());
    }
    @Transactional
    public SubtitleVersion createSubtitle(UUID project, UUID scene, UUID base, JsonNode cues) {
        require(project != null && scene != null, "project and scene are required");
        List<UUID> owners = jdbc.query("SELECT s.project_id FROM scenes c JOIN episodes e ON e.id=c.episode_id JOIN scripts s ON s.id=e.script_id WHERE c.id=? FOR UPDATE OF c", (r,n)->r.getObject(1,UUID.class), scene);
        if (owners.isEmpty() || !project.equals(owners.get(0))) throw missing("scene not found in project");
        require(cues != null && cues.isArray() && cues.size() <= 1000, "invalid cues");
        for (JsonNode cue : cues) {
            require(cue.isObject() && cue.size() == 4 && cue.has("start_ms") && cue.has("end_ms") && cue.has("text") && cue.has("speaker_id"), "invalid cue fields");
            int start = integer(cue.get("start_ms")); int end = integer(cue.get("end_ms"));
            require(start >= 0 && end > start && end <= 86400000, "invalid cue interval");
            require(cue.get("text").isTextual() && !cue.get("text").asText().isBlank() && cue.get("text").asText().length() <= 2000, "invalid cue text");
            if (!cue.get("speaker_id").isNull()) {
                UUID speaker;
                try { speaker = UUID.fromString(cue.get("speaker_id").asText()); } catch (IllegalArgumentException e) { throw bad("invalid speaker_id"); }
                characterOwned(project, speaker, false);
            }
        }
        Head head = head("subtitle_track_versions", "scene_id", scene); checkBase(head, base);
        UUID id = UUID.randomUUID(); int next = head == null ? 1 : head.version() + 1;
        jdbc.update("INSERT INTO subtitle_track_versions (id,project_id,scene_id,version,parent_id,cues) VALUES (?,?,?,?,?,CAST(? AS jsonb))", id, project, scene, next, base, cues.toString());
        return new SubtitleVersion(id, project, scene, next, base, cues.deepCopy());
    }
    public VoiceVersion getVoice(UUID project, UUID id) {
        List<VoiceVersion> rows = jdbc.query("SELECT id,project_id,character_id,version,parent_id,voice_id,settings::text FROM project_voice_versions WHERE project_id=? AND id=?", (r,n)->new VoiceVersion(r.getObject(1,UUID.class),r.getObject(2,UUID.class),r.getObject(3,UUID.class),r.getInt(4),r.getObject(5,UUID.class),r.getString(6),parse(r.getString(7))), project,id);
        if (rows.isEmpty()) throw missing("voice version not found"); return rows.get(0);
    }
    public List<VoiceVersion> listVoices(UUID project) {
        return jdbc.query("SELECT id,project_id,character_id,version,parent_id,voice_id,settings::text FROM project_voice_versions WHERE project_id=? ORDER BY character_id, version DESC", (r,n)->new VoiceVersion(r.getObject(1,UUID.class),r.getObject(2,UUID.class),r.getObject(3,UUID.class),r.getInt(4),r.getObject(5,UUID.class),r.getString(6),parse(r.getString(7))), project);
    }
    public SubtitleVersion getSubtitle(UUID project, UUID id) {
        List<SubtitleVersion> rows = jdbc.query("SELECT id,project_id,scene_id,version,parent_id,cues::text FROM subtitle_track_versions WHERE project_id=? AND id=?", (r,n)->new SubtitleVersion(r.getObject(1,UUID.class),r.getObject(2,UUID.class),r.getObject(3,UUID.class),r.getInt(4),r.getObject(5,UUID.class),parse(r.getString(6))), project,id);
        if (rows.isEmpty()) throw missing("subtitle version not found"); return rows.get(0);
    }
    private void characterOwned(UUID project, UUID character, boolean lock) {
        List<UUID> owners = jdbc.query("SELECT n.project_id FROM characters c JOIN novels n ON n.id=c.novel_id WHERE c.id=?" + (lock ? " FOR UPDATE OF c" : ""), (r,n)->r.getObject(1,UUID.class), character);
        if (owners.isEmpty() || !project.equals(owners.get(0))) throw missing("character not found in project");
    }
    private Head head(String table, String column, UUID id) {
        List<Head> rows = jdbc.query("SELECT id,version FROM " + table + " WHERE " + column + "=? ORDER BY version DESC LIMIT 1", (r,n)->new Head(r.getObject(1,UUID.class),r.getInt(2)),id);
        return rows.isEmpty() ? null : rows.get(0);
    }
    private static void checkBase(Head head, UUID base) { if (head == null ? base != null : !head.id().equals(base)) throw new ResponseStatusException(HttpStatus.CONFLICT, "base version is stale"); }
    private JsonNode parse(String value) { try { return mapper.readTree(value); } catch (Exception e) { throw new IllegalStateException("invalid stored JSON",e); } }
    private static int integer(JsonNode node) { if (node == null || !node.isIntegralNumber() || !node.canConvertToInt()) throw bad("invalid time"); return node.intValue(); }
    private static void require(boolean ok, String message) { if (!ok) throw bad(message); }
    private static ResponseStatusException bad(String message) { return new ResponseStatusException(HttpStatus.BAD_REQUEST,message); }
    private static ResponseStatusException missing(String message) { return new ResponseStatusException(HttpStatus.NOT_FOUND,message); }
}
