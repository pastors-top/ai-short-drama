package com.pastors.asset;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

/**
 * {@code image_generations} 表的 JdbcTemplate 访问（无 JPA）。
 *
 * <p>每次生成一行，只追加不更新；列表按 {@code created_at} 降序（最新在前）。
 */
@Repository
public class ImageGenerationRepository {

    private static final String COLUMNS = "id, asset_id, prompt, negative_prompt, seed, width, height, "
            + "parameters, vram_peak_mb, model_key, created_at";

    private final JdbcTemplate jdbc;

    public ImageGenerationRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    /** 追加一条生成记录（{@code parameters} 以 JSONB 文本写入，可为 {@code null}）。 */
    public ImageGeneration insert(
            UUID assetId,
            String prompt,
            String negativePrompt,
            long seed,
            int width,
            int height,
            String parameters,
            Integer vramPeakMb,
            String modelKey) {
        UUID id = UUID.randomUUID();
        jdbc.update("INSERT INTO image_generations (" + COLUMNS + ") "
                        + "VALUES (?, ?, ?, ?, ?, ?, ?, CAST(? AS JSONB), ?, ?, now())",
                id, assetId, prompt, negativePrompt, seed, width, height, parameters, vramPeakMb, modelKey);
        return findById(id)
                .orElseThrow(() -> new IllegalStateException("image_generations insert 回读失败: " + id));
    }

    public Optional<ImageGeneration> findById(UUID id) {
        List<ImageGeneration> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM image_generations WHERE id = ?",
                ImageGenerationRepository::mapRow, id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    /** 该资产的全部生成记录，按 {@code created_at} 降序。 */
    public List<ImageGeneration> findByAssetId(UUID assetId) {
        return jdbc.query("SELECT " + COLUMNS + " FROM image_generations WHERE asset_id = ? "
                        + "ORDER BY created_at DESC",
                ImageGenerationRepository::mapRow, assetId);
    }

    private static ImageGeneration mapRow(ResultSet rs, int rowNum) throws SQLException {
        Integer vram = rs.getObject("vram_peak_mb", Integer.class);
        return new ImageGeneration(
                rs.getObject("id", UUID.class),
                rs.getObject("asset_id", UUID.class),
                rs.getString("prompt"),
                rs.getString("negative_prompt"),
                rs.getLong("seed"),
                rs.getInt("width"),
                rs.getInt("height"),
                rs.getString("parameters"),
                vram,
                rs.getString("model_key"),
                rs.getObject("created_at", java.time.OffsetDateTime.class));
    }
}
