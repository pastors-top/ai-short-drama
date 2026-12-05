"""Version-bound creation stages; reference analysis is never fictional canon.

Standard-library only. StoryForge's retained MIT notices cover the related
continuity/repair integrations in third-party/storyforge; no training is used.
"""
import copy
import hashlib
import json
import re


TYPES = ('REFERENCE_CORE_ELEMENTS', 'REFERENCE_STORY_BLUEPRINT', 'REFERENCE_CHAPTER_PLAN')
STAGES = dict(zip(TYPES, ('CORE_ELEMENTS', 'STORY_BLUEPRINT', 'CHAPTER_PLAN')))
CORE_FIELDS = ('summary', 'themes', 'characters', 'world', 'conflicts', 'structure')
BLUEPRINT_FIELDS = ('title', 'premise', 'world', 'characters', 'conflict', 'masterOutline', 'ending', 'immutableRules')


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _hash(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value) is not None


def creative(snapshot):
    return any(snapshot.get(k) is True for k in ('creativeDraft', 'creativePlanDraft', 'creativeStageDraft'))

def derived_analysis(snapshot):
    return snapshot.get('analysisPurpose') == 'CREATION_CORE' and snapshot.get('type') in ('REFERENCE_REDUCE', 'REFERENCE_CORE_ELEMENTS')


def derived_sources(snapshot):
    """Secondary, already-reviewed summaries. Never raw source evidence."""
    parents = snapshot.get('children') if snapshot.get('type') == 'REFERENCE_REDUCE' else [snapshot.get('rootSummary')]
    _require(isinstance(parents, list) and 1 <= len(parents) <= 8, 'derived analysis needs one to eight complete reviewed summaries')
    result = []
    for parent in parents:
        _require(isinstance(parent, dict) and _text(parent.get('id')) and _text(parent.get('content')), 'invalid derived summary dependency')
        content = parent['content']
        digest = hashlib.sha256(json.dumps(content, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()
        result.append({'id':'derived:' + parent['id'], 'kind':'REVIEWED_SUMMARY', 'contentSha256':digest, 'content':content})
    _require(len({s['id'] for s in result}) == len(result), 'duplicate derived summary dependency')
    return result


def validate_input(snapshot):
    stage = snapshot.get('creationStage')
    task_type = snapshot.get('type')
    pinned = 'creationPipelineVersion' in snapshot
    if task_type not in TYPES and not pinned:
        # Existing unpinned snapshots remain readable; the backend creates only
        # pinned stages and rejects adopting legacy creation candidates.
        return
    _require(type(snapshot.get('creationPipelineVersion')) is int and snapshot['creationPipelineVersion'] == 1,
             'creation pipeline v1 is required')
    expected = STAGES.get(task_type, 'CHAPTER_DRAFT' if task_type == 'REFERENCE_NOVEL_GENERATE' else None)
    _require(stage == expected and expected is not None, 'creation stage differs from task type')
    _require(snapshot.get('mode') == 'CREATION', 'creation pipeline requires CREATION mode')
    _require(not snapshot.get('creativePlanDraft'), 'legacy creative plan draft cannot enter the versioned creation pipeline')
    analysis = snapshot.get('analysisVersion')
    root = snapshot.get('rootSummary')
    _require(isinstance(analysis, dict) and isinstance(root, dict), 'complete reference analysis is required')
    for key in ('id', 'referenceId', 'rootTaskId'):
        _require(_text(analysis.get(key)), 'analysisVersion.' + key + ' is required')
    for key in ('textSha256', 'manifestSha256', 'coverageHash'):
        _require(_hash(analysis.get(key)), 'analysisVersion.' + key + ' must be sha256')
    _require(analysis['referenceId'] == snapshot.get('referenceId'), 'analysis belongs to another reference')
    coverage = root.get('coverage')
    count = analysis.get('totalSegments')
    _require(type(count) is int and count > 0 and isinstance(coverage, list) and len(coverage) == count
             and all(_text(v) for v in coverage) and len(set(coverage)) == count, 'analysis must cover every segment exactly once')
    digest = hashlib.sha256(','.join(coverage).encode('utf-8')).hexdigest()
    _require(root.get('id') == analysis['rootTaskId'] and root.get('coverageHash') == analysis['coverageHash'] == digest,
             'analysis root or coverage dependency changed')
    _require(_text(root.get('content')), 'complete reference root summary is required')
    if stage == 'CORE_ELEMENTS':
        _require(not creative(snapshot), 'reference core elements cannot be fictional canon')
        _require(snapshot.get('analysisPurpose') == 'CREATION_CORE' and snapshot.get('analysisGeneration') == 'creation-core-v1',
                 'core elements must retain the derived reference-analysis policy')
        return
    _require(creative(snapshot), 'new story stages require creative policy')
    if stage in ('STORY_BLUEPRINT', 'CHAPTER_PLAN'):
        _require(snapshot.get('creativeStageDraft') is True, 'creative stage draft marker is required')
    core = _dependency(snapshot, 'coreElements', analysis['id'])
    validate_output('REFERENCE_CORE_ELEMENTS', core['content'])
    if stage == 'STORY_BLUEPRINT':
        _require(_text(snapshot.get('direction')), 'new story direction is required')
        return
    blueprint = _dependency(snapshot, 'storyBlueprint', analysis['id'])
    _require(blueprint.get('coreElementsVersionId') == core['id'], 'story blueprint uses a different core elements version')
    validate_output('REFERENCE_STORY_BLUEPRINT', blueprint['content'])
    if stage == 'CHAPTER_PLAN':
        return
    plan = _dependency(snapshot, 'chapterPlan', analysis['id'])
    _require(plan.get('coreElementsVersionId') == core['id'] and plan.get('storyBlueprintVersionId') == blueprint['id'],
             'chapter plan uses different story dependencies')
    validate_output('REFERENCE_CHAPTER_PLAN', plan['content'])
    _require(snapshot.get('creativeDraft') is True, 'chapter draft marker is required')
    if 'manualCandidateContent' in snapshot or 'manualCandidateVersionId' in snapshot:
        _require(_text(snapshot.get('manualCandidateContent')) and _text(snapshot.get('manualCandidateVersionId')),
                 'manual candidate content and version id are both required')
    _require('sourceText' not in snapshot and not snapshot.get('episode', {}).get('ranges')
             and not snapshot.get('qualitySources'), 'chapter generation must use its new canon, not a source excerpt')
    episode = snapshot.get('episode', {})
    number = episode.get('number')
    chapters = plan['content']['chapters']
    _require(type(number) is int and 1 <= number <= len(chapters), 'chapter is outside the pinned plan')
    chapter = chapters[number - 1]
    _require(episode.get('title') == chapter['title'] and episode.get('summary') == chapter['brief'],
             'selected chapter differs from the pinned chapter plan')


def _dependency(snapshot, key, analysis_id):
    value = snapshot.get(key)
    _require(isinstance(value, dict) and _text(value.get('id')) and isinstance(value.get('content'), dict), key + ' version is required')
    _require(value.get('analysisVersionId') == analysis_id, key + ' uses a different analysis version')
    return value


def validate_output(task_type, content):
    _require(isinstance(content, dict), 'creation stage content must be an object')
    if task_type == 'REFERENCE_CHAPTER_PLAN':
        _require(set(content) == {'chapters'} and isinstance(content['chapters'], list) and 1 <= len(content['chapters']) <= 100,
                 'chapter plan must contain 1 to 100 chapters')
        for chapter in content['chapters']:
            _require(isinstance(chapter, dict) and set(chapter) == {'title', 'brief'}, 'chapter plan needs exactly title and brief')
            for key, limit in (('title', 300), ('brief', 3000)):
                _require(_text(chapter[key]) and len(chapter[key].encode('utf-16-le')) // 2 <= limit, 'invalid chapter ' + key)
            _require('\n' not in chapter['title'] and '\r' not in chapter['title'], 'chapter title must be one line')
    else:
        fields = CORE_FIELDS if task_type == 'REFERENCE_CORE_ELEMENTS' else BLUEPRINT_FIELDS
        _require(set(content) == set(fields), 'creation stage fields differ from the contract')
        for key in fields:
            _require(_text(content[key]) and len(content[key].encode('utf-16-le')) // 2 <= (300 if key == 'title' else 12000), 'invalid creation field ' + key)
    _require(len(json.dumps(content, ensure_ascii=False, separators=(',', ':')).encode('utf-16-le')) // 2 <= 30000,
             'creation stage content exceeds 30000 UTF-16 code units')
    return content


def output_schema(task_type):
    string = {'type': 'string', 'minLength': 1, 'maxLength': 12000}
    if task_type == 'REFERENCE_CHAPTER_PLAN':
        fields = {'chapters': {'type': 'array', 'minItems': 1, 'maxItems': 100, 'items': {
            'type': 'object', 'properties': {'title': {'type': 'string', 'minLength': 1, 'maxLength': 300},
                                          'brief': {'type': 'string', 'minLength': 1, 'maxLength': 3000}},
            'required': ['title', 'brief'], 'additionalProperties': False}}}
    else:
        fields = {key: ({'type':'string','minLength':1,'maxLength':300} if key == 'title' else string)
                  for key in (CORE_FIELDS if task_type == 'REFERENCE_CORE_ELEMENTS' else BLUEPRINT_FIELDS)}
    return {'type': 'object', 'properties': fields, 'required': list(fields), 'additionalProperties': False}


def prompt_view(snapshot):
    """Keep large coverage proofs and reference story prose out of fiction input."""
    value = copy.deepcopy(snapshot)
    value.pop('manualCandidateContent', None)  # Candidate is supplied separately to review.
    if value.get('creationPipelineVersion') != 1:
        return value
    if isinstance(value.get('rootSummary'), dict):
        root = value['rootSummary']
        root['coverageCount'] = len(root.pop('coverage', []))
    if value.get('creationStage') != 'CORE_ELEMENTS':
        value.pop('rootSummary', None)
        value.pop('sourceText', None)
        value.pop('qualitySources', None)
        value.pop('primarySources', None)
        value.pop('retrievalContext', None)
        # Derived core elements have explicit inspiration scope. They do not
        # override the independently established world/characters/ending.
        value['referenceInspiration'] = value.pop('coreElements', None)
        if value.get('creationStage') == 'CHAPTER_DRAFT':
            value.pop('referenceInspiration', None)
            plan = value.get('chapterPlan', {})
            if isinstance(plan.get('content'), dict):
                plan['content'] = {'chapterIndex': [{'number': i + 1, 'title': c['title']}
                                                    for i, c in enumerate(plan['content']['chapters'])]}
    return value


# Shared by writing and review. Free-form plans are not parsed into facts.
TEMPORAL_PROJECTION = (
    '时态分层：storyBlueprint.world和immutableRules是世界规则约束；人物设定应保留，但其中有时间限定的状态或未来伤势不能覆盖当前事实。'
    'storyBlueprint.masterOutline、ending和creativeContext.relevantPlan中的相邻章brief是作者计划和未来安排，不是已经发生的事实。'
    '当前已发生的事实以已采用历史正文、creativeContext.stateMemory和本章实际动作判断；本章计划只有在正文中发生后才成为本章事实。'
    '未改变的状态从已采用历史继承，不要求正文重复；角色说法和计划不能代替实际动作。'
)

DIRECTIVES = {
    'REFERENCE_CORE_ELEMENTS': '根据已完整解析原著的分层全书总结提取核心元素。content是对象，恰含summary、themes、characters、world、conflicts、structure六个非空字符串。分析主题、人物动机与关系、世界规则、冲突和叙事结构。明确区分原文叙述事实、角色说法与分析推断；推断写明可能/推测，不把角色说辞升级为事实。此处不是新故事设定。',
    'REFERENCE_STORY_BLUEPRINT': '参考全书核心元素与direction设计独立的新故事设定和总纲。content是对象，恰含title、premise、world、characters、conflict、masterOutline、ending、immutableRules八个非空字符串。world明确世界规则及能力边界；characters写独立人物的目标、动机、弱点、关系；conflict明确主线矛盾；masterOutline给从开端至结局的因果总纲；ending固定最终结果；immutableRules列后续不得改变的约束。参考分析只是灵感，角色说法及分析推断不是新故事事实。全部八字段共同构成原创canon，禁止只改原著人物姓名。',
    'REFERENCE_CHAPTER_PLAN': '严格依据已固定storyBlueprint的新故事设定、总纲、终局和不可变约束制定连续章节计划。content是对象，恰含chapters数组，每章恰含title和brief。brief明确本章目标、因果推进、人物动机、关键行动、物品/位置/知情变化、结尾状态及与下一章的衔接。全计划必须通向固定ending；不得重做世界或人物设定，不得按原著片段续写。1至100章，整体按输出预算精炼。',
    'CHAPTER_DRAFT': '依据固定storyBlueprint原创canon、chapterPlan及当前episode写完整中文小说章节。content为纯小说正文字符串。遵守世界规则、角色动机/关系、冲突、终局及immutableRules。落实本章brief的关键行动与状态交接，衔接previousChapter和累计stateMemory。物品交接、回收、移动必须在叙述中清楚发生；人物谎言不能充当实际动作。勿输出JSON残片、分析过程或计划清单；章节结尾与下一章计划相容。',
}
