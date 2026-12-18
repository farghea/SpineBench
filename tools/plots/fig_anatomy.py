"""SpineBench anatomical map: a side view (anterior to the left) of the trunk and spine, each structure tinted by
how many of its SpineBench units the submission places inside the experimental band, with a callout per structure
giving the per-card counts.

The drawing is the SpineTwin reference geometry (data/anatomy_geometry.json: projected outlines, shading, ribs,
muscles, silhouette and callout anchors, in mm; rebuilt only by the maintainer script data/build_geometry.py). All
counts, tints, r values, headline and notes are computed from the submission's score (and, when given, its
provenance). make(ctx, out_dir) writes figure.png (300 dpi) / .svg / .pdf and caption.md into out_dir.
"""
import json
import os
import re
import sys

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt                                     # noqa: E402
from matplotlib import font_manager as fm                           # noqa: E402
from matplotlib.patches import Circle, PathPatch, Rectangle         # noqa: E402
from matplotlib.path import Path                                    # noqa: E402
from matplotlib.transforms import Affine2D                          # noqa: E402

from .common import join_and                                        # noqa: E402

GEOMETRY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "anatomy_geometry.json")

# ----------------------------------------------------------------- style
C = {"p1": "#2a78d6", "p2": "#1baf7a", "out": "#eb6834", "na": "#c9c8c0"}
INK, MUTED = "#1f1f1e", "#6b6a64"
BONE, BONE_EDGE = "#e8e6df", "#9b9a93"
SKIN_FILL, SKIN_EDGE = "#f7f6f2", "#d9d7cf"
WHITE = "#ffffff"


def _family():
    d, fs = "/mnt/c/Windows/Fonts", ["segoeui.ttf", "seguisb.ttf", "segoeuib.ttf"]
    if all(os.path.exists(os.path.join(d, f)) for f in fs):
        for f in fs:
            fm.fontManager.addfont(os.path.join(d, f))
        return "Segoe UI"
    return "DejaVu Sans"


# labels of the cards in the "strongest agreement" line and the caption
LABEL = {"lumbar_idp_invivo": "lumbar disc pressure in vivo", "thoracic_idp_invivo": "thoracic disc pressure in vivo",
         "flexion_relaxation": "flexion-relaxation EMG", "emg_load_holding": "load-holding EMG",
         "maximal_exertions": "maximal exertions", "implant_loads_invivo": "implant loads", "lumbar_rom": "lumbar ROM",
         "thoracic_rom": "thoracic ROM", "lumbar_resection": "lumbar resection",
         "thoracic_resection": "thoracic resection", "idp_invitro": "disc pressure in vitro",
         "facet_forces": "facet forces", "segment_stiffness": "segment stiffness", "annulus_tissue": "annulus tissue",
         "ligament_tissue": "ligament tissue", "ribcage_tissue": "rib-cage tissue"}
# headline topics (lumbar + thoracic of one kind merge into one topic)
TOPIC = {"lumbar_idp_invivo": ("idp", "in vivo lumbar disc pressure"),
         "thoracic_idp_invivo": ("idp", "in vivo thoracic disc pressure"),
         "lumbar_rom": ("rom", "lumbar range of motion"), "thoracic_rom": ("rom", "thoracic range of motion"),
         "lumbar_resection": ("res", "lumbar resection"), "thoracic_resection": ("res", "thoracic resection")}
MERGED = {"idp": "in vivo disc pressure", "rom": "range of motion", "res": "resection"}
COMPLIANCE_KEYS = {"disp", "rot", "flex_lin", "flex_rot", "disp_pct"}   # segment stiffness: + = softer


def ranked(ctx):
    """Answered cards by share of units within 2 SD (best first)."""
    cs = [c for c, s in ctx.S.items() if s.get("answered") and s.get("units")]
    return sorted(cs, key=lambda c: -ctx.S[c]["passed_2sd"] / ctx.S[c]["units"])


def headline_topics(ctx, top):
    out, used = [], set()
    for c in top:
        kind, name = TOPIC.get(c, (c, LABEL.get(c, c)))
        if kind in used:
            continue
        pair = [k for k, (kk, _) in TOPIC.items() if kk == kind]
        if kind in MERGED and all(k in top for k in pair):
            name = MERGED[kind]
        used.add(kind)
        out.append(name)
    return out


def na_units(ctx, cards):
    return [(c, u) for c in cards for u in ctx.units(c) if not ctx.answered(c, u)]


def n_reason(ctx, units, pat):
    return sum(bool(re.search(pat, ctx.reason_text(c, u).lower())) for c, u in units)


def stiffness_side(ctx):
    """'stiffer' / 'softer' when the segment stiffness misses (band points outside 1 SD) lean to one side."""
    hi = lo = 0
    for sid, r in (ctx.R.get("segment_stiffness") or {}).items():
        for slot, pts in (r.get("failed_points") or {}).items():
            flip = slot.split("|")[0] in COMPLIANCE_KEYS
            for _, why in pts:
                if why in ("above", "below"):
                    stiff = (why == "above") != flip
                    hi += stiff
                    lo += not stiff
    if hi >= 5 and hi >= 1.5 * lo:
        return "stiffer"
    if lo >= 5 and lo >= 1.5 * hi:
        return "softer"
    return None


def make(ctx, out_dir):
    with plt.rc_context():
        plt.rcdefaults()
        plt.rcParams.update({"font.family": _family(), "font.size": 9, "text.color": INK,
                             "svg.fonttype": "path", "pdf.fonttype": 42})
        return _make(ctx, out_dir)


def _make(ctx, out_dir):
    # ----------------------------------------------------------------- data
    SUMMARY, OVERALL = ctx.S, ctx.OV
    PROV = ctx.has_prov
    NA_LABEL = "not modelled yet" if PROV else "not answered"
    warnings = []


    def card(key):
        s = SUMMARY[key]
        r = s.get("emg_r", {}).get("all", {}).get("r")
        return dict(key=key, units=s["units"], answered=s["answered"],
                    p1=s["passed"], p2=s["passed_2sd"], r=r)


    def tier(keys):
        """Tint rule for a structure, pooled over its cards' units."""
        cs = [card(k) for k in keys]
        U = sum(c["units"] for c in cs)
        if sum(c["answered"] for c in cs) == 0:
            return "na"
        if sum(c["p1"] for c in cs) / U >= 0.5:
            return "p1"
        if sum(c["p2"] for c in cs) / U >= 0.5:
            return "p2"
        return "out"



    # ----------------------------------------------------------------- figure
    W, H = 14.0, 10.0
    fig = plt.figure(figsize=(W, H), dpi=100)
    fig.patch.set_facecolor(WHITE)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, W)
    ax.set_ylim(0, H)
    ax.set_aspect("equal")
    ax.axis("off")

    # ----------------------------------------------------------------- anatomy (from anatomy_geometry.json)
    with open(GEOMETRY) as fh:
        G = json.load(fh)

    T_DISC_T = tier(["thoracic_idp_invivo"])
    T_DISC_L = tier(["lumbar_idp_invivo", "idp_invitro"])
    T_SEG_T = tier(["thoracic_rom", "thoracic_resection"])
    T_SEG_L = tier(["lumbar_rom", "lumbar_resection", "segment_stiffness"])
    T_MUSC = tier(["maximal_exertions", "flexion_relaxation", "emg_load_holding"])
    T_FACET = tier(["facet_forces"])
    T_IMPL = tier(["implant_loads_invivo"])
    T_LIG = tier(["ligament_tissue"])
    T_RIB = tier(["ribcage_tissue"])
    T_ANN = tier(["annulus_tissue"])

    # fit the drawing (mm) into the central box between the callout columns
    _sil = np.vstack([G["silhouette"]["front"], G["silhouette"]["back"]])
    BOX = (4.72, 9.28, 0.12, 8.22)                     # x0, x1, y0, y1 in inches
    K = min((BOX[1] - BOX[0]) / np.ptp(_sil[:, 0]), (BOX[3] - BOX[2]) / np.ptp(_sil[:, 1]))
    OX = 0.5 * (BOX[0] + BOX[1]) - K * 0.5 * (_sil[:, 0].min() + _sil[:, 0].max())
    OY = BOX[2] - K * _sil[:, 1].min()
    TA = Affine2D().scale(K).translate(OX, OY) + ax.transData
    MM = K * 72.0                                       # points per mm


    def to_in(p):
        p = np.asarray(p, float)
        return np.array([OX + K * p[0], OY + K * p[1]])


    def rings_path(rings):
        verts, codes = [], []
        for r in rings:
            r = np.asarray(r, float)
            if len(r) < 3:
                continue
            verts += list(r) + [r[0]]
            codes += [Path.MOVETO] + [Path.LINETO] * (len(r) - 1) + [Path.CLOSEPOLY]
        return Path(np.array(verts), codes)


    def patch(rings, z, fc="none", ec="none", lw=0.0, alpha=1.0, clip=None):
        p = PathPatch(rings_path(rings), fc=fc, ec=ec, lw=lw, alpha=alpha, zorder=z, transform=TA,
                      joinstyle="round")
        ax.add_patch(p)
        if clip is not None:
            p.set_clip_path(clip)
        return p


    def line(pts, color, lw_mm, z, alpha=1.0, lw_pt=None):
        pts = np.asarray(pts, float)
        ax.plot(pts[:, 0], pts[:, 1], color=color, lw=lw_pt if lw_pt else lw_mm * MM, alpha=alpha, zorder=z,
                solid_capstyle="round", solid_joinstyle="round", transform=TA)


    BONE_SH1, BONE_SH2, BONE_HI = "#d8d5cb", "#c3c0b5", "#f4f3ef"


    def draw_bone(entry, z, rings=None, alpha=1.0):
        """bone fill, its posterised shading (clipped to the bone) and outline."""
        rings = rings if rings is not None else entry["outline"]
        base = patch(rings, z, fc=BONE, alpha=alpha)
        for key, col in (("shade1", BONE_SH1), ("shade2", BONE_SH2), ("light", BONE_HI)):
            for poly in entry.get(key, []):
                patch(poly, z + 0.01, fc=col, alpha=alpha, clip=base)
        patch(rings, z + 0.02, ec=BONE_EDGE, lw=0.55, alpha=alpha)
        return base


    # body silhouette (soft): fill between the front and back profiles, open at the neck and thighs
    fr_, bk_ = np.array(G["silhouette"]["front"]), np.array(G["silhouette"]["back"])
    patch([np.vstack([fr_, bk_[::-1]])], 1.0, fc=SKIN_FILL)
    line(fr_, SKIN_EDGE, 0, 1.1, lw_pt=1.3)
    line(bk_, SKIN_EDGE, 0, 1.1, lw_pt=1.3)

    # pelvis (faint context) and femoral head
    for o in G["ilium"]["outline"]:
        patch([o], 1.5, fc=BONE, ec=BONE_EDGE, lw=0.5, alpha=0.55)
    for poly in G["ilium"]["shade1"]:
        patch(poly, 1.51, fc=BONE_SH1, alpha=0.45)
    ax.add_patch(Circle(G["hip"]["centre"], G["hip"]["r"], fc=BONE, ec=BONE_EDGE, lw=0.5, alpha=0.5,
                        zorder=1.52, transform=TA))

    # erector spinae (MSK model fascicles, left side)
    for o in G["muscle_envelope"]:
        patch([o], 2.0, fc=C[T_MUSC], alpha=0.20)
        patch([o], 2.01, ec=C[T_MUSC], lw=0.9, alpha=0.85)
    for f_ in G["muscle_fibres"]:
        line(f_, C[T_MUSC], 0, 2.02, alpha=0.45, lw_pt=0.4)

    # vertebrae and sacrum (SpineTwin shape-model mesh)
    SPINE = [f"T{i}" for i in range(1, 13)] + [f"L{i}" for i in range(1, 6)] + ["S1"]
    for L in SPINE:
        draw_bone(G["bones"][L], 3.0)

    # rib cage (MSK model, near side): ribs over the posterior arches, under the bodies and discs
    RIB_EDGE = "#aeada5"
    for i in range(1, 13):
        for o in G["ribs"][str(i)]:
            patch([o], 4.0, fc=C["na"], ec=RIB_EDGE, lw=0.4, alpha=0.8)
    for i, c_ in G["cartilage"].items():
        line(c_, C["na"], 4.0 if int(i) <= 7 else 3.4, 3.95, alpha=0.6)
    for o in G["sternum"]:
        patch([o], 4.0, fc=C["na"], ec=RIB_EDGE, lw=0.4)

    # discs, then the vertebral bodies again on top (so the ribs pass behind the column)
    for up_, dsc in G["discs"].items():
        lumbar = up_[0] == "L" or up_ == "T12"
        patch([dsc["poly"]], 4.4, fc=C[T_DISC_L] if lumbar else C[T_DISC_T], ec=WHITE, lw=0.5)
    for L in SPINE[:-1]:
        if L == "L1":
            continue
        draw_bone(G["bones"][L], 4.6, rings=G["bones"][L]["body"])

    # implant: vertebral body replacement in place of the L1 body
    ax_L1 = G["level_axes"]["L1"]
    upv, antv = np.array(ax_L1["up"]), np.array(ax_L1["ant"])
    body = G["bones"]["L1"]["body"]
    bp = np.vstack([np.array(r) for r in body])
    hgt = (bp - bp.mean(0)) @ upv
    cl = patch(body, 4.7, fc="#f7c9b1", ec="#b44c1f", lw=0.9)
    cen_ = bp.mean(0)
    perp = np.array([upv[1], -upv[0]])
    for fr in np.linspace(-0.3, 0.3, 4):
        q = cen_ + fr * np.ptp(hgt) * upv
        ln_, = ax.plot(*np.array([q - 30 * perp, q + 30 * perp]).T, color="#b44c1f", lw=0.6, zorder=4.71,
                       transform=TA)
        ln_.set_clip_path(cl)
    for sgn in (-1, 1):
        q = cen_ + sgn * (0.5 * np.ptp(hgt) - 1.3) * upv
        ln_, = ax.plot(*np.array([q - 30 * perp, q + 30 * perp]).T, color=C[T_IMPL], lw=2.4 * MM, zorder=4.72,
                       transform=TA, solid_capstyle="butt")
        ln_.set_clip_path(cl)

    # facet joints of the lumbar spine (tinted), T12-L1 to L5-S1
    for up_ in ("T12", "L1", "L2", "L3", "L4", "L5"):
        f_ = G["facets"][up_]
        c_, a_ = np.array(f_["centre"]), np.array(f_["axis"]) * 4.0
        line([c_ - a_, c_ + a_], WHITE, 5.4, 4.8)
        line([c_ - a_, c_ + a_], C[T_FACET], 3.8, 4.81)

    # ligaments (declined tissue tests: grey)
    line(G["ligaments"]["anterior_longitudinal"], C["na"], 1.6, 4.9)
    line(G["ligaments"]["supraspinous"], C["na"], 1.9, 4.9)


    # motion-segment glyphs: a curved double arrow in front of one disc per region
    def rot_glyph(up_, col, gap=10.0, span=36):
        dsc = G["discs"][up_]
        c_, f_ = np.array(dsc["centre"]), np.array(dsc["front"])
        v_ = f_ - c_
        r = np.linalg.norm(v_) + gap
        base = np.arctan2(v_[1], v_[0])
        th = np.linspace(base - np.radians(span), base + np.radians(span), 60)
        arc = c_ + r * np.column_stack([np.cos(th), np.sin(th)])
        line(arc, col, 1.6, 6.0)
        for end, prev in ((arc[0], arc[4]), (arc[-1], arc[-5])):
            d_ = (end - prev) / np.linalg.norm(end - prev)
            q = np.array([-d_[1], d_[0]])
            head = np.array([end + 5.5 * d_, end - 1.5 * d_ + 3.6 * q, end - 1.5 * d_ - 3.6 * q])
            patch([head], 6.0, fc=col)
        return c_ + r * np.array([np.cos(base), np.sin(base)])


    seg_T_pt = rot_glyph(G["anchors"]["seg_T_disc"], C[T_SEG_T])
    seg_L_pt = rot_glyph(G["anchors"]["seg_L_disc"], C[T_SEG_L], gap=12.0)

    for key, txt in (("T1_label", "T1"), ("S1_label", "S1")):
        q = to_in(G["anchors"][key] if key == "T1_label" else np.array(G["discs"]["L5"]["front"]) + [-13.0, -13.0])
        ax.text(q[0], q[1], txt, fontsize=8.4, color=MUTED, ha="center", va="center", zorder=7)

    A = G["anchors"]
    TGT = {k: np.array(A[k], float) for k in ("rib", "disc_T", "disc_L", "lig", "musc", "impl", "facet", "ann")}
    TGT["seg_T"], TGT["seg_L"] = seg_T_pt, seg_L_pt


    # ----------------------------------------------------------------- callouts
    _renderer = fig.canvas.get_renderer()


    def text_w(t):
        bb = t.get_window_extent(renderer=_renderer)
        return bb.width / fig.dpi


    def seg_bar(x, y, w, c, h=0.085):
        U = c["units"]
        parts = [("p1", c["p1"]), ("p2", c["p2"] - c["p1"]), ("out", c["answered"] - c["p2"]),
                 ("na", c["units"] - c["answered"])]
        gap = 0.018
        xx = x
        for k, n in parts:
            if n <= 0:
                continue
            ww = w * n / U
            ax.add_patch(Rectangle((xx, y), max(ww - gap, 0.004), h, fc=C[k], ec="none", zorder=7))
            xx += ww


    TAG = {"msk": "MSK · in vivo", "fe": "FE · in vitro", "tissue": "FE · tissue", "mskfe": "MSK + FE"}
    CW = 3.9            # callout width (in)
    ROW_H = 0.47
    TITLE_H = 0.33
    NOTE_H = 0.19

    # correlation of model with measured means for in vivo disc pressure (the score stores it for EMG only)
    R_IDP = {k: ctx.msk_r(k)[0] for k in ("lumbar_idp_invivo", "thoracic_idp_invivo")}


    def callout_height(spec):
        return TITLE_H + ROW_H * len(spec["rows"]) + NOTE_H * len(spec.get("note", [])) + 0.02


    def runs_right(xr, y, parts):
        """right-aligned consecutive runs [(text, size, weight, color, gap_before)]"""
        x = xr
        for txt, size, wt, col, gap in reversed(parts):
            t = ax.text(x, y, txt, fontsize=size, fontweight=wt, color=col, va="center", ha="right",
                        zorder=7)
            x -= text_w(t) + gap
        return x


    def draw_callout(x, ytop, spec):
        tcol = C[spec["tier"]]
        y = ytop
        ax.add_patch(Circle((x + 0.075, y - 0.13), 0.062, fc=tcol, ec="none", zorder=7))
        ax.text(x + 0.2, y - 0.13, spec["title"], fontsize=12.5, fontweight="semibold",
                va="center", ha="left", color=INK, zorder=7)
        ax.text(x + CW, y - 0.13, TAG[spec["tag"]], fontsize=8.4, va="center", ha="right",
                color=MUTED, zorder=7)
        y -= TITLE_H
        for lab, key, extra in spec["rows"]:
            c = card(key)
            yt = y - 0.1
            tl = ax.text(x + 0.2, yt, lab, fontsize=10, va="center", ha="left", color=INK, zorder=7)
            r = (c["r"] if extra == "r" else R_IDP.get(key)) if extra else None
            if r is not None:
                ax.text(x + 0.2 + text_w(tl) + 0.08, yt, f"r {r:.2f}", fontsize=8.8, va="center",
                        color=MUTED, zorder=7)
            if c["answered"] == 0:
                runs_right(x + CW, yt, [(f"0/{c['units']}", 10, "bold", MUTED, 0),
                                        (spec.get("na_text", NA_LABEL), 9.2, "normal", MUTED, 0.06)])
            else:
                U = c["units"]
                runs_right(x + CW, yt, [("1 SD", 8.8, "normal", MUTED, 0),
                                        (f"{c['p1']}/{U}", 10, "bold", INK, 0.05),
                                        ("·", 9, "normal", MUTED, 0.09),
                                        ("2 SD", 8.8, "normal", MUTED, 0.09),
                                        (f"{c['p2']}/{U}", 10, "bold", INK, 0.05)])
            seg_bar(x + 0.2, y - 0.31, CW - 0.2, c, h=0.095)
            y -= ROW_H
        for line in spec.get("note", []):
            ax.text(x + 0.2, y - 0.07, line, fontsize=8.8, color=MUTED, va="center", zorder=7)
            y -= NOTE_H
        return (x, ytop - 0.13)


    # notes: computed from the score; reasons quoted only when the provenance gives them
    rib_na = na_units(ctx, ["ribcage_tissue"])
    NOTE_RIB = []
    if card("ribcage_tissue")["answered"] == 0:
        NOTE_RIB = (["The FE model has no rib cage yet."] if PROV and n_reason(ctx, rib_na, r"rib cage|no ribs") * 2
                    >= len(rib_na) else ["No rib-cage test answered."])
    seg_t = ["thoracic_rom", "thoracic_resection"]
    seg_t_na = na_units(ctx, seg_t)
    n_rib = n_reason(ctx, seg_t_na, r"rib cage|rib-cage|no ribs") if PROV else 0
    U_T = sum(card(k)["units"] for k in seg_t)
    NOTE_SEG_T = ([f"{n_rib} of the {U_T} units need a rib cage (not modelled yet)."] if n_rib
                  else [f"{len(seg_t_na)} of the {U_T} units not answered."] if seg_t_na else [])
    side = stiffness_side(ctx)
    NOTE_STIFF = [f"Stiffness: the model is {side} than most specimens."] if side else []
    lig_na = na_units(ctx, ["ligament_tissue"])
    lig_cs = PROV and lig_na and n_reason(ctx, lig_na, r"cross-section") * 2 >= len(lig_na)
    NA_LIG = "out of scope" if lig_cs else NA_LABEL
    NOTE_LIG = (["Ligaments are modelled as force–elongation springs",
                 "without a cross-section, so tissue stress is undefined."] if lig_cs else [])
    impl_na = na_units(ctx, ["implant_loads_invivo"])
    why_impl = [w for w, pat in (("dynamic tasks", r"dynamic"), ("supports", r"support"), ("fixator", r"fixator"))
                if PROV and n_reason(ctx, impl_na, pat)]
    n_scope = sum(bool(re.search(r"dynamic|support|fixator", ctx.reason_text(c, u).lower())) for c, u in impl_na)
    U_I = card("implant_loads_invivo")["units"]
    NOTE_IMPL = ["Telemetered vertebral body replacement and fixator;"] + (
        [f"{n_scope} of {U_I} out of scope ({', '.join(why_impl)})."] if PROV and n_scope
        else [f"{len(impl_na)} of {U_I} not answered."] if impl_na else [])

    LEFT = [
        dict(id="rib", title="Rib cage", tag="tissue", tier=T_RIB,
             rows=[("Rib-cage tissue", "ribcage_tissue", None)],
             note=NOTE_RIB),
        dict(id="disc_T", title="Thoracic discs", tag="msk", tier=T_DISC_T,
             rows=[("Disc pressure, in vivo", "thoracic_idp_invivo", "r_idp")]),
        dict(id="seg_T", title="Thoracic motion segments", tag="fe", tier=T_SEG_T,
             rows=[("Range of motion", "thoracic_rom", None), ("Resection steps", "thoracic_resection", None)],
             note=NOTE_SEG_T),
        dict(id="seg_L", title="Lumbar motion segments", tag="fe", tier=T_SEG_L,
             rows=[("Range of motion", "lumbar_rom", None), ("Resection (% of intact)", "lumbar_resection", None),
                   ("Stiffness", "segment_stiffness", None)],
             note=NOTE_STIFF),
        dict(id="disc_L", title="Lumbar discs", tag="mskfe", tier=T_DISC_L,
             rows=[("Disc pressure, in vivo", "lumbar_idp_invivo", "r_idp"),
                   ("Disc pressure, in vitro", "idp_invitro", None)],
             note=["In vitro row includes a few thoracic specimens."]),
    ]
    RIGHT = [
        dict(id="lig", title="Spinal ligaments", tag="tissue", tier=T_LIG, na_text=NA_LIG,
             rows=[("Ligament stress–strain", "ligament_tissue", None)],
             note=NOTE_LIG),
        dict(id="musc", title="Back muscles", tag="msk", tier=T_MUSC,
             rows=[("Maximal exertions", "maximal_exertions", "r"),
                   ("Flexion–relaxation", "flexion_relaxation", "r"),
                   ("Load holding (EMG)", "emg_load_holding", "r")],
             note=["r here: model vs measured EMG."]),
        dict(id="impl", title="Implant", tag="msk", tier=T_IMPL,
             rows=[("Implant loads", "implant_loads_invivo", None)],
             note=NOTE_IMPL),
        dict(id="facet", title="Facet joints", tag="fe", tier=T_FACET,
             rows=[("Facet contact force", "facet_forces", None)]),
        dict(id="ann", title="Annulus fibrosus", tag="tissue", tier=T_ANN,
             rows=[("Lamella and disc tissue", "annulus_tissue", None)]),
    ]


    def layout(specs, top, bottom):
        hs = [callout_height(s) for s in specs]
        gap = (top - bottom - sum(hs)) / (len(specs) - 1)
        if gap < 0.15:
            warnings.append(f"callout column too tall, gap {gap:.3f}")
        ys, y = [], top
        for h in hs:
            ys.append(y)
            y -= h + gap
        return ys, hs


    LEADERS = []


    def leader(a, target, side):
        tx, ty = to_in(target)
        ax_, ay_ = a
        if side == "L":
            x0 = ax_ + CW + 0.12
            pts = [(x0, ay_), (x0 + 0.22, ay_), (tx, ty)]
        else:
            x0 = ax_ - 0.12
            pts = [(x0, ay_), (x0 - 0.22, ay_), (tx, ty)]
        pts = np.array(pts)
        ax.plot(pts[:, 0], pts[:, 1], color=MUTED, lw=0.7, zorder=8, solid_capstyle="round")
        ax.add_patch(Circle((tx, ty), 0.03, fc=INK, ec=WHITE, lw=0.9, zorder=9))
        LEADERS.append(pts)


    TOP = 7.9
    XL, XR = 0.35, W - 0.35 - CW
    for side, specs, x, bottom in (("L", LEFT, XL, 0.25), ("R", RIGHT, XR, 0.95)):
        ys, hs = layout(specs, TOP, bottom)
        for spec, y in zip(specs, ys):
            a = draw_callout(x, y, spec)
            leader((x, a[1]), TGT[spec["id"]], side)

    # ----------------------------------------------------------------- header
    order = ranked(ctx)
    top5 = [c for c in order if SUMMARY[c]["passed_2sd"] / SUMMARY[c]["units"] >= 0.5][:5]
    topics = headline_topics(ctx, top5)[:2]
    HEAD = (f"{ctx.Name} reproduces {join_and(topics)}" if topics else
            f"{ctx.Name} on the SpineBench validation benchmark")
    ax.text(0.35, 9.62, HEAD,
            fontsize=19, fontweight="semibold", va="center", color=INK)
    ax.text(0.35, 9.28, f"SpineBench validation, {OVERALL['units']} units in {len(SUMMARY)} cards, scored "
            f"against the experimental mean ± 1 SD and ± 2 SD.  MSK: {ctx.desc_msk or 'musculoskeletal model'} "
            f"(in vivo).  FE: {ctx.desc_fe or 'finite element model'} (in vitro).", fontsize=10, va="center",
            color=MUTED)

    o = OVERALL
    tot = dict(units=o["units"], answered=sum(s_["answered"] for s_ in SUMMARY.values()),
               p1=o["passed"], p2=o["passed_2sd"])
    bx, bw, byy = 0.35, W - 0.7, 8.6


    def runs(x, y, parts):
        """draw consecutive text runs [(text, size, weight, color, gap_after)]"""
        for txt, size, wt, col, gap in parts:
            t = ax.text(x, y, txt, fontsize=size, fontweight=wt, color=col, va="baseline", ha="left")
            x += text_w(t) + gap
        return x


    yb = byy + 0.25
    runs(bx, yb, [(f"{o['passed']}", 17, "bold", INK, 0.07),
                  (f"/ {o['units']} units within 1 SD", 10, "normal", INK, 0.1),
                  (f"mean card score {o['mean_card_score']:.3f}", 9, "normal", MUTED, 0.5),
                  (f"{o['passed_2sd']}", 17, "bold", INK, 0.07),
                  (f"/ {o['units']} within 2 SD", 10, "normal", INK, 0.1),
                  (f"mean card score {o['mean_card_score_2sd']:.3f}", 9, "normal", MUTED, 0)])
    seg_bar(bx, byy, bw, tot, h=0.13)

    leg = [("p1", "within 1 SD"), ("p2", "within 2 SD only"), ("out", "outside 2 SD"),
           ("na", "not modelled yet / out of scope" if PROV else "not answered")]
    lx = W - 0.35
    for k, lab in reversed(leg):
        t = ax.text(lx, yb, lab, fontsize=9.4, va="baseline", ha="right", color=INK)
        lx -= text_w(t)
        ax.add_patch(Rectangle((lx - 0.19, yb - 0.005), 0.13, 0.11, fc=C[k], ec="none"))
        lx -= 0.42

    # strongest agreement, straight from the scores
    def frac2(k):
        c = card(k)
        return f"{c['p2']}/{c['units']}"


    def strong_item(k):
        r = R_IDP.get(k)
        return f"{LABEL.get(k, k)} {frac2(k)}" + (f" (r {r:.2f})" if r is not None and k == "lumbar_idp_invivo" else "")
    parts = [("Strongest agreement (within 2 SD):", 9.6, "semibold", INK, 0.12)]
    for i_, k in enumerate(top5):
        if i_:
            parts.append(("·", 9.6, "normal", MUTED, 0.1))
        parts.append((strong_item(k), 9.6, "normal", INK, 0.1))
    if not top5:
        parts.append(("no card with half of its units within 2 SD", 9.6, "normal", MUTED, 0))
    runs(bx, byy - 0.24, parts)

    # how to read (bottom right, under the right column), wrapped to the column width
    def wrap(text, width, size):
        words, lines, cur = text.split(), [], ""
        for wd in words:
            trial = (cur + " " + wd).strip()
            t = ax.text(0, 0, trial, fontsize=size, alpha=0)
            if text_w(t) > width and cur:
                lines.append(cur)
                cur = wd
            else:
                cur = trial
            t.remove()
        return lines + [cur]


    howto = ("How to read: a bar holds all units of one card: within 1 SD, within 2 SD only, outside 2 SD, "
             "not answered. A structure is blue when at least half of its units fall within 1 SD, green when "
             "at least half fall within 2 SD, orange otherwise, grey when no unit is answered"
             + (" (not modelled yet or out of scope). " if PROV else ". ") +
             "r: correlation of model with measured means.")
    for i, line in enumerate(wrap(howto, CW - 0.2, 8.3)):
        ax.text(XR + 0.2, 0.84 - i * 0.165, line, fontsize=8.3, color=MUTED, va="center")

    def _cross(p, q):
        def ccw(a, b, c):
            return (c[1] - a[1]) * (b[0] - a[0]) - (b[1] - a[1]) * (c[0] - a[0])
        for i in range(len(p) - 1):
            for j in range(len(q) - 1):
                a, b, c, d = p[i], p[i + 1], q[j], q[j + 1]
                if ccw(a, c, d) * ccw(b, c, d) < 0 and ccw(a, b, c) * ccw(a, b, d) < 0:
                    return True
        return False


    for i in range(len(LEADERS)):
        for j in range(i + 1, len(LEADERS)):
            if _cross(LEADERS[i], LEADERS[j]):
                warnings.append(f"leaders cross {i} {j}")

    for ext in ("png", "svg", "pdf"):
        kw = {"dpi": 300} if ext == "png" else {}
        fig.savefig(os.path.join(out_dir, f"figure.{ext}"), facecolor=WHITE, **kw)
    plt.close(fig)
    for w_ in warnings:
        print(f"3_anatomy layout warning: {w_}", file=sys.stderr)
    cap = caption(ctx, HEAD, top5, R_IDP, PROV)
    with open(os.path.join(out_dir, "caption.md"), "w", encoding="utf-8") as fh:
        fh.write(cap + "\n")
    return [os.path.join(out_dir, f) for f in ("figure.png", "figure.svg", "figure.pdf", "caption.md")]


def caption(ctx, head, top5, r_idp, prov):
    S, o = ctx.S, ctx.OV

    def pair(k):
        s = S[k]
        r = r_idp.get(k)
        return f"{s['passed']}/{s['units']} and {s['passed_2sd']}/{s['units']}" + (f", r = {r:.2f}" if r is not None else "")
    from .common import MSK
    msk = [k for k in top5 if k in MSK]
    fe = [k for k in top5 if k not in MSK]
    bits = []
    if msk:
        bits.append("the MSK model reproduces " + join_and([f"{LABEL[k]} ({pair(k)})" for k in msk]))
    if fe:
        bits.append("the FE model reproduces " + join_and([f"{LABEL[k]} ({pair(k)})" for k in fe]))
    strong = (" ".join(["In units within 1 SD and within 2 SD,", "; ".join(bits) + ";"]) + " overall, ") if bits \
        else "Overall, "
    weak = [c for c in sorted((c for c, s in S.items() if s.get("answered", 0) >= 10),
                              key=lambda c: S[c]["passed"] / S[c]["answered"])][:3]
    weak = [c for c in weak if S[c]["passed"] / S[c]["answered"] < 0.5]
    grey = [c for c, s in S.items() if not s.get("answered")]
    txt = (f"**{head}: SpineBench validation mapped onto the anatomy each test probes (side view drawn from the "
           "SpineTwin reference geometry: its T1–S1 shape-model mesh, with the rib cage and erector spinae of its "
           f"OpenSim MSK model).** {strong}{o['passed']} of {o['units']} units fall within 1 SD of the experimental "
           f"mean (mean card score {o['mean_card_score']:.3f}) and {o['passed_2sd']} within 2 SD "
           f"({o['mean_card_score_2sd']:.3f}). Each structure is tinted by its pooled units: blue when at least half "
           "are within 1 SD, green when at least half are within 2 SD, orange otherwise, and grey where no unit is "
           "answered" + (f" ({join_and([LABEL[c] for c in grey])})" if grey else "") + ".")
    if weak:
        txt += (" The model agrees least on " + join_and([f"{LABEL[c]} ({S[c]['passed']}/{S[c]['units']} and "
                                                          f"{S[c]['passed_2sd']}/{S[c]['units']})" for c in weak])
                + " (lowest share of answered units within 1 SD).")
    return txt

