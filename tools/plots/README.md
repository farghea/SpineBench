# SpineBench validation plots

Makes the full set of validation plots for **any** scored SpineBench submission: the per-test plots of every card,
the scorecard and the summary figures. Bands, pass marks and per-test rules are read with the scorer's own code
(`tools/score_agent.py`), so the plots always agree with the score.

## Run

```bash
# score and plot in one go (writes DIR/score.json, then the plots)
python tools/plots/make_all.py submission.json --out DIR \
    [--score score.json] [--provenance provenance.json] \
    [--model-name NAME] [--model-desc-msk TEXT] [--model-desc-fe TEXT]

# or from the scorer: score as usual, then plot the same submission and score
python tools/score_agent.py submission.json --out score.json --plots DIR
```

Example (the SpineTwin run):

```bash
python tools/plots/make_all.py final_answers.json --out results/ --score final_score.json \
    --provenance final_provenance.json --model-name SpineTwin \
    --model-desc-msk "OpenSim trunk model" --model-desc-fe "FEBio T1-S1 spine model, no rib cage"
```

Needs Python 3 with numpy and matplotlib, and the benchmark data in `site/data/` (`answers.json`,
`agent_tasks.jsonl`). A full run takes well under a minute (scoring included).

## Inputs

| input | required | what |
|---|---|---|
| `submission.json` | yes | the answers, in any form `score_agent.py` accepts |
| `--score` | no | the scorer's report (`score_agent.py --out`). Without it the submission is scored here exactly as the scorer's CLI does and written to `DIR/score.json` |
| `--provenance` | no | the agent's per-unit provenance `{card: {unit: {"status", "reason", ...}}}`. Its decline reasons are quoted in the scorecard notes and in the card plots ("Not shown: ... not answered: <reason>"). Without it unanswered units are simply "not answered" |
| `--model-name` | no | used in titles, legends and captions (default: "the model" / "Model") |
| `--model-desc-msk`, `--model-desc-fe` | no | short descriptions of the musculoskeletal and finite element models, used in the anatomy subtitle and the key-results caption |
| `--answers` | no | another `answers.json` (default `site/data/answers.json`) |

`score_agent.py --plots DIR` uses the defaults for the optional inputs; call `make_all.py` for names and provenance.

## Outputs

```
DIR/score.json                       only when scored by make_all.py
DIR/scorecard.md                     one row per test (FE, tissue) or per study (MSK), with 1 SD / 2 SD marks
DIR/plots/00_summary.png             every scoring unit as one square, coloured by result
DIR/plots/NN_<card>*.png             per card (see below)
DIR/plots/99_scorecard_p*.png        the scorecard as figures
DIR/overview/3_anatomy/              figure.png/.svg/.pdf, caption.md
DIR/overview/5_key_results/          figure.png/.svg/.pdf, panel_a..f.png/.svg/.pdf, caption.md
```

### Per-card plots (`cards.py`)

- **MSK cards** (`01`-`06`): one column per task, one bar per band the scorer reads (pooled mean ± SD, else one bar
  per study; dark = ±1 SD, light = ±2 SD), the model as a dot (blue pass, green within 2 SD only, orange fail), and
  r(model, measured means) per output. Large cards are split into pages (`_p1`, `_p2`, ...).
- **FE and tissue cards** (`07`-`16`): `_curves` (one panel per swept output: band, model curve, the band points
  coloured by result, a test schematic beside it), `_values` (single-value outputs as bars with the model dot,
  off-axis values printed), `_levels` (FE: % of band points inside 1 SD per test and spinal level).
- A card without any answered unit gets no card figure (it still appears in the summary and the scorecard).

### Anatomical map (`fig_anatomy.py`)

A side view of trunk and spine (the SpineTwin reference geometry in `data/anatomy_geometry.json`; the same drawing
for every submission) with each structure tinted by its pooled units (blue: at least half within 1 SD, green: at
least half within 2 SD, orange otherwise, grey: nothing answered) and a callout per structure with the per-card
1 SD / 2 SD counts and bars. The headline ("<model> reproduces ...") and the "strongest agreement" line rank the
cards by share of units within 2 SD; the disc-pressure r values are computed from the submission; the notes
(rib cage, ligaments, implant scope, stiffness bias) are computed from the score and, when given, the provenance
reasons; without provenance unanswered units are "not answered". `data/build_geometry.py` rebuilds the geometry
file from the SpineTwin meshes; it is a maintainer script and is **not** needed to make the plots.

### Key results (`fig_key_results.py`)

Six fixed comparisons, chosen to show strengths and weaknesses side by side: (a) in vivo L4-L5 disc pressure over
11 postures (Wilke 2001), (b) L4-L5 flexion-extension ROM under pure moments, (c) L4-L5 extension ROM after stepwise
resection, (d) axial stiffness vs preload, (e) longissimus EMG while holding loads (Elrich 2004), (f) facet force in
seven load cases. Every title, pass mark, number and caption sentence is computed from the submission (e.g.
"Disc pressure follows posture (r = 0.91)" needs r >= 0.8; "Back-muscle activity 7-12x too low" is the measured /
model ratio). A test the submission did not answer is drawn as its band with "not answered"; values far off the band
are drawn at the axis edge with their value; the schematic moves to a free corner (or is left out) when data would
cover it. Layout problems (text outside the figure, overlapping texts) are printed as warnings, never fatal.

## Code

| file | what |
|---|---|
| `make_all.py` | CLI and `make_all()`; scores when no score is given; runs every module below |
| `common.py` | repo-relative paths, palette, `Context` (submission, score, provenance, benchmark data) and the readers shared with the scorer's rules (MSK bands via `score_agent.ref_band` with the unit / IDP floors, FE bands from `answers.json`, model curves read at the band x by linear interpolation, never extrapolated) |
| `cards.py` | per-card plots, summary and scorecard |
| `fig_anatomy.py` | the anatomical map |
| `fig_key_results.py` | the key-results figure and its six standalone panels |
| `data/anatomy_geometry.json` | the side-view drawing (outlines, shading, anchors; mm) |
| `data/build_geometry.py` | maintainer only: rebuilds `anatomy_geometry.json` (needs plan_agent, scipy, contourpy) |

## Adding a figure

`make_all.OVERVIEW` lists the overview figures as `(folder, module)`; a listed module that does not exist is skipped
with a note. To add a figure:

1. put the module in `tools/plots/` with `make(ctx, out_dir) -> list of written files`, writing
   `figure.png/.svg/.pdf` and `caption.md` into `out_dir`;
2. put its data (e.g. the anatomy geometry file) in `tools/plots/data/` and open it relative to the module
   (`Path(__file__).parent / "data" / ...`);
3. read results only through `ctx` (`ctx.S`, `ctx.R`, `ctx.state(card, unit)`, `ctx.sim_outputs(...)`,
   `ctx.msk_study(...)`, `ctx.name`, ...), so it works for any submission and without provenance.

A module that raises is reported and skipped; the other figures are still written.
