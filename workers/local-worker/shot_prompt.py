"""Offline storyboard prompt builder for the photoreal live-action baseline.

Six fixed segments, in this order (09-视觉风格设计.md §9.0):
  1. style sentence  2. era anchor  3. framing  4. per-object detail
  5. light and wind  6. negative list

Values are copied verbatim from the two source documents and are not paraphrased:
  09-视觉风格设计.md  §一 / §二 / §9.0 / §十一  (style, light, negatives)
  10-地域视觉设定.md  §二  each prefecture's 「生成关键词」 line (per-object detail)

This module only builds strings. It does not submit tasks, read config or touch
models, so it stays out of the task pipeline.
"""
from __future__ import annotations

# --- segment 1: style sentence -------------------------------------------------
# 09-视觉风格设计.md §一 (photoreal live action) + §二 (film grain, hard light,
# low saturation) + §五 (everything weathered), as fixed by the dispatch.
STYLE_SENTENCE = (
    'Photorealistic live-action film still, cinema camera, natural film grain, '
    'hard-edged key light, low saturation, everything weathered and dusty.'
)

# --- segment 2: era anchor ------------------------------------------------------
# 01-世界观.md model shapes are Tang/Song; "poor northern county village" is the
# baseline location the story opens in.
ERA_ANCHOR = 'Ancient China, Tang dynasty era, a poor northern county village in {region_en}.'

# Prefecture English names, mapped per dispatch §3.
REGION_EN = {
    '冀州': 'Ji Prefecture',
    '并州': 'Bing Prefecture',
    '幽州': 'You Prefecture',
    '青州': 'Qing Prefecture',
    '徐州': 'Xu Prefecture',
    '扬州': 'Yang Prefecture',
    '荆州': 'Jing Prefecture',
    '益州': 'Yi Prefecture',
    '凉州': 'Liang Prefecture',
    '京畿': 'the capital region',
}

# --- segment 4: per-object detail ----------------------------------------------
# Copied word by word from 10-地域视觉设定.md §二, one line per prefecture:
#   冀州 :37  并州 :47  幽州 :57  青州 :67  徐州 :77
#   扬州 :87  荆州 :97  益州 :107 凉州 :117 京畿 :127
# Every prefecture in the source has a 生成关键词 line, so nothing here is invented.
REGION_KEYWORDS = {
    '冀州': ('rammed earth walls', 'low grey tile roofs', 'river levee market street',
             'willow', 'muddy ground', 'dust haze'),
    '并州': ('stone fortress', 'thick walls', 'small windows', 'flat roof',
             'mountain pass', 'beacon tower', 'iron grey', 'snow', 'wind-blown banner'),
    '幽州': ('wooden stilt houses on mountain slope', 'deep eaves', 'thatch roof',
             'narrow stone-step street', 'misty valley', 'dense forest', 'moss'),
    '青州': ('stone houses with stones on roof', 'shell-lime white walls', 'salt pans',
             'fishing market at dawn', 'wet stone street', 'sea fog', 'seagulls'),
    '徐州': ('grey brick courtyard houses', 'carved gate towers', 'memorial archways',
             'straight street', 'orderly shops', 'plane trees'),
    '扬州': ('white walls black tiles', 'waterside houses',
             'wooden balconies over canal', 'arched stone bridge', 'boat market',
             'lantern reflection', 'humid haze'),
    '荆州': ('stilt houses over water', 'bamboo and thatch', 'reed marsh',
             'river docks', 'boats moored', 'humid green'),
    '益州': ('timber frame houses', 'deep overhanging eaves', 'grey tile',
             'teahouse with bamboo chairs', 'narrow alley', 'foggy basin', 'bamboo'),
    '凉州': ('rammed earth fortress', 'thick walls', 'flat roof with parapet',
             'desert oasis', 'camel caravan', 'dust haze',
             'snow mountains in distance'),
    '京畿': ('palace with double eaves and dougong', 'yellow glazed tiles',
             'vermilion columns', 'white marble terrace', 'walled ward',
             'stone lions'),
}

# --- segment 3: framing --------------------------------------------------------
# Chinese 景别 / 机位 tokens from the storyboard column, mapped to the English
# phrase that opens the framing segment. Longest token wins, so "大远景" is
# tested before "远景" and "特写" never steals "大特写".
SHOT_TYPE_MAP = (
    ('大远景', 'Extreme wide shot'),
    ('大特写', 'Extreme close-up'),
    ('远景', 'Wide shot'),
    ('全景', 'Full shot'),
    ('中近景', 'Medium close-up'),
    ('中景', 'Medium shot'),
    ('近景', 'Close shot'),
    ('特写', 'Close-up'),
    ('空镜', 'Empty shot'),
)

# 机位 / 运镜 tokens. 09-视觉风格设计.md §8.2 allows only static or very slow
# moves; everything else collapses onto the locked-off baseline.
CAMERA_MAP = (
    ('固定', 'locked-off static camera'),
    ('静止', 'locked-off static camera'),
    ('锁死', 'locked-off static camera'),
    ('手持', 'slight handheld camera'),
    ('跟拍', 'follow shot from behind'),
    ('缓推', 'slow push in'),
    ('缓拉', 'slow pull out'),
    ('推', 'slow push in'),
    ('拉', 'slow pull out'),
)

# Fallback when the column carries no recognised 机位 token.
DEFAULT_CAMERA = 'locked-off static camera'

# --- segment 5: light and wind -------------------------------------------------
DEFAULT_LIGHT = '侧逆 45° 硬光'
DEFAULT_WIND = '西北风'

# Chinese light descriptions -> the English clause emitted in segment 5.
# First matching key wins; keys are matched as substrings of ``light``.
LIGHT_MAP = (
    ('侧逆', 'Hard 45-degree back-side key light'),
    ('逆', 'Hard 45-degree back light'),
    ('侧', 'Hard 45-degree side key light'),
    ('顶', 'Hard overhead key light'),
    ('正', 'Hard frontal key light'),
    ('平', 'Flat overcast light'),
)

WIND_MAP = (
    ('西北', 'wind from the northwest'),
    ('东北', 'wind from the northeast'),
    ('西南', 'wind from the southwest'),
    ('东南', 'wind from the southeast'),
    ('北', 'wind from the north'),
    ('南', 'wind from the south'),
    ('东', 'wind from the east'),
    ('西', 'wind from the west'),
    ('无风', 'no wind'),
)

# --- segment 6: negatives ------------------------------------------------------
# 09-视觉风格设计.md §十一, fixed list as given by the dispatch. Only style- and
# era-bound items live here; scene-dependent ones (sunlight / warm colors /
# clean snow / people) belong to the shot and arrive through ``extra_avoid``,
# per §9.0 「镜头专属排除项，只作收尾，不承担主责」. 52 shots, 45 of them carry
# 江砚 / 老周婆 / 管事 / 孝子, so a blanket 'people' would forbid the subject.
BASE_AVOID = (
    'modern buildings', 'concrete', 'glass windows', 'electric wires',
    'utility poles', 'street lamps', 'asphalt', 'vehicles', 'plastic',
    'glowing magic effects', 'floating cloth', 'illustration', 'anime',
    'painting', '3d render', 'cgi', 'cartoon',
)

STYLE_CHOICES = ('photoreal',)


def _region_keywords(region):
    """Return the keyword tuple for ``region``; unknown regions raise ValueError."""
    try:
        return REGION_KEYWORDS[region]
    except KeyError:
        raise ValueError(
            'unknown region %r; expected one of %s' % (region, ', '.join(REGION_EN))
        ) from None


def _shot_phrase(shot_type):
    """Pick the English 景别 phrase out of the Chinese storyboard text."""
    for token, phrase in SHOT_TYPE_MAP:
        if token in shot_type:
            return phrase
    # No recognised 景别 token: fall back to a neutral mid shot rather than
    # emitting Chinese into an English prompt.
    return 'Medium shot'


def _camera_phrase(shot_type):
    """Pick the camera clause out of the Chinese 机位 text."""
    for token, phrase in CAMERA_MAP:
        if token in shot_type:
            return phrase
    return DEFAULT_CAMERA


def _light_phrase(light):
    for token, phrase in LIGHT_MAP:
        if token in light:
            return phrase
    return LIGHT_MAP[0][1]


def _wind_phrase(wind):
    for token, phrase in WIND_MAP:
        if token in wind:
            return phrase
    return WIND_MAP[0][1]


def _avoid_list(extra_avoid):
    """Fixed negatives plus this shot's own, de-duplicated, order preserved."""
    seen = set()
    ordered = []
    for item in tuple(BASE_AVOID) + tuple(extra_avoid):
        token = str(item).strip().lower()
        if not token or token in seen:
            continue
        seen.add(token)
        ordered.append(str(item).strip())
    return ordered


def _orientation(aspect):
    try:
        w, h = (float(x) for x in str(aspect).split(':'))
    except Exception:
        raise ValueError('invalid aspect %r' % (aspect,))
    return 'horizontal' if w >= h else 'vertical'


def build(*, region, shot_type, visual, light=None, wind=None,
          aspect='16:9', fps=24, extra_avoid=(), style='photoreal'):
    """Build the six-segment prompt for one storyboard shot.

    ``visual`` is the Chinese 画面 column. It is accepted for manual cross-check
    only and is deliberately **not** copied into the prompt: segment 4 is
    expanded from that prefecture's keyword line instead, so the model does not
    drift into a modern village.
    """
    if style not in STYLE_CHOICES:
        raise ValueError(
            'unsupported style %r; only %s is implemented'
            % (style, ', '.join(STYLE_CHOICES))
        )
    keywords = _region_keywords(region)

    segments = [
        # 1. style sentence
        STYLE_SENTENCE,
        # 2. era anchor
        ERA_ANCHOR.format(region_en=REGION_EN[region]),
        # 3. framing: 景别, 机位, 画幅, 帧率
        '%s, %s, %s %s, %d fps.' % (
            _shot_phrase(shot_type), _camera_phrase(shot_type),
            _orientation(aspect), aspect, fps),
        # 4. per-object detail
        ', '.join(keywords) + '.',
        # 5. light and wind
        '%s, %s.' % (
            _light_phrase(light if light is not None else DEFAULT_LIGHT),
            _wind_phrase(wind if wind is not None else DEFAULT_WIND)),
        # 6. negatives
        'No text, no watermark. Avoid: %s.' % ', '.join(_avoid_list(extra_avoid)),
    ]
    return ' '.join(segments)
