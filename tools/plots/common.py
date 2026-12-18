"""Shared pieces of the SpineBench validation plots: paths, palette, the submission context and the readers that
read bands and model values exactly as tools/score_agent.py scores them.

Every figure module takes one `Context` (built by make_all.py) and an output directory; nothing here is tied to a
particular model or run.
"""
import json
import os
import sys
from pathlib import Path

import numpy as np

TOOLS = Path(__file__).resolve().parent.parent           # SpineBench/tools
ROOT = TOOLS.parent                                      # SpineBench
DATA = ROOT / "site" / "data"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
import score_agent as SA                                  # noqa: E402  (the scorer's own band and pass rules)

# ------------------------------------------------------------------------------------------------ cards
MSK = ["lumbar_idp_invivo", "thoracic_idp_invivo", "flexion_relaxation", "emg_load_holding", "maximal_exertions",
       "implant_loads_invivo"]
FE = ["lumbar_rom", "thoracic_rom", "lumbar_resection", "thoracic_resection", "idp_invitro", "facet_forces",
      "segment_stiffness"]
TIS = ["annulus_tissue", "ligament_tissue", "ribcage_tissue"]
ORDER = MSK + FE + TIS

# ------------------------------------------------------------------------------------------------ palette
INK, MUTED, GRID = "#1f1f1e", "#6b6a64", "#ecebe6"
C1, C2, CF, CNA = "#2a78d6", "#1baf7a", "#eb6834", "#c9c8c0"      # within 1 SD, within 2 SD only, outside, n/a
B1, B2 = "#a9a8a0", "#e2e1db"                                     # 1 SD band, 2 SD band
SPINE = "#c3c2b7"


def use_arial():
    """Register Arial from the Windows fonts when it is there (WSL); matplotlib falls back to DejaVu Sans."""
    from matplotlib import font_manager
    for f in ("arial.ttf", "arialbd.ttf", "ariali.ttf"):
        p = os.path.join("/mnt/c/Windows/Fonts", f)
        if os.path.exists(p):
            try:
                font_manager.fontManager.addfont(p)
            except Exception:                                     # noqa: BLE001  (a font is a nicety, never fatal)
                pass


# ------------------------------------------------------------------------------------------------ readers
def get(tree, path):
    for k in path:
        if not isinstance(tree, dict) or k not in tree:
            return None
        tree = tree[k]
    return tree


def is_curve(v):
    return isinstance(v, list) and bool(v) and isinstance(v[0], (list, tuple))


def model_at(v, x):
    """Model value at band x: a number as is, a curve [[x, y], ...] interpolated (None outside its range)."""
    if v is None:
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    if isinstance(v, dict) and len(v) == 1:
        return model_at(next(iter(v.values())), x)
    if is_curve(v):
        try:
            X = np.array([p[0] for p in v], float)
            Y = np.array([p[1] for p in v], float)
        except (TypeError, ValueError, IndexError):
            return None
        ok = np.isfinite(X) & np.isfinite(Y)
        X, Y = X[ok], Y[ok]
        if not len(X) or x is None or x < X.min() - 1e-9 or x > X.max() + 1e-9:
            return None
        o = np.argsort(X)
        return float(np.interp(x, X[o], Y[o]))
    return None


def pearson(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() < 3 or np.std(x[ok]) < 1e-12 or np.std(y[ok]) < 1e-12:
        return None, int(ok.sum())
    return float(np.corrcoef(x[ok], y[ok])[0, 1]), int(ok.sum())


def msk_floor(card, unit):
    return lambda c: max(SA.ABS_FLOOR.get(unit, 0.0), SA.REL_FLOOR.get(card, 0.0) * abs(c))


def msk_bands(card, t, k, per_subject=False):
    """The scorer's bands of one MSK task, k = 1 or 2 SD: ("pooled" | "studies", [(label, lo, hi, centre, subject)])
    -- the pooled band where the task has one (and the answer is one number), else one band per reference
    (score_agent.ref_band with the unit / IDP floors), as score_task reads them."""
    unit = t.get("unit") or ""
    floor = msk_floor(card, unit)
    p = t.get("pooled") or {}
    pm, ps = SA.num(p.get("mean")), SA.num(p.get("sd"))
    if pm is not None and not per_subject:
        half = k * max(ps or 0.0, floor(pm))                     # as score_task
        return "pooled", [("pooled", pm - half, pm + half, pm, None)]
    out = []
    for r in t.get("refs") or []:
        bb = SA.ref_band(r, floor, k)
        if bb:
            out.append((r.get("study"), bb[0], bb[1], bb[2], SA.subject_key(r)))
    return "studies", out


# ------------------------------------------------------------------------------------------------ the context
class Context:
    """One submission with its score (and optionally provenance), plus the benchmark data, read once."""

    def __init__(self, submission, score, provenance=None, model_name=None, desc_msk=None, desc_fe=None,
                 answers_path=None, tasks_path=None):
        self.A = json.loads(Path(answers_path or DATA / "answers.json").read_text(encoding="utf-8"))
        self.TASKS = {}
        for line in Path(tasks_path or DATA / "agent_tasks.jsonl").read_text(encoding="utf-8").splitlines():
            if line.strip():
                c = json.loads(line)
                self.TASKS[c.get("card") or c.get("id")] = c
        cards = {cid: {"tasks": t, "sims": (self.A.get("simulations") or {}).get(cid) or {}}
                 for cid, t in self.A["answers"].items()}
        self.M = SA.normalise(submission or {}, cards, None)      # {card: {unit: answer}}, as the scorer reads it
        self.SC = score
        self.R, self.S, self.OV = score["results"], score["summary"], score["overall"]
        self.PV = provenance if isinstance(provenance, dict) and provenance else None
        self.has_prov = self.PV is not None
        self.default_name = not model_name
        self.name = model_name or "the model"
        self.Name = model_name or "The model"
        self.desc_msk = desc_msk or ""
        self.desc_fe = desc_fe or ""

    # ------------------------------------------------------------------ units
    def units(self, card):
        """All scoring units of a card, in benchmark order."""
        if card in MSK:
            return list((self.A["answers"].get(card) or {}))
        return list((self.A["simulations"].get(card) or {}))

    def res(self, card, uid):
        return (self.R.get(card) or {}).get(uid) or {}

    def answered(self, card, uid):
        """As the scorer counts it (summary "answered")."""
        r = self.res(card, uid)
        if card in MSK:
            return r.get("value") is not None or str(r.get("hits", "")).endswith("subjects")
        return bool(r.get("answered"))

    def status(self, card, uid):
        """2 = pass (1 SD), 1 = pass within 2 SD only, 0 = fail / not answered."""
        r = self.res(card, uid)
        return 2 if r.get("pass") else (1 if r.get("pass_2sd") else 0)

    def state(self, card, uid):
        """"p1" | "p2" | "out" | "na"."""
        st = self.status(card, uid)
        if st == 2:
            return "p1"
        if st == 1:
            return "p2"
        return "out" if self.answered(card, uid) else "na"

    # ------------------------------------------------------------------ why not answered (optional provenance)
    def reason_text(self, card, uid):
        if not self.has_prov:
            return ""
        pv = (self.PV.get(card) or {}).get(uid) or {}
        return str(pv.get("reason") or "") if isinstance(pv, dict) else ""

    # ------------------------------------------------------------------ FE / tissue
    def sim_outputs(self, card, sid):
        """[(output, model answer, [(x, lo1, hi1, lo2, hi2, centre, model at x)])] of one simulation."""
        sim = self.A["simulations"][card][sid]
        ms = (self.M.get(card) or {}).get(sid)
        out = []
        for o in sim["outputs"]:
            mv = get(ms, o["path"]) if isinstance(ms, dict) else None
            if mv is None and len(sim["outputs"]) == 1:
                mv = ms
            b2 = {(p[0] if p[0] is None else round(float(p[0]), 9)): p for p in (o.get("band_2sd") or o["band"])}
            pts = []
            for x, lo, hi, mid in o["band"]:
                q = b2.get(x if x is None else round(float(x), 9), [x, lo, hi, mid])
                pts.append((x, lo, hi, q[1], q[2], mid, model_at(mv, x)))
            out.append((o, mv, pts))
        return out

    def fe_output(self, card, sid, path):
        """One FE output by path: (rows [(x, lo1, hi1, lo2, hi2, mean)], model answer) or None when the benchmark
        has no such output."""
        sim = (self.A["simulations"].get(card) or {}).get(sid)
        if not sim:
            return None
        for o, mv, pts in self.sim_outputs(card, sid):
            if list(o["path"]) == list(path):
                return [p[:6] for p in pts], mv
        return None

    # ------------------------------------------------------------------ MSK
    def msk_value(self, card, tid):
        t = self.A["answers"][card][tid]
        return SA.unwrap((self.M.get(card) or {}).get(tid), t.get("output"))

    def msk_study(self, card, tid, study):
        """One MSK task read against one study's reference (ref_band, 1 and 2 SD): (lo1, hi1, lo2, hi2, mean,
        model value for that study or None), or None when the benchmark has no such reference."""
        t = (self.A["answers"].get(card) or {}).get(tid)
        if not t:
            return None
        r = next((r for r in t.get("refs") or [] if r.get("study") == study), None)
        if r is None:
            return None
        fl = msk_floor(card, t.get("unit") or "")
        b1, b2 = SA.ref_band(r, fl, 1.0), SA.ref_band(r, fl, SA.K_RELAXED)
        if not b1 or not b2:
            return None
        v = self.msk_value(card, tid)
        if isinstance(v, dict):
            v = v.get(SA.subject_key(r) or "", v.get(study))
        return b1[0], b1[1], b2[0], b2[1], b1[2], SA.num(v)

    def msk_r(self, card):
        """Pearson r of the model with the measured means over all answered tasks of a card (per task: the pooled
        mean, else the mean of the reference centres the scorer reads against)."""
        xs, ys = [], []
        for tid, t in (self.A["answers"].get(card) or {}).items():
            v = self.msk_value(card, tid)
            if v is None:
                continue
            fl = msk_floor(card, t.get("unit") or "")
            p = t.get("pooled") or {}
            if not isinstance(v, dict) and SA.num(p.get("mean")) is not None:
                if SA.num(v) is None:
                    continue
                xs.append(SA.num(p["mean"]))
                ys.append(SA.num(v))
                continue
            cs, vs = [], []
            for r in t.get("refs") or []:
                b = SA.ref_band(r, fl, 1.0)
                if not b:
                    continue
                if isinstance(v, dict):
                    x = SA.num(v.get(SA.subject_key(r) or "", v.get(r.get("study"))))
                    if x is None:
                        continue
                    vs.append(x)
                cs.append(b[2])
            y = np.mean(vs) if vs else (SA.num(v) if not isinstance(v, dict) else None)
            if cs and y is not None:
                xs.append(np.mean(cs))
                ys.append(y)
        r, n = pearson(xs, ys)
        return r, n


def save_all(fig, stem, dpi=300, **kw):
    """stem.png / .svg / .pdf."""
    for ext in ("png", "svg", "pdf"):
        fig.savefig(f"{stem}.{ext}", dpi=dpi if ext == "png" else kw.pop("vector_dpi", None) or dpi, **kw)


def write_caption(path, text):
    Path(path).write_text(text.rstrip() + "\n", encoding="utf-8")


def join_and(items):
    items = list(items)
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " and " + items[-1]


def sgn(v, nd=2):
    return f"{v:+.{nd}f}".replace("-", "−")
