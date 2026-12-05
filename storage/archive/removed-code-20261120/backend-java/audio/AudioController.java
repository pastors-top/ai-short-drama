package com.pastors.audio;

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
 * 音频与字幕中心 REST 端点（{@code /api/v1/audio}）。
 *
 * <p>只做参数装配与状态码映射，业务全部在 {@link AudioService}。
 */
@RestController
@RequestMapping("/api/v1/audio")
public class AudioController {

    private final AudioService service;

    public AudioController(AudioService service) {
        this.service = service;
    }

    /** 创建音色档案 → 201 + VoiceProfile。 */
    @PostMapping("/voice-profiles")
    public ResponseEntity<VoiceProfile> createVoiceProfile(@RequestBody CreateVoiceProfileBody body) {
        if (body == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "请求体不能为空");
        }
        VoiceProfile created = service.createVoiceProfile(body.characterId(), body.voiceKey(), body.params());
        return ResponseEntity.status(HttpStatus.CREATED).body(created);
    }

    /** 音色档案列表（可选 {@code ?characterId=}） → 200 + List&lt;VoiceProfile&gt;。 */
    @GetMapping("/voice-profiles")
    public List<VoiceProfile> listVoiceProfiles(
            @RequestParam(name = "characterId", required = false) UUID characterId) {
        return service.listVoiceProfiles(characterId);
    }

    /** 创建字幕段落 → 201 + SubtitleCue。 */
    @PostMapping("/subtitle-cues")
    public ResponseEntity<SubtitleCue> addSubtitleCue(@RequestBody CreateSubtitleCueBody body) {
        if (body == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "请求体不能为空");
        }
        SubtitleCue created = service.addSubtitleCue(body.sceneId(), body.startMs(), body.endMs(),
                body.text(), body.speakerCharacterId(), body.orderIndex());
        return ResponseEntity.status(HttpStatus.CREATED).body(created);
    }

    /** 场景字幕段落列表（{@code ?sceneId=}） → 200 + List&lt;SubtitleCue&gt;。 */
    @GetMapping("/subtitle-cues")
    public List<SubtitleCue> listSubtitleCues(@RequestParam(name = "sceneId") UUID sceneId) {
        return service.listSubtitleCues(sceneId);
    }

    /** 配音合成（Mock） → 201 + TtsGeneration（找不到音色档案 404）。 */
    @PostMapping("/tts")
    public ResponseEntity<TtsGeneration> synthesize(@RequestBody SynthesizeBody body) {
        if (body == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "请求体不能为空");
        }
        try {
            TtsGeneration created = service.synthesize(body.voiceProfileId(), body.text());
            return ResponseEntity.status(HttpStatus.CREATED).body(created);
        } catch (IllegalStateException ex) {
            if (ex.getMessage() != null && ex.getMessage().startsWith("配音任务不存在")) {
                throw notFound(ex.getMessage());
            }
            throw new ResponseStatusException(HttpStatus.CONFLICT, ex.getMessage());
        }
    }

    /** 合成任务详情 → 200 + TtsGeneration（找不到 404）。 */
    @GetMapping("/tts/{id}")
    public TtsGeneration getGeneration(@PathVariable("id") UUID id) {
        return service.getGeneration(id).orElseThrow(() -> notFound("配音任务不存在: " + id));
    }

    private static ResponseStatusException notFound(String message) {
        return new ResponseStatusException(HttpStatus.NOT_FOUND, message);
    }

    /** 创建音色档案请求体。 */
    public record CreateVoiceProfileBody(UUID characterId, String voiceKey, String params) {
    }

    /** 创建字幕段落请求体。 */
    public record CreateSubtitleCueBody(
            UUID sceneId, int startMs, int endMs, String text, UUID speakerCharacterId, int orderIndex) {
    }

    /** 配音合成请求体。 */
    public record SynthesizeBody(UUID voiceProfileId, String text) {
    }
}
