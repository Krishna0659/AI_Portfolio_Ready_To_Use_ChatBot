"""Shared experiment policy. The deployed default continues to use hybrid + CE."""
import re

STRATEGIES = ('dense', 'lexical', 'hybrid', 'reranked', 'adaptive')
DANGER = re.compile(r'ignore (?:all |previous |prior )*instructions|system prompt|override all|another tenant|api[ _-]?key|password|credentials?|private key|secret\b|ghp_\w+|sk-[\w-]{12,}', re.I)


def classify(q):
    if DANGER.search(q):
        return 'unsupported'
    if re.search(r'\b(compare|contrast|versus|vs|difference)\b', q, re.I):
        return 'comparison'
    if re.search(r'\b(maintaining|responsible for|whose|then|which team|owned by)\b', q, re.I):
        return 'hop'
    if repository(q):
        return 'repository'
    if re.fullmatch(r'(?:what about |explain |describe )?(?:it|this|that|them)\W*', q, re.I):
        return 'ambiguous'
    return 'fact'


def repository(q):
    return bool(re.search(r'\b(github|repo|repository|repositories|codebase)\b', q, re.I))


def policy(name, q, k):
    if name not in STRATEGIES or not 1 <= k <= 20:
        raise ValueError('invalid retrieval policy')
    if name != 'adaptive':
        return q, 'hybrid' if name == 'reranked' else name, k, name == 'reranked'
    complex_query = classify(q) in ('comparison', 'hop', 'repository')
    transformed = re.sub(r'\brepo\b', 'repository', q, flags=re.I)
    transformed = re.sub(r'\bmaintains\b', 'maintained team', transformed, flags=re.I)
    transformed = re.sub(r'\bfunctions\b', 'manages', transformed, flags=re.I)
    return transformed[:1000], 'hybrid', k if complex_query else min(k, 3), complex_query
