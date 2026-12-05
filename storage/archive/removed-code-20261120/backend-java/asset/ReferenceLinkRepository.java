package com.pastors.asset;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

/**
 * {@code reference_links} 表的 JdbcTemplate 访问（无 JPA）。
 *
 * <p>只追加不更新；列表按 {@code created_at} 升序（关联先后顺序）。
 */
@Repository
public class ReferenceLinkRepository {

    private static final String COLUMNS = "id, asset_id, reference_asset_id, created_at";

    private final JdbcTemplate jdbc;

    public ReferenceLinkRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    /** 追加一条参考图关联。 */
    public ReferenceLink insert(UUID assetId, UUID referenceAssetId) {
        UUID id = UUID.randomUUID();
        jdbc.update("INSERT INTO reference_links (" + COLUMNS + ") VALUES (?, ?, ?, now())",
                id, assetId, referenceAssetId);
        return findById(id)
                .orElseThrow(() -> new IllegalStateException("reference_links insert 回读失败: " + id));
    }

    public Optional<ReferenceLink> findById(UUID id) {
        List<ReferenceLink> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM reference_links WHERE id = ?",
                ReferenceLinkRepository::mapRow, id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    /** 该资产的全部参考图关联，按 {@code created_at} 升序。 */
    public List<ReferenceLink> findByAssetId(UUID assetId) {
        return jdbc.query("SELECT " + COLUMNS + " FROM reference_links WHERE asset_id = ? "
                        + "ORDER BY created_at ASC",
                ReferenceLinkRepository::mapRow, assetId);
    }

    private static ReferenceLink mapRow(ResultSet rs, int rowNum) throws SQLException {
        return new ReferenceLink(
                rs.getObject("id", UUID.class),
                rs.getObject("asset_id", UUID.class),
                rs.getObject("reference_asset_id", UUID.class),
                rs.getObject("created_at", java.time.OffsetDateTime.class));
    }
}
