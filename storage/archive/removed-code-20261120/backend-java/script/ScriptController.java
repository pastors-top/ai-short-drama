package com.pastors.script;

import java.net.URI;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

/**
 * 剧本与分镜中心 REST 端点（{@code /api/v1/scripts}）。
 *
 * <p>只做参数装配与状态码映射，业务全部在 {@link ScriptService}。
 */
@RestController
@RequestMapping("/api/v1/scripts")
public class ScriptController {

    private final ScriptService service;

    public ScriptController(ScriptService service) {
        this.service = service;
    }

    /** 从小说生成剧本；当前真实生成未接通，返回 503。 */
    @PostMapping("/from-novel/{novelId}")
    public ResponseEntity<Map<String, String>> generateFromNovel(
            @PathVariable("novelId") UUID novelId) {
        try {
            UUID scriptId = service.generateFromNovel(novelId);
            return ResponseEntity.created(URI.create("/api/v1/scripts/" + scriptId))
                    .body(Map.of("scriptId", scriptId.toString(),
                            "location", "/api/v1/scripts/" + scriptId));
        } catch (java.util.NoSuchElementException ex) {
            throw notFound(ex.getMessage());
        }
    }

    /** 剧本详情 → 200 + Script（找不到 404）。 */
    @GetMapping("/{id}")
    public Script getScript(@PathVariable("id") UUID id) {
        return service.getScript(id).orElseThrow(() -> notFound("剧本不存在: " + id));
    }

    /** 分集列表 → 200 + List&lt;Episode&gt;。 */
    @GetMapping("/{id}/episodes")
    public List<Episode> listEpisodes(@PathVariable("id") UUID id) {
        return service.listEpisodes(requireScript(id).id());
    }

    /** 场次列表 → 200 + List&lt;Scene&gt;。 */
    @GetMapping("/{id}/episodes/{episodeId}/scenes")
    public List<Scene> listScenes(
            @PathVariable("id") UUID id, @PathVariable("episodeId") UUID episodeId) {
        requireScript(id);
        requireEpisode(id, episodeId);
        return service.listScenes(episodeId);
    }

    /** 对白列表 → 200 + List&lt;Dialogue&gt;。 */
    @GetMapping("/{id}/episodes/{episodeId}/scenes/{sceneId}/dialogues")
    public List<Dialogue> listDialogues(
            @PathVariable("id") UUID id,
            @PathVariable("episodeId") UUID episodeId,
            @PathVariable("sceneId") UUID sceneId) {
        requireScript(id);
        requireScene(id, episodeId, sceneId);
        return service.listDialogues(sceneId);
    }

    /** 镜头卡列表 → 200 + List&lt;Shot&gt;。 */
    @GetMapping("/{id}/episodes/{episodeId}/scenes/{sceneId}/shots")
    public List<Shot> listShots(
            @PathVariable("id") UUID id,
            @PathVariable("episodeId") UUID episodeId,
            @PathVariable("sceneId") UUID sceneId) {
        requireScript(id);
        requireScene(id, episodeId, sceneId);
        return service.listShots(sceneId);
    }

    /** 分镜列表 → 200 + List&lt;Storyboard&gt;。 */
    @GetMapping("/{id}/episodes/{episodeId}/scenes/{sceneId}/shots/{shotId}/storyboards")
    public List<Storyboard> listStoryboards(
            @PathVariable("id") UUID id,
            @PathVariable("episodeId") UUID episodeId,
            @PathVariable("sceneId") UUID sceneId,
            @PathVariable("shotId") UUID shotId) {
        requireScript(id);
        requireScene(id, episodeId, sceneId);
        if (service.listShots(sceneId).stream().noneMatch(shot -> shot.id().equals(shotId))) throw notFound("镜头不存在");
        return service.listStoryboards(shotId);
    }

    private void requireEpisode(UUID scriptId, UUID episodeId) {
        if (service.listEpisodes(scriptId).stream().noneMatch(e -> e.id().equals(episodeId))) throw notFound("分集不存在");
    }

    private void requireScene(UUID scriptId, UUID episodeId, UUID sceneId) {
        requireEpisode(scriptId, episodeId);
        if (service.listScenes(episodeId).stream().noneMatch(s -> s.id().equals(sceneId))) throw notFound("场次不存在");
    }

    /** 路径上的剧本必须存在，否则 404。 */
    private Script requireScript(UUID id) {
        return service.getScript(id).orElseThrow(() -> notFound("剧本不存在: " + id));
    }

    private static ResponseStatusException notFound(String message) {
        return new ResponseStatusException(HttpStatus.NOT_FOUND, message);
    }
}


