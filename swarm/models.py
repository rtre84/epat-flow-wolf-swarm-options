"""Strict data contract for everything downstream.

An LLM cannot hand the executor anything that is not a valid TradeSpec.
Phase 4's IBridgePy executor trusts this schema and only this schema.
Phase 21 adds `prose_cap_violations`: the schema validates the
max_risk_usd FIELD; the validator checks the STRUCTURE the prose
describes (the mentor's cap flag — the chair's SMTC prose risked $360
while its field read $300).
"""
import re
from datetime import date
from enum import Enum

from pydantic import BaseModel, Field, field_validator


class Strategy(str, Enum):
    LONG_CALL = "long_call"
    LONG_PUT = "long_put"
    BULL_PUT_SPREAD = "bull_put_spread"
    BEAR_CALL_SPREAD = "bear_call_spread"
    BULL_CALL_SPREAD = "bull_call_spread"
    BEAR_PUT_SPREAD = "bear_put_spread"


class SpecStatus(str, Enum):
    PENDING_BACKTEST = "pending_backtest"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXECUTED = "executed"


class TradeSpec(BaseModel):
    trade_id: str = Field(description="date_ticker, e.g. 2026-10-25_TSLA")
    scan_date: date
    underlying: str = Field(min_length=1, max_length=8)
    strategy: Strategy = Field(description="defined-risk strategies only")
    expiry: str = Field(description="e.g. weekly, monthly, or ISO date")
    max_risk_usd: float = Field(gt=0, le=300, description="max loss per spec")
    entry_trigger: str = Field(min_length=1)
    invalidation: str = Field(min_length=1)
    confidence: float = Field(ge=0, le=10)
    signals: list[str] = Field(min_length=1)
    backtest_gate: SpecStatus = SpecStatus.PENDING_BACKTEST

    @field_validator("trade_id")
    @classmethod
    def check_id_format(cls, v: str) -> str:
        if "_" not in v or len(v.split("_")) != 2:
            raise ValueError("trade_id must be YYYY-MM-DD_TICKER")
        return v


# ---- Phase 21: prose-strike cap validation ----------------------------
# The chair writes spreads as two PROSE legs ("sell the $595 put and buy
# the $590 put"), never as schema fields; the executor fills GEOMETRY
# strikes (Phase 7 budget-capped, always safe by construction). This
# closes the gap between the spec's max_risk_usd FIELD and the structure
# its prose describes — the structure the report's listed view prices.
LEG_RE = re.compile(
    r"\b(sell|short|buy|long)\b[^.;]{0,80}?\$?(\d+(?:\.\d+)?)\s*[- ]?\s*(puts?|calls?)\b",
    re.IGNORECASE,
)
CREDIT_RE = re.compile(r"\bcredit\b[^.;]{0,40}?\$?(\d+(?:\.\d+)?)", re.IGNORECASE)
DEBIT_RE = re.compile(r"\bdebit\b[^.;]{0,40}?\$?(\d+(?:\.\d+)?)", re.IGNORECASE)


def prose_cap_violations(spec: TradeSpec) -> list[str]:
    """Prose-strike cap check (Phase 21 — the mentor's cap flag).

    Scans entry_trigger + invalidation for a two-leg spread in the
    chair's language — "sell the $595 put and buy the $590 put" — and
    validates the described structure against the spec's max_risk_usd:

      debit stated   -> risk = debit x 100 (a debit spread's max loss)
      credit stated  -> risk = (width - credit) x 100 — the worst case
                       at the stated floor ("credit of $2.00 or more")
      neither stated -> risk = width x 100, the conservative width-only
                       bound: prose that describes strikes without a
                       premium is unvalidatable at its claimed risk, and
                       the refusal forces the chair to state it

    Dates ("12/17"), gamma levels, and put-wall phrases never pair into
    a structure — only one-sold-one-bought legs of the same right do.
    Returns one message per violating field; empty list = the prose fits
    or describes no leg pair (prose without a describable structure, like
    the 2026-11-03 record, is beyond this check — a documented limit).
    Pure string work: no LLM, no network.
    """
    out: list[str] = []
    for field in ("entry_trigger", "invalidation"):
        text = getattr(spec, field) or ""
        legs = LEG_RE.findall(text)
        if len(legs) < 2:
            continue
        (_, k1, kind1), (_, k2, kind2) = legs[0], legs[1]
        a1, a2 = legs[0][0].lower(), legs[1][0].lower()
        if (a1 in ("sell", "short")) == (a2 in ("sell", "short")):
            continue  # both sold or both bought: not a described spread
        if kind1[:3] != kind2[:3]:
            continue  # mixed puts/calls: not a describable vertical
        short_k, long_k = float(k1), float(k2)
        width = abs(short_k - long_k)
        debit = DEBIT_RE.search(text)
        credit = CREDIT_RE.search(text)
        if debit:
            d = float(debit.group(1))
            risk, basis = d * 100, f"net debit ${d:g}"
        elif credit:
            c = float(credit.group(1))
            risk, basis = (width - c) * 100, f"credit ${c:g} -> (width - credit)"
        else:
            risk, basis = width * 100, "premium unstated -> width-only bound"
        if risk > spec.max_risk_usd + 1e-9:
            out.append(
                f"{field}: prose strikes {short_k:g}/{long_k:g} risk "
                f"${risk:.2f} ({basis}) exceed the ${spec.max_risk_usd:g} cap")
    return out
