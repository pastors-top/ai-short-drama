package com.pastors.audio;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

/**
 * {@code voice_profiles} 表的 JdbcTemplate 访问（无 JPA）。
 *
 * <p>插入后立即回读整行；{@code params} 为空时落 {@code NULL}，否则按 JSONB 字面量写入。
 * 按角色查询结果按 {@code created_at} 升序（先建的音色在前）。
 */
@Repository
public class VoiceProfileRepository {

    private static final String COLUMNS = "id, character_id, voice_key, params, created_at";

    private final JdbcTemplate jdbc;

    public VoiceProfileRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    /**
     * 插入一条音色档案并回读。
     *
     * @param characterId 所属角色主键，不可为空
     * @param voiceKey    音色键，不可为空
     * @param params      音色参数（JSON 文本）；为空时落 {@code NULL}
     */
    public VoiceProfile insert(UUID characterId, String voiceKey, String params) {
        UUID id = UUID.randomUUID();
        if (params == null || params.isBlank()) {
            jdbc.update("INSERT INTO voice_profiles (id, character_id, voice_key, params) VALUES (?, ?, ?, NULL)",
                    id, characterId, voiceKey);
        } else {
            jdbc.update("INSERT INTO voice_profiles (id, character_id, voice_key, params) "
                            + "VALUES (?, ?, ?, CAST(? AS JSONB))",
                    id, characterId, voiceKey, params);
        }
        return findById(id)
                .orElseThrow(() -> new IllegalStateException("voice_profiles insert 回读失败: " + id));
    }

    public Optional<VoiceProfile> findById(UUID id) {
        List<VoiceProfile> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM voice_profiles WHERE id = ?",
                VoiceProfileRepository::mapRow, id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    /** 全部音色档案，按 {@code created_at} 升序。 */
    public List<VoiceProfile> findAll() {
        return jdbc.query("SELECT " + COLUMNS + " FROM voice_profiles ORDER BY created_at ASC",
                VoiceProfileRepository::mapRow);
    }

    /** 某角色的全部音色，按 {@code created_at} 升序。 */
    public List<VoiceProfile> findByCharacterId(UUID characterId) {
        return jdbc.query("SELECT " + COLUMNS + " FROM voice_profiles WHERE character_id = ? "
                        + "ORDER BY created_at ASC",
                VoiceProfileRepository::mapRow, characterId);
    }

    private static VoiceProfile mapRow(ResultSet rs, int rowNum) throws SQLException {
        Object params = rs.getObject("params");
        return new VoiceProfile(
                rs.getObject("id", UUID.class),
                rs.getObject("character_id", UUID.class),
                rs.getString("voice_key"),
                params == null ? null : params.toString(),
                rs.getObject("created_at", OffsetDateTime.class));
    }
}
