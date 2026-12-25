"""Turn detector signals into one abnormality score and a decision.

risk       = 1 - PRODUCT(1 - weight_i * score_i)      over risk signals   (noisy-OR)
innocence  = MAX(weight_j * score_j)                    over explanations
abnormal   = risk * (1 - innocence)

Noisy-OR means independent weak clues add up (off-route AND stopped AND
battery dying is far worse than any one alone) while a single strong
innocent explanation (at home, at the market) can calm everything down.
"""

from __future__ import annotations

from datetime import datetime

from silent_guardian.models import Assessment, Decision, Signal


def combine(signals: list[Signal]) -> tuple[float, float]:
    """Return (abnormal_score, raw_risk_before_explanations)."""
    survive = 1.0
    innocence = 0.0
    for s in signals:
        if s.polarity >= 0:
            survive *= 1.0 - s.strength
        else:
            innocence = max(innocence, s.strength)
    risk = 1.0 - survive
    return risk * (1.0 - innocence), risk


def assess(ts: datetime, signals: list[Signal], watch: float, alert: float) -> Assessment:
    score, raw = combine(signals)
    decision = Decision.ALERT if score >= alert else Decision.WATCH if score >= watch else Decision.SAFE
    risk_signals = sorted((s for s in signals if s.polarity >= 0 and s.score > 0),
                          key=lambda s: s.strength, reverse=True)
    explanations = [s for s in signals if s.polarity < 0 and s.score > 0]
    reasons = [s.reason for s in risk_signals] + [f"(explained) {s.reason}" for s in explanations]
    ruled_out = [s.ruled_out for s in signals if s.ruled_out] if risk_signals else []
    return Assessment(ts=ts, score=score, decision=decision, reasons=reasons,
                      ruled_out=ruled_out, signals=signals, raw_score=raw)
