"""Bounded review requests with complete, ordered candidate coverage.

Batching changes neither the candidate nor the final review contract. No text,
claims, state transitions, or context dependencies are silently truncated.
"""
import re


def output_estimate(unit_count, creative):
    # Conservative planning estimate, not a tokenizer claim. Faithful review
    # leaves room for two assertions per unit; the transport still rejects any
    # actual token-limit finish. State extraction has a separate fixed reserve.
    return 640 + unit_count * (54 if creative else 210)


def partition(units, creative, num_predict, fits):
    if not units:
        raise ValueError('candidate has no reviewable units')
    if output_estimate(1, creative) > num_predict:
        raise ValueError('review output budget cannot hold one candidate unit')
    batches, current = [], {}
    for path, text in units.items():
        proposed = dict(current, **{path: text})
        if (output_estimate(len(proposed), creative) > num_predict or len(proposed) > (24 if creative else 12)
                or not fits(proposed)):
            if not current:
                raise ValueError('one review unit and fixed context exceed the review budget')
            batches.append(current)
            current = {path: text}
            if not fits(current):
                raise ValueError('one review unit and fixed context exceed the review budget')
        else:
            current = proposed
    if current:
        batches.append(current)
    if [p for b in batches for p in b] != list(units):
        raise ValueError('review batching omitted or duplicated candidate units')
    return batches


def neighboring_units(units, batch, count=2):
    """Read-only boundary context; never counted as reviewed target paths."""
    paths = list(units)
    first = paths.index(next(iter(batch)))
    last = first + len(batch)
    return {'before': {p: units[p] for p in paths[max(0, first-count):first]},
            'after': {p: units[p] for p in paths[last:last+count]}}


def surface_problems(fields):
    """Catch broken model serialization/quotation, not literary style."""
    issues = []
    pairs = {'“': '”', '‘': '’', '「': '」', '『': '』'}
    closing = set(pairs.values())
    for path, text in fields.items():
        if re.search(r'"(?:edits|replacement|content|path)"\s*:', text) or '```json' in text:
            issues.append({'field': path, 'reason': 'novel text contains model JSON or edit protocol fragments'})
        stack = []
        for offset, char in enumerate(text):
            if char in pairs:
                stack.append((pairs[char], offset))
            elif char in closing:
                if not stack or stack[-1][0] != char:
                    issues.append({'field': path, 'offset': offset, 'reason': 'unmatched closing quotation mark'})
                    break
                stack.pop()
        if stack:
            issues.append({'field': path, 'offset': stack[-1][1], 'reason': 'unclosed quotation mark'})
    return issues


def preserve_quote_edges(original, replacement):
    """A sentence unit may end inside dialogue; preserve its quote balance.

    The existing cross-language unit protocol is kept unchanged. Reject a
    localized edit that adds/removes boundary quotes instead of repairing the
    whole quoted passage. A later complete-candidate check catches nesting.
    """
    for left, right in (('“', '”'), ('‘', '’'), ('「', '」'), ('『', '』')):
        if original.count(left) - original.count(right) != replacement.count(left) - replacement.count(right):
            raise ValueError('localized repair changes quotation boundaries; revise the same unit without dropping its quotes')
