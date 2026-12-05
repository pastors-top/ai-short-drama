package com.pastors.asset;

import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Service;

import com.pastors.generation.InvokeRequest;
import com.pastors.generation.InvokeResponse;
import com.pastors.generation.ModelApiAdapter;

/**
 * 视觉资产与图片生成业务编排（M4 骨架）。
 *
 * <p>全部读写走 3 个 JdbcTemplate Repository；图片生成走 {@link ModelApiAdapter}（本段注入的是
 * {@link MockImageAdapter}），生成的取证字段（提示词 / 种子 / 分辨率 / 参数 / 显存峰值 / 模型键）
 * 全部落 {@code image_generations} 一行。本段不接真实图片模型。
 */
@Service
public class AssetService {

    /** Mock 生成的固定显存峰值（MB），由派单指定。 */
    static final int MOCK_VRAM_PEAK_MB = 8151;

    private static final String DEFAULT_PARAMETERS_JSON = "{}";

    private final VisualAssetRepository assetRepository;
    private final ImageGenerationRepository generationRepository;
    private final ReferenceLinkRepository referenceRepository;
    private final ModelApiAdapter modelApiAdapter;

    public AssetService(
            VisualAssetRepository assetRepository,
            ImageGenerationRepository generationRepository,
            ReferenceLinkRepository referenceRepository,
            @Qualifier("mockImageAdapter") ModelApiAdapter modelApiAdapter) {
        this.assetRepository = assetRepository;
        this.generationRepository = generationRepository;
        this.referenceRepository = referenceRepository;
        this.modelApiAdapter = modelApiAdapter;
    }

    /** 创建资产（同名同类型时 {@code version} 递增）。 */
    public VisualAsset createAsset(String assetType, String name, String description) {
        if (assetType == null || assetType.isBlank()) {
            throw new IllegalArgumentException("资产类型不能为空");
        }
        if (name == null || name.isBlank()) {
            throw new IllegalArgumentException("资产名不能为空");
        }
        return assetRepository.insert(assetType, name, description);
    }

    /** 资产列表；{@code assetType} 为空时列出全部。 */
    public List<VisualAsset> listAssets(String assetType) {
        return assetRepository.findByType(assetType);
    }

    /** 资产详情；不存在返回空。 */
    public Optional<VisualAsset> getAsset(UUID assetId) {
        return assetRepository.findById(assetId);
    }

    /** 基于现有版本行创作新版本：以同名同类型重新插入，{@code version} 递增。 */
    public VisualAsset createVersion(UUID assetId, String description) {
        VisualAsset current = requireAsset(assetId);
        return assetRepository.insert(current.assetType(), current.name(),
                description == null ? current.description() : description);
    }

    /**
     * 生成图片（Mock）：调 {@link ModelApiAdapter#invoke} 取图片引用，
     * 并把提示词 / 种子 / 分辨率 / 参数 / 显存峰值 / 模型键落 {@code image_generations}。
     *
     * @throws IllegalArgumentException 提示词为空 / 分辨率非正
     */
    public ImageGeneration generateImage(UUID assetId, String prompt, long seed, int width, int height) {
        if (modelApiAdapter instanceof MockImageAdapter) throw new org.springframework.web.server.ResponseStatusException(org.springframework.http.HttpStatus.SERVICE_UNAVAILABLE, "真实图片生成与资产入库尚未接通");
        requireAsset(assetId);
        if (prompt == null || prompt.isBlank()) {
            throw new IllegalArgumentException("提示词不能为空");
        }
        if (width <= 0 || height <= 0) {
            throw new IllegalArgumentException("分辨率必须为正数");
        }
        String modelKey = modelKeyOf(modelApiAdapter);
        String parametersJson = "{\"width\":" + width + ",\"height\":" + height
                + ",\"seed\":" + seed + "}";
        InvokeRequest request = new InvokeRequest(modelKey, prompt, java.util.Map.of(
                "assetId", assetId.toString(),
                "seed", Long.toString(seed),
                "width", Integer.toString(width),
                "height", Integer.toString(height)));
        InvokeResponse response = modelApiAdapter.invoke(request);
        if (response == null) {
            throw new IllegalStateException("图片模型无返回: " + modelKey);
        }
        return generationRepository.insert(assetId, prompt, null, seed, width, height,
                parametersJson, MOCK_VRAM_PEAK_MB, modelKey);
    }

    /** 该资产的全部生成记录，按创建时间降序。 */
    public List<ImageGeneration> listGenerations(UUID assetId) {
        requireAsset(assetId);
        return generationRepository.findByAssetId(assetId);
    }

    /** 关联参考图。 */
    public ReferenceLink addReference(UUID assetId, UUID referenceAssetId) {
        requireAsset(assetId);
        if (referenceAssetId == null) {
            throw new IllegalArgumentException("参考资产 ID 不能为空");
        }
        requireAsset(referenceAssetId);
        return referenceRepository.insert(assetId, referenceAssetId);
    }

    /** 参考图关联列表。 */
    public List<ReferenceLink> listReferences(UUID assetId) {
        requireAsset(assetId);
        return referenceRepository.findByAssetId(assetId);
    }

    private VisualAsset requireAsset(UUID assetId) {
        return assetRepository.findById(assetId)
                .orElseThrow(() -> new java.util.NoSuchElementException("视觉资产不存在: " + assetId));
    }

    private static String modelKeyOf(ModelApiAdapter adapter) {
        return adapter instanceof MockImageAdapter mock ? mock.modelKey() : "mock-image";
    }
}
