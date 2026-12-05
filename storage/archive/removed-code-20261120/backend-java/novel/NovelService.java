package com.pastors.novel;

import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.stereotype.Service;

import com.fasterxml.jackson.databind.JsonNode;

/** Novel records and project associations used by script authoring. */
@Service
public class NovelService {

    private final NovelRepository novelRepository;
    private final NovelChapterRepository chapterRepository;
    private final CharacterRepository characterRepository;
    private final CharacterRelationshipRepository relationshipRepository;
    private final StoryBibleRepository storyBibleRepository;

    public NovelService(
            NovelRepository novelRepository,
            NovelChapterRepository chapterRepository,
            CharacterRepository characterRepository,
            CharacterRelationshipRepository relationshipRepository,
            StoryBibleRepository storyBibleRepository,
            org.springframework.jdbc.core.JdbcTemplate jdbc) {
        this.jdbc = jdbc;
        this.novelRepository = novelRepository;
        this.chapterRepository = chapterRepository;
        this.characterRepository = characterRepository;
        this.relationshipRepository = relationshipRepository;
        this.storyBibleRepository = storyBibleRepository;
    }

    /** 创建小说。 */
    public Novel createNovel(UUID projectId, String name) {
        if (name == null || name.isBlank()) {
            throw new IllegalArgumentException("小说名不能为空");
        }
        requireProject(projectId);
        return novelRepository.insert(projectId, name);
    }

    /** 小说列表。 */
    public List<Novel> listNovels(UUID projectId) {
        requireProject(projectId);
        return novelRepository.findAll(projectId);
    }

    /** 小说详情；不存在返回空。 */
    public Optional<Novel> getNovel(UUID novelId) {
        return novelRepository.findById(novelId);
    }

    /**
     * 创建 / 修改章节：一律插入新版本行，{@code version = 当前最大版本 + 1}，旧行保留。
     *
     * @throws IllegalArgumentException 小说不存在 / 标题或正文为空
     */
    @org.springframework.transaction.annotation.Transactional
    public NovelChapter createOrUpdateChapter(UUID novelId, UUID chapterId, String title, String content) {
        requireNovel(novelId);
        if (title == null || title.isBlank()) {
            throw new IllegalArgumentException("章节标题不能为空");
        }
        if (content == null || content.isBlank()) {
            throw new IllegalArgumentException("章节正文不能为空");
        }
        lockNovel(novelId);
        return chapterRepository.insert(novelId, chapterId, title, content);
    }

    /** 章节全量版本历史，按 version 升序。 */
    public List<NovelChapter> listChapterVersions(UUID novelId, UUID chapterId) {
        return chapterRepository.findVersions(novelId, chapterId);
    }

    /** 该小说每章的最新版本列表（每 chapter_id 一行）。 */
    public List<NovelChapter> listLatestChapters(UUID novelId) {
        requireNovel(novelId);
        return chapterRepository.findLatestPerChapter(novelId);
    }

    /** 创建人物。 */
    public Character createCharacter(UUID novelId, String name, String description) {
        requireNovel(novelId);
        if (name == null || name.isBlank()) {
            throw new IllegalArgumentException("人物名不能为空");
        }
        return characterRepository.insert(novelId, name, description);
    }

    /** 人物列表。 */
    public List<Character> listCharacters(UUID novelId) {
        requireNovel(novelId);
        return characterRepository.findByNovelId(novelId);
    }

    /** 创建人物关系。 */
    public CharacterRelationship createRelationship(
            UUID novelId, UUID characterAId, UUID characterBId, String relationshipType) {
        requireNovel(novelId);
        if (characterAId == null || characterBId == null) {
            throw new IllegalArgumentException("关系双方人物 ID 不能为空");
        }
        if (relationshipType == null || relationshipType.isBlank()) {
            throw new IllegalArgumentException("关系类型不能为空");
        }
        if (characterRepository.findById(characterAId).filter(c -> c.novelId().equals(novelId)).isEmpty()
                || characterRepository.findById(characterBId).filter(c -> c.novelId().equals(novelId)).isEmpty())
            throw new org.springframework.web.server.ResponseStatusException(org.springframework.http.HttpStatus.NOT_FOUND, "Characters not found in novel");
        return relationshipRepository.insert(novelId, characterAId, characterBId, relationshipType);
    }

    private final org.springframework.jdbc.core.JdbcTemplate jdbc;
    public void requireProjectNovel(UUID projectId, UUID novelId) {
        if (projectId == null || novelRepository.findById(novelId).filter(n -> projectId.equals(n.projectId())).isEmpty())
            throw new org.springframework.web.server.ResponseStatusException(org.springframework.http.HttpStatus.NOT_FOUND, "Novel not found in project");
    }
    public void requireProject(UUID projectId) {
        if (projectId == null || jdbc.queryForObject("SELECT count(*) FROM projects WHERE id = ?", Integer.class, projectId) == 0)
            throw new org.springframework.web.server.ResponseStatusException(org.springframework.http.HttpStatus.NOT_FOUND, "Project not found");
    }
    private void lockNovel(UUID novelId) { jdbc.queryForObject("SELECT id FROM novels WHERE id = ? FOR UPDATE", UUID.class, novelId); }
    @org.springframework.transaction.annotation.Transactional
    public StoryBible saveBible(UUID novelId, JsonNode content) {
        if (content == null || !content.isObject()) throw new org.springframework.web.server.ResponseStatusException(org.springframework.http.HttpStatus.BAD_REQUEST, "content must be an object");
        lockNovel(novelId);
        return storyBibleRepository.insert(novelId, content.toString());
    }
    public List<StoryBible> listBibles(UUID novelId) { return storyBibleRepository.findVersions(novelId); }

    private Novel requireNovel(UUID novelId) {
        return novelRepository.findById(novelId)
                .orElseThrow(() -> new java.util.NoSuchElementException("小说不存在: " + novelId));
    }

}
