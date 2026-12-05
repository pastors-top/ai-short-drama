package com.pastors.script;

import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.stereotype.Service;

import com.pastors.novel.Character;
import com.pastors.novel.CharacterRepository;
import com.pastors.novel.Novel;
import com.pastors.novel.NovelRepository;

/**
 * 剧本与分镜中心业务编排（M3 骨架）。
 *
 * <p>真实剧本生成未实现，生成入口返回不可用。
 */
@Service
public class ScriptService {

    private final ScriptRepository scriptRepository;
    private final EpisodeRepository episodeRepository;
    private final SceneRepository sceneRepository;
    private final DialogueRepository dialogueRepository;
    private final ShotRepository shotRepository;
    private final StoryboardRepository storyboardRepository;
    private final NovelRepository novelRepository;
    private final CharacterRepository characterRepository;

    public ScriptService(
            ScriptRepository scriptRepository,
            EpisodeRepository episodeRepository,
            SceneRepository sceneRepository,
            DialogueRepository dialogueRepository,
            ShotRepository shotRepository,
            StoryboardRepository storyboardRepository,
            NovelRepository novelRepository,
            CharacterRepository characterRepository) {
        this.scriptRepository = scriptRepository;
        this.episodeRepository = episodeRepository;
        this.sceneRepository = sceneRepository;
        this.dialogueRepository = dialogueRepository;
        this.shotRepository = shotRepository;
        this.storyboardRepository = storyboardRepository;
        this.novelRepository = novelRepository;
        this.characterRepository = characterRepository;
    }

    /** 真实剧本生成尚未接通，返回 503。 */
    public UUID generateFromNovel(UUID novelId) {
        throw new org.springframework.web.server.ResponseStatusException(
                org.springframework.http.HttpStatus.SERVICE_UNAVAILABLE, "真实剧本生成尚未接通");
    }

    /** 剧本详情；不存在返回空。 */
    public Optional<Script> getScript(UUID scriptId) {
        return scriptRepository.findById(scriptId);
    }

    /** 分集列表（按集号升序）。 */
    public List<Episode> listEpisodes(UUID scriptId) {
        return episodeRepository.findByScriptId(scriptId);
    }

    /** 场次列表（按场号升序）。 */
    public List<Scene> listScenes(UUID episodeId) {
        return sceneRepository.findByEpisodeId(episodeId);
    }

    /** 对白列表（按场内顺序升序）。 */
    public List<Dialogue> listDialogues(UUID sceneId) {
        return dialogueRepository.findBySceneId(sceneId);
    }

    /** 镜头卡列表（按镜号升序）。 */
    public List<Shot> listShots(UUID sceneId) {
        return shotRepository.findBySceneId(sceneId);
    }

    /** 分镜列表（按版本升序）。 */
    public List<Storyboard> listStoryboards(UUID shotId) {
        return storyboardRepository.findByShotId(shotId);
    }

}

