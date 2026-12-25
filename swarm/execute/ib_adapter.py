"""Interactive Brokers bridge (ib_insync) — DRY-RUN by design.

Mentor item: 'please note that iBridgePy execution is not built yet.'
This module implements the integration; activation stays gated.

Client choice, evidence-backed: the current gateway's minimum-version
enforcement rejects IBridgePy 23.1.12 (errorCode 977, observed
2026-12-03), so the bridge targets ib_insync — maintained, pure-Python,
native arm64, first-class BAG combo support. The OrderRecord integration
contract from the original stub is unchanged.

Safety model:
- PAPER ONLY: _connect() refuses any account not DU-prefixed.
- TRANSMIT GATE: execute_real() requires >= 30 closed paper POSITIONS
  (counted position-once — Phase 23, mentor round 3: the three MU
  order records are ONE position) AND the explicit IB_TRANSMIT=1 env
  flag. The book stands at 2/30 position-once — real transmission is
  impossible by accident.
- DRY RUN is the deliverable: dry_run_listed() builds the chair's listed
  spread as a real BAG combo, resolves both legs' conIds on IB, and asks
  the paper account for a what-if margin check — no order is ever
  transmitted. The margin answer is IB's own defined-risk confirmation.
  WHAT-IF STATUS (mentor-corrected Dec 8): the Dec 3 rejection (error
  201, 'riskless/guaranteed-loss combination') was a CONSTRUCTION BUG —
  the SELL order applied on top of sell-structured legs, netting to a
  guaranteed-loss structure — not an account policy as first believed.
  Legs are now the TWS debit-mirror convention (BUY higher / SELL
  lower) with the SELL order netting to the intended credit spread.
  RETRY RESULT (Dec 8, gateway up): the corrected combos' what-ifs were
  ACCEPTED (ib_whatif_error null on both; error 201 gone — the
  construction fix is confirmed live). IB's margin preview returns its
  DBL_MAX sentinel for the combos AND a plain stock control what-if
  returns nothing — the paper account's what-if engine is not producing
  margin figures account-wide, so the defined-risk margin is stated
  from the structure instead ($270 MU / $360 SMTC per spread).
  Construction: VERIFIED per the mentor's bar; margin figure:
  unavailable from the preview, documented as an account state.

Env (optional): IB_HOST (127.0.0.1), IB_PORT (7496), IB_CLIENT_ID (10).
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from swarm.models import TradeSpec

PNL_SUMMARY = Path("data/pnl/summary.json")
ORDERS_DIR = Path("data/orders")  # third binding (paper, tracker, here) — see decisions' tmpdir gotcha
CLOSED_TRADES_REQUIRED = 30  # locked decision; do not lower casually

DEFAULTS = {"host": "127.0.0.1", "port": 7496, "client_id": 10}


class IBActivationGateError(RuntimeError):
    """Real transmission attempted before the activation gate is met."""


def _env_or(key: str, default: int | str) -> int | str:
    raw = os.getenv(key)
    return default if raw in (None, "") else raw


def _connect(host: str | None = None, port: int | None = None,
             client_id: int | None = None):
    """Connect to the running TWS/Gateway and REFUSE non-paper accounts."""
    from ib_insync import IB

    ib = IB()
    host = host or _env_or("IB_HOST", DEFAULTS["host"])
    port = int(port or _env_or("IB_PORT", DEFAULTS["port"]))
    client_id = int(client_id or _env_or("IB_CLIENT_ID", DEFAULTS["client_id"]))
    ib.connect(host, port, clientId=client_id, timeout=15)
    accounts = ib.managedAccounts()
    if not accounts or not all(a.startswith("DU") for a in accounts):
        ib.disconnect()
        raise RuntimeError(
            f"IB bridge is PAPER-ONLY; connected accounts {accounts} are "
            "not DU-prefixed paper accounts — refusing to continue")
    return ib


def activation_state(orders_dir: Path = ORDERS_DIR) -> dict:
    """The locked activation gate: >= 30 closed paper POSITIONS plus an
    explicit env flag. Reported honestly by the CLI.

    Phase 23 (mentor round 3): counted position-once. The order records
    are deduped by (entry_date, underlying) — the repo's position-once
    convention — so the three MU records (one real position; two of
    them backdated bookkeeping duplicates the PIT policy excludes)
    count as ONE. The previous source, summary.json's raw `closed`
    record count (4), triple-counted the MU position; the honest gate
    reads the orders themselves and tolerates foreign files (the
    Phase 14.1 dry-run-evidence convention). The book stands at
    2/30 position-once."""
    positions: set[tuple[str, str]] = set()
    for path in sorted(Path(orders_dir).glob("*.json")):
        try:
            rec = json.loads(path.read_text())
        except (OSError, ValueError, json.JSONDecodeError):
            continue  # corrupt/foreign files never gate-crash the check
        if (isinstance(rec, dict) and rec.get("status") == "closed"
                and rec.get("entry_date") and rec.get("underlying")):
            positions.add((rec["entry_date"], rec["underlying"]))
    closed = len(positions)
    env_flag = os.getenv("IB_TRANSMIT") == "1"
    return {
        "closed_trades": closed,
        "required": CLOSED_TRADES_REQUIRED,
        "env_flag": env_flag,
        "ready": closed >= CLOSED_TRADES_REQUIRED and env_flag,
    }


def build_combo_legs(short_conid: int, long_conid: int) -> list:
    """BAG combo legs for a bull put spread SOLD for a credit.

    TWS combo convention (mentor-corrected, Dec 8): the ORDER action
    applies on top of each leg's action. With legs (SELL 595 / BUY 590)
    AND a SELL order — the Dec 3 construction — IB nets to BUY 595 /
    SELL 590, a guaranteed-loss structure, which is exactly what error
    201 ('riskless/guaranteed-loss combination orders') rejected: a
    construction bug, not an account policy. The correct construction
    defines the combo as the debit mirror (BUY the higher strike /
    SELL the lower) and places a SELL order at the positive credit
    limit — netting to SELL 595 / BUY 590, the intended credit spread."""
    from ib_insync import ComboLeg

    return [
        ComboLeg(conId=short_conid, ratio=1, action="BUY",
                 exchange="SMART", openClose=0),
        ComboLeg(conId=long_conid, ratio=1, action="SELL",
                 exchange="SMART", openClose=0),
    ]


DRYRUN_DIR = Path("data/orders")


def dry_run_listed(trade_id: str, credit_target: float,
                   host: str | None = None, port: int | None = None,
                   client_id: int | None = None,
                   report_path: Path | None = None) -> dict:
    """Construct the chair's listed spread as a real IB BAG combo, resolve
    both legs, and ask the paper account for a what-if margin check.
    NO ORDER IS TRANSMITTED — this is the activation evidence.

    trade_id: one of the listed structures in swarm.study.reprice
    (2026-11-25_MU or 2026-11-25_SMTC). credit_target: the limit credit.
    """
    from ib_insync import Bag, LimitOrder, Option
    from swarm.study.reprice import STRUCTURES

    s = next((x for x in STRUCTURES if x["trade_id"] == trade_id), None)
    if s is None:
        known = ", ".join(x["trade_id"] for x in STRUCTURES)
        raise ValueError(f"unknown listed structure {trade_id}; known: {known}")

    ib = _connect(host, port, client_id)
    whatif_errors: list[str] = []
    try:
        def _on_error(reqId, errorCode, errorString, contract):
            if errorCode in (201, 202, 203):
                whatif_errors.append(f"{errorCode}: {errorString.strip()[:200]}")
        ib.errorEvent += _on_error
        expiry = s["expiry"].strftime("%Y%m%d")  # IB wants yyyyMMdd strings
        short = Option(s["underlying"], expiry, s["short_k"], "P", "SMART")
        long_ = Option(s["underlying"], expiry, s["long_k"], "P", "SMART")
        qualified = ib.qualifyContracts(short, long_)
        if len(qualified) < 2 or not short.conId or not long_.conId:
            raise RuntimeError(
                "IB could not qualify both legs — check expiry/strikes "
                f"({s['underlying']} {s['short_k']}/{s['long_k']}P "
                f"exp {s['expiry']})")
        legs = build_combo_legs(short.conId, long_.conId)
        bag = Bag(symbol=s["underlying"], exchange="SMART",
                  currency="USD", comboLegs=legs)
        order = LimitOrder("SELL", 1, credit_target, tif="DAY")
        what_if = ib.whatIfOrder(bag, order)
        margin = getattr(what_if, "initMarginChange", None)
        report = {
            "trade_id": trade_id,
            "structure": f"{s['underlying']} {s['short_k']:.0f}/"
                         f"{s['long_k']:.0f}P exp {s['expiry'].isoformat()}",
            "conids": [short.conId, long_.conId],
            "qualified": True,
            "order": "SELL 1 BAG @ limit "
                     f"{credit_target:.2f} (credit), DAY",
            "transmitted": False,
            "ib_init_margin_change": None if margin is None else float(margin),
            "ib_whatif_error": whatif_errors[0] if whatif_errors else None,
            "expected_margin_note":
                "defined-risk margin = (width - credit) x 100 x qty = "
                f"${(s['short_k'] - s['long_k'] - credit_target) * 100:.0f}"
                " per spread",
            "account": ib.managedAccounts()[0],
        }
        if report_path is not None:
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(json.dumps(report, indent=2))
        return report
    finally:
        ib.disconnect()


def execute_real(spec: TradeSpec):
    """The stub's contract, now enforced by the activation gate. Real
    transmission requires >= 30 closed paper trades AND IB_TRANSMIT=1 —
    until both hold, this raises and the paper book stays the execution
    authority."""
    state = activation_state()
    if not state["ready"]:
        raise IBActivationGateError(
            f"IB activation gate not met: {state['closed_trades']}/"
            f"{state['required']} closed paper trades, env_flag="
            f"{state['env_flag']} (set IB_TRANSMIT=1 and reach the "
            "precondition to activate; the paper book remains the "
            "execution authority)")


def main(argv: list[str]) -> int:
    """CLI:
      python -m swarm.execute.ib_adapter status                 # the gate
      python -m swarm.execute.ib_adapter dry-run 2026-11-25_MU  # what-if
    """
    if not argv:
        print(__doc__)
        return 2
    cmd = argv[0]
    if cmd == "status":
        print(json.dumps(activation_state(), indent=2))
        return 0
    if cmd == "dry-run":
        if len(argv) < 2:
            print("usage: dry-run <trade_id> [credit_target]", file=sys.stderr)
            return 2
        credit = float(argv[2]) if len(argv) > 2 else _default_credit(argv[1])
        report = dry_run_listed(
            argv[1], credit,
            report_path=DRYRUN_DIR / f"dryrun_{argv[1]}.json")
        print(json.dumps(report, indent=2))
        return 0
    if cmd == "orders":
        conn = _connect()
        try:
            found = conn.openOrders()
            print(f"{len(found)} open orders on the paper account")
            for o in found:
                print(" ", o)
        finally:
            conn.disconnect()
        return 0
    print(f"unknown command: {cmd}", file=sys.stderr)
    return 2


def _default_credit(trade_id: str) -> float:
    return 2.30 if trade_id.endswith("_MU") else 1.40


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
