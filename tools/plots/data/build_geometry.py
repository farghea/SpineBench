"""Build anatomy_geometry.json: the 2D side-view drawing used by tools/plots/fig_anatomy.py.

MAINTAINER SCRIPT, NOT NEEDED TO MAKE PLOTS: the plots read the committed anatomy_geometry.json. Run this only to
rebuild that file from the SpineTwin meshes (needs plan_agent, scipy and contourpy, which the plots do not).

Run once (needs plan_agent, read-only; ~1 min):
    /home/faghea/miniconda3/envs/vertlm/bin/python -B build_geometry.py

Sources (nothing in plan_agent is written; bytecode writing is switched off):
  * Spine T1-S1 and pelvis: the SpineTwin shape-model mesh (plan_agent/spine42/spine42.npz: faces, bone and
    class labels) on the app's no-film spine `ssm42.mean_spine()` -- the mean bones in the 42 spines' average
    pose (= the FE template geometry, reference_mesh/avg_template.npz "V"), lordosis raised to PI - 5 and turned
    to a pelvic tilt of 20 deg (standing).  +x anterior, +y left, +z up, mm.
  * Rib cage (left ribs 1-12, sternum), cervical spine and the erector spinae fascicles: the OpenSim MSK model
    (plan_agent/msk/opensim_files/280_SizeScaled_CurvatureAdjust_MuscleAdjust.osim + Geometry/*.vtp) at its
    default pose, placed on the spine by a 2D similarity fitted on the vertebral centroids.

Output (one JSON file, mm, x to the right = posterior, y up): polygons are lists of rings; see `geo` below.
tools/plots/fig_anatomy.py only needs this file, so the figure can be drawn without plan_agent.
"""
import json
import os
import re
import sys
import xml.etree.ElementTree as ET

import numpy as np
import matplotlib

matplotlib.use("Agg")
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.collections import PolyCollection, LineCollection
from scipy.ndimage import gaussian_filter, binary_closing, binary_fill_holes
import contourpy

sys.dont_write_bytecode = True
PLAN = "/mnt/c/Users/Utilisateur/Desktop/plan_agent"
sys.path.insert(0, PLAN)
from app.core.shape import ssm42, spine42  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "anatomy_geometry.json")
OSIM = os.path.join(PLAN, "msk/opensim_files/280_SizeScaled_CurvatureAdjust_MuscleAdjust.osim")
GEO = os.path.join(os.path.dirname(OSIM), "Geometry")

LEVELS = [f"T{i}" for i in range(1, 13)] + [f"L{i}" for i in range(1, 6)]
SPINE = LEVELS + ["S1"]
RES = 0.25          # mm per pixel of the bone rasters
LIGHT = np.array([0.35, 0.80, 0.50])   # world: anterior, toward the viewer (left), up
LIGHT /= np.linalg.norm(LIGHT)


# ------------------------------------------------------------------ helpers
def to2(P):
    """world (x ant, y left, z up) -> drawing (x posterior to the right, y up)."""
    P = np.atleast_2d(P)
    return np.column_stack([-P[:, 0], P[:, 2]])


def rdp(P, eps):
    """Ramer-Douglas-Peucker on an open or closed polyline."""
    P = np.asarray(P, float)
    if len(P) < 4:
        return P
    keep = np.zeros(len(P), bool)
    keep[0] = keep[-1] = True
    stack = [(0, len(P) - 1)]
    while stack:
        a, b = stack.pop()
        if b <= a + 1:
            continue
        d = P[b] - P[a]
        n = np.hypot(*d)
        seg = P[a + 1:b] - P[a]
        dist = np.abs(seg[:, 0] * d[1] - seg[:, 1] * d[0]) / n if n > 1e-9 else np.hypot(seg[:, 0], seg[:, 1])
        k = int(np.argmax(dist))
        if dist[k] > eps:
            keep[a + 1 + k] = True
            stack += [(a, a + 1 + k), (a + 1 + k, b)]
    return P[keep]


class Raster:
    """An exact-colour Agg canvas over a mm box: draw primitives, read back the pixels."""

    def __init__(self, x0, x1, y0, y1, res=RES):
        self.x0, self.y0, self.res = x0, y0, res
        self.w, self.h = int(np.ceil((x1 - x0) / res)), int(np.ceil((y1 - y0) / res))
        self.fig = Figure(figsize=(self.w / 100, self.h / 100), dpi=100)
        FigureCanvasAgg(self.fig)
        self.ax = self.fig.add_axes([0, 0, 1, 1])
        self.ax.set_xlim(x0, x0 + self.w * res)
        self.ax.set_ylim(y0, y0 + self.h * res)
        self.ax.axis("off")
        self.fig.patch.set_facecolor((0, 0, 0))

    def image(self):
        self.fig.canvas.draw()
        a = np.asarray(self.fig.canvas.buffer_rgba())[:, :, :3].astype(int)
        return a[::-1]          # row 0 = lowest y

    def grid(self):
        xs = self.x0 + (np.arange(self.w) + 0.5) * self.res
        ys = self.y0 + (np.arange(self.h) + 0.5) * self.res
        return xs, ys


def contours(xs, ys, field, level, eps=0.2, min_len=6):
    cg = contourpy.contour_generator(xs, ys, field)
    out = []
    for L in cg.lines(level):
        if len(L) >= min_len:
            out.append(rdp(L, eps))
    return out


def filled(xs, ys, field, lo, hi, eps=0.25, min_area=1.0):
    """polygons (list of rings) where lo <= field < hi."""
    cg = contourpy.contour_generator(xs, ys, field, fill_type=contourpy.FillType.OuterOffset)
    pts, offs = cg.filled(lo, hi)
    polys = []
    for P, o in zip(pts, offs):
        rings = [rdp(P[o[i]:o[i + 1]], eps) for i in range(len(o) - 1)]
        rings = [r for r in rings if len(r) >= 4]
        if not rings:
            continue
        x, y = rings[0][:, 0], rings[0][:, 1]
        if 0.5 * abs(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1))) < min_area:
            continue
        polys.append(rings)
    return polys


def smooth_in(field, mask, sigma):
    num = gaussian_filter(field * mask, sigma)
    den = gaussian_filter(mask.astype(float), sigma)
    return np.where(den > 1e-6, num / np.maximum(den, 1e-6), 0.0)


def similarity2(A, B):
    """s, R, t with B ~ s R A + t (Umeyama)."""
    ma, mb = A.mean(0), B.mean(0)
    A0, B0 = A - ma, B - mb
    U, S, Vt = np.linalg.svd(B0.T @ A0)
    D = np.diag([1, np.sign(np.linalg.det(U @ Vt))])
    R = U @ D @ Vt
    s = np.trace(np.diag(S) @ D) / (A0 ** 2).sum()
    return s, R, mb - s * R @ ma


# ------------------------------------------------------------------ the spine mesh
d = spine42.data()
V = ssm42.mean_spine()
F = d["F"].astype(int)
bone = d["bone"].astype(int)
cls = d["cls"].astype(int)
BN = list(d["bones"])
fr = ssm42.frames(V)
up = {L: fr[L][0][2] for L in LEVELS}
ant = {L: fr[L][0][1] for L in LEVELS}
cen = {L: fr[L][1] for L in LEVELS}
up["S1"], ant["S1"], cen["S1"] = fr["PELVIS"][0][2], fr["PELVIS"][0][1], fr["PELVIS"][1]

fbone = bone[F[:, 0]]
same = (bone[F] == fbone[:, None]).all(1)
F, fbone = F[same], fbone[same]
fcls = np.array([np.bincount(c + 1, minlength=5).argmax() - 1 for c in cls[F]])

# outward normals per bone (signed volume)
T3 = V[F]
N = np.cross(T3[:, 1] - T3[:, 0], T3[:, 2] - T3[:, 0])
for b in np.unique(fbone):
    k = fbone == b
    vol = np.einsum("ij,ij->i", T3[k, 0], np.cross(T3[k, 1], T3[k, 2])).sum()
    if vol < 0:
        N[k] *= -1
N /= np.linalg.norm(N, axis=1, keepdims=True) + 1e-12
shade = 0.18 + 0.82 * np.clip(N @ LIGHT, 0, 1)

P2 = to2(V)
pad = 6.0


def render_bones(bones_idx):
    k = np.isin(fbone, bones_idx)
    tri = P2[F[k]]
    x0, y0 = tri.reshape(-1, 2).min(0) - pad
    x1, y1 = tri.reshape(-1, 2).max(0) + pad
    R = Raster(x0, x1, y0, y1)
    depth = T3[k][:, :, 1].mean(1)          # +y = toward the viewer
    order = np.argsort(depth)
    cols = np.column_stack([(fbone[k] + 1) / 255.0, shade[k], (fcls[k] + 2) / 255.0])[order]
    pc = PolyCollection(tri[order], facecolors=cols, edgecolors=cols, linewidths=0.35, antialiased=False)
    R.ax.add_collection(pc)
    img = R.image()
    return R, img


geo = {"units": "mm; x to the right = posterior, y up (drawing frame, anterior to the left)",
       "source": "SpineTwin shape-model mesh (ssm42.mean_spine) + OpenSim MSK rib cage and muscles",
       "bones": {}, "discs": {}, "facets": {}, "anchors": {}}

R, img = render_bones([BN.index(L) for L in SPINE])
xs, ys = R.grid()
ident = img[:, :, 0]
shd = img[:, :, 1] / 255.0
icls = img[:, :, 2]
for L in SPINE:
    m = ident == BN.index(L) + 1
    m = binary_fill_holes(binary_closing(m, iterations=2))
    mf = gaussian_filter(m.astype(float), 0.8)
    outline = contours(xs, ys, mf, 0.5, eps=0.18)
    sh = smooth_in(shd, m, 2.2)
    sh = np.where(m, sh, 1.0)
    levels = {}
    for nm, lo, hi in (("shade2", -1, 0.42), ("shade1", 0.42, 0.62), ("light", 0.86, 2.0)):
        f = np.where(mf > 0.5, sh, 1.0 if nm != "light" else 0.0)
        levels[nm] = [[r.round(2).tolist() for r in p] for p in filled(xs, ys, f, lo, hi)]
    entry = {"outline": [o.round(2).tolist() for o in outline], **levels}
    if L != "S1":       # the vertebral body alone (drawn again over the ribs; the implant marker at L1)
        mb = (ident == BN.index(L) + 1) & (icls == 2)
        mb = binary_fill_holes(binary_closing(mb, iterations=2))
        entry["body"] = [o.round(2).tolist() for o in contours(xs, ys, gaussian_filter(mb.astype(float), 0.8), 0.5)]
    geo["bones"][L] = entry

# ilium (near side) + hip centre, drawn faint behind
Ri, imgi = render_bones([BN.index("ILIUM_L")])
xi, yi = Ri.grid()
mi = binary_fill_holes(binary_closing(imgi[:, :, 0] == BN.index("ILIUM_L") + 1, iterations=2))
mfi = gaussian_filter(mi.astype(float), 1.0)
shi = np.where(mi, smooth_in(imgi[:, :, 1] / 255.0, mi, 3.0), 1.0)
geo["ilium"] = {"outline": [o.round(2).tolist() for o in contours(xi, yi, mfi, 0.5, eps=0.3)],
                "shade1": [[r.round(2).tolist() for r in p] for p in filled(xi, yi, np.where(mfi > 0.5, shi, 1.0), -1, 0.5, eps=0.35)]}
hip = to2(ssm42.hip_centre(V, "ILIUM_L"))[0]
geo["hip"] = {"centre": hip.round(2).tolist(), "r": 23.0}


# ------------------------------------------------------------------ discs (between the endplate bands)
def endplate_band(L, which, band=3.5):
    k = (bone == BN.index(L)) & (cls == 0)
    Q = V[k]
    h = (Q - cen[L]) @ up[L]
    sel = h < h.min() + band if which == "inf" else h > h.max() - band
    return Q[sel]


def hull(P):
    from scipy.spatial import ConvexHull
    hh = ConvexHull(P)
    return P[hh.vertices]


pairs = list(zip(SPINE[:-1], SPINE[1:]))
for a, b in pairs:
    Q = np.vstack([endplate_band(a, "inf"), endplate_band(b, "sup")])
    H = hull(to2(Q))
    # a little anterior / posterior bulge so the disc reads past the rims
    c = H.mean(0)
    geo["discs"][a] = {"poly": H.round(2).tolist(), "upper": a, "lower": b,
                       "front": to2(Q[np.argmax(Q @ ant[a])])[0].round(2).tolist(),
                       "back": to2(Q[np.argmin(Q @ ant[a])])[0].round(2).tolist(),
                       "centre": c.round(2).tolist()}

# ------------------------------------------------------------------ facet joints (near side)
from scipy.spatial import cKDTree  # noqa: E402
for a, b in pairs:
    ka = (bone == BN.index(a)) & (cls == 3) & (V[:, 1] > 3)
    kb = (bone == BN.index(b)) & (cls == 3) & (V[:, 1] > 3)
    if b == "S1":
        kb = (bone == BN.index(b)) & (V[:, 1] > 3)
    A, B = V[ka], V[kb]
    dd, j = cKDTree(B).query(A)
    close = dd < min(dd.min() + 2.5, 6.0)
    C = np.vstack([A[close], B[j[close]]])
    C2 = to2(C)
    m = C2.mean(0)
    u, s, vt = np.linalg.svd(C2 - m)
    ax_ = vt[0]
    half = max(2.2, 2.0 * np.sqrt(s[0] ** 2 / len(C2)))
    geo["facets"][a] = {"centre": m.round(2).tolist(), "axis": ax_.round(4).tolist(),
                        "half_len": round(float(half), 2), "gap": round(float(dd.min()), 2)}

# ------------------------------------------------------------------ ligaments
tips, fronts = [], []
for L in LEVELS:
    k = (bone == BN.index(L)) & (cls == 2)
    Q = V[k]
    tips.append(to2(Q[np.argmin(Q @ ant[L] + 0.15 * (Q @ up[L]))])[0])
for L in SPINE:
    k = (bone == BN.index(L)) & (cls == 0)
    Q = V[k]
    h = (Q - cen[L]) @ up[L]
    for lo, hi in ((0.75, 1.0), (0.4, 0.6), (0.0, 0.25)):
        hq = (h - h.min()) / (h.max() - h.min())
        sel = (hq >= lo) & (hq <= hi) & (np.abs(Q[:, 1]) < 6)
        if sel.sum():
            fronts.append(to2(Q[sel][np.argmax(Q[sel] @ ant[L])])[0])
    if L == "S1":
        break
geo["ligaments"] = {"supraspinous": np.array(tips).round(2).tolist(),
                    "anterior_longitudinal": np.array(fronts).round(2).tolist()}

# ------------------------------------------------------------------ MSK model: forward kinematics
def vec(el, tag):
    e = el.find(tag)
    return np.array([float(x) for x in e.text.split()]) if e is not None and e.text and e.text.strip() else np.zeros(3)


def rx(a): c, s = np.cos(a), np.sin(a); return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
def ry(a): c, s = np.cos(a), np.sin(a); return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
def rz(a): c, s = np.cos(a), np.sin(a); return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def hom(R, p):
    M = np.eye(4); M[:3, :3] = R; M[:3, 3] = p
    return M


root = ET.parse(OSIM).getroot()
bodies = {}
for b in root.iter("Body"):
    j = b.find("Joint")
    jj = list(j)[0] if j is not None and len(list(j)) else None
    vo = b.find("VisibleObject")
    dgs = [(dg.find("geometry_file").text, vec(dg, "transform") if dg.find("transform") is not None else np.zeros(6))
           for dg in b.iter("DisplayGeometry") if dg.find("geometry_file") is not None and dg.find("geometry_file").text]
    info = {"geoms": [g for g, _ in dgs], "gtf": {g: t for g, t in dgs},
            "scale": vec(vo, "scale_factors") if vo is not None and vo.find("scale_factors") is not None else np.ones(3)}
    if jj is not None:
        info.update(parent=jj.find("parent_body").text, lip=vec(jj, "location_in_parent"),
                    oip=vec(jj, "orientation_in_parent"), loc=vec(jj, "location"), ori=vec(jj, "orientation"))
    bodies[b.get("name")] = info
# every coordinate's default value is 0 and every transform-axis function is 0 there: the joint transforms
# are the fixed parent / child frames only.
assert all(float(e.text) == 0 for e in root.iter("default_value"))
XG = {"ground": np.eye(4)}


def xg(nm):
    if nm not in XG:
        b = bodies[nm]
        eul = lambda v: rx(v[0]) @ ry(v[1]) @ rz(v[2])          # noqa: E731
        XG[nm] = xg(b["parent"]) @ hom(eul(b["oip"]), b["lip"]) @ np.linalg.inv(hom(eul(b["ori"]), b["loc"]))
    return XG[nm]


def read_vtp(path):
    txt = open(path).read()

    def arr(section, name):
        sec = re.search(r"<%s>(.*?)</%s>" % (section, section), txt, re.S)
        if not sec:
            return np.zeros(0, int)
        m = re.search(r'Name="%s"[^>]*>(.*?)</DataArray>' % name, sec.group(1), re.S)
        return np.array(m.group(1).split(), float).astype(int) if m and m.group(1).strip() else np.zeros(0, int)
    sec = re.search(r"<Points>(.*?)</Points>", txt, re.S)
    m = re.search(r"<DataArray[^>]*>(.*?)</DataArray>", sec.group(1), re.S)
    P = np.array(m.group(1).split(), float).reshape(-1, 3)
    out = {"P": P}
    for sec in ("Lines", "Polys"):
        c, o = arr(sec, "connectivity"), arr(sec, "offsets")
        out[sec] = [c[s:e] for s, e in zip(np.r_[0, o[:-1]], o)] if len(o) else []
    return out


def body_geom(nm):
    """[(points world-mm in OpenSim axes, lines, polys)] for a body's meshes."""
    b = bodies[nm]
    M = xg(nm)
    res = []
    for g in b["geoms"]:
        p = os.path.join(GEO, g)
        if not os.path.exists(p):
            continue
        G = read_vtp(p)
        tf = b["gtf"][g]
        Rg = rx(tf[0]) @ ry(tf[1]) @ rz(tf[2])
        P = (G["P"] @ Rg.T + tf[3:6]) * b["scale"]
        P = P @ M[:3, :3].T + M[:3, 3]
        res.append((P * 1000.0, G["Lines"], G["Polys"]))
    return res


def os2(P):
    """OpenSim (x ant, y up, z right) -> drawing."""
    return np.column_stack([-P[:, 0], P[:, 1]])


msk_name = {**{f"T{i}": f"thoracic{i}" for i in range(1, 13)}, **{f"L{i}": f"lumbar{i}" for i in range(1, 6)}}
A_, B_ = [], []
for L in LEVELS:
    P = np.vstack([g[0] for g in body_geom(msk_name[L])])
    A_.append(os2(P).mean(0))
    B_.append(to2(V[bone == BN.index(L)]).mean(0))
A_, B_ = np.array(A_), np.array(B_)
s_t, R_t, t_t = similarity2(A_[:12], B_[:12])        # rib cage: fitted on T1-T12
s_a, R_a, t_a = similarity2(A_, B_)                   # muscles: T1-L5
place_t = lambda P: (s_t * (R_t @ os2(P).T)).T + t_t     # noqa: E731
place_a = lambda P: (s_a * (R_a @ os2(P).T)).T + t_a     # noqa: E731
print("rib-cage fit: scale %.3f, residual %.1f mm" % (s_t, np.abs((s_t * (R_t @ A_[:12].T)).T + t_t - B_[:12]).max()))


def stroke_polys(segs, width, res=0.5, eps=0.35, close=2):
    """filled outline of a set of 2D segments drawn `width` mm wide (a number or one per segment)."""
    allp = np.vstack(segs)
    wmax = float(np.max(width))
    x0, y0 = allp.min(0) - wmax - 3
    x1, y1 = allp.max(0) + wmax + 3
    Rr = Raster(x0, x1, y0, y1, res)
    lw_pt = np.asarray(width, float) / res * 72 / 100           # mm -> pixels -> points (dpi 100)
    Rr.ax.add_collection(LineCollection(segs, colors="w", linewidths=lw_pt, capstyle="round", antialiased=False))
    im = Rr.image()[:, :, 0] > 127
    im = binary_fill_holes(binary_closing(im, iterations=close))
    xs_, ys_ = Rr.grid()
    return [p.round(2).tolist() for p in contours(xs_, ys_, gaussian_filter(im.astype(float), 1.0), 0.5, eps=eps)]


# ribs (left = near side) and sternum
geo["ribs"] = {}
RIBPTS = {}
for i in range(1, 13):
    segs = []
    for P, lines, polys in body_geom(f"rib{i}_L"):
        Q = place_t(P)
        for ln in lines:
            segs += [Q[ln[k:k + 2]] for k in range(len(ln) - 1)]
        for pl in polys:
            segs += [Q[np.r_[pl, pl[0]][k:k + 2]] for k in range(len(pl))]
    S_ = np.array(segs)
    xm = S_.mean(1)[:, 0]
    u = np.clip((xm - xm.min()) / (xm.max() - xm.min()), 0, 1)        # 0 anterior end .. 1 at the spine
    wmax = {1: 5.5, 11: 5.0, 12: 4.5}.get(i, 6.8)
    widths = 3.4 + (wmax - 3.4) * np.sin(np.pi * np.clip(0.1 + 0.85 * u, 0, 1)) ** 0.7
    geo["ribs"][str(i)] = stroke_polys(segs, widths, close=3)
    RIBPTS[i] = np.vstack(segs)
segs = []
for P, lines, polys in body_geom("sternum"):
    Q = place_t(P)
    for ln in lines:
        segs += [Q[ln[k:k + 2]] for k in range(len(ln) - 1)]
STP = np.vstack(segs)
_m = STP.mean(0)
_ax = np.linalg.svd(STP - _m)[2][0]
_ax = _ax if _ax[1] > 0 else -_ax
_t = (np.array(segs).mean(1) - _m) @ _ax
_t = (_t - _t.min()) / np.ptp(_t)                       # 0 xiphoid .. 1 manubrium
geo["sternum"] = stroke_polys(segs, np.interp(_t, [0, 0.12, 0.2, 0.7, 0.78, 1], [3.5, 5, 9, 10, 13, 13]), close=4)

# costal cartilages (not in the MSK meshes): ribs 1-7 to the sternum, 8-10 to the cartilage above
m_ = STP.mean(0)
_, _, vt_ = np.linalg.svd(STP - m_)
sax = vt_[0] if vt_[0][1] > 0 else -vt_[0]                 # up along the sternum
proj = (STP - m_) @ sax
st_top, st_bot = m_ + proj.max() * sax, m_ + proj.min() * sax
st_front = np.array([-sax[1], sax[0]])                    # normal pointing anterior (to the left)
if st_front[0] > 0:
    st_front = -st_front
FRAC = {1: 0.06, 2: 0.24, 3: 0.40, 4: 0.53, 5: 0.65, 6: 0.76, 7: 0.86}
ends = {i: RIBPTS[i][np.argmin(RIBPTS[i][:, 0])] for i in range(1, 13)}
cart = {}


def bez(p0, p1, p2, p3, n=30):
    t = np.linspace(0, 1, n)[:, None]
    return (1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t ** 2 * p2 + t ** 3 * p3


for i in range(1, 8):
    q = st_top + FRAC[i] * (st_bot - st_top) - 4.0 * st_front
    e = ends[i]
    dv = q - e
    cart[i] = bez(e, e + np.array([dv[0] * 0.45, -abs(dv[0]) * 0.12 * (i > 4)]), q - 0.35 * dv[0] * np.array([1, 0]) * 0 - np.array([dv[0] * 0.15, 0]) + np.array([0, -4.0 * (i > 3)]), q)
for i in (8, 9, 10):
    tgt = cart[i - 1][int(len(cart[i - 1]) * 0.55)]
    e = ends[i]
    cart[i] = bez(e, e + 0.4 * (tgt - e) + np.array([0, -6.0]), tgt + np.array([6.0, -8.0]), tgt)
geo["cartilage"] = {str(i): rdp(c, 0.2).round(2).tolist() for i, c in cart.items()}
geo["sternum_axis"] = {"top": st_top.round(2).tolist(), "bottom": st_bot.round(2).tolist()}

# erector spinae (left): iliocostalis, longissimus, multifidus fascicles
mus = {}
for el in root.iter():
    nm = el.get("name") or ""
    if el.tag.endswith("Muscle") and nm.startswith(("IL_", "LTpT_", "LTpL_", "MF_")) and nm.endswith("_l"):
        pts = [xg(pp.find("body").text)[:3, :3] @ vec(pp, "location") + xg(pp.find("body").text)[:3, 3]
               for pp in el.iter() if pp.tag.endswith("PathPoint") and pp.find("location") is not None]
        mus[nm] = place_a(np.array(pts) * 1000.0)
geo["muscle_fibres"] = [rdp(P, 0.3).round(2).tolist() for P in mus.values()]
segs = [P[k:k + 2] for P in mus.values() for k in range(len(P) - 1)]
geo["muscle_envelope"] = stroke_polys(segs, 9.0, res=0.6, eps=0.5, close=6)

# ------------------------------------------------------------------ anchors (callout targets)
def disc(a):
    return geo["discs"][a]


def ring_pts(polys):
    return np.vstack([np.array(r) for p in polys for r in (p if isinstance(p[0][0], list) else [p])])


rib2 = ring_pts(geo["ribs"]["2"])
env = ring_pts(geo["muscle_envelope"])
c9 = to2(cen["T9"])[0]
row = env[np.abs(env[:, 1] - c9[1]) < 4]
mus_pt = np.array([row[:, 0].mean(), c9[1]]) if len(row) else c9 + [45, 0]
l1b = ring_pts([geo["bones"]["L1"]["body"]])
tipT = geo["ligaments"]["supraspinous"]
geo["anchors"] = {
    "disc_T": disc("T6")["front"], "disc_L": disc("L4")["front"], "ann": disc("L4")["back"],
    "facet": geo["facets"]["L3"]["centre"],
    "impl": l1b.mean(0).round(2).tolist(),
    "lig": (0.5 * (np.array(tipT[2]) + np.array(tipT[3]))).round(2).tolist(),
    "musc": mus_pt.round(2).tolist(),
    "rib": rib2[np.argmin(np.abs(rib2[:, 0] - (rib2[:, 0].min() * 0.55 + rib2[:, 0].max() * 0.45)) + 0.0 * rib2[:, 1])].round(2).tolist(),
    "seg_T_disc": "T9", "seg_L_disc": "L2",
    "T1_label": (to2(cen["T1"])[0] + [-30, 0]).round(2).tolist(),
    "S1_label": (to2(cen["S1"])[0] + [-38, -6]).round(2).tolist(),
}
geo["level_axes"] = {L: {"centre": to2(cen[L])[0].round(2).tolist(),
                         "ant": to2(ant[L][None] + 0 * cen[L])[0].round(4).tolist(),
                         "up": to2(up[L][None])[0].round(4).tolist()} for L in SPINE}

# ------------------------------------------------------------------ body silhouette (soft outline)
def ring_all(polys):
    return np.vstack([np.array(r) for p in polys for r in p]) if polys and isinstance(polys[0][0][0], list) \
        else np.vstack([np.array(r) for r in polys])


spine_pts = np.vstack([np.array(o) for L in SPINE for o in geo["bones"][L]["outline"]])
env_pts = np.vstack([np.array(o) for o in geo["muscle_envelope"]])
il_pts = np.vstack([np.array(o) for o in geo["ilium"]["outline"]])
cage = np.vstack([RIBPTS[i] for i in range(1, 13)] + [STP] + list(cart.values()))
t1 = np.array(geo["bones"]["T1"]["outline"][0])
y_top = t1[:, 1].max() + 75.0
y_bot = il_pts[:, 1].min() - 25.0


def prof(P, y, fn, half=6.0):
    k = np.abs(P[:, 1] - y) < half
    return fn(P[k, 0]) if k.any() else np.nan


# back: muscles / spine / sacrum + soft tissue; buttocks below the iliac crest
ys_b = np.arange(y_bot, y_top + 1, 8.0)
back = np.array([np.nanmax([prof(env_pts, y, np.max), prof(spine_pts, y, np.max)]) for y in ys_b])
crest = il_pts[:, 1].max()
sac_low = spine_pts[:, 1].min()
for k, y in enumerate(ys_b):
    if np.isnan(back[k]):
        back[k] = np.nan
back = np.interp(ys_b, ys_b[~np.isnan(back)], back[~np.isnan(back)])
add = np.where(ys_b > crest, 12.0, 12.0 + 32.0 * np.clip((crest - ys_b) / (crest - sac_low), 0, 1) ** 0.7)
glute_end = sac_low - 10
add = np.where(ys_b < glute_end, add - 2.2 * (glute_end - ys_b), add)
back = gaussian_filter(back + add, 2.0)
neck_b = ys_b > t1[:, 1].max() - 10
back[neck_b] = np.minimum(back[neck_b], back[~neck_b][-1] - 0.25 * (ys_b[neck_b] - ys_b[~neck_b][-1]))
# front: chest wall from the rib cage, abdomen down to the pubis, neck above
ys_f = ys_b
chest = np.array([prof(cage, y, np.min, 8.0) for y in ys_f])
pubis = il_pts[np.argmin(il_pts[:, 0])]
cm_low = cage[np.argmin(cage[:, 1])]
xiph = st_bot
front = chest - 14.0
abd = (ys_f < xiph[1]) & (ys_f > pubis[1])
ta = (ys_f[abd] - pubis[1]) / (xiph[1] - pubis[1])
x_abd = (pubis[0] - 22.0) * (1 - ta) + (np.nanmin(chest) - 14.0) * ta - 14.0 * np.sin(np.pi * ta) ** 1.2
front[abd] = np.fmin(np.where(np.isnan(front[abd]), np.inf, front[abd]), x_abd)
below = ys_f <= pubis[1]
front[below] = pubis[0] - 22.0 + 0.35 * (pubis[1] - ys_f[below])
upper = ys_f >= st_top[1] - 5
x_neck = np.array(geo["bones"]["T1"]["outline"][0])[:, 0].min() - 32.0
front[upper] = np.fmax(np.where(np.isnan(front[upper]), -np.inf, front[upper]),
                       np.interp(ys_f[upper], [st_top[1] - 5, st_top[1] + 25, y_top], [st_top[0] - 14, x_neck, x_neck + 4]))
ok = ~np.isnan(front)
front = np.interp(ys_f, ys_f[ok], front[ok])
front = gaussian_filter(front, 2.2)
geo["silhouette"] = {"front": np.column_stack([front, ys_f]).round(1).tolist(),
                     "back": np.column_stack([back, ys_b]).round(1).tolist()}

with open(OUT, "w") as fh:
    json.dump(geo, fh, separators=(",", ":"))
print("wrote", OUT, os.path.getsize(OUT) // 1024, "kB")
