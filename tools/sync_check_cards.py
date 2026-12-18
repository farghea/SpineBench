"""Check that every ref of every outcome card (bench/outcomes/*.json) matches its current test in bench/tests.

For each ref: find the test (bench/tests/*/*.json, not _dropped), find the data row that holds the ref's value, and
compare value (mean or median), SD, min/max, n, unit, level and loading direction with the card.
Refs to tests that were dropped or split (bench/tests/_dropped/...) are listed as dangling; for split tests the new ids
(old id + suffix) are listed.
When the ref's value is not in the current test, older copies of the test (audit backups) are searched for it: the row
that held it identifies the row to compare against now ("changed: old -> new").

Usage: python3 tools/sync_check_cards.py [card ids...] [--json out.json] [-q]
Exit status 1 if any dangling ref or mismatch is found.
"""
import glob, json, math, os, re, sys

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
TESTS = {os.path.basename(f)[:-5]: f for f in glob.glob(f'{ROOT}/bench/tests/*/*.json')}
DROPPED = {}
for f in glob.glob(f'{ROOT}/bench/tests/_dropped/**/*.json', recursive=True):
    DROPPED[os.path.basename(f)[:-5]] = f
OLD_DIRS = sorted(glob.glob(f'{ROOT}/paper/manuscripts/R3_audit/FULL_F*/backup')) + \
           [f'{ROOT}/paper/manuscripts/R3_audit/FINAL_CHECK/backup']
_cache = {}


def load(path):
    if path not in _cache:
        _cache[path] = json.load(open(path, encoding='utf-8'))
    return _cache[path]


def old_versions(tid):
    out = []
    for d in OLD_DIRS:
        p = os.path.join(d, tid + '.json')
        if os.path.exists(p):
            try: out.append(load(p))
            except Exception: pass
    return out


def isnum(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and not (isinstance(x, float) and math.isnan(x))


def decimals(b):
    s = repr(b)
    if 'e' in s or 'E' in s: return 6
    return len(s.split('.')[1]) if '.' in s else 0


def close(a, b):
    """a = value in the test (after transform), b = value written in the card (may be rounded)."""
    if a is None and b is None: return True
    if not (isnum(a) and isnum(b)): return False
    tol = max(1e-6, min(0.5 * 10 ** -decimals(b) + 1e-9, 0.005 * abs(a)), 1e-4 * abs(a))
    return abs(a - b) <= tol


TRANSFORMS = [('', lambda x: x), ('x100', lambda x: x * 100), ('/100', lambda x: x / 100),
              ('neg', lambda x: -x), ('abs', lambda x: abs(x))]


def tf(name):
    return dict(TRANSFORMS + [('plus100', lambda x: x + 100)])[name]


def ref_value(r):
    if r.get('stat') == 'median': return 'median', r.get('median')
    return 'mean', r.get('mean')


STAT_FIELDS = {'mean': ['mean'], 'median': ['median']}
ALT_FIELDS = ['median_printed', 'pct_increase_vs_intact', 'pct_of_0N', 'pct_of_T2S1', 'pct_of_primary',
              'pct_of_previous_median', 'pct_of_same_plane_MVC']


def find_rows(test, field, v, stat=None):
    """rows whose stat field (or an alternative numeric field) equals v under a transform: [(idx, field, tname)]
    stat 'value' (one printed number, e.g. the largest single value) may also sit in the row's max field."""
    hits = []
    for i, row in enumerate(test.get('data') or []):
        if not isinstance(row, dict): continue
        extra = ['max'] if stat == 'value' and not isnum(row.get('mean')) else []
        for f in STAT_FIELDS[field] + ALT_FIELDS + extra:
            a = row.get(f)
            if not isnum(a): continue
            for tn, fn in TRANSFORMS + ([('plus100', lambda x: x + 100)] if f == 'pct_increase_vs_intact' else []):
                if close(fn(a), v):
                    hits.append((i, f, tn)); break
    # prefer the plain stat field, then no transform
    hits.sort(key=lambda h: (h[1] not in STAT_FIELDS[field], h[2] != ''))
    return hits


def norm(s):
    return re.sub(r'[^a-z0-9.+-]', '', str(s).lower())


def descriptor(row):
    return {k: v for k, v in row.items() if k not in ('mean', 'sd', 'min', 'max', 'median', 'n', 'sem', 'se', 'note',
                                                      'q1', 'q3', 'mad', 'ci95_lo', 'ci95_hi', 'ci95_half', 'lower',
                                                      'upper', 'crosscheck', 'orig', 'median_printed')
            and not isinstance(v, (dict, list))}


def input_score(task, row):
    vals = {norm(v) for v in descriptor(row).values() if v is not None}
    s = 0
    for k, v in (task.get('inputs') or {}).items():
        if v is None: continue
        if norm(v) in vals: s += 1
        elif isinstance(v, str) and any(len(x) >= 3 and (x in norm(v) or norm(v) in x) for x in vals): s += 0.5
        elif isnum(v) and any(isnum(x) and abs(x - v) < 1e-9 for x in descriptor(row).values()): s += 1
    if task.get('level') and norm(task['level']) == norm(row.get('level', '')): s += 1
    return s


LEVEL_RE = re.compile(r'\b(C\d|T\d{1,2}|Th\d{1,2}|L\d|S\d|ribs?)\b', re.I)


def level_tokens(s):
    toks = set()
    for m in LEVEL_RE.findall(str(s or '')):
        m = m.upper().replace('TH', 'T')
        toks.add('RIB' if m.startswith('RIB') else m)
    return toks


def expand_range(toks):
    """T1-T12 -> T1..T12 so that a segment inside a whole-spine specimen overlaps."""
    return toks


def level_ok(task_level, test, row):
    tl = level_tokens(task_level)
    src = row.get('level') if row and row.get('level') else ' '.join(test.get('levels') or [])
    sl = level_tokens(src)
    if not tl or not sl: return True, src
    if tl & sl: return True, src
    # ranges: e.g. card L1-L5 vs test L2-L3 inside the specimen
    def span(tokset):
        out = set()
        for t in tokset:
            m = re.match(r'([CTLS])(\d+)', t)
            if m: out.add((m.group(1), int(m.group(2))))
        return out
    a, b = span(tl), span(sl)
    order = {'C': 0, 'T': 10, 'L': 30, 'S': 40}
    if a and b:
        ia = [order[r] + n for r, n in a]; ib = [order[r] + n for r, n in b]
        if min(ia) <= max(ib) and min(ib) <= max(ia): return True, src
    return False, src


DIR_WORDS = [('flex', re.compile(r'flex|\bfe\b|fe_', re.I)), ('ext', re.compile(r'exten|\bfe\b|fe_', re.I)),
             ('lat', re.compile(r'lateral|\blb\b|lb_|\blb\d|side.?bend', re.I)),
             ('rot', re.compile(r'axial rot|rotation|twist|torsion|\bar\b|ar_', re.I))]


def dir_set(s):
    s = str(s or '')
    return {k for k, rx in DIR_WORDS if rx.search(s)}


CUR = {'domain': None}


def direction_ok(task, test, row):
    d = (task.get('inputs') or {}).get('direction')
    if not d or str(d).lower() in ('none', 'neutral', ''): return True, ''
    td = dir_set(d)
    if not td: return True, ''
    if CUR['domain'] == 'msk':  # exertion direction: named in the test id / title (rows hold posture angles)
        rs = test.get('id', '') + ' ' + (test.get('title') or '')
        rd = dir_set(rs.replace('_', ' ')) | ({'rot'} if re.search(r'axial', rs, re.I) else set())
        if not rd: return True, ''
        return bool(td & rd), rs[:80]
    rs = ' '.join(str(v) for k, v in descriptor(row).items() if isinstance(v, str))
    rd = dir_set(rs)
    if not rd:  # the row does not name a direction: use the test condition/title
        rs = (test.get('condition') or '') + ' ' + (test.get('title') or '')
        rd = dir_set(rs)
        if not rd or len(rd) > 2: return True, ''
    return bool(td & rd), rs[:80]


def norm_unit(u):
    u = str(u or '').strip().lower().replace(' ', '').replace('·', '').replace('*', '')
    u = {'n.m': 'nm', 'nm': 'nm', '%intact': '%', '%ofintact': '%', '%change': '%', 'percent': '%'}.get(u, u)
    if u.startswith('%') and u not in ('%ofstanding', '%mvc') and re.search(r'of|max|change|intact|increase', u): u = '%'
    return u


FRACTION_UNITS = {'', '-', 'fraction', 'ratio', 'mm/mm', 'dimensionless', '1'}


def unit_ok(card_unit, test, row, tname, derived):
    tu = row.get('unit') if row and row.get('unit') else test.get('quantity', {}).get('unit')
    if derived: return True, tu
    cu, nu = norm_unit(card_unit), norm_unit(tu)
    if cu == nu: return True, tu
    if tname == 'x100' and cu == '%' and nu in FRACTION_UNITS: return True, tu
    if tname == '/100' and nu == '%' and cu in FRACTION_UNITS: return True, tu
    return False, tu


def sd_from_row(row, n):
    if isnum(row.get('sd')): return [row['sd']]
    out = []
    for k in ('sem', 'se'):
        if isnum(row.get(k)) and isnum(n): out.append(row[k] * math.sqrt(n))
    return out


DERIVED_RE = re.compile(r'derived: ([-\d.]+) / ([-\d.]+)')
STRESS_RE = re.compile(r'stress = F / ([\d.]+) mm')


def study_tests(tid):
    pre = '.'.join(tid.split('.')[:2]) + '.'
    pre2 = tid.split('.')[1]
    return [t for t in TESTS if t.startswith(pre) or (t.split('.')[1:2] == [pre2])]


def row_fits(task, test, row):
    """row has the task's loading direction and (if both state one) its moment"""
    if not direction_ok(task, test, row)[0]: return False
    m = (task.get('inputs') or {}).get('moment_nm')
    if isnum(m):
        rm = row.get('moment_Nm', row.get('moment_nm'))
        if not isnum(rm):
            mm = re.search(r'([\d.]+)\s*Nm', str(row.get('load') or ''))
            rm = float(mm.group(1)) if mm else None
        if isnum(rm) and abs(rm - m) > 1e-6: return False
    return True


def value_in_tests(ids, field, v, task=None):
    for t in ids:
        te = load(TESTS[t])
        hits = find_rows(te, field, v)
        if task is not None: hits = [h for h in hits if row_fits(task, te, te['data'][h[0]])]
        if hits: return t
    return None


SIDE_KEYS = {'side', 'site', 'muscle', 'muscle_code', 'note'}


def pair_check(test, field, r):
    """card value = mean of two rows that differ only in side (left/right averaged). None if not that."""
    rows = [row for row in test.get('data') or [] if isnum(row.get(field))]
    v = r.get('mean' if field == 'mean' else 'median')
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            a, b = rows[i], rows[j]
            if not close((a[field] + b[field]) / 2, v): continue
            da = {k: x for k, x in descriptor(a).items() if k not in SIDE_KEYS}
            db = {k: x for k, x in descriptor(b).items() if k not in SIDE_KEYS}
            if da != db or a.get('side') == b.get('side'): continue
            probs = []
            if isnum(a.get('sd')) and isnum(b.get('sd')):
                sd = (a['sd'] + b['sd']) / 2
                if r.get('sd') is None: probs.append(f'sd missing in card (L/R mean {sd:.4g})')
                elif not close(sd, r['sd']): probs.append(f'sd {r["sd"]} != L/R mean {sd:.4g}')
            if r.get('n') != a.get('n'): probs.append(f'n {r.get("n")} != {a.get("n")}')
            return probs
    return None


def x_match(task, row):
    """1 if the row's x_value equals a numeric input of the task (x1, x100, /100), 0 if not, -1 if no x_value."""
    xs = [row.get(k) for k in ('x_value', 'nominal_strain', 'lagrangian_strain') if isnum(row.get(k))]
    xs += [row[k] - 1 for k in ('stretch', 'x_stretch') if isnum(row.get(k))]
    if not xs: return -1
    for k, v in (task.get('inputs') or {}).items():
        if not isnum(v) or v == 0: continue  # 0 inputs (no hand load, origin) do not identify a curve point
        for xv in xs:
            for f in (1, 100, 0.01):
                if abs(xv * f - v) <= max(1e-6, 0.006 * abs(v)): return 1
    return 0


def xfilter(task, rows, hits):
    """curve tests: keep only hits whose x_value matches the task's numeric input, if any row of the test matches it."""
    if not hits: return hits
    xr = [i for i, row in enumerate(rows) if x_match(task, row) == 1]
    if not xr: return hits
    best = max(input_score(task, rows[i]) for i in xr)
    return [h for h in hits if x_match(task, rows[h[0]]) == 1 and input_score(task, rows[h[0]]) >= best]


def aggregate_check(test, field, r):
    """card value = mean of all rows of the test (group value computed from per-case rows). None if not that."""
    vals = [row.get(field) for row in test.get('data') or []]
    if len(vals) < 2 or not all(isnum(x) for x in vals): return None
    m = sum(vals) / len(vals)
    if not close(m, r.get('mean' if field == 'mean' else 'median')): return None
    probs = []
    sd = (sum((x - m) ** 2 for x in vals) / (len(vals) - 1)) ** 0.5
    if r.get('sd') is not None and not close(sd, r['sd']): probs.append(f'sd {r["sd"]} != {sd:.4g}')
    if r.get('min') is not None and not close(min(vals), r['min']): probs.append(f'min {r["min"]} != {min(vals)}')
    if r.get('max') is not None and not close(max(vals), r['max']): probs.append(f'max {r["max"]} != {max(vals)}')
    if r.get('n') != len(vals): probs.append(f'n {r.get("n")} != {len(vals)} rows')
    return probs


def compare(task, r, card_unit):
    """-> (status, details, info)"""
    tid = r.get('test_id')
    field, v = ref_value(r)
    info = {}
    note = r.get('note') or ''
    if tid not in TESTS:
        if tid in DROPPED:
            p = DROPPED[tid]
            if '/split/' in p.replace('\\', '/'):
                new = sorted(t for t in TESTS if t.startswith(tid + '_'))
                return 'dangling-split', f'split test; new ids: {", ".join(new) or "?"}', {'new_ids': new}
            return 'dangling-dropped', f'dropped test ({os.path.relpath(p, ROOT)})', {}
        return 'dangling-unknown', 'test id not found anywhere', {}
    test = load(TESTS[tid])
    rows = test.get('data') or []
    if not isnum(v):
        return 'mismatch', f'ref has no numeric {field}', {}
    derived = None
    m = DERIVED_RE.search(note)
    if m:  # resection / relative values: A (this test) / B (intact test of the same study) x 100
        A, B = float(m.group(1)), float(m.group(2))
        hits = find_rows(test, field, A) or find_rows(test, 'mean' if field == 'median' else 'median', A)
        hits = [h for h in hits if row_fits(task, test, rows[h[0]])]
        if not hits:
            return 'mismatch', f'derived numerator {A} not in the test row of this direction/moment', {}
        others = [t for t in TESTS if t.split('.')[1:2] and re.search(r'\b' + re.escape(t.split('.')[1]) + r'\b', note)]
        other = 'mean' if field == 'median' else 'median'
        bt = value_in_tests(study_tests(tid) + others, field, B, task) or value_in_tests(study_tests(tid) + others, other, B, task)
        problems = []
        if not bt: problems.append(f'derived denominator {B} not found in a {tid.split(".")[1]} test row of this direction/moment')
        if not close(A / B * 100, v) and abs(A / B * 100 - v) > 0.06: problems.append(f'value {v} != {A}/{B}x100 = {A / B * 100:.2f}')
        derived = 'ratio'
        idx = hits[0][0]
    else:
        ms = STRESS_RE.search(note)
        if ms:  # ligament stress from force: stress = F / CSA, strain = dL / L x 100, on the curve of the task's level
            csa = float(ms.group(1))
            ml = re.search(r'strain = dL / ([\d.]+) mm', note)
            L = float(ml.group(1)) if ml else None
            strain = (task.get('inputs') or {}).get('strain')
            lev = norm(task.get('level', ''))
            cands = [i for i, row in enumerate(rows) if lev and lev in norm(row.get('x', ''))] or list(range(len(rows)))
            if L and isnum(strain):
                cands = [i for i in cands if isnum(rows[i].get('x_value')) and abs(rows[i]['x_value'] / L * 100 - strain) <= 0.006]
            problems = []
            if len(cands) != 1:
                return 'mismatch', f'no single curve point at strain {strain} (dL = {strain * L / 100 if L and isnum(strain) else "?"} mm) on the {task.get("level")} curve', {}
            idx = cands[0]; row = rows[idx]
            F = row.get(field)
            if not isnum(F) or abs(F / csa - v) > max(0.0006, 0.001 * abs(v)):
                problems.append(f'stress {v} != {F} N / {csa} mm2 = {F / csa if isnum(F) else None}')
            sdt = row['sd'] / csa if isnum(row.get('sd')) else None
            if (sdt is None) != (r.get('sd') is None) or (sdt is not None and abs(sdt - r['sd']) > max(0.0006, 0.001 * sdt)):
                problems.append(f'sd {r.get("sd")} != {row.get("sd")} N / {csa} mm2')
            derived = 'stress'
        elif 'derived: published' in note or 'polynomial evaluated' in note:
            derived = 'poly'; problems = []; idx = None
        else:
            hits = xfilter(task, rows, find_rows(test, field, v, r.get('stat')))
            if not hits and v == 0 and note.lower().startswith('origin'):
                return 'ok', 'constructed origin', {}
            if not hits:
                pr = pair_check(test, field, r)
                if pr is not None:
                    return ('ok', 'mean of left/right rows', {}) if not pr else ('mismatch', 'mean of left/right rows: ' + '; '.join(pr), {})
            if not hits:
                agg = aggregate_check(test, field, r)
                if agg is not None:
                    return ('ok', 'mean of all test rows', {}) if not agg else ('mismatch', 'mean of all rows: ' + '; '.join(agg), {})
            if not hits:
                # wrong statistic?  value present in the other stat field
                other = 'mean' if field == 'median' else 'median'
                if find_rows(test, other, v):
                    return 'mismatch', f'value {v} stored as {other} in the test, card stat {r.get("stat")}', {}
                # look in older copies of the test to find the row that held the value
                for old in old_versions(tid):
                    oh = xfilter(task, old['data'], find_rows(old, field, v))
                    if oh:
                        orow = old['data'][oh[0][0]]
                        od = descriptor(orow)
                        cand = [i for i, row in enumerate(rows) if descriptor(row) == od]
                        if not cand and len(old['data']) == len(rows): cand = [oh[0][0]]
                        if len(cand) >= 1:
                            row = rows[cand[0]]
                            fn = tf(oh[0][2])
                            new = {k: (fn(row[k]) if isnum(row.get(k)) else row.get(k)) for k in ('mean', 'median', 'sd', 'min', 'max', 'n')}
                            if oh[0][2] == 'neg': new['min'], new['max'] = new['max'], new['min']
                            info = {'row': cand[0], 'new': new, 'transform': oh[0][2]}
                            return 'changed', f'{field} {v} -> {row.get(field)} (row {cand[0]}: {json.dumps(descriptor(row), ensure_ascii=False)[:120]})', info
                # best guess by inputs
                best = sorted(range(len(rows)), key=lambda i: (-x_match(task, rows[i]), -input_score(task, rows[i])))[:1]
                g = ''
                if best:
                    row = rows[best[0]]
                    g = f'; closest row by inputs {best[0]}: {field}={row.get(field)} {json.dumps(descriptor(row), ensure_ascii=False)[:120]}'
                return 'mismatch', f'{field} {v} not found in test{g}', {}
            # several rows with the value: pick the one that also matches spread and inputs
            def full(h):
                row = rows[h[0]]; fn = tf(h[2]); sc = 0
                if close(fn(row['sd']) if isnum(row.get('sd')) and h[2] != 'neg' else (abs(row['sd']) if isnum(row.get('sd')) else None), r.get('sd')): sc += 2
                if r.get('n') == row.get('n'): sc += 1
                for k in ('min', 'max'):
                    if isnum(row.get(k)) and close(fn(row[k]), r.get(k)): sc += 1
                return (row_fits(task, test, row), sc, input_score(task, row))
            hits.sort(key=lambda h: full(h), reverse=True)
            idx = hits[0][0]
            problems = []
            row = rows[idx]; tn = hits[0][2]; fn = tf(tn)
            info = {'row': idx, 'transform': tn, 'field': hits[0][1]}
            if hits[0][1] not in STAT_FIELDS[field]:
                info['alt_field'] = hits[0][1]
            else:
                # sd
                sds = sd_from_row(row, r.get('n') or row.get('n'))
                if tn in ('x100', '/100'): sds = [fn(s) for s in sds]
                if r.get('sd') is None and sds and field == 'mean' and not (r.get('stat') == 'value' and f'{sds[0]:g}' in note):
                    # (a single specimen's SD of repeated trials may be kept in the note instead of the sd field)
                    problems.append(f'sd missing in card (test {sds[0]:.4g})')
                elif r.get('sd') is not None and not any(close(s, r['sd']) or abs(s - r['sd']) <= 0.011 * abs(s) for s in sds):
                    problems.append(f'sd {r.get("sd")} != test {[round(s, 4) for s in sds] or None}')
                # min / max
                lo, hi = row.get('min'), row.get('max')
                if isnum(lo): lo = fn(lo)
                if isnum(hi): hi = fn(hi)
                if tn == 'neg': lo, hi = hi, lo
                for k, tv in (('min', lo), ('max', hi)):
                    cv = r.get(k)
                    if cv is None and tv is None: continue
                    if cv is None: problems.append(f'{k} missing in card (test {tv})')
                    elif not close(tv, cv): problems.append(f'{k} {cv} != test {tv}')
        # n
        if idx is not None:
            row = rows[idx]
            tn_ = row.get('n') if isnum(row.get('n')) else test.get('source', {}).get('n')
            single = r.get('stat') == 'value' and r.get('n') == 1 and not isnum(row.get('n'))  # one plotted trace, n not stated
            single = single or (str(row.get('x', '')).lower() == 'origin' and not isnum(row.get('n')))  # curve origin, n of the curve
            single = single or (v == 0 and note.lower().startswith('origin'))  # common origin drawn for several curves
            # per-patient rows (n counts that patient's trials/clips): the ref counts one subject
            single = single or (r.get('n') == 1 and row.get('patient') not in (None, '') and not str(row.get('patient')).lower().startswith('all'))
            if derived != 'ratio' and not single and r.get('n') != tn_ and not (r.get('n') is None and tn_ is None):
                if not (isinstance(tn_, str) and str(r.get('n')) in tn_):
                    problems.append(f'n {r.get("n")} != test {tn_}')
        if idx is not None and 'row' not in info:
            info['row'] = idx
    row = rows[info['row']] if info.get('row') is not None else {}
    ok, tu = unit_ok(card_unit, test, row, info.get('transform', ''), derived or (str(info.get('field', '')).startswith('pct_') and norm_unit(card_unit) == '%'))
    if not ok: problems.append(f'unit {card_unit} != test {tu}')
    ok, src = level_ok(task.get('level'), test, row)
    if not ok: problems.append(f'level {task.get("level")} != test {src}')
    if row:
        ok, src = direction_ok(task, test, row)
        if not ok: problems.append(f'direction {task["inputs"].get("direction")} != test "{src}"')
        elif derived != 'ratio' and not row_fits(task, test, row):
            problems.append(f'moment {task["inputs"].get("moment_nm")} Nm != test row "{row.get("load")}"')
    if problems:
        return 'mismatch', '; '.join(problems), info
    return 'ok', '', info


def check_card(path):
    card = load(path)
    CUR['domain'] = card.get('domain')
    units = {o['key']: o.get('unit') for o in card.get('outputs', [])}
    res = []
    for t in card.get('tasks', []):
        for j, r in enumerate(t.get('refs', [])):
            st, det, info = compare(t, r, units.get(t.get('output')))
            res.append({'card': card['id'], 'task': t['id'], 'ref': j, 'study': r.get('study'), 'test_id': r.get('test_id'),
                        'status': st, 'detail': det, 'info': info})
    return res


def main(argv):
    out_json, quiet = None, False
    ids = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == '--json': out_json = argv[i + 1]; i += 2; continue
        if a == '-q': quiet = True
        else: ids.append(a)
        i += 1
    files = sorted(glob.glob(f'{ROOT}/bench/outcomes/*.json'))
    if ids: files = [f for f in files if os.path.basename(f)[:-5] in ids]
    allres = []
    tot = {}
    for f in files:
        res = check_card(f)
        allres += res
        c = {}
        for x in res: c[x['status']] = c.get(x['status'], 0) + 1
        print(f'{os.path.basename(f)[:-5]:22s} refs {len(res):4d}  ' + '  '.join(f'{k} {v}' for k, v in sorted(c.items())))
        for k, v in c.items(): tot[k] = tot.get(k, 0) + v
        if not quiet:
            for x in res:
                if x['status'] != 'ok':
                    print(f'   [{x["status"]}] {x["task"]} ref{x["ref"]} {x["study"]} {x["test_id"]}: {x["detail"]}')
    bad = sum(v for k, v in tot.items() if k != 'ok')
    dangling = sum(v for k, v in tot.items() if k.startswith('dangling'))
    mism = sum(v for k, v in tot.items() if k in ('mismatch', 'changed'))
    print(f'TOTAL refs {sum(tot.values())}: ok {tot.get("ok", 0)}, mismatches {mism}, dangling {dangling}')
    if out_json:
        json.dump(allres, open(out_json, 'w'), indent=1, ensure_ascii=False)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
