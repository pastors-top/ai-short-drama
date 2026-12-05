package com.pastors.audio;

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
 * 音频与字幕中心业务编排（M6 骨架）。
 *
 * <p>全部读写走 3 个 JdbcTemplate Repository；配音合成本段一律 Mock：注入的是
 * {@link MockTtsAdapter}，{@link #synthesize} 沿 M1 冻结状态机把任务从 {@link TaskState#CREATED}
 * 推到 {@link TaskState#SUCCEEDED}，转移合法性由 {@code TtsGenerationRepository.updateState} 内的
 * {@code canTransition} 校验。不接真实 TTS / ASR 模型。
 */
@Service
public class AudioService {

    private final VoiceProfileRepository voiceProfileRepository;
    private final SubtitleCueRepository subtitleCueRepository;
    private final TtsGenerationRepository generationRepository;
    private final ModelApiAdapter modelApiAdapter;

    public AudioService(
            VoiceProfileRepository voiceProfileRepository,
            SubtitleCueRepository subtitleCueRepository,
            TtsGenerationRepository generationRepository,
            @Qualifier("mockTtsAdapter") ModelApiAdapter modelApiAdapter) {
        this.voiceProfileRepository = voiceProfileRepository;
        this.subtitleCueRepository = subtitleCueRepository;
        this.generationRepository = generationRepository;
        this.modelApiAdapter = modelApiAdapter;
    }

    /**
     * 为角色创建音色档案。
     *
     * @throws IllegalArgumentException 角色主键为空 / 音色键为空
     */
    public VoiceProfile createVoiceProfile(UUID characterId, String voiceKey, String params) {
        if (characterId == null) {
            throw new IllegalArgumentException("角色主键不能为空");
        }
        if (voiceKey == null || voiceKey.isBlank()) {
            throw new IllegalArgumentException("音色键不能为空");
        }
        return voiceProfileRepository.insert(characterId, voiceKey, params);
    }

    /** 音色档案列表；{@code characterId} 为空时列全部（按创建时间升序）。 */
    public List<VoiceProfile> listVoiceProfiles(UUID characterId) {
        if (characterId != null) {
            return voiceProfileRepository.findByCharacterId(characterId);
        }
        return voiceProfileRepository.findAll();
    }

    /** 音色档案详情；不存在返回空。 */
    public Optional<VoiceProfile> getVoiceProfile(UUID id) {
        return voiceProfileRepository.findById(id);
    }

    /**
     * 为场景添加一条字幕段落。
     *
     * @throws IllegalArgumentException 场景 / 说话角色主键为空、时间区间非法或正文为空
     */
    public SubtitleCue addSubtitleCue(
            UUID sceneId, int startMs, int endMs, String text, UUID speakerCharacterId, int orderIndex) {
        if (sceneId == null) {
            throw new IllegalArgumentException("场景主键不能为空");
        }
        if (speakerCharacterId == null) {
            throw new IllegalArgumentException("说话角色主键不能为空");
        }
        if (startMs < 0) {
            throw new IllegalArgumentException("起始时间不能为负（毫秒）");
        }
        if (endMs <= startMs) {
            throw new IllegalArgumentException("结束时间必须大于起始时间（毫秒）");
        }
        if (text == null || text.isBlank()) {
            throw new IllegalArgumentException("字幕正文不能为空");
        }
        return subtitleCueRepository.insert(sceneId, startMs, endMs, text, speakerCharacterId, orderIndex);
    }

    /** 场景字幕段落列表（按 {@code order_index} 升序）。 */
    public List<SubtitleCue> listSubtitleCues(UUID sceneId) {
        return subtitleCueRepository.findBySceneId(sceneId);
    }

    /** 合成任务详情；不存在返回空。 */
    public Optional<TtsGeneration> getGeneration(UUID id) {
        return generationRepository.findById(id);
    }

    /** 合成任务列表，按创建时间降序。 */
    public List<TtsGeneration> listGenerations() {
        return generationRepository.findAll();
    }

    /**
     * 配音合成（Mock）：落一行 {@link TaskState#CREATED} → 调 {@link ModelApiAdapter#invoke} →
     * 状态推到 {@link TaskState#SUCCEEDED} → 回填音频产物引用。
     *
     * @throws IllegalArgumentException 音色档案主键为空或文本为空
     * @throws IllegalStateException    状态转移非法（{@code canTransition} 拒绝）
     */
    public TtsGeneration synthesize(UUID voiceProfileId, String text) {
        if (modelApiAdapter instanceof MockTtsAdapter) throw new org.springframework.web.server.ResponseStatusException(org.springframework.http.HttpStatus.SERVICE_UNAVAILABLE, "真实语音合成尚未接通");
        if (voiceProfileId == null) {
            throw new IllegalArgumentException("音色档案主键不能为空");
        }
        if (text == null || text.isBlank()) {
            throw new IllegalArgumentException("待合成文本不能为空");
        }
        TtsGeneration task = generationRepository.insert(voiceProfileId, text);

        InvokeRequest request = new InvokeRequest(modelKeyOf(modelApiAdapter), text, Map.of(
                "voiceProfileId", voiceProfileId.toString()));
        InvokeResponse response = modelApiAdapter.invoke(request);
        if (response == null) {
            throw new IllegalStateException("语音模型无返回: " + request.modelKey());
        }

        generationRepository.updateState(task.id(), TaskState.SUCCEEDED);
        return generationRepository.updateResult(task.id(), response.content());
    }

    private static String modelKeyOf(ModelApiAdapter adapter) {
        return adapter instanceof MockTtsAdapter mock ? mock.modelKey() : "mock-tts";
    }
}
