package com.pastors.timeline;

import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;

import org.springframework.stereotype.Service;

/**
 * 时间线与成片导出业务编排（M7 骨架）。
 *
 * <p>真实成片渲染未实现，导出入口返回不可用。
 */
@Service
public class TimelineService {

    /** 合法轨道类型。 */
    private static final Set<String> TRACK_TYPES = Set.of("VIDEO", "AUDIO", "SUBTITLE");

    private final TimelineRepository timelineRepository;
    private final TimelineTrackRepository trackRepository;
    private final TimelineClipRepository clipRepository;
    private final ExportRepository exportRepository;
    private final MockFfmpegRenderer renderer;

    public TimelineService(
            TimelineRepository timelineRepository,
            TimelineTrackRepository trackRepository,
            TimelineClipRepository clipRepository,
            ExportRepository exportRepository,
            MockFfmpegRenderer renderer) {
        this.timelineRepository = timelineRepository;
        this.trackRepository = trackRepository;
        this.clipRepository = clipRepository;
        this.exportRepository = exportRepository;
        this.renderer = renderer;
    }

    /**
     * 为剧本创建时间线（版本递增：{@code version = 该剧本当前最大版本 + 1}）。
     *
     * @throws IllegalArgumentException 剧本主键为空或名称为空
     */
    public Timeline createTimeline(UUID scriptId, String name) {
        if (scriptId == null) {
            throw new IllegalArgumentException("剧本主键不能为空");
        }
        if (name == null || name.isBlank()) {
            throw new IllegalArgumentException("时间线名称不能为空");
        }
        return timelineRepository.insert(scriptId, name);
    }

    /** 时间线详情；不存在返回空。 */
    public Optional<Timeline> getTimeline(UUID id) {
        return timelineRepository.findById(id);
    }

    /** 某剧本的时间线列表（全部版本，按 {@code version} 升序）。 */
    public List<Timeline> listTimelines(UUID scriptId) {
        if (scriptId == null) {
            throw new IllegalArgumentException("剧本主键不能为空");
        }
        return timelineRepository.findVersions(scriptId);
    }

    /**
     * 给时间线加一条轨道。
     *
     * @throws IllegalArgumentException 主键为空、轨道类型非法或顺序为负
     * @throws IllegalStateException    时间线不存在
     */
    public TimelineTrack addTrack(UUID timelineId, String trackType, int orderIndex) {
        if (timelineId == null) {
            throw new IllegalArgumentException("时间线主键不能为空");
        }
        String normalized = trackType == null ? null : trackType.trim().toUpperCase();
        if (normalized == null || !TRACK_TYPES.contains(normalized)) {
            throw new IllegalArgumentException("轨道类型只能是 VIDEO / AUDIO / SUBTITLE: " + trackType);
        }
        if (orderIndex < 0) {
            throw new IllegalArgumentException("轨道顺序不能为负");
        }
        requireTimeline(timelineId);
        return trackRepository.insert(timelineId, normalized, orderIndex);
    }

    /** 时间线的轨道列表（按 {@code order_index} 升序）。 */
    public List<TimelineTrack> listTracks(UUID timelineId) {
        return trackRepository.findByTimelineId(timelineId);
    }

    /**
     * 给轨道加一条片段。
     *
     * @throws IllegalArgumentException 主键为空、素材引用为空、时间区间非法或顺序为负
     * @throws IllegalStateException    轨道不存在或不属于该时间线
     */
    public TimelineClip addClip(
            UUID timelineId, UUID trackId, String assetRef, int startMs, int endMs, int orderIndex) {
        if (trackId == null) {
            throw new IllegalArgumentException("轨道主键不能为空");
        }
        if (assetRef == null || assetRef.isBlank()) {
            throw new IllegalArgumentException("素材引用不能为空");
        }
        if (startMs < 0) {
            throw new IllegalArgumentException("起始时间不能为负（毫秒）");
        }
        if (endMs <= startMs) {
            throw new IllegalArgumentException("结束时间必须大于起始时间（毫秒）");
        }
        if (orderIndex < 0) {
            throw new IllegalArgumentException("片段顺序不能为负");
        }
        TimelineTrack track = requireTrack(trackId);
        if (timelineId != null && !timelineId.equals(track.timelineId())) {
            throw new IllegalStateException("轨道不属于该时间线: trackId=" + trackId + ", timelineId=" + timelineId);
        }
        return clipRepository.insert(trackId, assetRef, startMs, endMs, orderIndex);
    }

    /** 轨道的片段列表（按 {@code order_index} 升序）。 */
    public List<TimelineClip> listClips(UUID trackId) {
        return clipRepository.findByTrackId(trackId);
    }

    /** 真实成片导出尚未接通，返回 503。 */
    public Export exportTimeline(UUID timelineId, String format) {
        // The only configured renderer is a mock; no output file can be produced.
        throw new org.springframework.web.server.ResponseStatusException(
                org.springframework.http.HttpStatus.SERVICE_UNAVAILABLE, "真实成片导出尚未接通");
    }

    /** 导出记录详情；不存在返回空。 */
    public Optional<Export> getExport(UUID id) {
        return exportRepository.findById(id);
    }

    /** 某时间线的导出记录列表（按 {@code created_at} 降序）。 */
    public List<Export> listExports(UUID timelineId) {
        return exportRepository.findByTimelineId(timelineId);
    }

    private Timeline requireTimeline(UUID timelineId) {
        return timelineRepository.findById(timelineId)
                .orElseThrow(() -> new IllegalStateException("时间线不存在: " + timelineId));
    }

    private TimelineTrack requireTrack(UUID trackId) {
        return trackRepository.findById(trackId)
                .orElseThrow(() -> new IllegalStateException("轨道不存在: " + trackId));
    }
}
