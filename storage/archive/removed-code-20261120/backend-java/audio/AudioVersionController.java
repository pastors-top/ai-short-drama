package com.pastors.audio;
import com.fasterxml.jackson.databind.JsonNode;
import java.util.UUID;
import java.util.List;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1/audio/versions")
public class AudioVersionController {
    private final AudioVersionService service;
    public AudioVersionController(AudioVersionService service) { this.service = service; }
    public record VoiceBody(UUID projectId, UUID characterId, UUID parentVersionId, String voiceId, JsonNode settings) {}
    public record SubtitleBody(UUID projectId, UUID sceneId, UUID parentVersionId, JsonNode cues) {}
    @PostMapping("/voices") public ResponseEntity<AudioVersionService.VoiceVersion> createVoice(@RequestBody VoiceBody body) {
        return ResponseEntity.status(HttpStatus.CREATED).body(service.createVoice(body.projectId(),body.characterId(),body.parentVersionId(),body.voiceId(),body.settings()));
    }
    @GetMapping("/voices/{id}") public AudioVersionService.VoiceVersion getVoice(@PathVariable UUID id, @RequestParam UUID projectId) { return service.getVoice(projectId,id); }
    @GetMapping("/voices") public List<AudioVersionService.VoiceVersion> listVoices(@RequestParam UUID projectId) { return service.listVoices(projectId); }
    @PostMapping("/subtitles") public ResponseEntity<AudioVersionService.SubtitleVersion> createSubtitle(@RequestBody SubtitleBody body) {
        return ResponseEntity.status(HttpStatus.CREATED).body(service.createSubtitle(body.projectId(),body.sceneId(),body.parentVersionId(),body.cues()));
    }
    @GetMapping("/subtitles/{id}") public AudioVersionService.SubtitleVersion getSubtitle(@PathVariable UUID id, @RequestParam UUID projectId) { return service.getSubtitle(projectId,id); }
}
