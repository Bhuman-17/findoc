"""Offline identifiability check for a saved SLO judge run; never calls services.

The judge export sorts page sets and omits scores/text. Enumerating possible
nonempty retained subsets gives bounds, NOT a prediction of the score cutoff.
Reference labels are used for measurement only, never for runtime selection.
"""
from __future__ import annotations

import argparse
from itertools import combinations
import json
from pathlib import Path
from statistics import mean


def summarize(rows):
    precision, recall, available_recall = [], [], []
    precision_bounds, recall_bounds = [], []
    for row in rows:
        refs, cited = set(row['references']), set(row['cited'])
        basis = set(row.get('composer') or []) or cited
        if basis:
            precision.append(len(basis & refs) / len(basis) if refs else 0.0)
            options = [set(c) for k in range(1, len(basis) + 1)
                       for c in combinations(sorted(basis), k)]
            scores = [len(s & refs) / len(s) if refs else 0.0 for s in options]
            precision_bounds.append((min(scores), max(scores)))
            if refs:
                scores = [len(s & cited & refs) / len(refs) for s in options]
                recall_bounds.append((min(scores), max(scores)))
        if refs:
            recall.append(len(cited & refs) / len(refs))
            available_recall.append(len(basis & refs) / len(refs))
    avg = lambda xs: mean(xs) if xs else None
    return {
        'cases': len(rows),
        'before': {'context_precision': avg(precision), 'citation_recall': avg(recall),
                   'composer_page_recall': avg(available_recall)},
        'after': {'context_precision': None, 'citation_recall': None},
        'possible_subset_bounds_not_prediction': {
            'context_precision': [avg([s[i] for s in precision_bounds]) for i in (0, 1)],
            'retained_original_citation_recall': [avg([s[i] for s in recall_bounds]) for i in (0, 1)]},
        'status': 'LIMITED',
        'reason': 'Saved sorted page sets omit scores, passage text and retrieval order. '
                  'Cannot replay relative-score cutoff or deduplication, or predict new citations. '
                  'Need an authorized offline ranked-passage snapshot for exact before/after replay.'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('judge_cases', type=Path)
    args = parser.parse_args()
    print(json.dumps(summarize(json.loads(args.judge_cases.read_text(encoding='utf-8'))), indent=2))
