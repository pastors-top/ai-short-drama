import json
import hashlib
import re
import urllib.parse
import urllib.request
import uuid


class GenerationError(Exception):
    def __init__(self, message, evidence=None):
        super().__init__(message)
        self.evidence = evidence or {}


def _text(value, name, maximum=20000):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise GenerationError(f'{name} must be nonblank text of at most {maximum} characters')
    return value


def _uuid(value, name):
    try:
        parsed = str(uuid.UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise GenerationError(f'{name} must be a UUID')
    if parsed != value:
        raise GenerationError(f'{name} must be a canonical UUID')
    return value


def _version(value, name):
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise GenerationError(f'{name} must be a positive integer')
    return value


def _array(value, name, maximum):
    if not isinstance(value, list) or not 1 <= len(value) <= maximum:
        raise GenerationError(f'{name} must contain 1 to {maximum} items')
    return value


def _object(value, keys, name):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise GenerationError(f'{name} has missing or unknown fields')
    return value


def snapshot_sha256(snapshot):
    canonical = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


def validate_input(params):
    _object(params, ['project_id', 'novel_id', 'snapshot_sha256', 'chapters', 'characters'], 'parameters')
    _uuid(params['project_id'], 'project_id'); _uuid(params['novel_id'], 'novel_id')
    digest = params['snapshot_sha256']
    if not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest):
        raise GenerationError('snapshot_sha256 must be a lowercase SHA-256 digest')
    snapshot = {key: value for key, value in params.items() if key != 'snapshot_sha256'}
    if snapshot_sha256(snapshot) != digest:
        raise GenerationError('snapshot digest mismatch')
    ids = set()
    for chapter in _array(params['chapters'], 'chapters', 20):
        _object(chapter, ['id', 'version', 'title', 'content'], 'chapter')
        cid = _uuid(chapter['id'], 'chapter.id')
        if cid in ids: raise GenerationError('duplicate chapter id')
        ids.add(cid); _version(chapter['version'], 'chapter.version')
        _text(chapter['title'], 'chapter.title', 500); _text(chapter['content'], 'chapter.content', 20000)
    if sum(len(c['content']) for c in params['chapters']) > 30000:
        raise GenerationError('total chapter content exceeds 30000 characters')
    if not isinstance(params['characters'], list) or len(params['characters']) > 100:
        raise GenerationError('characters must be an array of at most 100 items')
    ids = set()
    for character in params['characters']:
        _object(character, ['id', 'name'], 'character')
        cid = _uuid(character['id'], 'character.id')
        if cid in ids: raise GenerationError('duplicate character id')
        ids.add(cid); _text(character['name'], 'character.name', 200)
    return params


def validate_script(value, params):
    _object(value, ['title', 'episodes'], 'script')
    _text(value['title'], 'script.title', 500)
    sources = {c['id']: c['content'] for c in params['chapters']}
    characters = {c['id'] for c in params['characters']}
    for episode in _array(value['episodes'], 'episodes', 20):
        _object(episode, ['title', 'scenes'], 'episode'); _text(episode['title'], 'episode.title', 500)
        for scene in _array(episode['scenes'], 'scenes', 50):
            _object(scene, ['title', 'content', 'chapter_id', 'source_quote', 'dialogues', 'shots'], 'scene')
            _text(scene['title'], 'scene.title', 500); _text(scene['content'], 'scene.content', 10000)
            chapter_id = _uuid(scene['chapter_id'], 'scene.chapter_id')
            quote = _text(scene['source_quote'], 'scene.source_quote', 2000)
            if chapter_id not in sources or quote not in sources[chapter_id]:
                raise GenerationError('scene source_quote must exactly occur in referenced input chapter')
            if not isinstance(scene['dialogues'], list) or len(scene['dialogues']) > 100:
                raise GenerationError('dialogues must be an array of at most 100 items')
            for dialogue in scene['dialogues']:
                _object(dialogue, ['character_id', 'line'], 'dialogue')
                cid = _uuid(dialogue['character_id'], 'dialogue.character_id')
                if cid not in characters: raise GenerationError('dialogue character is not in input snapshot')
                _text(dialogue['line'], 'dialogue.line', 5000)
            for shot in _array(scene['shots'], 'shots', 100):
                _object(shot, ['shot_type', 'camera', 'action', 'duration_ms'], 'shot')
                for field in ('shot_type', 'camera', 'action'): _text(shot[field], 'shot.' + field, 5000)
                if isinstance(shot['duration_ms'], bool) or not isinstance(shot['duration_ms'], int) or not 100 <= shot['duration_ms'] <= 120000:
                    raise GenerationError('shot.duration_ms must be an integer from 100 to 120000')
    return value


def generate(params, config):
    """Return a review-only generation record; caller persists success or GenerationError.evidence."""
    validate_input(params)
    _object(config, ['ollama_url', 'model', 'timeout'], 'config')
    parsed = urllib.parse.urlsplit(config['ollama_url'])
    try: port = parsed.port
    except ValueError: raise GenerationError('invalid Ollama URL port')
    if (parsed.scheme != 'http' or parsed.hostname not in ('127.0.0.1', 'localhost', '::1')
            or parsed.username or parsed.password or parsed.path not in ('', '/') or parsed.query or parsed.fragment):
        raise GenerationError('Ollama URL must be an HTTP loopback origin')
    model = _text(config['model'], 'model', 200)
    if not re.fullmatch(r'[A-Za-z0-9_.:-]+', model): raise GenerationError('invalid model name')
    timeout = config['timeout']
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 1 <= timeout <= 600:
        raise GenerationError('timeout must be between 1 and 600 seconds')
    prompt = ('你是中文短剧编剧。根据输入小说章节创作剧本，只输出 JSON，不得输出 Markdown。'
              '根对象字段 title、episodes；每集字段 title、scenes；每场字段 title、content、chapter_id、source_quote、dialogues、shots。'
              'chapter_id 必须逐字复制输入章节的 id 字符串，不可使用数字；source_quote 必须逐字复制对应章节原文中的连续片段，不要改写、翻译或更换引号和标点；优先选择不带引号的短句；dialogues 每项字段 character_id、line，角色 ID 只能逐字复制输入角色的 id；'
              'episodes、每集 scenes、每场 shots 都必须非空；shots 每项字段 shot_type、camera、action、duration_ms（100 到 120000 的整数）。所有正文使用中文。\n输入快照：\n'
              + json.dumps(params, ensure_ascii=False, separators=(',', ':')))
    evidence = {'status': 'pending_review', 'input_snapshot': params, 'model': model, 'prompt': prompt, 'raw_response': None, 'validated_script': None}
    request = urllib.request.Request(config['ollama_url'].rstrip('/') + '/api/generate',
        json.dumps({'model': model, 'prompt': prompt, 'stream': False, 'format': 'json', 'think': False}, ensure_ascii=False).encode('utf-8'),
        {'Content-Type': 'application/json'}, method='POST')
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl): return None
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect()).open(request, timeout=timeout) as response:
            data = response.read(2 * 1024 * 1024 + 1)
        if len(data) > 2 * 1024 * 1024: raise GenerationError('model response exceeds size limit')
        response_obj = json.loads(data)
        raw = response_obj['response']
        if not isinstance(raw, str): raise GenerationError('model response must be text')
        evidence['raw_response'] = raw
        value = json.loads(raw)
        evidence['validated_script'] = validate_script(value, params)
        return evidence
    except Exception as exc:
        evidence['status'] = 'failed'
        evidence['error'] = str(exc)[:1000]
        raise GenerationError('script generation failed: ' + str(exc)[:1000], evidence) from exc



