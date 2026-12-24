#!/usr/bin/env python3
"""runner.py — claims the first unchecked experiment from QUEUE.md and runs it
under the GPU guard. Appends an honest entry to RESULTS.md, checks the box
with date + verdict.

Cron-friendly: no TTY, exits 0 even when a guard breach aborts (the breach
is recorded in RESULTS.md — failures are data, not errors).
"""
from __future__ import annotations

import datetime
import json
import os
import re
import subprocess
import sys
from pathlib import Path

LAB = Path(__file__).resolve().parent
sys.path.insert(0, str(LAB))
from guard import Guard  # noqa: E402

QUEUE = LAB / "QUEUE.md"
RESULTS = LAB / "RESULTS.md"
VENV_PY = Path.home() / "venvs/elephant-gpu/bin/python"

ITEM_RE = re.compile(r"^- \[ \] (E\d+)\s+(.+)$")
EXP_MOD = {
    "E1": "experiments.e1_real_glyph_contrast",
    "E2": "experiments.e2_flow_beat_vs_pool",
    "E2b": "experiments.e2b_flow_beat_revision",
    "E3": "experiments.e3_cast_heldout",
    "E4": "experiments.e4_next_room_transformer",
    "E4b": "experiments.e4b_next_room_revision",
    "E5": None,   # int8 probe — script pending
    "E6": None,   # harness self-test — script pending
    "E7": "experiments.e7_vjepa2_in_cells",
    "E8": "experiments.e8_encoder_swap_leaderboard",
    "E9": "experiments.e9_ijepa_stills",
    "E10": "experiments.e10_invariance_race",
    "E11": "experiments.e11_debounce_kill",
    "E15": "experiments.e15_encoder_swap_dial_read",
    "E18": "experiments.e18_sauna_plunge_contrast",
    "E25": "experiments.e25_fold_phase_transition",
    "D1": "experiments.d1_look_again_scale",
    "D1b": "experiments.d1b_lookagain_sweep",
    "D2": "experiments.d2_ternary_kernel",
    "D3": "experiments.d3_statevector_ceiling",
    "D4": "experiments.d4_canon_lora",
    "D5": "experiments.d5_probe_foundry",
    "D6": "experiments.d6_fun_scorer",
    "D7": "experiments.d7_quant_drift",
    "D10": "experiments.d10_cell_kernel",
    "D12": "experiments.d12_substrate_falsification",
    "D13": "experiments.d13_relational_growing",
    "D13b": "experiments.d13b_relational_confidence",
    "D13c": "experiments.d13c_relational_reinforce",
    "D13d": "experiments.d13d_shared_key",
    "D15": "experiments.d15_read_channel",
    "D15b": "experiments.d15b_read_channel_v2",
    "D15c": "experiments.d15c_tone_generalization",
    "D21": "experiments.d21_perception_ledger",
    "D22": "experiments.d22_ternary_forgiveness",
    "D16": "experiments.d16_embedder_readable",
    "D17": "experiments.d17_compiler_scale",
    "D14": "experiments.d14_qthe_timbre_proof",
    "D19": "experiments.d19_transitional_jepa",
    "D20": "experiments.d20_transitional_ablate",
}


def claim() -> tuple[str, str] | None:
    for line in QUEUE.read_text().splitlines():
        m = ITEM_RE.match(line)
        if m:
            eid = m.group(1)
            if EXP_MOD.get(eid) is None:
                print(f"[runner] {eid} has no script yet — skipping")
                continue
            return eid, m.group(2)
    return None


def check_off(eid: str, verdict: str) -> None:
    text = QUEUE.read_text()
    today = datetime.date.today().isoformat()
    pat = re.compile(rf"^- \[ \] {eid} (.+)$", re.M)
    text = pat.sub(
        rf"- [x] {eid} \1 — {today} {verdict}", text, count=1)
    QUEUE.write_text(text)


def run(eid: str) -> dict:
    guard = Guard(timeout_s=1800)
    if not guard.preflight():
        return {"experiment": eid, "verdict": "ABORTED", "reason": guard.breach,
                "guard": guard.summary()}
    env = dict(os.environ)
    env["PYTHONPATH"] = str(LAB)
    # chip_route gate (2026-09-28): one door for every fire. tensor class =
    # GPU serial (the sibling rule, G9-saga-hardened); rc=3 = refused, reason
    # on stderr. Per-experiment device classes can come later if the runner
    # ever carries CPU-class experiments.
    _cr = subprocess.run(
        [sys.executable, str(LAB / "tools" / "chip_route.py"), "--class", "tensor"],
        capture_output=True, text=True)
    if _cr.returncode == 3:
        return {"experiment": eid, "verdict": "ABORTED",
                "reason": f"chip_route refused: {_cr.stderr.strip()}"}
    for _line in _cr.stdout.splitlines():
        if "=" in _line:
            _k, _v = _line.split("=", 1)
            env[_k] = _v
    _lock = LAB / ".gpu.lock"
    _lock.write_text(str(os.getpid()))
    try:
        code, out, err = guard.run(
            [str(VENV_PY), "-m", EXP_MOD[eid]], cwd=str(LAB), env=env)
    finally:
        if _lock.exists():
            _lock.unlink()
    result = {"experiment": eid, "guard": guard.summary()}
    if code != 0:
        result.update(verdict="ABORTED", reason=f"exit {code}",
                      stderr=err[-2000:])
        return result
    # experiment prints a single JSON object at the end
    try:
        # Parse the whole stdout as ONE top-level JSON object. The old
        # backward rfind('{') + raw_decode scan landed on INNERMOST nested
        # dicts (indent=2), dropping the verdict key and booking spurious
        # ABORTEDs (the E25 receipt bug, 2026-09-28).
        obj = json.loads(out)
        result.update(obj)
        result["guard_summary"] = result.pop("guard")
    except Exception:
        result.update(verdict="INCONCLUSIVE", reason="no parseable result",
                      stdout_tail=out[-1500:])
    return result


def main() -> int:
    claimed = claim()
    if not claimed:
        print("QUEUE: nothing the runner can claim. The chip rests (add experiments).")
        return 0
    eid, title = claimed
    print(f"claiming {eid}: {title}")
    res = run(eid)
    verdict = res.get("verdict", "ABORTED")
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    RESULTS.open("a").write(
        f"\n## {eid} — {title}\n- ran: {ts}\n- verdict: {verdict}\n"
        f"- result: ```json\n{json.dumps(res, indent=2)}\n```\n")
    check_off(eid, verdict)
    print(f"{eid} -> {verdict}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
