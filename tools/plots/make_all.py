#!/usr/bin/env python3
"""Make every SpineBench validation plot for one submission.

usage:
  python tools/plots/make_all.py submission.json --out DIR [--score score.json] [--provenance prov.json]
         [--model-name NAME] [--model-desc-msk TEXT] [--model-desc-fe TEXT]

Without --score the submission is scored first, exactly as `tools/score_agent.py submission.json --out DIR/score.json`
does it. Writes
  DIR/score.json                    (only when scored here)
  DIR/plots/*.png                   per-card validation plots (00_summary, one or more per card, 99_scorecard_p*)
  DIR/scorecard.md                  per test (FE, tissue) or per study (MSK)
  DIR/overview/3_anatomy/           figure.png/.svg/.pdf, caption.md (anatomical map of the results)
  DIR/overview/5_key_results/       figure.png/.svg/.pdf, panel_a..f.png/.svg/.pdf, caption.md (six key tests)
--provenance (optional) is the agent's per-unit provenance {card: {unit: {"status", "reason", ...}}}; its decline
reasons are quoted in the scorecard and the card plots. Without it unanswered units are shown as "not answered".
"""
import argparse
import importlib
import json
import os
import sys
import time
import traceback
from pathlib import Path

if __package__ in (None, ""):                              # run as a script: make `plots` importable
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = "plots"                                  # noqa: A001

from plots import common                                   # noqa: E402
from plots.common import SA, DATA                          # noqa: E402

# (output folder under overview/, module in tools/plots); a module that does not exist yet is skipped with a note.
# Each module has make(ctx, out_dir) -> list of written files, and writes figure.* and caption.md into out_dir.
OVERVIEW = [("3_anatomy", "fig_anatomy"),                   # anatomical map (geometry: data/anatomy_geometry.json)
            ("5_key_results", "fig_key_results")]                # six key tests, balanced set


def score_submission(sub, out_json, answers=None):
    """Score as the scorer's CLI does (score_agent.main without --card) and write the report json."""
    cards = SA.load(answers or str(DATA / "answers.json"))
    r = SA.score(sub, cards, None)
    Path(out_json).write_text(json.dumps(r, indent=1, ensure_ascii=False), encoding="utf-8")
    return r


def make_all(submission, out, score=None, provenance=None, model_name=None, desc_msk=None, desc_fe=None,
             answers=None, log=print):
    """submission / score / provenance: paths or already loaded dicts. Returns {"plots": [...], "overview": {...}}."""
    t0 = time.time()
    os.makedirs(out, exist_ok=True)
    load = lambda p: json.loads(Path(p).read_text(encoding="utf-8")) if isinstance(p, (str, Path)) else p  # noqa: E731
    sub = load(submission)
    if score is None:
        sc = score_submission(sub, os.path.join(out, "score.json"), answers)
        log(f"scored -> {os.path.join(out, 'score.json')}")
    else:
        sc = load(score)
    pv = load(provenance) if provenance else None
    ctx = common.Context(sub, sc, pv, model_name, desc_msk, desc_fe, answers_path=answers)
    from plots import cards
    files = cards.make(ctx, out)
    log(f"card plots: {len(files)} files -> {os.path.join(out, 'plots')}; scorecard -> {os.path.join(out, 'scorecard.md')}")
    done = {}
    for folder, mod in OVERVIEW:
        try:
            m = importlib.import_module(f"plots.{mod}")
        except ModuleNotFoundError as e:
            if e.name == f"plots.{mod}":
                log(f"overview/{folder}: skipped (tools/plots/{mod}.py not added yet)")
                continue
            raise
        d = os.path.join(out, "overview", folder)
        os.makedirs(d, exist_ok=True)
        try:
            done[folder] = m.make(ctx, d)
            log(f"overview/{folder}: {len(done[folder] or [])} files")
        except Exception:                                    # noqa: BLE001  one figure failing must not stop the rest
            log(f"overview/{folder}: FAILED\n{traceback.format_exc()}")
    log(f"done in {time.time() - t0:.0f} s")
    return {"plots": files, "overview": done}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("submission", help="the submission json (as given to score_agent.py)")
    ap.add_argument("--out", required=True, help="output directory")
    ap.add_argument("--score", help="score json from score_agent.py --out (default: score the submission now)")
    ap.add_argument("--provenance", help="optional per-unit provenance json (decline reasons)")
    ap.add_argument("--model-name", help='name used in titles and captions (default: "the model")')
    ap.add_argument("--model-desc-msk", help='short description of the musculoskeletal model, e.g. "OpenSim trunk model"')
    ap.add_argument("--model-desc-fe", help='short description of the finite element model, e.g. "FEBio T1-S1 spine model"')
    ap.add_argument("--answers", help="answers.json (default: site/data/answers.json)")
    a = ap.parse_args(argv)
    make_all(a.submission, a.out, a.score, a.provenance, a.model_name, a.model_desc_msk, a.model_desc_fe, a.answers)


if __name__ == "__main__":
    main()
