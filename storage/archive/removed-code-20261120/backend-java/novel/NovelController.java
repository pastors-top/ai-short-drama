package com.pastors.novel;

import java.util.List;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import com.fasterxml.jackson.annotation.JsonAlias;
import com.fasterxml.jackson.databind.JsonNode;

@RestController
@RequestMapping("/api/v1/novels")
public class NovelController {
    private final NovelService service;
    public NovelController(NovelService service) { this.service = service; }
    @PostMapping
    public ResponseEntity<Novel> createNovel(@RequestBody CreateNovelBody body) {
        return ResponseEntity.status(HttpStatus.CREATED).body(service.createNovel(body.projectId(), body.name()));
    }
    @GetMapping
    public List<Novel> listNovels(@RequestParam("project_id") UUID projectId) { return service.listNovels(projectId); }
    @GetMapping("/{id}")
    public Novel getNovel(@PathVariable UUID id, @RequestParam("project_id") UUID projectId) {
        service.requireProjectNovel(projectId, id); return service.getNovel(id).orElseThrow();
    }
    @PostMapping("/{id}/chapters")
    public NovelChapter createOrUpdateChapter(@PathVariable UUID id, @RequestParam("project_id") UUID projectId, @RequestBody ChapterBody body) {
        service.requireProjectNovel(projectId, id); return service.createOrUpdateChapter(id, body.chapterId(), body.title(), body.content());
    }
    @GetMapping("/{id}/chapters")
    public List<NovelChapter> listChapters(@PathVariable UUID id, @RequestParam("project_id") UUID projectId) {
        service.requireProjectNovel(projectId, id); return service.listLatestChapters(id);
    }
    @GetMapping("/{id}/chapters/{chapterId}/versions")
    public List<NovelChapter> listChapterVersions(@PathVariable UUID id, @PathVariable UUID chapterId, @RequestParam("project_id") UUID projectId) {
        service.requireProjectNovel(projectId, id); return service.listChapterVersions(id, chapterId);
    }
    @PostMapping("/{id}/characters")
    public ResponseEntity<Character> createCharacter(@PathVariable UUID id, @RequestParam("project_id") UUID projectId, @RequestBody CharacterBody body) {
        service.requireProjectNovel(projectId, id); return ResponseEntity.status(HttpStatus.CREATED).body(service.createCharacter(id, body.name(), body.description()));
    }
    @GetMapping("/{id}/characters")
    public List<Character> listCharacters(@PathVariable UUID id, @RequestParam("project_id") UUID projectId) {
        service.requireProjectNovel(projectId, id); return service.listCharacters(id);
    }
    @PostMapping("/{id}/relationships")
    public ResponseEntity<CharacterRelationship> createRelationship(@PathVariable UUID id, @RequestParam("project_id") UUID projectId, @RequestBody RelationshipBody body) {
        service.requireProjectNovel(projectId, id); return ResponseEntity.status(HttpStatus.CREATED).body(service.createRelationship(id, body.characterAId(), body.characterBId(), body.relationshipType()));
    }
    @PostMapping("/{id}/bible/versions")
    public StoryBible saveBible(@PathVariable UUID id, @RequestParam("project_id") UUID projectId, @RequestBody BibleBody body) {
        service.requireProjectNovel(projectId, id); return service.saveBible(id, body.content());
    }
    @GetMapping("/{id}/bible/versions")
    public List<StoryBible> listBibles(@PathVariable UUID id, @RequestParam("project_id") UUID projectId) {
        service.requireProjectNovel(projectId, id); return service.listBibles(id);
    }
    public record CreateNovelBody(@JsonAlias("project_id") UUID projectId, String name) {}
    public record ChapterBody(@JsonAlias("chapter_id") UUID chapterId, String title, String content) {}
    public record CharacterBody(String name, String description) {}
    public record RelationshipBody(UUID characterAId, UUID characterBId, String relationshipType) {}
    public record BibleBody(JsonNode content) {}
}
