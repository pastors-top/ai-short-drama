package com.pastors.video;

import java.time.OffsetDateTime;
import java.time.temporal.ChronoUnit;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;

import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Service;

import com.pastors.generation.InvokeRequest;
import com.pastors.generation.InvokeResponse;
import com.pastors.generation.ModelApiAdapter;
import com.pastors.generation.TaskState;

/**
 * 视频生成中心业务编排（M5 骨架）。
 *
 * <p>全部读写走 {@link VideoGenerationRepository}；视频生成本段一律 Mock：注入的是
 * {@link MockVideoAdapter}，{@link #run} 沿 M1 冻结状态机把任务从 {@link TaskState#CREATED}
 * 推到 {@link TaskState#SUCCEEDED}，每步转移都由 {@code canTransition} 校验。
 * 不接真实 H3 / 云端视频模型。
 */
@Service
public class VideoService {

    /** Mock 生成的固定显存峰值（MB），由派单指定。 */
    static final int MOCK_VRAM_PEAK_MB = 8151;

    /** Mock 生成的固定计费（分，即 0 元）。 */
    static final int MOCK_COST_CENTS = 0;

    private static final String DEFAULT_RESOLUTION = "1920x1080";

    private final VideoGenerationRepository generationRepository;
    private final ModelApiAdapter modelApiAdapter;

    public VideoService(VideoGenerationRepository generationRepository,
            @Qualifier("mockVideoAdapter") ModelApiAdapter modelApiAdapter) {
        this.generationRepository = generationRepository;
        this.modelApiAdapter = modelApiAdapter;
    }

    /**
     * 提交视频生成任务：落一行 {@link TaskState#CREATED} 记录。
     *
     * @throws IllegalArgumentException 提示词为空 / 时长非正
     */
    public VideoGeneration submit(String prompt, long durationMs, String resolution) {
        if (modelApiAdapter instanceof MockVideoAdapter) throw new org.springframework.web.server.ResponseStatusException(org.springframework.http.HttpStatus.SERVICE_UNAVAILABLE, "真实视频生成尚未接通");
        if (prompt == null || prompt.isBlank()) {
            throw new IllegalArgumentException("提示词不能为空");
        }
        if (durationMs <= 0) {
            throw new IllegalArgumentException("时长必须为正数（毫秒）");
        }
        String usedResolution = (resolution == null || resolution.isBlank()) ? DEFAULT_RESOLUTION : resolution;
        String modelKey = modelKeyOf(modelApiAdapter);
        String parametersJson = "{\"durationMs\":" + durationMs
                + ",\"resolution\":\"" + usedResolution + "\"}";
        return generationRepository.insert(prompt, durationMs, usedResolution, parametersJson, modelKey);
    }

    /** 任务详情；不存在返回空。 */
    public Optional<VideoGeneration> getTask(UUID id) {
        return generationRepository.findById(id);
    }

    /** 任务列表，按创建时间降序。 */
    public List<VideoGeneration> listTasks() {
        return generationRepository.findAll();
    }

    /**
     * 推进任务（Mock）：{@link TaskState#CREATED} -> {@link TaskState#RUNNING} ->
     * {@link TaskState#SUCCEEDED}，每步走 {@link VideoGenerationRepository#updateState}
     * （内部 {@code canTransition} 校验），最后回填产物引用 / 显存峰值 / 计费。
     *
     * @throws IllegalStateException 任务不存在或状态转移非法（如对终态任务重复推进）
     */
    public VideoGeneration run(UUID id) {
        if (modelApiAdapter instanceof MockVideoAdapter) throw new org.springframework.web.server.ResponseStatusException(org.springframework.http.HttpStatus.SERVICE_UNAVAILABLE, "真实视频生成尚未接通");
        VideoGeneration task = generationRepository.findById(id)
                .orElseThrow(() -> new IllegalStateException("视频任务不存在: " + id));
        String modelKey = task.modelKey();
        InvokeRequest request = new InvokeRequest(modelKey, task.prompt(), Map.of(
                "durationMs", Long.toString(task.durationMs()),
                "resolution", task.resolution()));
        InvokeResponse response = modelApiAdapter.invoke(request);
        if (response == null) {
            throw new IllegalStateException("视频模型无返回: " + modelKey);
        }

        OffsetDateTime startedAt = OffsetDateTime.now().truncatedTo(ChronoUnit.SECONDS);
        generationRepository.updateState(id, TaskState.RUNNING, startedAt, null);

        OffsetDateTime finishedAt = OffsetDateTime.now().truncatedTo(ChronoUnit.SECONDS);
        generationRepository.updateState(id, TaskState.SUCCEEDED, null, finishedAt);

        return generationRepository.updateResult(id, response.content(), MOCK_VRAM_PEAK_MB, MOCK_COST_CENTS);
    }

    private static String modelKeyOf(ModelApiAdapter adapter) {
        return adapter instanceof MockVideoAdapter mock ? mock.modelKey() : "mock-video";
    }
}
