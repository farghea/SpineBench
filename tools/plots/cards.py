"""Per-card validation plots and the scorecard of one SpineBench submission.

make(ctx, out_dir) writes out_dir/plots/*.png (00_summary, one or more figures per card, 99_scorecard_p*) and
out_dir/scorecard.md. Bands, pass marks and the per-test rules are the scorer's (tools/score_agent.py)."""
import json
import math
import os
import re
import textwrap

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt                           # noqa: E402
import numpy as np                                        # noqa: E402
from matplotlib.colors import ListedColormap, BoundaryNorm   # noqa: E402
from matplotlib.patches import Patch, FancyBboxPatch, Ellipse, FancyArrowPatch, Rectangle, Circle, Arc   # noqa: E402

from .common import (MSK, FE, TIS, ORDER, INK, MUTED, GRID, C1, C2, CF, CNA, B1, B2, SA, get, is_curve,   # noqa: E402
                     model_at, pearson, msk_bands)

RC = {"font.size": 11, "axes.edgecolor": "#c3c2b7", "axes.labelcolor": MUTED, "xtick.color": MUTED,
      "ytick.color": INK, "axes.titlecolor": INK, "axes.spines.top": False, "axes.spines.right": False}

# bound by make(): the submission context and what is read from it
CTX = A = M = R = S = SC = TASKS = SIMT = TL = OUT = None

CARD_TEXT = {
    "lumbar_idp_invivo": "In vivo lumbar intradiscal pressure (needle transducer in volunteers) in postures and while holding "
                         "loads.",
    "thoracic_idp_invivo": "In vivo thoracic intradiscal pressure (Polga 2004) in standing, sitting, flexion and "
                           "lifting.",
    "flexion_relaxation": "Back-muscle EMG while flexing forward, and the trunk angle at which the back muscles fall silent "
                          "(flexion-relaxation).",
    "emg_load_holding": "Back and abdominal muscle EMG (% of a maximal contraction) while holding loads in front of the body.",
    "maximal_exertions": "Maximal voluntary trunk moments (main and coupled axes) and the muscle EMG during those exertions.",
    "implant_loads_invivo": "Force in an instrumented vertebral body replacement and fixator moments in patients, per activity.",
    "lumbar_rom": "Cadaveric lumbar specimens under pure moments (with or without preload): rotation (range of motion) "
                  "per segment and in total.",
    "thoracic_rom": "Cadaveric thoracic specimens under pure moments, with or without the rib cage: segmental "
                    "and total ROM.",
    "lumbar_resection": "Structures removed step by step: ROM after each step as % of the same model's intact ROM.",
    "thoracic_resection": "Thoracic structures removed step by step (some steps include the rib cage): ROM as % of "
                          "intact.",
    "idp_invitro": "Nucleus pressure in cadaveric specimens under pure moments, compression, eccentric and shear loads.",
    "facet_forces": "Facet joint contact force (or share of the axial load) under moments, compression, shear and imposed "
                    "rotations.",
    "segment_stiffness": "Motion segment stiffness and displacement: compression, shear, six-DOF stiffness, follower load.",
    "annulus_tissue": "Annulus fibrosus tissue tests: stress vs strain of lamellae and strips.",
    "ligament_tissue": "Ligament tissue tests: stress vs strain.",
    "ribcage_tissue": "Rib, costal cartilage and costovertebral joint tests.",
}
OUT_TEXT = {"idp": "Intradiscal pressure", "emg": "Muscle activation (EMG)", "fr_angle": "Flexion-relaxation angle",
            "fr_angle_rel": "Flexion-relaxation angle (% of max flexion)", "moment_primary": "Maximal moment, main axis",
            "moment_coupled_signed": "Coupled moment (signed)", "moment_coupled_abs": "Coupled moment (magnitude)",
            "moment_coupled_pct": "Coupled moment (% of main)", "vbr_force": "Implant (VBR) force",
            "vbr_force_increase": "Implant force increase", "vbr_force_change": "Implant force change",
            "fixator_moment_rel": "Fixator moment (% of standing)"}


def head(card):
    x = S[card]
    return (f"{card}: {x['passed']} of {x['units']} passed within 1 SD, {x['passed_2sd']} within 2 SD "
            f"({x['answered']} answered)")


def wrap(s, n):
    return "\n".join(textwrap.wrap(s, n))


def short(s, n):
    s = str(s)
    return s if len(s) <= n else s[:n - 1] + "…"


def unit_status(card, uid):
    r = (R.get(card) or {}).get(uid) or {}
    return 2 if r.get("pass") else (1 if r.get("pass_2sd") else 0)


def ucol(st):
    return (CF, C2, C1)[st]


# ============================================================================================= schematics
SCH_W, SCH_H = 1.35, 1.9                     # every schematic has this size (inches), drawn beside its plot, never on it



def num_(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def study_name(s):
    m = re.match(r"([a-z_]+?)(\d{4})([a-z]?)$", str(s))
    return f"{m.group(1).replace('_', ' ').title()} {m.group(2)}{m.group(3)}" if m else str(s)


def wrap_lab(s, n, k):
    """s wrapped to lines of n characters, at most k lines (the last one ends with … if cut)."""
    ls = textwrap.wrap(str(s), n) or [""]
    if len(ls) > k:
        ls = ls[:k]
        ls[-1] = ls[-1][:n - 1].rstrip() + "…"
    return "\n".join(ls)


def _vert(ax, x, y, w=1.6, h=0.7, c="#d9d8d2", process=True):
    ax.add_patch(FancyBboxPatch((x - w / 2, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.12", fc=c, ec=MUTED, lw=0.8))
    if process:                                                                               # posterior process
        ax.add_patch(Rectangle((x - w / 2 - 0.55, y + 0.2), 0.55, 0.3, fc=c, ec=MUTED, lw=0.6))


def _disc(ax, x, y, w=1.5, fc="#9ec5f4"):
    ax.add_patch(Ellipse((x, y), w, 0.28, fc=fc, ec=C1, lw=0.8))


def _arrow(ax, p, q, c=INK, lw=1.8, style="-|>", ms=12, ls="-", conn=None):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle=style, mutation_scale=ms, color=c, lw=lw, linestyle=ls,
                                 connectionstyle=conn or "arc3,rad=0"))


def sch_axes(fig, W, H, x_in, y_top_in):
    """A schematic of the fixed size, top-left corner x_in / y_top_in inches from the figure's left / top."""
    ax = fig.add_axes([x_in / W, 1 - (y_top_in + SCH_H) / H, SCH_W / W, SCH_H / H])
    ax.set_xlim(-2.6, 2.6)
    ax.set_ylim(-3.0, -3.0 + 5.2 * SCH_H / SCH_W)
    ax.set_aspect("equal")
    ax.axis("off")
    return ax


def sch_caption(ax, lines):
    """The schematic's legend, below the drawing: what is applied and what is measured."""
    out = []
    for line in lines:
        out += textwrap.wrap(line, 24)
    if len(out) > 5:
        out = out[:5]
        out[-1] = out[-1][:23] + "…"
    ax.text(0, -0.75, "\n".join(out), ha="center", va="top", fontsize=7.5, color=INK, linespacing=1.25)


def _swept(s, *keys):
    return (s.get("sweep") or {}).get("key") in keys


def fe_info(card, sid):
    """What the test applies and measures, from the card's own inputs (a load of 0 is not drawn)."""
    s = SIMT.get(card, {}).get(sid) or {}
    fx, var = s.get("fixed") or {}, s.get("variants") or {}
    title = str(s.get("title") or A["simulations"][card][sid].get("title") or "")
    allt = " ".join([title] + [f"{k} {v}" for k, v in list(fx.items()) + list(var.items())]).lower()
    inf = {"tissue": card in TIS}
    if inf["tissue"]:
        m = fx.get("mode") or (var.get("mode") or [""])[0] or fx.get("ligament") or "tension"
        inf["mode"] = str(m)
        return inf
    spec = (str(fx.get("specimen") or "") + " " + str(var.get("specimen") or "") + " " + title).lower()
    inf["levels"] = 3 if re.search(r"spine|l1-s1|l1-l5|t1-t12|l1-sacrum|t12-l4|c7-l1|4-vertebra|\(4 segments\)|t2-s1|"
                                   r"l3-s1|l2-l5|t12-l2|multi", spec) else 2
    d = (str(fx.get("direction") or "") + " " + str(var.get("direction") or "") + " " + title).lower()
    inf["mode"] = None
    if re.search(r"4 directions|all directions|per direction|each direction|six-dof|6-dof", d):
        inf["mode"] = "each direction"
    elif "flexion" in d and "extension" in d and "lateral" not in d and "axial rotation" not in d:
        inf["mode"] = "flexion-extension"
    for key, lab in (("flexion+extension", "flexion-extension"), ("flexion-extension", "flexion-extension"),
                     ("lateral bending", "lateral bending"), ("axial rotation", "axial rotation"),
                     ("torsion", "axial rotation"), ("extension", "extension"), ("flexion", "flexion")):
        if inf["mode"]:
            break
        if key in d:
            inf["mode"] = lab
            break
    lt = (str(fx.get("load") or "") + " " + str(var.get("load") or "")).lower()
    ft = (str(fx.get("load_type") or "") + " " + str(var.get("load_type") or "") + " " + lt + " "
          + str(fx.get("condition") or "") + " " + title).lower()
    if (_swept(s, "rotation_deg", "angle_deg") or (num_(fx.get("rotation_deg")) or 0) > 0 or "rotation-controlled" in allt
            or ("imposed" in lt and "deg" in lt)):
        inf["rotation"] = "swept" if _swept(s, "rotation_deg", "angle_deg") else (
            f"{fx['rotation_deg']}°" if fx.get("rotation_deg") not in (None, "", 0) else "")
    elif _swept(s, "moment_nm", "moment_Nm"):
        inf["moment"] = "swept"
    else:
        raw = fx.get("moment_nm")
        mv = num_(raw)
        if mv is not None and mv > 0:
            inf["moment"] = f"{mv:g} Nm"
        elif mv is None and raw not in (None, ""):
            inf["moment"] = f"{raw} Nm"
        elif mv is None and inf["mode"] and ("moment" in allt or "rom" in title.lower() or "stiffness" in allt):
            inf["moment"] = ""
    fol_sweep = _swept(s, "follower_n") or (_swept(s, "load_n") and "follower" in ft)
    fv = num_(fx.get("follower_n"))
    if fol_sweep or (fv or 0) > 0 or ("follower" in ft and "follower_n 0" not in allt):
        inf["follower"] = "swept" if fol_sweep else (f"{fv:g} N" if fv else "")
    for k in ("axial_n", "preload_n", "load_n", "compression_n"):
        v = num_(fx.get(k))
        if "follower" in inf and k != "axial_n":            # the preload of a follower test is the follower load
            if v and v > 0 and not inf["follower"]:
                inf["follower"] = f"{v:g} N"
            continue
        if _swept(s, k):
            inf["axial"] = "swept"
            break
        if v and v > 0:
            inf["axial"] = f"{v:g} N"
            break
    else:
        cond = (str(fx.get("condition") or "") + " " + str(var.get("condition") or "") + " " + title).lower()
        mq = re.search(r"\d+(?:\.\d+)? ?(?:N|MPa)\b", cond.replace("mpa", "MPa").replace(" n ", " N "))
        if ((_swept(s, "force_N", "displacement_mm") and "compress" in allt) or re.search(r"compress|eccentric", title.lower())
                or (re.search(r"preload|axial load", cond) and not re.search(r"no preload|without preload", cond)
                    and "follower" not in inf)):
            inf["axial"] = mq.group(0) if mq and "follower" not in inf else ""
    if "follower" in inf and not inf["follower"] and inf.get("axial") not in (None, "", "swept"):
        inf["follower"] = inf.pop("axial")                       # the axial load of a follower test is the follower
    if "shear" in allt or "a-p force" in allt:
        inf["shear"] = True
    step = fx.get("step") or (var.get("step") or [None])[0]
    cut_txt = (title + " " + str(fx.get("condition") or "") + " " + str(var.get("condition") or "") + " "
               + str(fx.get("specimen") or "")).lower()
    if card in ("lumbar_resection", "thoracic_resection") or step or re.search(r"removed|nucleotomy|\bcut\b", cut_txt):
        m_ = re.search(r"step[^:]*:\s*([^(,]+)", title, re.I)
        what = step or (m_.group(1) if m_ else None)
        if not what:
            m_ = re.search(r"([a-z]+(?: [a-z]+)?)\s+(?:removed|cut)\b", cut_txt)
            what = m_.group(1) if m_ else ("nucleus" if "nucleotomy" in cut_txt else "structures")
        what = re.sub(r"\b(removed|cut|w/o)\b", "", str(what)).strip(" +")
        inf["cut"] = what or "structures"
    if card == "facet_forces":
        inf["facet"] = True
    if card == "idp_invitro":
        inf["idp"] = True
    return inf


def schematic_fe(ax, inf):
    cap = []
    if inf.get("tissue"):
        ax.add_patch(Rectangle((-1.1, 1.0), 2.2, 0.8, fc="#f2e3c9", ec=MUTED, lw=0.8))
        for k in range(5):
            ax.plot([-1.0 + 0.45 * k, -0.7 + 0.45 * k], [1.05, 1.75], color="#c9a46a", lw=0.8)
        _arrow(ax, (-1.15, 1.4), (-2.4, 1.4), c=CF)
        _arrow(ax, (1.15, 1.4), (2.4, 1.4), c=CF)
        sch_caption(ax, ["tissue sample: " + inf.get("mode", "tension")])
        return
    front = inf.get("mode") == "lateral bending"                                  # lateral bending: front view
    n = 3 if inf.get("levels", 2) >= 3 else 2
    ys = [0.0, 1.0, 2.0][:n]
    ax.add_patch(Rectangle((-1.0, -0.45), 2.0, 0.4, fc="none", ec=MUTED, hatch="////", lw=0.6))   # fixed base
    for k, y in enumerate(ys):
        _vert(ax, 0.0, y, process=not front)
        if k < n - 1:
            _disc(ax, 0.0, y + 0.85, fc="#2a78d6" if inf.get("idp") else "#9ec5f4")
    top = ys[-1] + 0.7
    if "follower" in inf:
        ax.plot([0, 0], [ys[0] + 0.35, ys[-1] + 0.35], color=CF, lw=1.5, ls=(0, (3, 2)))
        ax.plot([0] * n, [y + 0.35 for y in ys], "o", ms=3.5, color=CF)
        v = inf["follower"]
        cap.append("- - follower load" + (" (swept)" if v == "swept" else (f" {v}" if v else "")))
    for key, colr, letter in (("moment", C1, "M"), ("rotation", C2, "θ")):
        if key not in inf:
            continue
        m = inf.get("mode")
        sty = "<|-|>" if m == "flexion-extension" or (m or "").endswith("(full range)") else "-|>"
        if m == "axial rotation":
            _arrow(ax, (-1.0, top + 0.25), (1.0, top + 0.25), c=colr, style=sty, conn="arc3,rad=0.45")
            ax.text(-1.45, top + 0.35, letter, ha="center", fontsize=9, color=colr, fontweight="bold")
        else:
            p, q = ((0.9, top + 0.3), (-0.8, top + 0.3)) if m == "extension" else ((-0.8, top + 0.3), (0.9, top + 0.3))
            _arrow(ax, p, q, c=colr, style=sty, conn="arc3,rad=-0.5")
            ax.text(0.05, top + 0.95, letter, ha="center", fontsize=9, color=colr, fontweight="bold")
        v = inf[key]
        what = (m or "pure moment") if key == "moment" else f"imposed {m or ''} rotation".replace("  ", " ")
        cap.append(f"{letter}: {what}" + (" (swept)" if v == "swept" else (f", {v}" if v else "")))
    if "axial" in inf:
        _arrow(ax, (1.6, top + 1.3), (1.6, top + 0.1), c=CF, lw=2.0, ms=13)
        ax.text(1.95, top + 0.75, "F", fontsize=9, color=CF, fontweight="bold")
        v = inf["axial"]
        cap.append("F: axial force" + (" (swept)" if v == "swept" else (f" {v}" if v else "")))
    if inf.get("shear"):
        _arrow(ax, (2.5, ys[-1] + 0.35), (0.85, ys[-1] + 0.35), c=CF, lw=2.0, ms=13)
        cap.append("→ shear force")
    if "cut" in inf:
        cx, cy = (-1.1, ys[-1] + 0.45) if not front else (-0.95, ys[-1] + 0.35)
        ax.plot([cx - 0.2, cx + 0.2], [cy - 0.2, cy + 0.2], color=CF, lw=2.2)
        ax.plot([cx - 0.2, cx + 0.2], [cy + 0.2, cy - 0.2], color=CF, lw=2.2)
        cap.append("✕ removed: " + inf["cut"])
    if inf.get("facet") and not front:
        ax.add_patch(Circle((-1.05, ys[-2] + 0.8), 0.15, fc=C2, ec="none"))
        cap.append("● facet force measured")
    if inf.get("idp"):
        cap.append("disc (dark blue): nucleus pressure measured")
    if front:
        cap.append("(front view)")
    sch_caption(ax, cap or ["loads: see the experiment line"])


MSK_CAP = {"idp": "● disc pressure measured", "emg": "▬ back-muscle EMG measured",
           "fr_angle": "trunk angle at which the back muscles fall silent", "fr_angle_rel": "trunk angle at which the back "
           "muscles fall silent", "vbr_force": "■ force in an instrumented vertebral body implant",
           "fixator_moment_rel": "■ fixator bending moment"}


def schematic_msk(ax, out):
    ang = 0.0 if out not in ("fr_angle", "fr_angle_rel", "emg", "idp") else (45.0 if out.startswith("fr") else 25.0)
    a = math.radians(ang)
    u = np.array([math.sin(a), math.cos(a)])
    hip = np.array([-0.3, 1.5])
    sh = hip + 1.3 * u
    ax.plot([hip[0], hip[0]], [0, 1.5], color=INK, lw=2)                          # legs
    ax.plot(*zip(hip, sh), color=INK, lw=2.5)                                     # trunk
    ax.add_patch(Circle(sh + 0.32 * u, 0.26, fc="white", ec=INK, lw=1.6))
    hand = sh + np.array([0.55, -0.75])
    if not out.startswith("moment"):
        ax.plot(*zip(sh, hand), color=INK, lw=1.6)                               # arm
    if out in ("idp", "emg", "vbr_force", "vbr_force_increase", "vbr_force_change", "fixator_moment_rel"):
        ax.add_patch(Rectangle(hand + np.array([-0.05, -0.32]), 0.4, 0.3, fc="#d9d8d2", ec=MUTED))   # held load
    lum = hip + 0.35 * u
    if out == "idp":
        ax.add_patch(Circle(lum, 0.15, fc=C1, ec="none"))
    if out == "emg" or out.startswith("fr"):
        back = np.array([-0.14 * math.cos(a), 0.14 * math.sin(a)])
        ax.plot(*zip(hip + back, hip + back + 0.9 * u), color=CF, lw=3.2)
    if out.startswith("fr"):
        ax.add_patch(Arc(tuple(hip), 1.4, 1.4, theta1=90 - ang, theta2=90, color=C2, lw=1.6))
    if out.startswith("moment"):
        pad = sh + np.array([1.0, -0.2])
        ax.add_patch(Rectangle((pad[0], pad[1] - 0.35), 0.2, 0.7, fc="#d9d8d2", ec=MUTED))
        ax.plot([pad[0] + 0.2, pad[0] + 0.45], [pad[1], pad[1]], color=MUTED, lw=2)        # load cell to the frame
        _arrow(ax, (sh[0] + 0.15, pad[1]), (pad[0] - 0.03, pad[1]), c=CF, lw=2.2, ms=14)
    if out.startswith("vbr") or out.startswith("fixator"):
        ax.add_patch(Rectangle(lum + np.array([-0.09, -0.15]), 0.18, 0.45, fc=C2, ec="none"))
    cap = MSK_CAP.get(out) or ("→ maximal push against a fixed pad" if out.startswith("moment") else
                               "■ implant force measured" if out.startswith("vbr") else out)
    sch_caption(ax, [cap])


def sweep_name(sim):
    sw = sim.get("sweep")
    return (sw.get("label") or sw.get("key") or "") if isinstance(sw, dict) else str(sw or "")


def sweep_axis(card, sid):
    s = SIMT.get(card, {}).get(sid) or {}
    sw = s.get("sweep") or {}
    lab = sw.get("label") or sweep_name(A["simulations"][card][sid]).replace("_", " ")
    u = sw.get("unit") or A["simulations"][card][sid].get("sweep_unit") or ""
    return f"{lab} ({u})" if u else lab


def exp_caption(card, sid):
    """One or two lines on what the experiment is: specimen, condition, the swept input, the studies."""
    s = SIMT.get(card, {}).get(sid) or {}
    fx, var = s.get("fixed") or {}, s.get("variants") or {}
    parts = []
    spec = fx.get("specimen") or ("; ".join(map(str, var["specimen"])) if var.get("specimen") else "")
    if spec:
        parts.append(f"specimen: {spec}")
    for k in ("condition", "step", "rib_cage", "load", "mode", "structure", "region", "ligament", "facet"):
        v = fx.get(k)
        if v not in (None, "", 0, "0"):
            parts.append(f"{k.replace('_', ' ')}: {v}")
    sw = s.get("sweep") or {}
    if sw.get("label"):
        parts.append(f"swept: {sw['label'].lower()}" + (f" ({sw['unit']})" if sw.get("unit") else ""))
    st = s.get("studies") or []
    if st:
        parts.append("data: " + ", ".join(study_name(x) for x in st[:4]) + (f" +{len(st) - 4}" if len(st) > 4 else ""))
    return "Experiment: " + "; ".join(parts)


def stat_mark(st):
    return ("✓", C1) if st == 2 else (("✓ 2 SD", C2) if st == 1 else ("✗", CF))


def place_inset(ax, pts=None, size=(0.26, 0.40)):
    """An inset in the panel corner with the fewest data points (pts in axes fraction)."""
    w, h = size
    corners = [(1 - w - 0.01, 0.02), (0.01, 1 - h - 0.02), (1 - w - 0.01, 1 - h - 0.02), (0.01, 0.02)]
    if pts is not None and len(pts):
        P = np.asarray(pts, float)
        cnt = [((P[:, 0] > x) & (P[:, 0] < x + w) & (P[:, 1] > y) & (P[:, 1] < y + h)).sum() for x, y in corners]
        x0, y0 = corners[int(np.argmin(cnt))]
    else:
        x0, y0 = corners[0]
    ia = ax.inset_axes([x0, y0, w, h])
    ia.patch.set_facecolor("white")
    ia.patch.set_alpha(0.88)
    return ia


def axes_frac(ax, X, Y):
    ax.figure.canvas.draw_idle()
    t = ax.transData + ax.transAxes.inverted()
    return t.transform(np.column_stack([X, Y])) if len(X) else np.zeros((0, 2))



# ============================================================================================= 00 summary
def unit_list(c):
    return CTX.units(c)


def answered(c, u):
    return CTX.answered(c, u)


def summary_plot():
    W = 46
    rows = sum(math.ceil(len(unit_list(c)) / W) for c in ORDER)
    fig, ax = plt.subplots(figsize=(15, 0.36 * rows + 0.5 * len(ORDER) + 2.4), constrained_layout=True)
    y, yt, yl = 0, [], []
    for c in ORDER:
        us = unit_list(c)
        yl.append(f"{c}\n{S[c]['passed']}/{S[c]['units']} (2 SD {S[c]['passed_2sd']})")
        yt.append(y + 0.5 * (math.ceil(len(us) / W) - 1))
        for i, u in enumerate(us):
            st = unit_status(c, u) if answered(c, u) else -1
            ax.add_patch(plt.Rectangle((i % W, y + i // W - 0.4), 0.82, 0.8, color=CNA if st < 0 else ucol(st), lw=0))
        y += math.ceil(len(us) / W) + 0.7
    ax.set_xlim(-0.5, W + 1.0)
    ax.set_ylim(y, -1)
    ax.set_yticks(yt, yl, fontsize=10)
    ax.set_xticks([])
    for s_ in ("left", "bottom"):
        ax.spines[s_].set_visible(False)
    ax.legend(handles=[Patch(color=C1, label="passed (inside mean ± 1 SD band)"), Patch(color=C2, label="passes only within 2 SD"),
                       Patch(color=CF, label="answered, outside 2 SD"), Patch(color=CNA, label="not answered")],
              loc="lower left", bbox_to_anchor=(0, 1.0), ncol=4, frameon=False, fontsize=10.5)
    ov = SC["overall"]
    fig.suptitle(f"SpineBench, all {ov['units']} scoring units, one square each: {ov['passed']} passed "
                 f"(mean card score {ov['mean_card_score']:.3f}); {ov['passed_2sd']} within 2 SD ({ov['mean_card_score_2sd']:.3f})",
                 x=0.01, ha="left", fontsize=14, color=INK)
    fig.savefig(os.path.join(OUT, "00_summary.png"), dpi=110, bbox_inches="tight", pad_inches=0.2)
    plt.close(fig)


# ============================================================================================= MSK
def model_vals(card, tid, t, refs):
    """[(x offset index of the band it is read against or None, value)] of the task's answer."""
    v = SA.unwrap(M.get(card, {}).get(tid), t.get("output"))
    if v is None:
        return []
    if isinstance(v, dict):
        out = []
        for j, (st, lo, hi, c, subj) in enumerate(refs):
            x = SA.num(v.get(subj or "")) if subj else None
            if x is None:
                x = SA.num(v.get(st))
            if x is not None:
                out.append((j, x))
        return out
    x = SA.num(v)
    return [(None, x)] if x is not None else []


def msk_plots():
    for idx, card in enumerate(ORDER):
        if card not in MSK:
            continue
        tasks = A["answers"][card]
        groups = {}
        for tid, t in tasks.items():
            groups.setdefault((t.get("output") or "value", t.get("unit") or ""), []).append(tid)
        shown = [kk for kk in groups if any(M.get(card, {}).get(t_) is not None for t_ in groups[kk])]
        hidden = [kk for kk in groups if kk not in shown]
        note = ""
        if hidden:
            n_h = sum(len(groups[kk]) for kk in hidden)
            whys = sorted({w.strip() for kk in hidden for t_ in groups[kk] if not answered(card, t_)
                           for w in CTX.reason_text(card, t_).split(";")} - {""})        # provenance decline reasons
            why = (short("; ".join(whys), 220) if len(whys) <= 2 else "see the scorecard for the reasons") if whys \
                else "see the scorecard"
            note = f"  Not shown: {n_h} tasks ({', '.join(kk[0] for kk in hidden)}) not answered: {why}."
        er = S[card].get("emg_r")
        rr = f"  EMG r over all muscles and conditions = {er['all']['r']:.2f}." if isinstance(er, dict) and er.get("all") else ""
        intro = (CARD_TEXT[card] + "  Each column is one task; each bar is the band the scorer uses: the pooled mean ± SD "
                 "where the studies are pooled, else one bar per study (mean ± SD, or its range, or ±25 % without spread; "
                 "never narrower than the unit floor" + (", or 26 % for IDP" if card in SA.REL_FLOOR else "") + "). "
                 "Dark = ±1 SD (scored), light = ±2 SD. A task passes inside the pooled bar, or inside at least half of its "
                 "studies' bars. Dot = model (blue pass, green pass within 2 SD only, orange fail)." + rr + note)
        PER = 36
        pages = []
        for kk in shown:
            tids = groups[kk]
            for q in range(math.ceil(len(tids) / PER)):
                pages.append((kk, tids[q * PER:(q + 1) * PER], q + 1, math.ceil(len(tids) / PER)))
        for pi, ((out, unit), tids, q, nq) in enumerate(pages):
            nb, bands = [], []
            for tid in tids:
                t = tasks[tid]
                per = isinstance(SA.unwrap(M.get(card, {}).get(tid), t.get("output")), dict)
                b1 = msk_bands(card, t, 1.0, per)[1]
                b2 = msk_bands(card, t, 2.0, per)[1]
                bands.append((b1, b2))
                nb.append(max(1, len(b1)))
            wid = np.array([max(1.0, 0.26 * n + 0.4) for n in nb])          # a task with many studies gets a wider column
            xc = np.cumsum(np.r_[0.0, wid[:-1]]) + wid / 2
            Wd = max(13.0, 0.40 * wid.sum() + 3.0)
            hdr = textwrap.wrap(intro, int((Wd - SCH_W - 1.0) * 12.5))
            ht = 0.62 + 0.19 * len(hdr)
            hh = max(ht, SCH_H + 0.35 - 0.95)                             # header: text left, schematic right
            L_IN, AX_H, BOT = 1.0, 5.4, 3.0
            TOP = hh + 0.95                                               # legend row + axes title
            H = TOP + AX_H + BOT
            fig = plt.figure(figsize=(Wd, H))
            ax = fig.add_axes([L_IN / Wd, BOT / H, (Wd - L_IN - 0.3) / Wd, AX_H / H])
            xs_c, ys_m, labels = [], [], []
            for i, tid in enumerate(tids):
                t = tasks[tid]
                b1, b2 = bands[i]
                if i % 2:
                    ax.axvspan(xc[i] - wid[i] / 2, xc[i] + wid[i] / 2, color="#f6f5f1", lw=0, zorder=0)
                n = nb[i]
                half = wid[i] / 2 - 0.32
                offs = np.linspace(-half, half, n) if n > 1 else [0.0]
                for j, ((_, l1, h1, c1, _), (_, l2, h2, _, _)) in enumerate(zip(b1, b2)):
                    ax.plot([xc[i] + offs[j]] * 2, [l2, h2], color=B2, lw=5.5, solid_capstyle="butt", zorder=1)
                    ax.plot([xc[i] + offs[j]] * 2, [l1, h1], color=B1, lw=5.5, solid_capstyle="butt", zorder=2)
                    ax.plot(xc[i] + offs[j], c1, "_", ms=9, color=INK, mew=1.4, zorder=3)
                st = unit_status(card, tid)
                mv = model_vals(card, tid, t, b1)
                for j, v in mv:
                    ax.plot(xc[i] if j is None else xc[i] + offs[j], v, "o", ms=7, color=ucol(st), mec="white", mew=0.8, zorder=4)
                if mv:
                    xs_c.append(np.mean([b[3] for b in b1]) if b1 else np.nan)
                    ys_m.append(np.mean([v for _, v in mv]))
                lab = TL.get(card, {}).get(tid, {}).get("label") or tid
                mk = ("✓ " if st == 2 else "✓2 " if st == 1 else "✗ ") if mv else "– "
                labels.append(wrap_lab(mk + lab, 30, 3))
            ax.set_xticks(xc, labels, rotation=50, ha="right", rotation_mode="anchor", fontsize=8.5, linespacing=1.05)
            for tl_, tid in zip(ax.get_xticklabels(), tids):
                tl_.set_color(ucol(unit_status(card, tid)) if M.get(card, {}).get(tid) is not None else MUTED)
            ax.set_xlim(0, wid.sum())
            ax.set_ylabel(f"{OUT_TEXT.get(out, out)} [{unit}]")
            ax.grid(axis="y", color=GRID, lw=0.6)
            r_, n_ = pearson(xs_c, ys_m)
            fig.text(L_IN / Wd, 1 - (hh + 0.55) / H, f"{OUT_TEXT.get(out, out)} [{unit}]: {len(tids)} tasks"
                     + (f" (part {q} of {nq})" if nq > 1 else "")
                     + (f";  r(model, measured means) = {r_:.2f}, n {n_}" if r_ is not None else ""),
                     fontsize=12, color=INK, va="top")
            fig.legend(handles=[Patch(color=B1, label="measured ±1 SD (scored band)"), Patch(color=B2, label="±2 SD"),
                                plt.Line2D([], [], marker="_", ls="", color=INK, ms=9, mew=1.4, label="measured mean"),
                                plt.Line2D([], [], marker="o", ls="", color=C1, label="model: pass"),
                                plt.Line2D([], [], marker="o", ls="", color=C2, label="pass within 2 SD only"),
                                plt.Line2D([], [], marker="o", ls="", color=CF, label="fail")],
                       loc="upper left", bbox_to_anchor=(L_IN / Wd - 0.005, 1 - (hh + 0.02) / H), ncol=6, frameon=False,
                       fontsize=9.5, borderaxespad=0)
            schematic_msk(sch_axes(fig, Wd, H, Wd - SCH_W - 0.25, 0.15), out)
            fig.text(0.2 / Wd, 1 - 0.18 / H, head(card) + (f"  (figure {pi + 1} of {len(pages)})" if len(pages) > 1 else ""),
                     fontsize=14, color=INK, va="top")
            fig.text(0.2 / Wd, 1 - 0.58 / H, "\n".join(hdr), fontsize=10, color=MUTED, va="top")
            fig.savefig(os.path.join(OUT, f"{idx + 1:02d}_{card}" + (f"_p{pi + 1}" if len(pages) > 1 else "") + ".png"), dpi=95,
                        bbox_inches="tight", pad_inches=0.2)
            plt.close(fig)

# ============================================================================================= FE + tissue
LV = ["T1", "T2", "T3", "T4", "T5", "T6", "T7", "T8", "T9", "T10", "T11", "T12", "L1", "L2", "L3", "L4", "L5", "S1"]
LRE = re.compile(r"\b(T\d{1,2}|L[1-5])\s*-\s*(T\d{1,2}|L[1-5]|S1|sacrum)\b", re.I)


def level_of(path):
    if any("pooled" in str(p).lower() for p in path):
        return "pooled FSUs"
    for p in path:
        m = LRE.search(str(p))
        if m:
            return f"{m.group(1).upper()}-{m.group(2).upper().replace('SACRUM', 'S1')}"
    return "specimen"


def lv_key(s):
    u = s.split("-")[0]
    return (LV.index(u) if u in LV else 99, s)


def sim_outputs(card, sid):
    return CTX.sim_outputs(card, sid)



def inside(v, lo, hi):
    return v is not None and lo - 1e-9 <= v <= hi + 1e-9


def ftext(fig, W, H, x_in, y_in, s, **kw):
    """Text with its top-left corner x_in / y_in inches from the figure's left / top."""
    return fig.text(x_in / W, 1 - y_in / H, s, va="top", ha="left", **kw)


def page_header(fig, W, H, title, intro, legend_handles):
    """Title, explanation and legend; returns the height used (inches)."""
    ftext(fig, W, H, 0.2, 0.18, title, fontsize=14, color=INK)
    lines = textwrap.wrap(intro, int((W - 0.6) * 12.5))
    ftext(fig, W, H, 0.2, 0.58, "\n".join(lines), fontsize=10, color=MUTED)
    y = 0.62 + 0.19 * len(lines) + 0.12
    fig.legend(handles=legend_handles, loc="upper left", bbox_to_anchor=(0.2 / W, 1 - y / H), ncol=len(legend_handles),
               frameon=False, fontsize=9.5, borderaxespad=0)
    return y + 0.45


def header_height(W, intro):
    return 0.62 + 0.19 * len(textwrap.wrap(intro, int((W - 0.6) * 12.5))) + 0.12 + 0.45


LEG_CURVE = [Patch(color=B1, label="experiment ± 1 SD (scored)"), Patch(color=B2, label="± 2 SD"),
             plt.Line2D([], [], color=C1, lw=2.2, label="model"),
             plt.Line2D([], [], marker="o", ls="", color=C1, label="model inside 1 SD"),
             plt.Line2D([], [], marker="o", ls="", color=C2, label="inside 2 SD only"),
             plt.Line2D([], [], marker="o", ls="", color=CF, label="outside 2 SD")]
LEG_VAL = [Patch(color=B1, label="experiment ± 1 SD (scored)"), Patch(color=B2, label="± 2 SD"),
           plt.Line2D([], [], marker="o", ls="", color=C1, label="model inside 1 SD"),
           plt.Line2D([], [], marker="o", ls="", color=C2, label="inside 2 SD only"),
           plt.Line2D([], [], marker="o", ls="", color=CF, label="outside 2 SD"),
           plt.Line2D([], [], marker=">", ls="", color=CF, label="model off the axis (value printed)")]


def out_status(ins, ins2):
    n = len(ins)
    return 2 if n and sum(ins) / n >= 0.8 - 1e-9 else (1 if n and sum(ins2) / n >= 0.8 - 1e-9 else 0)


def fe_plots():
    for idx, card in enumerate(ORDER):
        if card in MSK:
            continue
        sims = A["simulations"][card]
        ans = [s for s in sims if ((R.get(card) or {}).get(s) or {}).get("answered")]
        declined = len(sims) - len(ans)
        curves, scal = [], {}
        for sid in ans:
            for o, mv, pts in sim_outputs(card, sid):
                if mv is None:
                    continue
                cv = next(iter(mv.values())) if isinstance(mv, dict) and len(mv) == 1 else mv
                if is_curve(cv) and len(o["band"]) > 1 and o["band"][0][0] is not None:
                    curves.append((sid, o, cv, pts))
                else:
                    scal.setdefault((sid, o.get("unit") or ""), []).append((o, pts))
        if not ans:
            continue
        dtxt = (f"  {declined} of {len(sims)} simulations not answered (see the scorecard)."
                if declined else "")
        intro = (CARD_TEXT[card] + "  Grey bands: experimental range of all studies of the test, dark = mean ± 1 SD "
                 "(what is scored), light = ± 2 SD; blue = model. A test passes when >= 80 % of its band points (over all its "
                 "outputs) are inside 1 SD; each panel marks its own output and, after 'test', the whole test." + dtxt)
        # ---- curves: one panel per output, its schematic beside it
        PER = 9
        pages = math.ceil(len(curves) / PER)
        per_page = math.ceil(len(curves) / max(pages, 1))
        ncol = min(3, len(curves)) if curves else 1
        AXW, YL, GAPS = 4.6, 0.8, 0.15
        CW = YL + AXW + GAPS + SCH_W + 0.45
        W = 0.2 + ncol * CW
        for pi in range(pages):
            grp = curves[pi * per_page:(pi + 1) * per_page]
            nr = math.ceil(len(grp) / ncol)
            texts = []
            for sid, o, cv, pts in grp:
                ins = [inside(p[6], p[1], p[2]) for p in pts]
                ins2 = [inside(p[6], p[3], p[4]) for p in pts]
                r_, n_ = pearson([p[5] for p in pts if p[6] is not None], [p[6] for p in pts if p[6] is not None])
                ost, tst = out_status(ins, ins2), unit_status(card, sid)
                om, oc = stat_mark(ost)
                tm, _ = stat_mark(tst)
                t1 = wrap_lab(sims[sid].get("title") or sid, 74, 2)
                t2 = wrap_lab(f"{om}  {' / '.join(str(p) for p in o['path'])}: {sum(ins)}/{len(pts)} points in 1 SD, "
                              f"{sum(ins2)} in 2 SD" + (f", r {r_:.2f}" if r_ is not None else "") + f"   (test {tm})", 92, 2)
                t3 = wrap_lab(exp_caption(card, sid), 104, 3)
                h = 0.18 * (t1.count("\n") + 1) + 0.165 * (t2.count("\n") + 1) + 0.14 * (t3.count("\n") + 1) + 0.12
                texts.append((t1, t2, oc, t3, h, ins, ins2, r_))
            row_h = [max(texts[k][4] for k in range(r * ncol, min(len(grp), (r + 1) * ncol))) for r in range(nr)]
            AXH, BELOW, GAP = 2.9, 0.62, 0.35
            HDR = header_height(W, intro)
            H = HDR + sum(th + AXH + BELOW + GAP for th in row_h)
            fig = plt.figure(figsize=(W, H))
            pg = f"  (curves, page {pi + 1} of {pages})" if pages > 1 else "  (curves)"
            page_header(fig, W, H, head(card) + pg, intro, LEG_CURVE)
            y = HDR
            for r in range(nr):
                for c in range(ncol):
                    k = r * ncol + c
                    if k >= len(grp):
                        break
                    sid, o, cv, pts = grp[k]
                    t1, t2, oc, t3, th, ins, ins2, r_ = texts[k]
                    x0 = 0.2 + c * CW
                    ftext(fig, W, H, x0 + YL, y, t1, fontsize=10, color=INK, linespacing=1.15)
                    y2 = y + 0.18 * (t1.count("\n") + 1)
                    ftext(fig, W, H, x0 + YL, y2, t2, fontsize=9, color=oc, linespacing=1.15)
                    y3 = y2 + 0.165 * (t2.count("\n") + 1)
                    ftext(fig, W, H, x0 + YL, y3, t3, fontsize=8, color=MUTED, linespacing=1.15)
                    ytop = y + row_h[r]
                    ax = fig.add_axes([(x0 + YL) / W, 1 - (ytop + AXH) / H, AXW / W, AXH / H])
                    P = np.array([[np.nan if v is None else v for v in p] for p in pts], float)
                    ax.fill_between(P[:, 0], P[:, 3], P[:, 4], color=B2, lw=0)
                    ax.fill_between(P[:, 0], P[:, 1], P[:, 2], color=B1, lw=0, alpha=0.7)
                    mx = np.array(cv, float)
                    ax.plot(mx[:, 0], mx[:, 1], "-", color=C1, lw=2.2)
                    ax.plot(mx[:, 0], mx[:, 1], ".", color=C1, ms=4 if len(mx) > 1 else 9)
                    for p, a1, a2 in zip(pts, ins, ins2):
                        if p[6] is not None:
                            ax.plot(p[0], p[6], "o", ms=6, color=C1 if a1 else (C2 if a2 else CF), mec="white", mew=0.6,
                                    zorder=3)
                    bx0, bx1 = np.nanmin(P[:, 0]), np.nanmax(P[:, 0])
                    mx0, mx1 = mx[:, 0].min(), mx[:, 0].max()
                    notes = []
                    if len(mx) > 1 and (bx1 - bx0) < 0.1 * (mx1 - mx0):      # measured range tiny next to the model run
                        pad = max(0.6 * (bx1 - bx0), 0.04 * (mx1 - mx0))
                        ax.set_xlim(bx0 - pad, bx1 + pad)
                        vis = (mx[:, 0] >= bx0 - pad) & (mx[:, 0] <= bx1 + pad)
                        yy = np.r_[P[:, 1:5].ravel(), mx[vis, 1]]
                        yy = yy[np.isfinite(yy)]
                        sp = max(yy.max() - yy.min(), 1e-9)
                        ax.set_ylim(yy.min() - 0.1 * sp, yy.max() + 0.1 * sp)
                        notes.append(f"axis cropped to the measured range; model run {mx0:g} to {mx1:g}")
                    elif mx1 > bx1 + 1e-9:                                   # model run further than any measurement
                        ax.axvline(bx1, color=MUTED, lw=0.8, ls=":")
                        ax.text(bx1, 0.97, "no measured data beyond →", transform=ax.get_xaxis_transform(), rotation=90,
                                fontsize=7.5, color=MUTED, ha="right", va="top")
                    top = np.nanmax(np.abs(P[:, 1:5]))
                    if np.nanmax(np.abs(mx[:, 1])) > 4 * max(top, 1e-9):
                        ax.set_ylim(min(np.nanmin(P[:, 3]), 0) - 0.1 * top, 1.8 * top)
                        notes.append(f"model reaches {np.nanmax(mx[:, 1]):.3g} (off the axis)")
                    if len(mx) == 1:
                        notes.append("the model gave a single point")
                    if notes:
                        ax.text(0.02, 0.97, "\n".join(notes), transform=ax.transAxes, ha="left", va="top", fontsize=8.5,
                                color=C1, bbox=dict(fc="white", ec="none", alpha=0.85, pad=1.5))
                    ax.set_xlabel(sweep_axis(card, sid))
                    ax.set_ylabel(o.get("unit") or "")
                    ax.grid(color=GRID, lw=0.6)
                    schematic_fe(sch_axes(fig, W, H, x0 + YL + AXW + GAPS, ytop), fe_info(card, sid))
                y += row_h[r] + AXH + BELOW + GAP
            fig.savefig(os.path.join(OUT, f"{idx + 1:02d}_{card}_curves" + (f"_p{pi + 1}" if pages > 1 else "") + ".png"),
                        dpi=95, bbox_inches="tight", pad_inches=0.2)
            plt.close(fig)
        # ---- single values: one block per (simulation, unit), its schematic beside it
        if scal:
            LAB, AXW_V = 4.4, 9.4
            W = 0.2 + LAB + AXW_V + 0.3 + SCH_W + 0.3
            RP = 0.42
            blocks = []
            for (sid, unit) in scal:
                rows_ = [(o, p) for o, pts in scal[(sid, unit)] for p in pts]
                st = unit_status(card, sid)
                mk, colr = stat_mark(st)
                t1 = wrap_lab(f"{mk}  {sims[sid].get('title') or sid}  [{unit}]", 120, 2)
                t3 = wrap_lab(exp_caption(card, sid), 150, 2)
                th = 0.2 * (t1.count("\n") + 1) + 0.15 * (t3.count("\n") + 1) + 0.1
                axh = RP * len(rows_) + 0.1
                body = max(axh + 0.55, SCH_H + 0.1)
                blocks.append(((sid, unit), rows_, st, colr, t1, t3, th, axh, th + body + 0.4))
            chunks, cur, h = [], [], 0.0
            for b in blocks:
                if cur and h + b[-1] > 24.0:
                    chunks.append(cur)
                    cur, h = [], 0.0
                cur.append(b)
                h += b[-1]
            chunks.append(cur)
            for pi, ck in enumerate(chunks):
                HDR = header_height(W, intro)
                H = HDR + sum(b[-1] for b in ck)
                fig = plt.figure(figsize=(W, H))
                pg = f"  (single values, page {pi + 1} of {len(chunks)})" if len(chunks) > 1 else "  (single values)"
                page_header(fig, W, H, head(card) + pg, intro, LEG_VAL)
                y = HDR
                for (sid, unit), rows_, st, colr, t1, t3, th, axh, bh in ck:
                    ftext(fig, W, H, 0.2, y, t1, fontsize=10.5, color=colr if st < 2 else INK, linespacing=1.15)
                    ftext(fig, W, H, 0.2, y + 0.2 * (t1.count("\n") + 1), t3, fontsize=8.5, color=MUTED, linespacing=1.15)
                    ytop = y + th
                    ax = fig.add_axes([(0.2 + LAB) / W, 1 - (ytop + axh) / H, AXW_V / W, axh / H])
                    band = [v for o, p in rows_ for v in (p[3], p[4]) if v is not None]
                    lo, hi = min(band), max(band)
                    span = max(hi - lo, 0.05 * max(abs(lo), abs(hi)), 1e-6)
                    mvals = [p[6] for o, p in rows_ if p[6] is not None]
                    keep = [v for v in mvals if lo - 2.5 * span <= v <= hi + 2.5 * span]
                    x0_, x1_ = min([lo] + keep), max([hi] + keep)
                    pad = 0.06 * (x1_ - x0_) or 1.0
                    x0_, x1_ = x0_ - pad, x1_ + pad
                    labs, cx, cy = [], [], []
                    for r_i, (o, (x, l1, h1, l2, h2, mid, v)) in enumerate(rows_):
                        ax.plot([l2, h2], [r_i, r_i], color=B2, lw=9, solid_capstyle="butt")
                        ax.plot([l1, h1], [r_i, r_i], color=B1, lw=9, solid_capstyle="butt", alpha=0.8)
                        if v is not None:
                            col = C1 if inside(v, l1, h1) else (C2 if inside(v, l2, h2) else CF)
                            if x0_ <= v <= x1_:
                                ax.plot(v, r_i, "o", ms=8, color=col, mec="white", mew=0.8, zorder=3)
                            else:
                                right = v > x1_
                                ax.plot(x1_ if right else x0_, r_i, ">" if right else "<", ms=9, color=col, zorder=3, clip_on=False)
                                ax.text(x1_ - 0.012 * (x1_ - x0_) if right else x0_ + 0.012 * (x1_ - x0_), r_i - 0.28,
                                        f"model {v:.3g}", ha="right" if right else "left", va="bottom", fontsize=8.5, color=col)
                            cx.append(mid)
                            cy.append(v)
                        lab = " / ".join(str(p) for p in o["path"][1:]) or str(o["path"][0])
                        labs.append(wrap_lab(lab + (f" @ {x:g}" if x is not None else ""), 50, 2))
                    ax.set_xlim(x0_, x1_)
                    ax.set_yticks(range(len(rows_)), labs, fontsize=9, linespacing=1.05)
                    ax.set_ylim(len(rows_) - 0.5, -0.5)
                    ax.grid(axis="x", color=GRID, lw=0.6)
                    r_, n_ = pearson(cx, cy)
                    ax.set_xlabel(unit + (f"      r(model, measured) = {r_:.2f}" if r_ is not None else ""), fontsize=9.5)
                    schematic_fe(sch_axes(fig, W, H, 0.2 + LAB + AXW_V + 0.3, ytop), fe_info(card, sid))
                    y += bh
                fig.savefig(os.path.join(OUT, f"{idx + 1:02d}_{card}_values" + (f"_p{pi + 1}" if len(chunks) > 1 else "")
                                         + ".png"), dpi=95, bbox_inches="tight", pad_inches=0.2)
                plt.close(fig)
        # ---- per level (FE)
        if card in FE:
            cells = {}
            for sid in ans:
                for o, mv, pts in sim_outputs(card, sid):
                    cells.setdefault(sid, {}).setdefault(level_of(o["path"]), []).extend(pts)
            lvls = sorted({lv for d in cells.values() for lv in d}, key=lv_key)
            sids = list(cells)
            G = np.full((len(sids), len(lvls)), np.nan)
            NA = np.zeros_like(G, bool)
            for a_, sid in enumerate(sids):
                for b_, lv in enumerate(lvls):
                    pts = cells[sid].get(lv)
                    if not pts:
                        continue
                    if all(p[6] is None for p in pts):
                        NA[a_, b_] = True
                    else:
                        G[a_, b_] = sum(inside(p[6], p[1], p[2]) for p in pts) / len(pts)
            labs = [f"{('✓' if unit_status(card, s) == 2 else ('✓2' if unit_status(card, s) == 1 else '✗'))}  "
                    + wrap_lab(sims[s].get("title") or s, 78, 2) for s in sids]
            cnt = {}
            for l_ in labs:
                cnt[l_] = cnt.get(l_, 0) + 1
            labs = [l_ + (f"  [{s}]" if cnt[l_] > 1 else "") for l_, s in zip(labs, sids)]
            cmap = ListedColormap(["#eb6834", "#f2b48a", "#9ec5f4", "#2a78d6"])
            norm = BoundaryNorm([0, 0.5, 0.8, 0.999, 1.001], cmap.N)
            W = max(14.0, 0.75 * len(lvls) + 8.3)
            title_ = (f"{card} per level: % of each test's band points inside 1 SD ({S[card]['passed']} of {S[card]['units']} "
                      f"passed; ✓ pass, ✓2 within 2 SD only, ✗ fail)")
            expl = ("Rows: the answered tests; columns: the spinal level the output belongs to ('specimen' = a whole-specimen "
                    "output, 'pooled FSUs' = mean over several FSUs).")
            HDR = header_height(W, expl)
            RH = 0.5
            H = HDR + RH * len(sids) + 1.0
            fig = plt.figure(figsize=(W, H))
            page_header(fig, W, H, title_, expl,
                        [Patch(color="#2a78d6", label="all points inside 1 SD"), Patch(color="#9ec5f4", label=">= 80 %"),
                         Patch(color="#f2b48a", label="50-80 %"), Patch(color="#eb6834", label="< 50 %"),
                         Patch(color=CNA, label="output not answered")])
            ax = fig.add_axes([7.4 / W, 1.0 / H, (W - 7.7) / W, RH * len(sids) / H])
            ax.imshow(G, cmap=cmap, norm=norm, aspect="auto")
            for a_ in range(len(sids)):
                for b_ in range(len(lvls)):
                    if NA[a_, b_]:
                        ax.add_patch(plt.Rectangle((b_ - 0.5, a_ - 0.5), 1, 1, color=CNA, lw=0))
                    elif not np.isnan(G[a_, b_]):
                        ax.text(b_, a_, f"{G[a_, b_] * 100:.0f}", ha="center", va="center", fontsize=9,
                                color="white" if (G[a_, b_] > 0.79 or G[a_, b_] < 0.5) else INK)
            ax.set_xticks(range(len(lvls)), lvls, rotation=40, ha="right", fontsize=10)
            ax.set_yticks(range(len(sids)), labs, fontsize=9, linespacing=1.05)
            for tl_, s in zip(ax.get_yticklabels(), sids):
                tl_.set_color(ucol(unit_status(card, s)) if unit_status(card, s) < 2 else INK)
            for s_ in ("top", "right", "left", "bottom"):
                ax.spines[s_].set_visible(False)
            fig.savefig(os.path.join(OUT, f"{idx + 1:02d}_{card}_levels.png"), dpi=100, bbox_inches="tight", pad_inches=0.2)
            plt.close(fig)


# ============================================================================================= scorecard
def reason(card, uid):
    """Short decline note for the scorecard, from the provenance text (without provenance: "not answered")."""
    if not CTX.has_prov:
        return "not answered"
    v = (CTX.PV.get(card) or {}).get(uid) or {}
    if not isinstance(v, dict):
        return "not answered"
    r = str(v.get("reason") or json.dumps(v.get("nulls") or "")).lower()
    for k, lab in [("rib", "no rib cage"), ("nucleotomy", "no nucleotomy mesh"), ("nucleus", "no nucleotomy mesh"),
                   ("creep", "no creep"), ("fixator", "no fixator in the MSK model"), ("dynamic or ground", "dynamic activity"),
                   ("support not modelled", "external support"), ("lateral reach", "turned load: not mapped"),
                   ("cross-section", "ligaments are springs"), ("a0", "ligaments are springs"),
                   ("without", "posture angle not given"), ("never fell below", "muscles never relax"),
                   ("obliquity", "pelvic tilt: not mapped"), ("fused", "fused posture: not mapped"),
                   ("posture", "fused posture: not mapped"), ("segments", "specimen > 6 segments: not run"),
                   ("outside [", "dropped by self-check"), ("physical bounds", "dropped by self-check")]:
        if k in r:
            return lab
    return "not answered"



def scorecard(res_dir):
    CAT = {"lumbar_idp_invivo": "MSK, in vivo", "thoracic_idp_invivo": "MSK, in vivo", "flexion_relaxation": "MSK, in vivo",
           "emg_load_holding": "MSK, in vivo", "maximal_exertions": "MSK, in vivo", "implant_loads_invivo": "MSK, in vivo",
           "lumbar_rom": "FE, range of motion", "thoracic_rom": "FE, range of motion", "lumbar_resection": "FE, resection",
           "thoracic_resection": "FE, resection", "idp_invitro": "FE, disc pressure", "facet_forces": "FE, facet forces",
           "segment_stiffness": "FE, stiffness", "annulus_tissue": "Tissue", "ligament_tissue": "Tissue",
           "ribcage_tissue": "Tissue"}
    lines = []                           # (category, card, label, mark1, mark2, note)
    for c in ORDER:
        if c in MSK:
            tl = {t["id"]: t for t in (TASKS.get(c) or {}).get("tasks") or []}
            groups = {}
            for tid in A["answers"][c]:
                st = (tl.get(tid, {}).get("studies") or ["?"])[0]
                groups.setdefault(st, []).append(tid)
            for st, tids in groups.items():
                n = len(tids)
                p1 = sum(unit_status(c, t) == 2 and answered(c, t) for t in tids)
                p2 = sum(unit_status(c, t) >= 1 and answered(c, t) for t in tids)
                na = sum(not answered(c, t) for t in tids)
                lines.append((CAT[c], c, f"{st}: {n} tasks", f"✓ {p1}  ✗ {n - na - p1}", f"✓ {p2}",
                              (f"{na} not answered ({reason(c, next(t for t in tids if not answered(c, t)))})" if na else "")))
        else:
            for sid, sim in A["simulations"][c].items():
                if not answered(c, sid):
                    lines.append((CAT[c], c, short(sim.get("title") or sid, 80), "–", "–", reason(c, sid)))
                    continue
                st = unit_status(c, sid)
                pp = ((R.get(c) or {}).get(sid) or {}).get("points_passed") or ""
                lines.append((CAT[c], c, short(sim.get("title") or sid, 80), "✓" if st == 2 else "✗",
                              "✓" if st >= 1 else "✗", f"{pp} points in band"))
    # markdown
    md = ["# SpineBench scorecard" + ("" if CTX.default_name else f": {CTX.name}"), "",
          "✓ = passed, ✗ = failed, – = not answered. FE and tissue: one row per test (simulation; it passes with >= 80 % "
          "of its band points inside). MSK: one row per study, counting its tasks.", ""]
    cur = None
    for cat_, c, lab, m1, m2, note in lines:
        if (cat_, c) != cur:
            cur = (cat_, c)
            md += ["", f"## {cat_}: {c} ({S[c]['passed']}/{S[c]['units']} within 1 SD, {S[c]['passed_2sd']} within 2 SD)", "",
                   "| test | 1 SD | 2 SD | note |", "|---|---|---|---|"]
        md.append(f"| {lab.replace('|', '/')} | {m1} | {m2} | {note} |")
    with open(os.path.join(res_dir, "scorecard.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    # figure pages
    pages = math.ceil(len(lines) / 48)
    PER = math.ceil(len(lines) / pages)
    for pi in range(pages):
        grp = lines[pi * PER:(pi + 1) * PER]
        H = 0.31 * len(grp) + 1.6
        fig = plt.figure(figsize=(16, H))
        ax = fig.add_axes([0.01, 0.4 / H, 0.98, 1 - 1.3 / H])
        ax.axis("off")
        ax.set_xlim(0, 100)
        ax.set_ylim(len(grp) + 0.5, -1.2)
        for col_x, hdr in ((0, "category / card"), (24, "test (FE, tissue) or study (MSK)"), (64, "1 SD"), (72, "2 SD"), (78, "note")):
            ax.text(col_x, -0.8, hdr, fontsize=10, color=MUTED, fontweight="bold")
        prev = None
        for k, (cat_, c, lab, m1, m2, note) in enumerate(grp):
            if k % 2 == 0:
                ax.add_patch(Rectangle((0, k - 0.5), 100, 1, color="#f6f5f1", lw=0))
            if (cat_, c) != prev:
                ax.text(0, k, f"{cat_}: {c}", fontsize=9.5, color=INK, fontweight="bold", va="center")
                prev = (cat_, c)
            ax.text(24, k, short(lab, 88), fontsize=9.5, color=INK, va="center")
            for xx, m in ((64, m1), (72, m2)):
                colr = C1 if m.startswith("✓") and "✗" not in m else (CF if m.startswith("✗") else (MUTED if m == "–" else INK))
                ax.text(xx, k, m, fontsize=10.5 if len(m) < 3 else 9.5, color=colr, va="center", fontweight="bold")
            ax.text(78, k, short(note, 52), fontsize=8.5, color=MUTED, va="center")
        fig.text(0.01, 1 - 0.25 / H, f"Scorecard, page {pi + 1} of {pages}: ✓ passed, ✗ failed, – not answered "
                 f"(FE/tissue: one row per test; MSK: one row per study with its task counts)", fontsize=13, color=INK,
                 va="top")
        fig.savefig(os.path.join(OUT, f"99_scorecard_p{pi + 1}.png"), dpi=100, bbox_inches="tight", pad_inches=0.2)
        plt.close(fig)


# ============================================================================================= entry point
def make(ctx, out_dir):
    """Write out_dir/plots/*.png and out_dir/scorecard.md for one submission (ctx: common.Context)."""
    global CTX, A, M, R, S, SC, TASKS, SIMT, TL, OUT
    CTX, A, M, R, S, SC, TASKS = ctx, ctx.A, ctx.M, ctx.R, ctx.S, ctx.SC, ctx.TASKS
    SIMT = {c: {s_["id"]: s_ for s_ in ((TASKS.get(c) or {}).get("simulations") or [])} for c in FE + TIS}
    TL = {c: {t["id"]: t for t in ((TASKS.get(c) or {}).get("tasks") or [])} for c in MSK}
    OUT = os.path.join(out_dir, "plots")
    os.makedirs(OUT, exist_ok=True)
    with plt.rc_context():
        plt.rcdefaults()
        plt.rcParams.update(RC)
        summary_plot()
        msk_plots()
        fe_plots()
        scorecard(out_dir)
    return sorted(os.listdir(OUT))
