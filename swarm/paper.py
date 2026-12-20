"""Paper-book CLI: execute approved specs, mark open positions, print summary.

  ./.venv/bin/python -m swarm.paper execute   # fill every approved, not-yet-executed spec
  ./.venv/bin/python -m swarm.paper mark     # mark-to-market / close expired, print stats

Phase 4 runner. Deterministic; LLM never touches this path.
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

from swarm.execute.paper import execute_paper
from swarm.execute.tracker import mark_all
from swarm.tools.uw import UWMCPClient

SPEC_FILE = Path("data/specs/trade_specs.json")

CHAIR_CONFIDENCE_FLOOR = 6.0  # mentor item: the chair's stated floor, now enforced in code


def _uw() -> UWMCPClient:
    uw = UWMCPClient()
    uw.initialize()
    return uw


def load_specs() -> list[dict]:
    if not SPEC_FILE.exists():
        return []
    return json.loads(SPEC_FILE.read_text())


def save_specs(specs: list[dict]) -> None:
    SPEC_FILE.write_text(json.dumps(specs, indent=2))


def fill_approved(specs: list[dict], uw: UWMCPClient,
                  iv_resolver=None) -> tuple[list[str], list[dict]]:
    """Fill every approved, not-yet-executed spec in-place (stamps status).

    Returns (filled trade_ids, skipped entries with the failure reason).
    Per-spec failures never abort the remaining fills.

    Phase 19: when no resolver is given and the real-IV mode is active
    (GATE_REAL_IV != "0", the default), fills price at Massive's real
    EOD IV through the gate's own ladder — one cached analytics call per
    fill, the same basis the gate backtested; a miss prices the proxy
    and the order records proxy_fallback. Mode off keeps the legacy
    proxy fills byte-identically (iv_source stays null).
    """
    from swarm.models import TradeSpec, prose_cap_violations
    if iv_resolver is None:
        from swarm.backtest.real_iv import entry_iv_for, mode_active
        if mode_active():
            iv_resolver = entry_iv_for
    filled: list[str] = []
    skipped: list[dict] = []
    for sp in specs:
        if sp.get("backtest_gate") != "approved" or sp.get("status") == "executed":
            continue
        conf = sp.get("confidence")
        if conf is None or float(conf) < CHAIR_CONFIDENCE_FLOOR:
            # mentor item: the chair's stated 6/10 floor, now enforced in
            # code — a downgraded-confidence spec cannot fill
            skipped.append({"trade_id": sp.get("trade_id", "?"),
                            "error": f"confidence {conf} below the chair floor "
                                     f"{CHAIR_CONFIDENCE_FLOOR}"})
            print(f"[skip] {sp.get('trade_id')}: confidence {conf} below "
                  f"the chair floor {CHAIR_CONFIDENCE_FLOOR}", file=sys.stderr)
            continue
        spec = TradeSpec.model_validate(sp)
        violations = prose_cap_violations(spec)
        if violations:
            # Phase 21 (mentor cap flag): the schema validated the
            # max_risk_usd FIELD; this refuses the STRUCTURE the prose
            # describes. Same fill-time enforcement point as the
            # confidence floor (Phase 11); the executed records predate
            # the rule — noted, not rewritten.
            skipped.append({"trade_id": spec.trade_id,
                            "error": f"prose-cap: {violations[0]}"})
            print(f"[skip] {spec.trade_id}: prose-cap: {violations[0]}",
                  file=sys.stderr)
            continue
        try:
            rec = execute_paper(spec, uw, iv_resolver=iv_resolver)
            sp["status"] = "executed"
            filled.append(rec.trade_id)
            print(f"[fill] {rec.trade_id} {rec.strategy} qty={rec.qty} "
                  f"net=${rec.net_usd} risk=${rec.committed_risk_usd}")
        except Exception as e:
            skipped.append({"trade_id": spec.trade_id, "error": str(e)[:200]})
            print(f"[skip] {spec.trade_id}: {e}", file=sys.stderr)
    return filled, skipped


def cmd_execute() -> int:
    specs = load_specs()
    filled, skipped = fill_approved(specs, _uw())
    save_specs(specs)
    print(f"=== EXECUTE: {len(filled)} filled, {len(skipped)} skipped ===")
    return 0


def cmd_mark() -> int:
    uw = _uw()
    summary = mark_all(uw)
    print(json.dumps(summary, indent=2))
    print("=== MARK: done ===")
    return 0


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    cmd = argv[0]
    if cmd == "execute":
        return cmd_execute()
    if cmd == "mark":
        return cmd_mark()
    print(f"unknown command: {cmd}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
