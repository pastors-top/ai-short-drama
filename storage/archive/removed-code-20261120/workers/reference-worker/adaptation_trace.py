"""Deterministic provenance for one reviewed candidate, never a book fact ledger.

The trace is produced after review. It is neither writer context nor an additional
model verdict. Coordinates identify raw source excerpts; assertion/state indexes
refer to the existing review, and creative assertions remain candidate fiction.

Hash v1 canonicalizes JSON with Unicode-code-point key order, UTF-8 strings, and
exact binary64 decimal values (integral values and negative zero normalize).
This is deliberately separate from the existing task/review proof hashes.
"""
import hashlib
import json
import math
from decimal import Decimal


HASH_ALGORITHM = 'sha256-canonical-json-exact-numbers-v1'


def canonical(value):
    if value is None:
        return 'null'
    if type(value) is bool:
        return 'true' if value else 'false'
    if type(value) is int:
        return str(value)
    if type(value) is float:
        if not math.isfinite(value):
            raise ValueError('non-finite trace dependency')
        if value == 0:
            return '0'
        return format(Decimal.from_float(value), 'f').rstrip('0').rstrip('.') if not value.is_integer() else str(int(value))
    if isinstance(value, str):
        # Reject lone UTF-16 surrogates rather than hashing replacement characters.
        value.encode('utf-8')
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return '[' + ','.join(canonical(item) for item in value) + ']'
    if isinstance(value, dict) and all(isinstance(key, str) for key in value):
        return '{' + ','.join(canonical(key) + ':' + canonical(value[key]) for key in sorted(value)) + '}'
    raise ValueError('non-JSON trace dependency')


def digest(value):
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()


def text_digest(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _hash(value):
    return isinstance(value, str) and len(value) == 64 and all(c in '0123456789abcdef' for c in value)


def build(snapshot, content, quality, units):
    """Derive a compact trace from the accepted review; do not infer any edge."""
    _require(type(snapshot.get('adaptationTraceVersion')) is int and snapshot['adaptationTraceVersion'] == 1,
             'adaptation trace v1 is not pinned')
    creative = bool(snapshot.get('creativeDraft') or snapshot.get('creativePlanDraft') or snapshot.get('creativeStageDraft'))
    derived = snapshot.get('analysisPurpose') == 'CREATION_CORE' and snapshot.get('type') in ('REFERENCE_REDUCE', 'REFERENCE_CORE_ELEMENTS')
    _require(quality.get('policy') == ('DERIVED_ANALYSIS' if derived else 'CREATIVE' if creative else 'FAITHFUL'), 'trace policy differs from task')
    review, proof, evidence = quality.get('review'), quality.get('reviewProof'), quality.get('evidence')
    _require(isinstance(review, dict) and isinstance(proof, dict) and isinstance(evidence, list), 'missing reviewed trace inputs')
    _require(review.get('checks') == dict.fromkeys(('facts', 'attribution', 'continuity', 'plan'), 'PASS')
             and review.get('findings') == [], 'trace needs a passed candidate review')
    _require(proof.get('status') == 'PASSED' and proof.get('distinctDigests') is True
             and _hash(proof.get('snapshotSha256')) and _hash(quality.get('contentSha256'))
             and proof.get('contentSha256') == quality['contentSha256'], 'trace needs bound independent review proof')
    policy = snapshot.get('reviewPolicy', {})
    _require(proof.get('generator') == policy.get('generator') and proof.get('reviewer') == policy.get('reviewer'),
             'trace review identity differs from pinned policy')
    claims, states = review.get('claims'), review.get('states')
    _require(isinstance(claims, list) and isinstance(states, list) and isinstance(units, dict), 'invalid reviewed trace records')

    sources, evidence_ids, secondary = [], set(), []
    if derived:
        parents = snapshot.get('children') if snapshot.get('type') == 'REFERENCE_REDUCE' else [snapshot.get('rootSummary')]
        _require(isinstance(parents, list) and bool(parents) and not evidence and not states and quality.get('stateMemory') == [],
                 'derived trace cannot contain original facts or story state')
        expected = []
        for parent in parents:
            _require(isinstance(parent, dict) and isinstance(parent.get('id'), str) and isinstance(parent.get('content'), str),
                     'missing derived summary dependency')
            encoded = json.dumps(parent['content'], ensure_ascii=False, separators=(',', ':')).encode('utf-8')
            expected.append({'id':'derived:' + parent['id'], 'kind':'REVIEWED_SUMMARY',
                             'contentSha256':hashlib.sha256(encoded).hexdigest(), 'content':parent['content']})
        _require(quality.get('derivedSources') == expected, 'derived summary dependencies changed')
        secondary = [{key: item[key] for key in ('id','kind','contentSha256')} for item in expected]
        evidence_ids = {item['id'] for item in secondary}
    for item in evidence:
        _require(isinstance(item, dict) and isinstance(item.get('id'), str) and item['id'] not in evidence_ids,
                 'invalid trace evidence identity')
        evidence_ids.add(item['id'])
        quote, start, end = item.get('quote'), item.get('start'), item.get('end')
        _require(isinstance(quote, str) and type(start) is int and type(end) is int and start >= 0
                 and end == start + len(quote) and isinstance(item.get('sourceId'), str), 'invalid trace source coordinates')
        sources.append({'evidenceId': item['id'], 'sourceId': item['sourceId'], 'start': start, 'end': end,
                        'quoteSha256': text_digest(quote)})

    assertions, covered = [], set()
    for index, claim in enumerate(claims):
        _require(isinstance(claim, dict) and isinstance(claim.get('path'), str) and claim['path'] in units
                 and claim.get('support') == 'SUPPORTED' and isinstance(claim.get('evidenceIds'), list),
                 'trace assertion does not belong to a supported candidate unit')
        ids = claim['evidenceIds']
        _require(all(isinstance(eid, str) and eid in evidence_ids for eid in ids) and len(ids) == len(set(ids)),
                 'trace assertion references unknown evidence')
        if creative:
            _require(claim.get('kind') in ('FICTION', 'PRESENTATION') and not ids,
                     'creative candidate cannot claim original-book fact support')
        if derived:
            _require(claim.get('kind') == 'INFERENCE' and claim.get('speaker') == '' and bool(ids),
                     'derived candidate must retain secondary-analysis attribution')
        covered.add(claim['path'])
        # A unit can contain several reviewed assertions: preserve every ordinal.
        assertions.append({'reviewIndex': index, 'unitPath': claim['path'], 'evidenceIds': list(ids)})
    _require(covered == set(units), 'trace omitted reviewed candidate units')

    positions, paths = {}, {}
    for position, (path, text) in enumerate(units.items()):
        positions[path] = position
        paths.setdefault(text, []).append(path)
    transitions = []
    for index, state in enumerate(states):
        _require(isinstance(state, dict) and isinstance(state.get('quote'), str) and isinstance(state.get('causeQuote'), str),
                 'invalid trace state quotation')
        matches = paths.get(state['quote'], [])
        causes = paths.get(state['causeQuote'], []) if state['causeQuote'] else []
        _require(len(matches) == 1 and (not state['causeQuote'] or len(causes) == 1),
                 'trace state must identify a unique complete candidate unit')
        path, cause = matches[0], causes[0] if causes else ''
        _require(not cause or positions[cause] <= positions[path], 'trace causal unit occurs after its state')
        transitions.append({'reviewIndex': index, 'unitPath': path, 'causalPath': cause})

    result = {
        'version': 1, 'scope': 'reviewed-candidate-only',
        'basis': 'derived-analysis' if derived else 'creative-context' if creative else 'source-evidence', 'hashAlgorithm': HASH_ALGORITHM,
        'snapshotSha256': proof['snapshotSha256'], 'snapshotBindingSha256': digest(snapshot),
        'contentSha256': quality['contentSha256'], 'candidateSha256': digest(content),
        'reviewSha256': digest(review), 'reviewProofSha256': digest(proof), 'evidenceSha256': digest(evidence),
        'qualitySha256': digest({key: value for key, value in quality.items() if key != 'adaptationTrace'}),
        'dependencies': [{'path': key, 'sha256': digest(snapshot[key])} for key in sorted(snapshot)],
        'sources': sources,
        'units': [{'path': path, 'sha256': text_digest(text)} for path, text in units.items()],
        'assertions': assertions, 'stateTransitions': transitions,
    }
    if derived: result['derivedSources'] = secondary
    return result


def validate(snapshot, content, quality, units):
    """Reject missing/stale/modified traces only for the explicitly pinned protocol."""
    version = snapshot.get('adaptationTraceVersion')
    if version is None and 'adaptationTraceVersion' not in snapshot:
        _require('adaptationTrace' not in quality, 'unversioned adaptation trace')
        return
    _require(type(version) is int and version == 1, 'unsupported adaptation trace version')
    if quality.get('policy') == 'WHITESPACE':
        _require('adaptationTrace' not in quality, 'whitespace has no model-reviewed candidate trace')
        return
    trace = quality.get('adaptationTrace')
    _require(isinstance(trace, dict) and canonical(trace) == canonical(build(snapshot, content, quality, units)),
             'adaptation trace is missing, modified or stale')
