package com.pastors.timeline;

import java.util.List;
import java.util.UUID;

import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

/**
 * 时间线与成片导出 REST 端点（{@code /api/v1/timelines}）。
 *
 * <p>只做参数装配与状态码映射，业务全部在 {@link TimelineService}。
 */
@RestController
@RequestMapping("/api/v1/timelines")
public class TimelineController {

    private final TimelineService service;

    public TimelineController(TimelineService service) {
        this.service = service;
    }

    /** 创建时间线 → 201 + Timeline。 */
    @PostMapping
    public ResponseEntity<Timeline> createTimeline(@RequestBody CreateTimelineBody body) {
        if (body == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "请求体不能为空");
        }
        Timeline created = service.createTimeline(body.scriptId(), body.name());
        return ResponseEntity.status(HttpStatus.CREATED).body(created);
    }

    /** 时间线列表（{@code ?scriptId=}） → 200 + List&lt;Timeline&gt;。 */
    @GetMapping
    public List<Timeline> listTimelines(@RequestParam(name = "scriptId") UUID scriptId) {
        return service.listTimelines(scriptId);
    }

    /** 时间线详情 → 200（找不到 404）。 */
    @GetMapping("/{id}")
    public Timeline getTimeline(@PathVariable("id") UUID id) {
        return service.getTimeline(id).orElseThrow(() -> notFound("时间线不存在: " + id));
    }

    /** 加轨道 → 201 + TimelineTrack（时间线不存在 404）。 */
    @PostMapping("/{id}/tracks")
    public ResponseEntity<TimelineTrack> addTrack(
            @PathVariable("id") UUID id, @RequestBody CreateTrackBody body) {
        if (body == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "请求体不能为空");
        }
        try {
            TimelineTrack created = service.addTrack(id, body.trackType(), body.orderIndex());
            return ResponseEntity.status(HttpStatus.CREATED).body(created);
        } catch (IllegalStateException ex) {
            throw asNotFoundOrConflict(ex);
        }
    }

    /** 轨道列表 → 200 + List&lt;TimelineTrack&gt;。 */
    @GetMapping("/{id}/tracks")
    public List<TimelineTrack> listTracks(@PathVariable("id") UUID id) {
        return service.listTracks(id);
    }

    /** 加片段 → 201 + TimelineClip（轨道不存在 / 不属于该时间线 404）。 */
    @PostMapping("/{id}/tracks/{trackId}/clips")
    public ResponseEntity<TimelineClip> addClip(
            @PathVariable("id") UUID id,
            @PathVariable("trackId") UUID trackId,
            @RequestBody CreateClipBody body) {
        if (body == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "请求体不能为空");
        }
        try {
            TimelineClip created = service.addClip(
                    id, trackId, body.assetRef(), body.startMs(), body.endMs(), body.orderIndex());
            return ResponseEntity.status(HttpStatus.CREATED).body(created);
        } catch (IllegalStateException ex) {
            throw asNotFoundOrConflict(ex);
        }
    }

    /** 片段列表 → 200 + List&lt;TimelineClip&gt;。 */
    @GetMapping("/{id}/tracks/{trackId}/clips")
    public List<TimelineClip> listClips(
            @PathVariable("id") UUID id, @PathVariable("trackId") UUID trackId) {
        return service.listClips(trackId);
    }

    /** 导出成片（Mock） → 201 + Export（时间线不存在 404）。 */
    @PostMapping("/{id}/export")
    public ResponseEntity<Export> exportTimeline(
            @PathVariable("id") UUID id, @RequestBody ExportBody body) {
        if (body == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "请求体不能为空");
        }
        try {
            Export created = service.exportTimeline(id, body.format());
            return ResponseEntity.status(HttpStatus.CREATED).body(created);
        } catch (IllegalStateException ex) {
            throw asNotFoundOrConflict(ex);
        }
    }

    private static ResponseStatusException notFound(String message) {
        return new ResponseStatusException(HttpStatus.NOT_FOUND, message);
    }

    /** 「不存在」类消息映射 404，其余业务冲突映射 409。 */
    private static ResponseStatusException asNotFoundOrConflict(IllegalStateException ex) {
        String message = ex.getMessage() == null ? "" : ex.getMessage();
        if (message.contains("不存在")) {
            return notFound(message);
        }
        return new ResponseStatusException(HttpStatus.CONFLICT, message);
    }

    /** 创建时间线请求体。 */
    public record CreateTimelineBody(UUID scriptId, String name) {
    }

    /** 加轨道请求体。 */
    public record CreateTrackBody(String trackType, int orderIndex) {
    }

    /** 加片段请求体。 */
    public record CreateClipBody(String assetRef, int startMs, int endMs, int orderIndex) {
    }

    /** 导出请求体。 */
    public record ExportBody(String format) {
    }
}
