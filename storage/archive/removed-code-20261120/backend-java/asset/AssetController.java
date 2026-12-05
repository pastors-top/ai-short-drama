package com.pastors.asset;

import java.util.List;
import java.util.UUID;

import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

/**
 * 视觉资产中心 REST 端点（{@code /api/v1/assets}）。
 *
 * <p>只做参数装配与状态码映射，业务全部在 {@link AssetService}。
 */
@RestController
@RequestMapping("/api/v1/assets")
public class AssetController {

    private final AssetService service;

    public AssetController(AssetService service) {
        this.service = service;
    }

    /** 创建资产 → 201 + VisualAsset。 */
    @PostMapping
    public ResponseEntity<VisualAsset> createAsset(@RequestBody CreateAssetBody body) {
        VisualAsset created = service.createAsset(body == null ? null : body.assetType(),
                body == null ? null : body.name(),
                body == null ? null : body.description());
        return ResponseEntity.status(HttpStatus.CREATED).body(created);
    }

    /** 资产列表（可选 {@code ?asset_type=}） → 200 + List&lt;VisualAsset&gt;。 */
    @GetMapping
    public List<VisualAsset> listAssets(@RequestParam(name = "asset_type", required = false) String assetType) {
        return service.listAssets(assetType);
    }

    /** 资产详情 → 200 + VisualAsset（找不到 404）。 */
    @GetMapping("/{id}")
    public VisualAsset getAsset(@PathVariable("id") UUID id) {
        return service.getAsset(id).orElseThrow(() -> notFound("视觉资产不存在: " + id));
    }

    /** 创建新版本（version 递增） → 200 + VisualAsset。 */
    @PostMapping("/{id}/versions")
    public VisualAsset createVersion(
            @PathVariable("id") UUID id, @RequestBody(required = false) VersionBody body) {
        try {
            return service.createVersion(id, body == null ? null : body.description());
        } catch (java.util.NoSuchElementException ex) {
            throw notFound(ex.getMessage());
        }
    }

    /** 图片生成（Mock） → 201 + ImageGeneration。 */
    @PostMapping("/{id}/generate-image")
    public ResponseEntity<ImageGeneration> generateImage(
            @PathVariable("id") UUID id, @RequestBody GenerateImageBody body) {
        if (body == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "请求体不能为空");
        }
        try {
            ImageGeneration created = service.generateImage(id, body.prompt(), body.seed(),
                    body.width(), body.height());
            return ResponseEntity.status(HttpStatus.CREATED).body(created);
        } catch (java.util.NoSuchElementException ex) {
            throw notFound(ex.getMessage());
        }
    }

    /** 关联参考图 → 201 + ReferenceLink。 */
    @PostMapping("/{id}/references")
    public ResponseEntity<ReferenceLink> addReference(
            @PathVariable("id") UUID id, @RequestBody ReferenceBody body) {
        if (body == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "请求体不能为空");
        }
        try {
            ReferenceLink created = service.addReference(id, body.referenceAssetId());
            return ResponseEntity.status(HttpStatus.CREATED).body(created);
        } catch (java.util.NoSuchElementException ex) {
            throw notFound(ex.getMessage());
        }
    }

    /** 参考图列表 → 200 + List&lt;ReferenceLink&gt;。 */
    @GetMapping("/{id}/references")
    public List<ReferenceLink> listReferences(@PathVariable("id") UUID id) {
        try {
            return service.listReferences(id);
        } catch (java.util.NoSuchElementException ex) {
            throw notFound(ex.getMessage());
        }
    }

    private static ResponseStatusException notFound(String message) {
        return new ResponseStatusException(HttpStatus.NOT_FOUND, message);
    }

    /** 创建资产请求体。 */
    public record CreateAssetBody(String assetType, String name, String description) {
    }

    /** 创建版本请求体。 */
    public record VersionBody(String description) {
    }

    /** 图片生成请求体。 */
    public record GenerateImageBody(String prompt, long seed, int width, int height) {
    }

    /** 关联参考图请求体。 */
    public record ReferenceBody(UUID referenceAssetId) {
    }
}
