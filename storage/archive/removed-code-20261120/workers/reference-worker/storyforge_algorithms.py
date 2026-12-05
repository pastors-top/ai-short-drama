"""Bounded repair guards and conservative fact keys.

The fact-key idea is adapted from StoryForge's MIT-licensed
packages/engine/src/kernel/factLedger.ts (commit 84747e649a2c094fffe7c207994b88328cd30c19).
Keys are only for display, search and conflict hints: equality proves neither
entity identity nor semantic equivalence and must never trigger an overwrite.
"""

import hashlib
import json
import re
from collections import namedtuple


class RepairContractError(ValueError):
    """A proposed repair no longer matches the frozen candidate and scope."""


class RepairContract(namedtuple('RepairContractBase', 'content_sha256 unit_hashes')):
    """Immutable, program-created repair scope; not an authentication token."""
    __slots__ = ()


def _digest(value):
    # Match generator._json, including hashing JSON strings with their quotes.
    try:
        encoded = json.dumps(value, ensure_ascii=False, sort_keys=True,
                             separators=(',', ':'), allow_nan=False).encode('utf-8')
    except (TypeError, ValueError, UnicodeError) as exc:
        raise RepairContractError('candidate cannot be canonically encoded') from exc
    return hashlib.sha256(encoded).hexdigest()


def _check_units(units):
    if not isinstance(units, dict) or any(not isinstance(k, str) or not k or
                                          not isinstance(v, str) for k, v in units.items()):
        raise RepairContractError('units must map non-empty paths to text')


def freeze_repair_contract(content, units, allowed_paths=None):
    """Freeze a candidate and trusted program-derived units, optionally a subset.

    Call with generator._units(content), never unit hashes supplied by a model.
    Omit allowed_paths to permit all units. A specified scope must be nonempty,
    unique and known; the returned tuple and all its members are immutable.
    """
    _check_units(units)
    if allowed_paths is None:
        paths = list(units)
    else:
        if not isinstance(allowed_paths, (list, tuple)):
            raise RepairContractError('allowed paths must be a list or tuple')
        paths = list(allowed_paths)
    if (not paths or any(not isinstance(p, str) or p not in units for p in paths)
            or len(set(paths)) != len(paths)):
        raise RepairContractError('allowed paths must be nonempty, unique and known')
    return RepairContract(_digest(content), tuple((p, _digest(units[p])) for p in paths))


def validate_repair_contract(contract, content, units, value):
    """Validate before generator._apply_edits(content, value); return None.

    Recompute units from the *current* candidate with the same trusted splitter.
    The contract covers structural integrity only, not the edit's meaning.
    """
    if not isinstance(contract, RepairContract):
        raise RepairContractError('invalid repair contract')
    if _digest(content) != contract.content_sha256:
        raise RepairContractError('candidate content drift')
    _check_units(units)
    allowed = dict(contract.unit_hashes)
    if any(p not in units or _digest(units[p]) != digest for p, digest in contract.unit_hashes):
        raise RepairContractError('candidate unit drift')
    if (not isinstance(value, dict) or set(value) != {'edits'} or
            not isinstance(value['edits'], list) or not 1 <= len(value['edits']) <= 12):
        raise RepairContractError('localized repair requires one to twelve unit edits')
    seen = set()
    for edit in value['edits']:
        if (not isinstance(edit, dict) or set(edit) != {'path', 'replacement'} or
                not isinstance(edit['path'], str) or edit['path'] not in allowed or
                edit['path'] in seen or not isinstance(edit['replacement'], str) or
                len(edit['replacement']) > 1200):
            raise RepairContractError('invalid or unauthorized localized repair unit')
        seen.add(edit['path'])


_CN_DIGITS = {'零': 0, '〇': 0, '一': 1, '二': 2, '两': 2, '三': 3,
              '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9}
_CN_UNITS = {'十': 10, '百': 100, '千': 1000}
_CN_RUN = re.compile('[零〇一二两三四五六七八九十百千]+')
_SKIPPED = frozenset('，。、；：！？“”‘’「」『』《》（）()[]【】,.;:!?"\'·…—-')


def _chinese_number(match):
    run = match.group()
    # Consecutive digits (e.g. 二〇二六) are identifiers/year notation, not sums.
    if len(run) == 1 and run in _CN_DIGITS:
        return str(_CN_DIGITS[run])
    total, digit, previous_unit, zero = 0, None, 10000, False
    for index, char in enumerate(run):
        if char in _CN_DIGITS:
            value = _CN_DIGITS[char]
            if value == 0:
                if digit is not None or zero or index == 0 or index == len(run) - 1:
                    return run
                zero = True
            elif digit is not None:
                return run
            else:
                digit = value
        else:
            unit = _CN_UNITS[char]
            if unit >= previous_unit or (digit is None and not (index == 0 and unit == 10)):
                return run
            if zero and previous_unit <= unit * 10:
                return run
            total += (digit if digit is not None else 1) * unit
            digit, previous_unit, zero = None, unit, False
    if digit is not None:
        # 一百五 is ambiguous in colloquial usage; do not assume 105 or 150.
        if previous_unit > 10 and previous_unit < 10000 and not zero:
            return run
        total += digit
    return str(total)


def fact_key(value):
    """Return a conservative comparison hint, never an identity or merge key."""
    if not isinstance(value, str):
        raise TypeError('fact value must be text')
    chars = [chr(ord(c) - 0xfee0) if 0xff01 <= ord(c) <= 0xff5e else c for c in value]

    def numeric(c):
        return c is not None and (('0' <= c <= '9') or c in _CN_DIGITS or c in _CN_UNITS)

    folded = []
    for i, char in enumerate(chars):
        before = chars[i - 1] if i else None
        after = chars[i + 1] if i + 1 < len(chars) else None
        numeric_punctuation = ((char == '.' and numeric(before) and numeric(after)) or
                               (char == '-' and numeric(after)))
        if numeric_punctuation or (not char.isspace() and char not in _SKIPPED):
            folded.append(char)
    return _CN_RUN.sub(_chinese_number, ''.join(folded)).lower()
