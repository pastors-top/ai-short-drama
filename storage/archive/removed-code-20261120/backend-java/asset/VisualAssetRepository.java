package com.pastors.asset;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

/**
 * {@code visual_assets} 表的 JdbcTemplate 访问（无 JPA）。
 *
 * <p>版本追踪语义同 novel 模块：每次修改 {@code INSERT} 新行、{@code version = 当前最大版本 + 1}，
 * 旧行一律保留可读。
 */
@Repository
public class VisualAssetRepository {

    private static final String COLUMNS = "id, asset_type, name, description, version, created_at";

    private final JdbcTemplate jdbc;

    public VisualAssetRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    /** 当前最大版本号；无历史时返回 0（下一个版本即为 1）。 */
    public int maxVersion(String assetType, String name) {
        Integer max = jdbc.queryForObject(
                "SELECT COALESCE(MAX(version), 0) FROM visual_assets WHERE asset_type = ? AND name = ?",
                Integer.class, assetType, name);
        return max == null ? 0 : max;
    }

    /**
     * 插入新版本：{@code version = 当前最大版本 + 1}，旧版本行不删除、不覆盖。
     */
    public VisualAsset insert(String assetType, String name, String description) {
        UUID id = UUID.randomUUID();
        int nextVersion = maxVersion(assetType, name) + 1;
        jdbc.update("INSERT INTO visual_assets (" + COLUMNS + ") VALUES (?, ?, ?, ?, ?, now())",
                id, assetType, name, description, nextVersion);
        return findById(id).orElseThrow(() -> new IllegalStateException("visual_assets insert 回读失败: " + id));
    }

    public Optional<VisualAsset> findById(UUID id) {
        List<VisualAsset> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM visual_assets WHERE id = ?",
                VisualAssetRepository::mapRow, id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    /** 按类型列出（{@code assetType} 为 {@code null} / 空则列出全部），按创建时间降序。 */
    public List<VisualAsset> findByType(String assetType) {
        if (assetType == null || assetType.isBlank()) {
            return jdbc.query("SELECT " + COLUMNS + " FROM visual_assets ORDER BY created_at DESC",
                    VisualAssetRepository::mapRow);
        }
        return jdbc.query("SELECT " + COLUMNS + " FROM visual_assets WHERE asset_type = ? "
                        + "ORDER BY created_at DESC",
                VisualAssetRepository::mapRow, assetType);
    }

    /** 同名同类型的全量版本历史，按 {@code version} 升序。 */
    public List<VisualAsset> findVersions(String assetType, String name) {
        return jdbc.query("SELECT " + COLUMNS + " FROM visual_assets WHERE asset_type = ? AND name = ? "
                        + "ORDER BY version ASC",
                VisualAssetRepository::mapRow, assetType, name);
    }

    private static VisualAsset mapRow(ResultSet rs, int rowNum) throws SQLException {
        return new VisualAsset(
                rs.getObject("id", UUID.class),
                rs.getString("asset_type"),
                rs.getString("name"),
                rs.getString("description"),
                rs.getInt("version"),
                rs.getObject("created_at", java.time.OffsetDateTime.class));
    }
}
