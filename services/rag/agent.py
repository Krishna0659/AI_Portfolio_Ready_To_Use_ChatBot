"""Request-scoped graph. No model-generated tool arguments, URLs or scope."""
import copy
import hashlib
import logging
import os
import re
import time
from typing import TypedDict

from generation import answer, GenerationConfig, MISSING_INFORMATION, UNAVAILABLE
from retrieval import experiment, RetrievalScope
from strategy import classify, repository, DANGER

LOG = logging.getLogger('rag.agent')
MAX_CALLS = 3


class State(TypedDict, total=False):
    kind: str
    plan: list
    tool: str
    rows: list
    sufficient: bool
    result: dict
    error: str


def metadata(row):
    return tuple(row['metadata'][key] for key in ('document_id', 'document_version', 'section'))


def compare(rows):
    # Different sections are meaningful even when the website publishes one profile.
    first, rest = {}, []
    for row in rows:
        key = metadata(row)
        if key in first:
            rest.append(row)
        else:
            first[key] = row
    return list(first.values()) + rest, len(first)


def citations_valid(result, rows, minimum):
    available = {r['metadata']['chunk_id']: r for r in rows}
    sources = set()
    for citation in result['citations']:
        row = available.get(citation['chunk_id'])
        if row is None or row['metadata']['section'] != citation['section']:
            return False
        sources.add(metadata(row))
    return len(sources) >= minimum


def covers_question(query, rows):
    """Require some descriptive support beyond a name match on a detailed factual request."""
    stop = set('who what where when how does did is are was were the this that for from and they their which'.split())
    def words(text):
        return {w[:5] for w in re.findall(r'[a-z]{3,}', text.lower()) if w not in stop}
    terms = words(query)
    if not terms:
        return False
    return any(len(terms & words(r['text'])) >= min(2,len(terms)) for r in rows)


def respond(client, provider, scope, query, *, github_sections=frozenset()):
    if not isinstance(scope, RetrievalScope) or not isinstance(query, str) or not query.strip() or len(query)>1000:
        raise ValueError('invalid scoped request')
    deadline = time.monotonic()+110
    calls = 0
    kind = classify(query)
    minimum = 2 if kind in ('hop','comparison') else 1

    def stop(status='insufficient_evidence'):
        return dict(status=status, answer=MISSING_INFORMATION if status=='insufficient_evidence' else UNAVAILABLE,
                    citations=[], grounded=False, confidence='low', profile_version=scope.profile_version,
                    generation=scope.generation)

    if os.getenv('RAG_GENERATION_DISABLED') == '1':
        return stop('service_unavailable')
    if kind in ('unsupported','ambiguous'):
        return stop()

    def plan(state):
        parts = re.split(r'\s+(?:and|versus|vs\.?)\s+', query, maxsplit=1, flags=re.I)
        return {'plan': parts if kind=='comparison' else [query]}

    def choose(state):
        tool = 'repository' if repository(query) else ('semantic' if calls else 'adaptive')
        return {'tool': tool}

    def search(state):
        nonlocal calls
        if calls >= MAX_CALLS or time.monotonic() >= deadline:
            return {'error':'retrieval_timeout'}
        calls += 1
        tool = state['tool']
        strategy = {'repository':'lexical' if calls==1 else 'reranked',
                    'semantic':'dense','adaptive':'adaptive','confirm':'reranked'}[tool]
        limited = copy.copy(client)
        limited.timeout = min(35, max(.01, deadline-time.monotonic()))
        response = experiment(limited, scope, state['plan'][0], strategy, 6)
        if response['status'] not in ('retrieved','insufficient_evidence'):
            return {'error':response['status']}
        rows = {r['metadata']['chunk_id']:r for r in state.get('rows', [])}
        for row in response['results']:
            meta = row['metadata']
            verified_section = (meta['source_type']=='approved_profile' and
                                meta['section'] in github_sections)
            if tool=='repository' and not verified_section and meta['source_type'] not in ('github','github_repository'):
                continue
            if DANGER.search(row['text']) or DANGER.search(meta['section']):
                continue
            rows[meta['chunk_id']] = row
        LOG.info('tool=%s call=%d selected=%s', tool, calls,
                 [hashlib.sha256(k.encode()).hexdigest()[:10] for k in rows])
        return {'rows':list(rows.values()), 'plan':state['plan'][1:]}

    def check(state):
        ranked, count = compare(state.get('rows', []))
        enough = count>=minimum and not state.get('plan') and (kind!='hop' or calls>1)
        return {'rows':ranked, 'sufficient':enough}

    def rewrite(state):
        if state['plan']:
            return {'plan':state['plan']}
        anchor = ''
        if state['rows']:
            match = re.search(r'\b(?:team|by|owner)\s+([A-Z][\w-]+)', state['rows'][0]['text'])
            if match:
                anchor = match[1]
        terms = re.sub(r'\b(what|which|how|is|the|does|compare|contrast)\b', '', query, flags=re.I)
        return {'plan':[(anchor+' '+' '.join(terms.split())).strip()[:1000] or query]}

    def generate(state):
        left = int(deadline-time.monotonic())
        if left<1 or state.get('error') or not state['sufficient']:
            return {'result':stop(state.get('error') or ('generation_timeout' if left<1 else 'insufficient_evidence'))}
        return {'result':answer(client, provider, scope, query, config=GenerationConfig(timeout_seconds=min(90,left)),
                                _validated_rows=state['rows'][:8])}

    def verify(state):
        result = state['result']
        if result['status']=='answered' and not citations_valid(result, state['rows'], minimum):
            return {'result':stop()}
        return {'result':result}

    if kind == 'fact':
        state = search({'plan':[query], 'tool':'adaptive'})
        if state.get('rows') and not covers_question(query,state['rows']):
            # Discard the uncertain fast path. Only the calibrated shortlist may proceed.
            state = search({'plan':[query], 'tool':'confirm'})
            if state.get('rows') and not covers_question(query,state['rows']):
                return stop()
        state.update(check(state))
        state.update(generate(state))
        return verify(state)['result']

    from langgraph.graph import StateGraph, START, END
    graph = StateGraph(State)
    nodes = dict(classify=lambda _: {'kind':kind}, plan=plan, select=choose, retrieve=search,
                 check=check, reformulate=rewrite, generate=generate, verify=verify)
    for name, fn in nodes.items():
        graph.add_node(name, fn)
    for before, after in [(START,'classify'),('classify','plan'),('plan','select'),('select','retrieve'),
                          ('retrieve','check'),('reformulate','select'),('generate','verify'),('verify',END)]:
        graph.add_edge(before,after)
    graph.add_conditional_edges('check', lambda s: 'generate' if s.get('error') or s['sufficient']
                                or calls>=MAX_CALLS else 'reformulate')
    for event in graph.compile().stream({'rows':[]}, {'recursion_limit':20}, stream_mode='updates'):
        LOG.info('agent_node=%s kind=%s calls=%d', next(iter(event)), kind, calls)
        if 'verify' in event:
            return event['verify']['result']
    return stop('service_unavailable')
