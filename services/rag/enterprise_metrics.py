"""Deterministic scores for whole-parent extractive answers."""
from pathlib import Path
from statistics import mean
import sys

from evaluation import metrics_at_k
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'knowledge-base'))
from ranking import tokens


def grade(case, keys, claims, cites, docs, k):
    gold = set(case['sources'])
    if not gold:
        return {'abstention': float(not claims), case['kind']+'_abstention': float(not claims)}
    metrics = metrics_at_k(keys, dict.fromkeys(gold, 1), k)
    hits = len(gold.intersection(cites))
    metrics.update(correct=float(set(claims)==set(case['reference'])),
                   citation_precision=hits/max(1,len(cites)), citation_recall=hits/len(gold))
    if claims:
        support = mean(any(i in keys and docs.get(i)==claim for i in cites) for claim in claims)
        metrics.update(faithfulness=support, unsupported=1-support,
                       relevance=mean(bool(set(tokens(case['query'])) & set(tokens(c))) for c in claims))
    return metrics
