"""Versioned, bounded video beat and episode planning contracts."""
import json


def _require(value, message):
    if not value:
        raise ValueError(message)


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def validate_input(task_type, snapshot):
    key = 'videoUnits' if task_type == 'REFERENCE_VIDEO_BEATS' else 'videoBeats'
    units = snapshot.get(key)
    _require(isinstance(units, list) and 1 <= len(units) <= 20, key + ' needs 1 to 20 items')
    ids = []
    for unit in units:
        _require(isinstance(unit, dict) and _text(unit.get('unitId')), 'invalid video unit ID')
        ids.append(unit['unitId'])
        if task_type == 'REFERENCE_VIDEO_BEATS':
            start, end, text = unit.get('start'), unit.get('end'), unit.get('text')
            _require(_text(unit.get('referenceId')) and isinstance(text, str) and bool(text), 'invalid video source')
            _require(type(start) is int and type(end) is int and start >= 0 and end > start and end - start == len(text), 'video source codepoint range mismatch')
        else:
            _require(_text(unit.get('summary')), 'video beat summary is required')
    _require(len(ids) == len(set(ids)), 'duplicate video unit ID')
    if task_type == 'REFERENCE_VIDEO_PLAN':
        seconds, count = snapshot.get('targetSeconds'), snapshot.get('targetEpisodes')
        _require(seconds is None or type(seconds) is int and 30 <= seconds <= 1800, 'invalid targetSeconds')
        _require(count is None or type(count) is int and count > 0, 'invalid targetEpisodes')


def validate_output(task_type, snapshot, value):
    _require(isinstance(value, dict) and set(value) == {'content'} and isinstance(value['content'], dict), 'invalid video content envelope')
    content = value['content']
    if task_type == 'REFERENCE_VIDEO_BEATS':
        beats = content.get('beats')
        _require(set(content) == {'beats'} and isinstance(beats, list), 'invalid video beats')
        ids = [u['unitId'] for u in snapshot['videoUnits']]
        _require(len(beats) == len(ids), 'video beats must cover every unit')
        for item, unit_id in zip(beats, ids):
            _require(isinstance(item, dict) and set(item) == {'unitId', 'summary'} and item['unitId'] == unit_id and _text(item['summary']), 'video beat must match its ordered source unit')
    else:
        episodes = content.get('episodes')
        _require(set(content) == {'episodes'} and isinstance(episodes, list) and 1 <= len(episodes) <= len(snapshot['videoBeats']), 'invalid video episodes')
        ids = [u['unitId'] for u in snapshot['videoBeats']]
        previous = -1
        for item in episodes:
            _require(isinstance(item, dict) and set(item) == {'endUnitId', 'title', 'summary'} and _text(item['title']) and _text(item['summary']), 'invalid video episode')
            _require(item['endUnitId'] in ids, 'unknown episode end unit')
            index = ids.index(item['endUnitId'])
            _require(index > previous, 'episode boundaries must increase')
            previous = index
        _require(previous == len(ids) - 1, 'episode boundaries must cover final beat')
    return content


def _object(fields):
    return {'type': 'object', 'properties': fields, 'required': list(fields), 'additionalProperties': False}


def schema(task_type):
    text = {'type': 'string', 'minLength': 1}
    if task_type == 'REFERENCE_VIDEO_BEATS':
        item = _object({'unitId': text, 'summary': text})
        return _object({'content': _object({'beats': {'type': 'array', 'minItems': 1, 'maxItems': 20, 'items': item}})})
    item = _object({'endUnitId': text, 'title': text, 'summary': text})
    return _object({'content': _object({'episodes': {'type': 'array', 'minItems': 1, 'maxItems': 20, 'items': item}})})


def prompt(task_type, snapshot):
    if task_type == 'REFERENCE_VIDEO_BEATS':
        instructions = ('逐一阅读每个单元，按输入顺序为每个unitId恰好输出一个剧情节拍概要，保留主要动作、冲突、转折及因果；'
                        '不得把角色声称或猜测当作客观事实，不编造。只输出JSON：{"content":{"beats":[{"unitId":"原ID","summary":"概要"}]}}。')
        data = {'videoUnits': snapshot['videoUnits']}
    else:
        instructions = ('按输入节拍顺序规划短剧分集，在动作、冲突、转折及悬念处选择边界，每集以输入中一个endUnitId结束；'
                        '边界严格递增，末集必须覆盖最后单元，允许一章多集或跨章合并。目标时长及集数只是偏好，不保证成片时长；'
                        '不得发明事实或把未来计划写成已发生。只输出JSON：{"content":{"episodes":[{"endUnitId":"原ID","title":"标题","summary":"剧情"}]}}。')
        data = {'videoBeats': snapshot['videoBeats'], 'targetSeconds': snapshot.get('targetSeconds') or 120,
                'targetEpisodes': snapshot.get('targetEpisodes')}
    return instructions + '\n输入：' + json.dumps(data, ensure_ascii=False, separators=(',', ':'))

def validate_prior_state(snapshot):
    continuity = snapshot.get('scriptContinuity', {})
    _require(isinstance(continuity, dict), 'invalid script continuity')
    prior = continuity.get('stateMemory', [])
    _require(isinstance(prior, list) and len(prior) <= 100, 'invalid bounded script state memory')
    seen = set()
    for state in prior:
        _require(isinstance(state, dict) and all(_text(state.get(k)) for k in ('entity', 'attribute', 'after', 'sourceVersionId')), 'script state needs adopted version provenance')
        _require(state['attribute'] in STATE_ATTRIBUTES, 'invalid script state attribute')
        key = state['entity'], state['attribute']
        _require(key not in seen, 'duplicate prior script state')
        seen.add(key)
    return prior


STATE_ATTRIBUTES = ('location', 'possession', 'knowledge', 'openConflict', 'time', 'condition', 'amount', 'quantity')


def state_schema():
    text = {'type': 'string'}
    state = _object({k: text for k in ('entity', 'attribute', 'before', 'after', 'unitId', 'causeUnitId')})
    return _object({'states': {'type': 'array', 'maxItems': 100, 'items': state}})


def state_prompt(units, prior):
    return ('独立复核已生成剧本的实际状态变化，不依赖计划推测已经发生的事。仅记录正文实际动作或已明确发生的知情、时间与状态变化；'
            '角色说法、承诺或计划本身不能证明物品交付、金额变化或其他客观事实。没有变化时输出空数组，未提及状态沿用前值。'
            '逐条给entity、attribute、before、after、unitId、causeUnitId；attribute只能为location、possession、knowledge、openConflict、time、condition、amount、quantity。'
            'unitId指向当前剧本完整单元；变化的因果必须明确，causeUnitId指向不晚于unitId的单元；未有前值时before为UNKNOWN。'
            '已知前值必须逐字等于已采用状态或本次前一变化after。不得从未来计划或小说来源中推断剧本已发生的事实。'
            '只输出JSON对象 {"states":[]}。\n已采用状态：' + json.dumps(prior, ensure_ascii=False, separators=(',', ':')) +
            '\n本集正文单元：' + json.dumps(units, ensure_ascii=False, separators=(',', ':')))


def validate_state_review(value, units, prior):
    import re
    _require(isinstance(value, dict) and set(value) == {'states'} and isinstance(value['states'], list) and len(value['states']) <= 100, 'invalid script state review')
    memory = {(s['entity'], s['attribute']): dict(s) for s in prior}
    positions = {key: i for i, key in enumerate(units)}
    last = -1
    for state in value['states']:
        fields = ('entity', 'attribute', 'before', 'after', 'unitId', 'causeUnitId')
        _require(isinstance(state, dict) and set(state) == set(fields) and all(_text(state.get(k)) for k in fields), 'invalid script state transition')
        _require(state['attribute'] in STATE_ATTRIBUTES, 'invalid script state attribute')
        unit, cause = state['unitId'], state['causeUnitId']
        _require(unit in positions and cause in positions and positions[cause] <= positions[unit] and positions[unit] >= last, 'invalid script state citation order')
        last = positions[unit]
        key = state['entity'], state['attribute']
        _require(state['before'] == (memory[key]['after'] if key in memory else 'UNKNOWN'), 'script state chain mismatch')
        _require(state['before'] != state['after'], 'unchanged state is not a transition')
        if state['attribute'] in ('location', 'possession', 'amount', 'quantity'):
            _require(not re.search(r'[“”‘’「」『』"\u0027:：]|声称|宣称|说道|表示|回应|告诉|回答|喊道|问道', units[unit]), 'objective state cannot be established by dialogue')
        memory[key] = {'entity': state['entity'], 'attribute': state['attribute'], 'after': state['after'], 'sourceUnitId': unit}
    return list(memory.values())


def fitting_prefix(task_type, snapshot, budget, num_ctx, num_predict, schema_bytes):
    """Largest ordered prefix whose exact prompt satisfies worker budget."""
    key = 'videoUnits' if task_type == 'REFERENCE_VIDEO_BEATS' else 'videoBeats'
    units = snapshot[key]
    count = 0
    for n in range(1, len(units) + 1):
        candidate = dict(snapshot, **{key: units[:n]})
        current = prompt(task_type, candidate)
        if len(current) > budget + 4500 or len(current.encode('utf-8')) + schema_bytes + num_predict + 1024 > num_ctx:
            break
        count = n
    return count
