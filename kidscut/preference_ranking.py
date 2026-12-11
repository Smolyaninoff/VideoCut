"""Optional score-level interface for experiments; no model loading or renderer dependency."""
from dataclasses import dataclass
import math
from typing import Optional, Sequence

@dataclass(frozen=True)
class Candidate:
    asset_id: str
    embedding: Sequence[float]
    semantic: float
    style: float
    colorfulness: float

@dataclass(frozen=True)
class RankedCandidate:
    asset_id: str
    score: float
    semantic: float
    style: float
    preference_score: Optional[float]
    reasons: tuple[str, ...]


def rank_candidates(candidates, *, strategy='clip', estimator=None, clip_weight=.75):
    """Return (ordered results, warning). Classifier must expose decision_function.

    Callers compute frozen embeddings/CLIP scores locally. Weights and gates are
    experimental; eligibility does not establish safety, rights or publishability.
    Missing or failing estimator falls back to CLIP for the whole call.
    """
    if strategy not in ('clip','preference','hybrid'): raise ValueError('unknown strategy')
    if not 0 <= clip_weight <= 1: raise ValueError('invalid weight')
    cs=list(candidates); ids=[c.asset_id for c in cs]
    if len(set(ids))!=len(ids): raise ValueError('duplicate asset_id')
    for c in cs:
        if len(c.embedding)!=512 or not all(math.isfinite(float(x)) for x in c.embedding) or not all(math.isfinite(x) for x in (c.semantic,c.style,c.colorfulness)): raise ValueError('invalid features')
    margins=None; warning=None
    if strategy!='clip' and cs:
        try:
            if estimator is None: raise RuntimeError('model missing')
            margins=list(estimator.decision_function([list(c.embedding)+[c.semantic,c.style] for c in cs]))
            if len(margins)!=len(cs) or not all(math.isfinite(float(v)) for v in margins): raise ValueError('invalid model output')
        except Exception:
            margins=None;warning='preference model unavailable; CLIP fallback'
    result=[]
    for i,c in enumerate(cs):
        reasons=tuple(r for flag,r in ((c.semantic<.15,'low semantic'),(c.style<0,'low style'),(c.colorfulness<.025,'monochrome')) if flag)
        pref=None if margins is None else 1/(1+math.exp(-max(-50,min(50,float(margins[i])))))
        if strategy=='preference' and pref is not None: score=pref
        elif strategy=='hybrid' and pref is not None: score=clip_weight*((max(-1,min(1,c.semantic))+1)/2)+(1-clip_weight)*pref
        else: score=(c.semantic+c.style)/2
        result.append(RankedCandidate(c.asset_id,score,c.semantic,c.style,pref,reasons))
    return sorted(result,key=lambda r:(bool(r.reasons),-r.score,r.asset_id)),warning
