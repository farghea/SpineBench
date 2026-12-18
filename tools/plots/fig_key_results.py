"""SpineBench key results at a glance: six panels (model vs experiment) plus each panel as a standalone figure.

Panels (fixed test ids, the "balanced" set): (a) in vivo lumbar disc pressure over 11 postures (Wilke 2001),
(b) L4-L5 flexion-extension ROM under pure moments, (c) L4-L5 extension ROM after stepwise resection,
(d) lumbar axial stiffness vs preload, (e) longissimus EMG while holding loads (Elrich 2004), (f) facet force in
seven load cases. Each panel: the experimental band (dark = mean +/- 1 SD, the scored band; light = +/- 2 SD), the
model (blue line / points; point colour = inside 1 SD, inside 2 SD only, outside), a small schematic of the test, a
one-line takeaway computed from the data, and a pass mark. A test the submission did not answer is drawn as its band
with "not answered".

Data are read exactly as the scorer reads them:
  FE      answers.json["simulations"][card][sim]["outputs"][i] -> band / band_2sd, model = submission[card][sim][path]
  MSK     answers.json["answers"][card][task]["refs"] -> score_agent.ref_band (with the scorer's unit / IDP floors)
  card    score["summary"][card] (units passed in the whole card)
make(ctx, out_dir) writes figure.png/.svg/.pdf, panel_a..f.png/.svg/.pdf and caption.md into out_dir.
"""
import os
import sys
import textwrap

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt                                     # noqa: E402
import numpy as np                                                  # noqa: E402
from matplotlib.lines import Line2D                                  # noqa: E402
from matplotlib.patches import Circle, FancyArrowPatch, FancyBboxPatch, Patch, Rectangle   # noqa: E402

from .common import INK, MUTED, GRID, SPINE, B1, B2, C1 as MODEL, C2 as IN2, CF as OUT, use_arial, join_and, \
    model_at   # noqa: E402

BONE, BONE_EC, DISC = "#e4e3dd", "#8d8c85", "#c9c8c0"
RC = {"font.family": ["Arial", "DejaVu Sans"], "font.size": 7, "axes.linewidth": 0.6, "axes.edgecolor": SPINE,
      "axes.labelcolor": INK, "axes.labelsize": 7, "xtick.color": MUTED, "ytick.color": MUTED,
      "xtick.labelcolor": INK, "ytick.labelcolor": INK, "xtick.labelsize": 6.5, "ytick.labelsize": 6.5,
      "xtick.major.width": 0.6, "ytick.major.width": 0.6, "xtick.major.size": 2.5, "ytick.major.size": 2.5,
      "xtick.major.pad": 2, "ytick.major.pad": 2, "axes.spines.top": False, "axes.spines.right": False,
      "axes.labelpad": 3, "svg.fonttype": "path", "pdf.fonttype": 42, "figure.facecolor": "white",
      "axes.facecolor": "white", "savefig.facecolor": "white"}

CTX = None                                                          # bound by make()


# ------------------------------------------------------------------------------------------------ helpers
def pcol(v, lo1, hi1, lo2, hi2):
    if v is None:
        return None
    if lo1 - 1e-9 <= v <= hi1 + 1e-9:
        return MODEL
    if lo2 - 1e-9 <= v <= hi2 + 1e-9:
        return IN2
    return OUT


def fnum(v):
    return None if v is None or not np.isfinite(v) else float(v)


def card_ctx(c):
    """Context for the pass mark: how the whole benchmark card (all its tests or tasks) scored."""
    s = CTX.S.get(c) or {}
    return f"card {s.get('passed', 0)}/{s.get('units', 0)}"


def fit_lim(default, band, model, pad=0.06):
    """Axis limits: the default range, widened to every band value and to model values that are not far off
    (beyond 1.5 band spans from the band they are drawn at the axis edge, see dot)."""
    lo, hi = default
    b = [v for v in band if v is not None and np.isfinite(v)]
    if b:
        blo, bhi = min(b), max(b)
        span = max(bhi - blo, 1e-9)
        m = [v for v in model if v is not None and np.isfinite(v) and blo - 1.5 * span <= v <= bhi + 1.5 * span]
        lo2, hi2 = min([blo] + m), max([bhi] + m)
        if lo2 < lo or hi2 > hi:
            r = max(hi2, hi) - min(lo2, lo)
            lo, hi = min(lo, lo2 - pad * r if lo2 < lo else lo), max(hi, hi2 + pad * r if hi2 > hi else hi)
    return lo, hi


def same_lim(a, b):
    return abs(a[0] - b[0]) < 1e-12 and abs(a[1] - b[1]) < 1e-12


def set_x(ax, default, lim, ticks):
    ax.set_xlim(*lim)
    if same_lim(default, lim):
        ax.set_xticks(ticks)


def set_y(ax, default, lim, ticks):
    ax.set_ylim(*lim)
    if same_lim(default, lim):
        ax.set_yticks(ticks)


def dot(ax, x, y, col, ms=4.6, z=6, horizontal=False):
    """A model point; a point beyond the axis is drawn as a triangle at the edge with its value."""
    if y is None or x is None or col is None:
        return
    if horizontal:                                                    # value on x
        lo, hi = sorted(ax.get_xlim())
        if lo <= x <= hi:
            ax.plot(x, y, "o", ms=ms, color=col, mec="white", mew=0.7, zorder=z, clip_on=False)
        else:
            e = hi if x > hi else lo
            ax.plot(e, y, ">" if x > hi else "<", ms=ms, color=col, zorder=z, clip_on=False)
            ax.text(e - 0.01 * (hi - lo) if x > hi else e + 0.01 * (hi - lo), y - 0.32, fmt_off(x), fontsize=5.5,
                    color=col, ha="right" if x > hi else "left", va="bottom")
        return
    lo, hi = sorted(ax.get_ylim())
    if lo <= y <= hi:
        ax.plot(x, y, "o", ms=ms, color=col, mec="white", mew=0.7, zorder=z, clip_on=False)
    else:
        e = hi if y > hi else lo
        ax.plot(x, e, "^" if y > hi else "v", ms=ms, color=col, zorder=z, clip_on=False)
        ax.text(x, e - 0.03 * (hi - lo) if y > hi else e + 0.03 * (hi - lo), fmt_off(y), fontsize=5.5, color=col,
                ha="center", va="top" if y > hi else "bottom")


def model_line(ax, xs, ys, **kw):
    pts = [(x, y) for x, y in zip(xs, ys) if x is not None and y is not None]
    if len(pts) > 1:
        lo, hi = sorted(ax.get_ylim())
        X = np.array([p[0] for p in pts], float)
        Y = np.clip(np.array([p[1] for p in pts], float), lo, hi)
        ax.plot(X, Y, color=MODEL, lw=1.6, zorder=4, solid_capstyle="round", **kw)


def not_answered(ax):
    ax.text(0.5, 0.5, "not answered", transform=ax.transAxes, ha="center", va="center", fontsize=8, color=MUTED,
            fontweight="bold", zorder=10, bbox=dict(fc="white", ec=SPINE, lw=0.6, pad=3, alpha=0.9))


def mark(n_in, n, answered=True):
    """Pass mark of a panel from the share of its points inside 1 SD (>= 80 % is the benchmark's per-test rule)."""
    if not answered or not n:
        return "–", MUTED, "not answered"
    f = n_in / n
    return (("✓", MODEL, "pass") if f >= 0.8 else ("◐", MUTED, "partly") if f >= 0.5 else ("✗", OUT, "fail"))


# ------------------------------------------------------------------------------------------------ schematics
def _arrow(ax, p, q, c=INK, lw=1.0, ms=6, conn="arc3,rad=0", style="-|>"):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle=style, mutation_scale=ms, color=c, lw=lw, connectionstyle=conn,
                                 shrinkA=0, shrinkB=0))


def _vertebra(ax, x, y, w=1.3, h=0.55, post=True):
    ax.add_patch(FancyBboxPatch((x - w / 2, y), w, h, boxstyle="round,pad=0,rounding_size=0.1", fc=BONE,
                                ec=BONE_EC, lw=0.6))
    if post:                                                       # posterior arch / spinous process (to the left)
        ax.add_patch(Rectangle((x - w / 2 - 0.55, y + 0.14), 0.55, 0.27, fc=BONE, ec=BONE_EC, lw=0.5))


def _segment(ax, removed=False, facet=False):
    """Two vertebrae and a disc, anterior to the right, fixed base. Returns the top of the upper vertebra."""
    ax.add_patch(Rectangle((-0.95, -0.32), 2.1, 0.22, fc="none", ec=BONE_EC, hatch="//////", lw=0.5))
    _vertebra(ax, 0.2, -0.1)
    ax.add_patch(FancyBboxPatch((0.2 - 0.6, 0.47), 1.2, 0.2, boxstyle="round,pad=0,rounding_size=0.08", fc=DISC,
                                ec=BONE_EC, lw=0.5))
    _vertebra(ax, 0.2, 0.69, post=not removed)
    if removed:                                                     # the removed posterior elements, dashed, crossed
        ax.add_patch(Rectangle((0.2 - 0.65 - 0.55, 0.83), 0.55, 0.27, fc="none", ec=INK, lw=0.6, ls=(0, (2, 1.4))))
        ax.plot([-0.95, -0.55], [0.78, 1.15], color=INK, lw=1.1, solid_capstyle="round")
        ax.plot([-0.95, -0.55], [1.15, 0.78], color=INK, lw=1.1, solid_capstyle="round")
    if facet:                                                       # the facet joint between the two arches
        ax.add_patch(Circle((-0.73, 0.57), 0.14, fc=INK, ec="white", lw=0.4, zorder=5))
        ax.text(-1.0, 0.57, "facet", fontsize=5.5, color=MUTED, ha="right", va="center")
    return 1.24


def schem_moment(ax, removed=False):
    top = _segment(ax, removed=removed)
    _arrow(ax, (-0.55, top + 0.25), (0.95, top + 0.25), conn="arc3,rad=-0.45", ms=5)
    ax.text(0.2, top + 0.72, "M", ha="center", va="bottom", fontsize=6, color=INK, fontweight="bold")


def schem_resection(ax):
    schem_moment(ax, removed=True)


def schem_axial(ax):
    top = _segment(ax)
    _arrow(ax, (0.2, top + 0.95), (0.2, top + 0.05), ms=5)
    ax.text(0.42, top + 0.55, "F", ha="left", va="center", fontsize=6, color=INK, fontweight="bold")


def schem_facet(ax):
    top = _segment(ax, facet=True)
    _arrow(ax, (-0.55, top + 0.25), (0.95, top + 0.25), conn="arc3,rad=-0.45", ms=5)
    _arrow(ax, (1.45, top + 0.95), (1.45, top + 0.1), ms=5)
    ax.text(0.2, top + 0.72, "M", ha="center", va="bottom", fontsize=6, color=INK, fontweight="bold")
    ax.text(1.6, top + 0.55, "F", ha="left", va="center", fontsize=6, color=INK, fontweight="bold")


def schem_person(ax, kind):
    """Stick figure. kind 'idp': flexed with a box (disc pressure dot); 'emg': upright holding a load in front of
    the thighs (back muscle highlighted)."""
    ang = np.radians(35 if kind == "idp" else 0)
    hip = np.array([0.0, 1.45])
    d = np.array([np.sin(ang), np.cos(ang)])
    sh = hip + 1.25 * d
    ax.plot([-0.12, 0.0, 0.12], [0.0, 1.45, 0.0], color=INK, lw=1.3, solid_capstyle="round", solid_joinstyle="round")
    ax.plot(*zip(hip, sh), color=INK, lw=1.7, solid_capstyle="round")
    ax.add_patch(Circle(sh + 0.33 * d, 0.24, fc="white", ec=INK, lw=1.1))
    if kind == "idp":
        hand = sh + np.array([0.15, -0.85])
        ax.plot(*zip(sh, hand), color=INK, lw=1.1, solid_capstyle="round")
        ax.add_patch(Rectangle(hand + np.array([-0.2, -0.32]), 0.42, 0.32, fc=BONE, ec=BONE_EC, lw=0.6))
        ax.add_patch(Circle(hip + 0.3 * d, 0.13, fc=INK, ec="white", lw=0.4, zorder=5))
    else:
        hand = sh + np.array([0.3, -1.0])
        ax.plot(*zip(sh, hand), color=INK, lw=1.1, solid_capstyle="round")
        ax.add_patch(Rectangle(hand + np.array([-0.08, -0.36]), 0.46, 0.36, fc=BONE, ec=BONE_EC, lw=0.6))
        back = np.array([-0.17, 0.0])
        ax.plot(*zip(hip + back + 0.12 * d, hip + back + 0.95 * d), color=MUTED, lw=2.6, solid_capstyle="round")


def place_schematic(ax, boxes, xs, ys, draw, xlim=(-1.3, 1.9), ylim=(-0.45, 2.45)):
    """Draw the schematic in the first box (axes fraction) that no data sample falls in; none free -> no schematic."""
    ax.figure.canvas.draw()
    xs, ys = np.asarray(xs, float), np.asarray(ys, float)
    ok = np.isfinite(xs) & np.isfinite(ys)
    P = (ax.transData + ax.transAxes.inverted()).transform(np.column_stack([xs[ok], ys[ok]])) if ok.any() \
        else np.zeros((0, 2))
    for box in boxes:
        x0, y0, w, h = box
        if not ((P[:, 0] > x0) & (P[:, 0] < x0 + w) & (P[:, 1] > y0) & (P[:, 1] < y0 + h)).any():
            ia = ax.inset_axes(box)
            ia.set_xlim(*xlim)
            ia.set_ylim(*ylim)
            ia.set_aspect("equal", adjustable="box", anchor="C")
            ia.axis("off")
            draw(ia)
            ia.patch.set_alpha(0)
            return box
    return None


def band_samples(x, lo, hi, n=40):
    """Dense samples of a band polygon (for place_schematic)."""
    xs, ys = [], []
    X = np.linspace(min(x), max(x), 200)
    o = np.argsort(x)
    L, H = np.interp(X, np.asarray(x)[o], np.asarray(lo)[o]), np.interp(X, np.asarray(x)[o], np.asarray(hi)[o])
    for f in np.linspace(0, 1, n):
        xs.extend(X)
        ys.extend(L + f * (H - L))
    return np.array(xs), np.array(ys)


def other_boxes(box):
    """The preferred box first, then the other three corners of the axes."""
    x0, y0, w, h = box
    cands = [box, [1 - w - 0.01, y0, w, h], [x0, 0.02, w, h], [1 - w - 0.01, 0.02, w, h]]
    out = []
    for c in cands:
        if c not in out:
            out.append(c)
    return out


# ------------------------------------------------------------------------------------------------ panel frame
def frame(ax, grid_axis="both"):
    ax.grid(axis=grid_axis, color=GRID, lw=0.6, zorder=0)
    ax.set_axisbelow(True)
    ax.tick_params(length=2.5)


def hbar(ax, y, lo1, hi1, lo2, hi2, c, h=0.62):
    ax.add_patch(Rectangle((lo2, y - h / 2), hi2 - lo2, h, fc=B2, ec="none", zorder=1))
    ax.add_patch(Rectangle((lo1, y - h / 2), hi1 - lo1, h, fc=B1, ec="none", zorder=2))
    ax.plot([c, c], [y - h / 2, y + h / 2], color=INK, lw=0.9, zorder=3, solid_capstyle="butt")


def vbar(ax, x, lo1, hi1, lo2, hi2, c, w=0.5):
    ax.add_patch(Rectangle((x - w / 2, lo2), w, hi2 - lo2, fc=B2, ec="none", zorder=1))
    ax.add_patch(Rectangle((x - w / 2, lo1), w, hi1 - lo1, fc=B1, ec="none", zorder=2))
    ax.plot([x - w / 2, x + w / 2], [c, c], color=INK, lw=0.9, zorder=3, solid_capstyle="butt")


def band_curve(ax, x, lo1, hi1, lo2, hi2, mid):
    ax.fill_between(x, lo2, hi2, color=B2, lw=0, zorder=1)
    ax.fill_between(x, lo1, hi1, color=B1, lw=0, zorder=2)
    ax.plot(x, mid, color=INK, lw=0.6, zorder=3)


def missing_panel(ax, what):
    """The benchmark has no such test (answers.json changed): an empty panel, never a crash."""
    ax.text(0.5, 0.5, f"{what}\nnot in this benchmark version", transform=ax.transAxes, ha="center", va="center",
            fontsize=7, color=MUTED)
    ax.set_xticks([])
    ax.set_yticks([])
    return dict(title=what, n_in=0, n=0, answered=False, context="", cols=set(), line=False,
                caption=f"{what}: not in this benchmark version.", topic=what)


def outlier_text(rows, unit, fmt="{:.2f}"):
    """'Lying prone and lying on side are overestimated (model 0.19 vs 0.10-0.12 MPa)' for rows outside 2 SD."""
    bits = []
    for word, test in (("overestimated", lambda v, c: v > c), ("underestimated", lambda v, c: v < c)):
        rr = [r for r in rows if r[6] is not None and pcol(r[6], *r[1:5]) == OUT and test(r[6], r[5])]
        if not rr:
            continue
        labs = [r[0] for r in rr]
        if any("," in lab for lab in labs):                       # labels with commas: list them in brackets
            labs = [f"{len(rr)} case{'s' if len(rr) > 1 else ''} ({'; '.join(labs)})"]
        else:
            labs = [labs[0]] + [lab[:1].lower() + lab[1:] for lab in labs[1:]]
        mv = sorted({fmt.format(r[6]) for r in rr}, key=float)
        me = sorted({fmt.format(r[5]) for r in rr}, key=float)
        rng = lambda v: v[0] if len(v) == 1 else f"{v[0]}-{v[-1]}"     # noqa: E731
        bits.append(f"{join_and(labs)} {'is' if len(rr) == 1 else 'are'} {word} (model {rng(mv)} vs "
                    f"{rng(me)} {unit})")
    return ". ".join(bits)


# =============================================================================================== panels
# Each panel draws into one axes and returns its header / legend / caption information.
def rows_panel(ax, rows, xlabel, xdef, xticks, box, draw_schem, schem_lims, sort=True):
    """Tests as rows: band per row, model dot (rows with no model value: band only)."""
    if sort:
        rows = sorted(rows, key=lambda r: r[5])
    lim = fit_lim(xdef, [v for r in rows for v in r[1:6]], [r[6] for r in rows])
    set_x(ax, xdef, lim, xticks)
    n_in, cols = 0, set()
    for i, (lab, lo1, hi1, lo2, hi2, c, v) in enumerate(rows):
        hbar(ax, i, lo1, hi1, lo2, hi2, c)
        col = pcol(v, lo1, hi1, lo2, hi2)
        n_in += col == MODEL
        if col:
            cols.add(col)
        dot(ax, v, i, col, horizontal=True)
    frame(ax, "x")
    ax.set_yticks(range(len(rows)), [r[0] for r in rows])
    ax.tick_params(axis="y", length=0, labelsize=6.5)
    ax.set_ylim(len(rows) - 0.4, -0.6)
    ax.set_xlabel(xlabel)
    ax.spines["left"].set_visible(False)
    answered = any(r[6] is not None for r in rows)
    if not answered:
        not_answered(ax)
    xs = np.concatenate([[lo2, hi2, np.nan if v is None else v] for _, _, _, lo2, hi2, _, v in rows])
    ys = np.repeat(np.arange(len(rows)), 3).astype(float)
    place_schematic(ax, other_boxes(box), xs, ys, draw_schem, *schem_lims)
    return rows, n_in, cols, answered


def panel_a(ax):
    card, study = "lumbar_idp_invivo", "wilke2001"
    post = [("lie_prone", "Lying prone"), ("lie_side", "Lying on side"), ("sit_erect", "Sitting erect"),
            ("standing", "Standing"), ("sit_relaxed", "Sitting relaxed"), ("sit_flex20", "Sitting bent 20°"),
            ("flex30", "Trunk flexion 30°"), ("hold_close", "20 kg at chest"), ("flex_full", "Full flexion"),
            ("hold_away", "20 kg at 60 cm"), ("lift_stoop", "Stoop lift 20 kg")]
    rows = [(lab,) + CTX.msk_study(card, tid, study) for tid, lab in post if CTX.msk_study(card, tid, study)]
    if not rows:
        return missing_panel(ax, "Lumbar disc pressure")
    rows, n_in, cols, answered = rows_panel(ax, rows, "L4-L5 intradiscal pressure (MPa)", (0, 3.6), [0, 1, 2, 3],
                                            [0.6, 0.6, 0.4, 0.4], lambda a_: schem_person(a_, "idp"),
                                            ((-1.0, 1.7), (-0.15, 3.35)))
    r, nr = CTX.msk_r(card)
    n = len(rows)
    n2 = sum(pcol(x[6], *x[1:5]) in (MODEL, IN2) for x in rows)
    rtxt = f" (r = {r:.2f})" if r is not None else ""
    if not answered:
        title = "Disc pressure vs posture"
    elif r is not None and r >= 0.8 and n_in / n >= 0.5:
        title = f"Disc pressure follows posture{rtxt}"
    elif r is not None and r >= 0.5:
        title = f"Disc pressure partly follows posture{rtxt}"
    else:
        title = f"Disc pressure does not follow posture{rtxt}"
    out = outlier_text(rows, "MPa")
    cap = (f"In vivo L4-L5 disc pressure (Wilke 2001, one volunteer) across {n} postures, from lying to a 20 kg stoop "
           f"lift, sorted by the measured mean: ")
    if answered:
        cap += f"{n_in} of {n} inside ±1 SD and {n2 - n_in} more inside ±2 SD"
        cap += (f"; r = {r:.2f} over all {nr} answered lumbar disc pressure tasks." if r is not None else ".")
        cap += (f" {out}." if out else "")
    else:
        cap += "not answered by this submission."
    return dict(title=title, n_in=n_in, n=n, answered=answered, context=card_ctx(card), cols=cols, line=False,
                caption=cap, topic="in vivo disc pressure")


def panel_b(ax):
    card = "lumbar_rom"
    n_in = n = 0
    allx, ally, cols, ys_all, bands, dev = [], [], set(), [], [], []
    got = []
    for sid, sgn in (("flex_none", 1), ("ext_none", -1)):
        fo = CTX.fe_output(card, sid, ["rom_segmental", "L4-L5"])
        if fo:
            got.append((sid, sgn, fo))
    if not got:
        return missing_panel(ax, "L4-L5 range of motion")
    ydef = (-9.5, 14.5)
    for sid, sgn, (rows, mv) in got:
        for r in rows:
            v = model_at(mv, r[0])
            bands += [sgn * r[k] for k in (3, 4)]
            ys_all.append(None if v is None else sgn * v)
    ylim = fit_lim(ydef, bands, ys_all)
    set_y(ax, ydef, ylim, [-5, 0, 5, 10])
    xdef = (-10.8, 10.8)
    xmax = max(abs(r[0]) for _, _, (rows, _) in got for r in rows)
    xlim = xdef if xmax <= 10.8 else (-xmax * 1.08, xmax * 1.08)
    set_x(ax, xdef, xlim, [-10, -5, 0, 5, 10])
    answered = False
    for sid, sgn, (rows, mv) in got:
        x = np.array([r[0] for r in rows], float) * sgn
        lo1, hi1, lo2, hi2, mid = (np.array([r[k] for r in rows], float) * sgn for k in (1, 2, 3, 4, 5))
        if sgn < 0:
            lo1, hi1, lo2, hi2 = hi1, lo1, hi2, lo2
        band_curve(ax, x, lo1, hi1, lo2, hi2, mid)
        bx, by = band_samples(x, lo2, hi2)
        allx.append(bx)
        ally.append(by)
        vals = [model_at(mv, r[0]) for r in rows]
        if any(v is not None for v in vals):
            answered = True
            mc = curve_array(mv)
            if mc is not None:
                ax.plot(mc[:, 0] * sgn, np.clip(mc[:, 1] * sgn, *sorted(ax.get_ylim())), color=MODEL, lw=1.6,
                        zorder=4, solid_capstyle="round")
                allx.append(mc[:, 0] * sgn)
                ally.append(mc[:, 1] * sgn)
        for r, v in zip(rows, vals):
            col = pcol(v, r[1], r[2], r[3], r[4])
            n_in += col == MODEL
            n += 1
            if col:
                cols.add(col)
                dev.append(np.sign(v - r[5]) if col != MODEL else 0)
            dot(ax, r[0] * sgn, None if v is None else v * sgn, col)
    ax.axhline(0, color=SPINE, lw=0.6, zorder=1)
    ax.axvline(0, color=SPINE, lw=0.6, zorder=1)
    ax.set_xlabel("Pure moment (N·m)")
    ax.set_ylabel("L4-L5 rotation (°)")
    ax.text(0.02, 0.02, "extension", transform=ax.transAxes, fontsize=6.3, color=MUTED, ha="left", va="bottom")
    ax.text(0.98, 0.02, "flexion", transform=ax.transAxes, fontsize=6.3, color=MUTED, ha="right", va="bottom")
    frame(ax)
    if not answered:
        not_answered(ax)
    place_schematic(ax, other_boxes([0.02, 0.56, 0.36, 0.42]), np.concatenate(allx), np.concatenate(ally),
                    schem_moment)
    s = CTX.S.get(card) or {}
    if not answered:
        title = "L4-L5 flexibility"
    elif n_in == n:
        title = "L4-L5 flexibility inside the band"
    elif n_in / n >= 0.8:
        title = "L4-L5 flexibility mostly inside the band"
    else:
        hi = sum(d > 0 for d in dev)
        lo = sum(d < 0 for d in dev)
        title = ("L4-L5 more flexible than measured" if hi > lo else "L4-L5 stiffer than measured" if lo > hi
                 else "L4-L5 flexibility partly in the band")
    cap = ("Cadaveric L4-L5 rotation under pure flexion and extension moments (no preload): "
           + ((f"all {n} points inside ±1 SD." if n_in == n else f"{n_in} of {n} points inside ±1 SD.") if answered
              else "not answered by this submission.")
           + f" Over the card, {s.get('passed', 0)} of {s.get('units', 0)} lumbar ROM tests pass "
             f"({s.get('passed_2sd', 0)} within ±2 SD).")
    return dict(title=title, n_in=n_in, n=n, answered=answered, context=card_ctx(card), cols=cols, line=True,
                caption=cap, topic="lumbar segment flexibility")


def panel_c(ax):
    card = "lumbar_resection"
    steps = [("fsu_ssl", "SSL"), ("fsu_isl", "ISL"), ("fsu_lf", "LF"), ("fsu_fc", "FC"), ("fsu_post", "Arch"),
             ("fsu_pll", "PLL"), ("fsu_all", "ALL")]
    data = []
    for sid, lab in steps:
        fo = CTX.fe_output(card, sid, ["rom_pct", "L4-L5", "extension"])
        if fo:
            x, lo1, hi1, lo2, hi2, c = fo[0][0]
            data.append((lab, lo1, hi1, lo2, hi2, c, model_at(fo[1], x)))
    if not data:
        return missing_panel(ax, "Resection")
    ydef = (40, 400)
    ylim = fit_lim(ydef, [v for d in data for v in d[1:6]], [d[6] for d in data])
    set_y(ax, ydef, ylim, [100, 200, 300, 400])
    ax.set_xlim(-0.6, len(data) - 0.4)
    xs, ys, n_in, cols = [], [], 0, set()
    for i, (lab, lo1, hi1, lo2, hi2, c, v) in enumerate(data):
        vbar(ax, i, lo1, hi1, lo2, hi2, c)
        xs += [i - 0.25, i + 0.25, i - 0.25, i + 0.25, i]
        ys += [lo2, lo2, hi2, hi2, np.nan if v is None else v]
    model_line(ax, list(range(len(data))), [d[6] for d in data])
    dev = []
    for i, (lab, lo1, hi1, lo2, hi2, c, v) in enumerate(data):
        col = pcol(v, lo1, hi1, lo2, hi2)
        n_in += col == MODEL
        if col:
            cols.add(col)
            dev.append(0 if col == MODEL else np.sign(v - c))
        dot(ax, i, v, col)
    answered = any(d[6] is not None for d in data)
    ax.axhline(100, color=SPINE, lw=0.6, zorder=1)
    frame(ax, "y")
    ax.set_xticks(range(len(data)), [d[0] for d in data])
    ax.tick_params(axis="x", length=0)
    ax.set_xlabel("Structure removed (cumulative)")
    ax.set_ylabel("L4-L5 extension ROM (% intact)")
    if not answered:
        not_answered(ax)
    place_schematic(ax, other_boxes([0.02, 0.58, 0.36, 0.42]), xs, ys, schem_resection)
    n = len(data)
    if not answered:
        title = "ROM rise after resection"
    elif n_in / n >= 0.8:
        title = "ROM rise after resection tracked"
    elif sum(d < 0 for d in dev) > sum(d > 0 for d in dev):
        title = "ROM rise after resection under-predicted"
    elif sum(d > 0 for d in dev) > sum(d < 0 for d in dev):
        title = "ROM rise after resection over-predicted"
    else:
        title = "ROM rise after resection partly tracked"
    s = CTX.S.get(card) or {}
    last = data[-1]
    cap = (f"L4-L5 extension ROM (% of intact, 7.5 N·m) as the ligaments and the posterior arch are removed step by "
           f"step ({', '.join(d[0] for d in data)}): ")
    if answered:
        cap += f"{n_in} of {n} steps inside ±1 SD"
        if last[6] is not None:
            cap += f"; after the last step (ALL cut) model {last[6]:.0f} % vs measured {last[5]:.0f} %"
        cap += "."
    else:
        cap += "not answered by this submission."
    cap += (f" {s.get('passed', 0)} of the {s.get('answered', 0)} answered lumbar resection tests pass "
            f"({s.get('passed', 0)} of {s.get('units', 0)} in the card).")
    return dict(title=title, n_in=n_in, n=n, answered=answered, context=card_ctx(card), cols=cols, line=True,
                caption=cap, topic="the ROM rise after resection")


def panel_d(ax):
    card = "segment_stiffness"
    fo = CTX.fe_output(card, "axial_vs_preload", ["k_lin", "axial compression"])
    if not fo:
        return missing_panel(ax, "Axial stiffness vs preload")
    rows, mv = fo
    x = np.array([r[0] for r in rows], float)
    lo1, hi1, lo2, hi2, mid = (np.array([r[k] for r in rows], float) for k in (1, 2, 3, 4, 5))
    vals = [model_at(mv, r[0]) for r in rows]
    answered = any(v is not None for v in vals)
    ydef, xdef = (-150, 3600), (-25, 525)
    ylim = fit_lim(ydef, list(lo2) + list(hi2), vals)
    set_y(ax, ydef, ylim, [0, 1000, 2000, 3000])
    xlim = xdef if x.min() >= -25 and x.max() <= 525 else (x.min() - 0.05 * np.ptp(x), x.max() + 0.05 * np.ptp(x))
    set_x(ax, xdef, xlim, [0, 100, 200, 300, 400, 500])
    band_curve(ax, x, lo1, hi1, lo2, hi2, mid)
    mc = curve_array(mv)
    if mc is not None:
        ax.plot(mc[:, 0], np.clip(mc[:, 1], *sorted(ax.get_ylim())), color=MODEL, lw=1.6, zorder=4,
                solid_capstyle="round")
    n_in, cols = 0, set()
    for r, v in zip(rows, vals):
        col = pcol(v, *r[1:5])
        n_in += col == MODEL
        if col:
            cols.add(col)
        dot(ax, r[0], v, col)
    ax.set_xlabel("Axial preload (N)")
    ax.set_ylabel("Axial stiffness (N/mm)")
    frame(ax)
    rs = mid[-1] / mid[0] if mid[0] else None
    rm = vals[-1] / vals[0] if (vals[0] and vals[-1] is not None) else None
    if answered and rs is not None and rm is not None:
        ax.text(0.97, 0.05, f"{x[0]:g} → {x[-1]:g} N:\nspecimens ×{rs:.1f}, model ×{rm:.1f}", transform=ax.transAxes,
                fontsize=6.3, color=MUTED, ha="right", va="bottom", linespacing=1.25)
    if not answered:
        not_answered(ax)
    bx, by = band_samples(x, lo2, hi2)
    sx = [bx] + ([mc[:, 0]] if mc is not None else [])
    sy = [by] + ([mc[:, 1]] if mc is not None else [])
    place_schematic(ax, other_boxes([0.03, 0.56, 0.32, 0.42]), np.concatenate(sx), np.concatenate(sy), schem_axial)
    n = len(rows)
    if not answered:
        title = "Axial stiffness vs preload"
    elif n_in / n >= 0.8:
        title = "Axial stiffness rises with preload as measured"
    elif rs and rm and rs > 1 and (rm - 1) < 0.35 * (rs - 1):
        title = "Axial stiffness barely rises with preload"
    elif rs and rm and rs > 1 and (rm - 1) > 1.5 * (rs - 1):
        title = "Axial stiffness rises too steeply with preload"
    elif all(v is not None and v > h for v, h in zip(vals, hi1)):
        title = "Axial stiffness too high at every preload"
    elif all(v is not None and v < lo for v, lo in zip(vals, lo1)):
        title = "Axial stiffness too low at every preload"
    else:
        title = "Axial stiffness vs preload partly in the band"
    cap = (f"Lumbar motion segment, axial compressive stiffness at {', '.join(f'{v:g}' for v in x)} N axial preload: ")
    if answered:
        cap += f"{n_in} of {n} points inside ±1 SD"
        if rs and rm:
            cap += (f"; from {x[0]:g} to {x[-1]:g} N the measured stiffness rises ×{rs:.1f}, the model's ×{rm:.1f}")
        cap += "."
    else:
        cap += "not answered by this submission."
    s = CTX.S.get(card) or {}
    cap += f" {s.get('passed', 0)} of {s.get('units', 0)} tests pass in the segment stiffness card."
    return dict(title=title, n_in=n_in, n=n, answered=answered, context=card_ctx(card), cols=cols, line=True,
                caption=cap, topic="axial stiffness under preload")


def panel_e(ax):
    card, study = "emg_load_holding", "elrich2004"
    loads = [0, 90, 180, 280, 380]
    got = [(L, CTX.msk_study(card, f"er_lg_front_{L}", study)) for L in loads]
    got = [(L, r) for L, r in got if r]
    if not got:
        return missing_panel(ax, "Back-muscle EMG")
    x = np.array([L for L, _ in got], float)
    lo1, hi1, lo2, hi2, mid = (np.array([r[k] for _, r in got], float) for k in range(5))
    mv = [r[5] for _, r in got]
    answered = any(v is not None for v in mv)
    ydef = (-6, 90)
    ylim = fit_lim(ydef, list(lo2) + list(hi2), mv)
    set_y(ax, ydef, ylim, [0, 20, 40, 60, 80])
    set_x(ax, (-18, 398), (-18, 398), [0, 100, 200, 300])
    band_curve(ax, x, lo1, hi1, lo2, hi2, mid)
    model_line(ax, list(x), mv)
    n_in, n2, cols = 0, 0, set()
    for i in range(len(x)):
        col = pcol(mv[i], lo1[i], hi1[i], lo2[i], hi2[i])
        n_in += col == MODEL
        n2 += col in (MODEL, IN2)
        if col:
            cols.add(col)
        dot(ax, x[i], mv[i], col)
    ax.axhline(0, color=SPINE, lw=0.6, zorder=1)
    ax.set_xlabel("Load held in front of thighs (N)")
    ax.set_ylabel("Longissimus L1 EMG (% MVC)")
    frame(ax)
    if not answered:
        not_answered(ax)
    bx, by = band_samples(x, lo2, hi2)
    place_schematic(ax, other_boxes([0.03, 0.64, 0.28, 0.35]), np.concatenate([bx, x]),
                    np.concatenate([by, [np.nan if v is None else v for v in mv]]),
                    lambda a_: schem_person(a_, "emg"), (-1.0, 1.6), (-0.15, 3.35))
    n = len(x)
    pairs = [(m, v) for m, v in zip(mid, mv) if v is not None and v > 0 and m > 0]
    fold = [m / v for m, v in pairs]

    def frange(f):
        a, b = min(f), max(f)
        return f"{a:.0f}" if round(a) == round(b) else f"{a:.0f}–{b:.0f}"
    if not answered:
        title = "Back-muscle activity vs load"
    elif n_in / n >= 0.8:
        title = "Back-muscle activity at the measured level"
    elif fold and len(fold) == len(mv) and min(fold) >= 1.5:
        title = f"Back-muscle activity {frange(fold)}× too low"
    elif fold and len(fold) == len(mv) and max(fold) <= 1 / 1.5:
        title = f"Back-muscle activity {frange([1 / f for f in fold])}× too high"
    else:
        title = "Back-muscle activity partly in the band"
    rising_m = answered and all(v is not None for v in mv) and mv[-1] > mv[0]
    cap = f"Longissimus (L1) EMG while holding {x[0]:g}-{x[-1]:g} N in front of the thighs (Elrich 2004): "
    if answered:
        vv = [v for v in mv if v is not None]
        cap += (f"the model's activation {'rises with the load, as measured' if rising_m else 'does not rise with the load as measured'}"
                f" ({vv[0]:.1f} → {vv[-1]:.1f} % MVC; measured mean {mid[0]:.1f} → {mid[-1]:.1f} % MVC)")
        if fold and min(fold) >= 1.5:
            cap += f", but it is {frange(fold)}× lower than the measured mean"
        elif fold and max(fold) <= 1 / 1.5:
            cap += f", but it is {frange([1 / f for f in fold])}× higher than the measured mean"
        cap += f". {n_in} of {n} points inside ±1 SD, {n2} within ±2 SD."
    else:
        cap += "not answered by this submission."
    s = CTX.S.get(card) or {}
    cap += f" {s.get('passed', 0)} of {s.get('units', 0)} tasks pass in the EMG load-holding card."
    return dict(title=title, n_in=n_in, n=n, answered=answered, context=card_ctx(card), cols=cols, line=True,
                caption=cap, topic="back-muscle activation")


FACET_GROUPS = {"torsion": "torsion", "bend": "lateral bending", "ext": "extension with compression"}


def panel_f(ax):
    card = "facet_forces"
    fac = [("pm_ar", ["facet_force", "L1-L2"], "Torsion, L1-L2", "torsion"),
           ("pm_ar", ["facet_force", "L3-L4"], "Torsion, L3-L4", "torsion"),
           ("pm_ar", ["facet_force", "L4-L5"], "Torsion, L4-L5", "torsion"),
           ("pm_lb", ["facet_force", "L4-L5"], "Lat. bending, L4-L5", "bend"),
           ("peak", ["facet_force", "lateral bending", "L1-L2"], "Lat. bend. peak, L1-L2", "bend"),
           ("ext_compression", ["facet_force", "L4-L5"], "Ext. + 1373 N, L4-L5", "ext"),
           ("ext_compression", ["facet_force", "L2-L3"], "Ext. + 1373 N, L2-L3", "ext")]
    rows, grp = [], []
    for sid, path, lab, g in fac:
        fo = CTX.fe_output(card, sid, path)
        if fo:
            xx, lo1, hi1, lo2, hi2, c = fo[0][0]
            rows.append((lab, lo1, hi1, lo2, hi2, c, model_at(fo[1], xx)))
            grp.append(g)
    if not rows:
        return missing_panel(ax, "Facet force")
    rows, n_in, cols, answered = rows_panel(ax, rows, "Facet contact force (N)", (-20, 680), [0, 200, 400, 600],
                                            [0.54, 0.5, 0.46, 0.5], schem_facet, ((-2.0, 1.9), (-0.45, 2.45)),
                                            sort=False)
    n = len(rows)
    ins = [pcol(r[6], *r[1:5]) == MODEL for r in rows]
    full = [g for g in FACET_GROUPS if g in grp and all(i for i, gg in zip(ins, grp) if gg == g)]
    if not answered:
        title = "Facet force"
    elif n_in / n >= 0.8:
        title = "Facet forces inside the band"
    elif full:
        title = f"Facet force right only in {join_and([FACET_GROUPS[g] for g in full])}"
    elif n_in == 0:
        title = "Facet force outside the band"
    else:
        title = f"Facet force right in {n_in} of {n} load cases"
    cap = "Facet joint contact force in seven lumbar load cases (pure torsion and lateral bending moments, " \
          "6-8° extension with 1373 N compression): "
    if answered:
        cap += f"{n_in} of {n} inside ±1 SD"
        if full and n_in < n:
            cap += f" (all of the {join_and([FACET_GROUPS[g] for g in full])} cases)"
        out = outlier_text(rows, "N", "{:.0f}")
        cap += "." + (f" {out}." if out else "")
    else:
        cap += "not answered by this submission."
    s = CTX.S.get(card) or {}
    cap += f" {s.get('passed', 0)} of {s.get('units', 0)} tests pass in the facet force card."
    return dict(title=title, n_in=n_in, n=n, answered=answered, context=card_ctx(card), cols=cols, line=False,
                caption=cap, topic="facet forces")


def curve_array(mv):
    """The model curve as an (n, 2) array sorted by x, or None (number, missing, malformed)."""
    v = mv
    while isinstance(v, dict) and len(v) == 1:
        v = next(iter(v.values()))
    if not (isinstance(v, list) and v and isinstance(v[0], (list, tuple))):
        return None
    try:
        a = np.array([p[:2] for p in v], float)
    except (TypeError, ValueError):
        return None
    a = a[np.isfinite(a).all(axis=1)]
    return a[np.argsort(a[:, 0])] if len(a) else None


PANELS = [("a", panel_a, 0.98), ("b", panel_b, 0.36), ("c", panel_c, 0.4),
          ("d", panel_d, 0.42), ("e", panel_e, 0.36), ("f", panel_f, 0.98)]   # (letter, draw, left pad in inch)


# =============================================================================================== layout pieces
def header(fig, x0, y_top, info, letter=None, title_size=7.8):
    """One-line takeaway (with the panel letter) and a pass-mark line: glyph + 'k/n inside 1 SD' + muted context.
    x0, y_top in figure fraction (y_top = baseline of the title line)."""
    W, H = fig.get_size_inches()
    xt = x0
    if letter:
        fig.text(x0, y_top, letter, fontsize=10, fontweight="bold", color=INK, va="baseline", ha="left")
        xt = x0 + 0.17 / W
    fig.text(xt, y_top, info["title"], fontsize=title_size, fontweight="bold", color=INK, va="baseline", ha="left")
    glyph, gcol, word = mark(info["n_in"], info["n"], info["answered"])
    y_s = y_top - 0.19 / H
    x = xt
    parts = [(f"{glyph} {word}", dict(fontweight="bold", color=gcol))]
    if info["answered"]:
        parts.append((f"{info['n_in']}/{info['n']} inside ±1 SD", dict(color=INK)))
    if info["context"]:
        parts.append(("·  " + info["context"], dict(color=MUTED)))
    for txt, kw in parts:
        t = fig.text(x, y_s, txt, fontsize=6.8, va="baseline", ha="left", **kw)
        fig.canvas.draw()
        x += t.get_window_extent().width / fig.dpi / W + 0.06 / W


def model_label():
    if CTX.default_name:
        return "Model"
    return CTX.name if "model" in CTX.name.lower() else f"{CTX.name} model"


def fmt_off(v):
    return f"{v:.0f}" if abs(v) >= 100 else f"{v:.3g}"


def legend_handles(cols=(MODEL, IN2, OUT), line=True):
    h = [Patch(fc=B1, ec="none", label="Experiment ±1 SD"), Patch(fc=B2, ec="none", label="±2 SD"),
         Line2D([], [], color=INK, lw=0.9, label="Experimental mean")]
    if line:
        h.append(Line2D([], [], color=MODEL, lw=1.6, label=model_label()))
    for c, lab in ((MODEL, "model inside ±1 SD" if not line else "inside ±1 SD"),
                   (IN2, "inside ±2 SD only"), (OUT, "outside ±2 SD")):
        if c in cols:
            h.append(Line2D([], [], marker="o", ls="", ms=4.6, color=c, mec="white", mew=0.7, label=lab))
    return h


def check_text(fig):
    """Report (never fail) text that leaves the figure or figure-level texts that overlap."""
    fig.canvas.draw()
    rr = fig.canvas.get_renderer()
    fb = fig.bbox
    issues = []
    arts = list(fig.texts)
    for a_ in fig.axes:
        arts += [t for t in a_.texts] + [a_.xaxis.label, a_.yaxis.label]
        arts += [t for t in a_.get_xticklabels() + a_.get_yticklabels() if t.get_visible() and t.get_text()]
    for t in arts:
        if not t.get_text():
            continue
        b = t.get_window_extent(rr)
        if b.x0 < fb.x0 - 0.5 or b.x1 > fb.x1 + 0.5 or b.y0 < fb.y0 - 0.5 or b.y1 > fb.y1 + 0.5:
            issues.append(f"text outside the figure: {t.get_text()!r}")
    bbs = [(t.get_text(), t.get_window_extent(rr)) for t in fig.texts if t.get_text()]
    for i in range(len(bbs)):
        for j in range(i + 1, len(bbs)):
            if bbs[i][1].overlaps(bbs[j][1]):
                issues.append(f"texts overlap: {bbs[i][0]!r} / {bbs[j][0]!r}")
    for lg in fig.legends:
        lb = lg.get_window_extent(rr)
        if lb.x1 > fb.x1 or lb.x0 < fb.x0:
            issues.append("legend wider than the figure")
    return issues


def save(fig, stem):
    for ext in ("png", "svg", "pdf"):
        fig.savefig(f"{stem}.{ext}", dpi=300)


PASS_KEY = ("Pass mark: ✓ ≥ 80 % of the panel's points inside ±1 SD (the benchmark's per-test rule)  "
            "·  ◐ 50–80 %  ·  ✗ < 50 %.    Card: units passed in the whole benchmark card.")
PASS_KEY_SHORT = ("Pass mark: ✓ ≥ 80 % of points inside ±1 SD (the benchmark's per-test rule), ◐ 50–80 %, ✗ < 50 %; "
                  "card = units passed in the whole benchmark card.")


def headline(infos):
    """'<Model> tracks X and Y' from the two best panels that pass or partly pass; honest fallbacks otherwise."""
    good = [v for v in infos.values() if v["answered"] and v["n"] and v["n_in"] / v["n"] >= 0.5]
    good.sort(key=lambda v: -v["n_in"] / v["n"])
    if good:
        return f"{CTX.Name} tracks {join_and([v['topic'] for v in good[:2]])}"
    if any(v["answered"] for v in infos.values()):
        return f"{CTX.Name} against six SpineBench experiments"
    return f"{CTX.Name}: none of the six key SpineBench tests answered"


# =============================================================================================== entry point
def make(ctx, out_dir):
    global CTX
    CTX = ctx
    use_arial()
    written, issues = [], []
    with plt.rc_context():
        plt.rcdefaults()
        plt.rcParams.update(RC)
        OV = ctx.OV
        W_IN, H_IN = 7.2, 6.12
        fig = plt.figure(figsize=(W_IN, H_IN))
        COLS = [0.08, 2.48, 4.88]                            # cell left edges (inch)
        CELL_W, HDR, AX_H = 2.26, 0.48, 1.62
        ROW_TOP = [H_IN - 0.99, H_IN - 0.99 - 2.62]          # cell top edges (inch)
        infos = {}
        axes = []
        for k, (letter, draw, lp) in enumerate(PANELS):
            col, row = k % 3, k // 3
            top = ROW_TOP[row] - HDR
            ax = fig.add_axes([(COLS[col] + lp) / W_IN, (top - AX_H) / H_IN, (CELL_W - lp) / W_IN, AX_H / H_IN])
            infos[letter] = draw(ax)
            axes.append((letter, col, row))
        for letter, col, row in axes:
            header(fig, COLS[col] / W_IN, (ROW_TOP[row] - 0.12) / H_IN, infos[letter], letter=letter)
        head = headline(infos)
        sub = (f"Six SpineBench comparisons, model vs experiment. Whole benchmark: {OV['passed']} of {OV['units']} "
               f"units within ±1 SD, {OV['passed_2sd']} within ±2 SD.")
        fig.text(0.08 / W_IN, 1 - 0.2 / H_IN, head, fontsize=10.5, fontweight="bold", color=INK, va="baseline")
        fig.text(0.08 / W_IN, 1 - 0.38 / H_IN, sub, fontsize=7, color=MUTED, va="baseline")
        fig.legend(handles=legend_handles(), loc="upper left", bbox_to_anchor=(0.08 / W_IN, 1 - 0.47 / H_IN), ncol=7,
                   frameon=False, fontsize=6.6, handlelength=1.5, handleheight=0.8, handletextpad=0.45,
                   columnspacing=1.15, borderaxespad=0)
        fig.text(0.08 / W_IN + 0.004, 1 - 0.78 / H_IN, PASS_KEY, fontsize=6.3, color=MUTED, ha="left", va="baseline")
        issues += check_text(fig)
        stem = os.path.join(out_dir, "figure")
        save(fig, stem)
        written += [f"{stem}.{e}" for e in ("png", "svg", "pdf")]
        plt.close(fig)

        # ---- standalone panels
        for letter, draw, lp in PANELS:
            Wp, axh, ncol = 3.5, 2.0, 3
            lp_s = lp + 0.08
            tmp = plt.figure()
            probe = draw(tmp.add_axes([0.2, 0.2, 0.7, 0.7]))              # probe draw: caption and legend size
            plt.close(tmp)
            cap = textwrap.wrap(probe["caption"], 74) + textwrap.wrap(PASS_KEY_SHORT, 74)
            hs = legend_handles(probe["cols"] or {MODEL}, probe["line"])
            top = 0.47 + 0.15 * int(np.ceil(len(hs) / ncol)) + 0.14
            bottom = 0.5 + 0.13 * len(cap) + 0.08
            Hp = top + axh + bottom
            fig = plt.figure(figsize=(Wp, Hp))
            ax = fig.add_axes([lp_s / Wp, bottom / Hp, (Wp - lp_s - 0.12) / Wp, axh / Hp])
            info = draw(ax)
            header(fig, 0.08 / Wp, 1 - 0.2 / Hp, info, letter=None, title_size=8)
            fig.legend(handles=hs, loc="upper left", bbox_to_anchor=(0.08 / Wp, 1 - 0.45 / Hp), ncol=ncol,
                       frameon=False, fontsize=6.3, handlelength=1.4, handleheight=0.8, handletextpad=0.4,
                       columnspacing=1.0, borderaxespad=0, labelspacing=0.35)
            fig.text(0.08 / Wp, 0.07 / Hp, "\n".join(cap), fontsize=6.3, color=MUTED, ha="left", va="bottom",
                     linespacing=1.35)
            issues += [f"panel {letter}: {i}" for i in check_text(fig)]
            stem = os.path.join(out_dir, f"panel_{letter}")
            save(fig, stem)
            written += [f"{stem}.{e}" for e in ("png", "svg", "pdf")]
            plt.close(fig)

    # ---- caption
    msk = f"the musculoskeletal model ({ctx.desc_msk})" if ctx.desc_msk else "the musculoskeletal model"
    fe = f"the finite element model ({ctx.desc_fe})" if ctx.desc_fe else "the finite element model"
    who = f"the {ctx.name} models" if not ctx.default_name else "the models"
    md = [f"# {head}", "",
          f"**Figure.** Six SpineBench comparisons of {who} with experiment: {msk} for the in vivo tasks (a, e) and "
          f"{fe} for the in vitro tests (b-d, f). Grey bands are the experimental reference exactly as the benchmark "
          "scores it: dark = mean ± 1 SD (the scored band), light = ± 2 SD, black line or tick = experimental mean. "
          "Where a study gives no SD, the band is its range, or ±25 % of the mean, and it is never narrower than the "
          "scorer's floor (26 % for in vivo disc pressure). Blue line = model. A point is blue when it lies inside "
          "±1 SD, green when it lies only inside ±2 SD, and orange when it lies outside ±2 SD. Pass mark: ✓ when at "
          "least 80 % of the panel's points lie inside ±1 SD (the benchmark's per-test rule), ◐ for 50-80 %, ✗ below "
          "50 %, – not answered. \"Card\" is the number of units passed (within 1 SD) in the whole benchmark card the "
          f"panel is drawn from. Across the whole benchmark, {OV['passed']} of {OV['units']} units fall within ±1 SD "
          f"(mean card score {OV['mean_card_score']:.3f}), and {OV['passed_2sd']} fall within ±2 SD "
          f"({OV['mean_card_score_2sd']:.3f}).", ""]
    for letter, _, _ in PANELS:
        v = infos[letter]
        md.append(f"- **({letter})** {v['title']}. {v['caption']}")
    md += ["", "Each panel is also available as a standalone figure (`panel_a` … `panel_f`, .png/.svg/.pdf), each with "
           "its own legend, schematic and caption. All come from `tools/plots/fig_key_results.py`, which reads the "
           "bands with the benchmark scorer's own rules (`tools/score_agent.py`)."]
    with open(os.path.join(out_dir, "caption.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    written.append(os.path.join(out_dir, "caption.md"))
    for i in issues:
        print(f"5_key_results layout warning: {i}", file=sys.stderr)
    return written
