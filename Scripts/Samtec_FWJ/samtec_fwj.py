"""Generate STEP models and the Altium build list for Samtec FWJ / HFWJ headers.

Run with FreeCAD's Python (it provides the FreeCAD and Part modules):
  "C:\\Program Files\\FreeCAD 1.1\\bin\\python.exe" samtec_fwj.py          review samples
  "C:\\Program Files\\FreeCAD 1.1\\bin\\python.exe" samtec_fwj.py --all    full set

Then run BuildSamtecFWJ.pas in Altium, which reads build_list.txt.

Origin is the post of pin 1, further pins run towards -Y, Z = 0 is the PCB surface.
All dimensions in mm, taken from the Samtec drawings FWJ-XX-XX-TX-S-XX (rev AC),
HFWJ-XX-XX-XX-X-XX-X (rev AC), FWJ-FT and HFWJ-SM.
"""
import multiprocessing
import os
import re
import sys

import FreeCAD
import Part
from FreeCAD import Vector as V

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
STEP_DIR = os.path.join(ROOT, 'STEP')
LIB = os.path.join(ROOT, 'PCB', 'Samtec_FWJ.PcbLib')

INCH = 25.4
PITCH = 0.156 * INCH
BODY_X = 0.250 * INCH / 2       # half width of the insulator
BODY_H = 0.125 * INCH
PIN = 0.045 * INCH              # square post
NOTCH_X = 1.27                  # insulator notch, as in Header_396.PcbLib
NOTCH_Y = 1.486

HOLE = 1.75
PAD_TH = (HOLE + 2 * 0.5, HOLE + 2 * 0.2)

SM_PAD = (0.140 * INCH, 0.085 * INCH)
SM_PAD_X = (0.360 * INCH - SM_PAD[0]) / 2
SM_BODY_TOP = 0.225 * INCH
SM_FOOT_TIP = BODY_X + 0.040 * INCH

# Not dimensioned by Samtec, for the 3D model only
BEND_R = 1.2                    # centre line bend radius
CHAMFER = 0.25

LINE_W = 0.2
TEXT_H = 2.0
TEXT_W = 0.254
TEXT_Y = {'TOVL': 2.5, 'M11': 2.5, 'BOVL': 1.5, 'M12': 1.5}   # centre of the "1", as in Header_396.PcbLib
TEXT_CORNER = (0.6431, 0.2358)  # centre to corner of an Arial "1" of 2 mm, rotated 270 deg
SM_CORNER = 25                  # corner radius of the SMD pads in percent
PAD_CLEAR = 0.2                 # overlay to SMD pad

GREY = (67 / 255,) * 3
NATURAL = (0.87, 0.80, 0.66)
TIN = (0.72, 0.72, 0.74)

# lead style: (post above body, tail below body), inches
TH = {'01': (.450, .175), '02': (.500, .175), '04': (.809, .156), '05': (.150, .475)}
# lead style: (post above body, bend height above body, tail, tip from body edge)
RA = {'02': (.500, .100, .175, .320), '04': (.809, .195, .156, .534)}
# lead style: post above body
SM = {'01': .412, '02': .462, '04': .752}


def mm2(x):
    """Round half up to 2 decimals, as Samtec does in its tables."""
    return int(x * 100 + 0.5 + 1e-6) / 100


def variant(series, kind, style, n):
    if kind == 'TH':
        h = TH[style][0] * INCH + BODY_H
        order, text = '%s-%02d-%s-T-S' % (series, n, style), 'through hole, %.2fmm height' % (mm2(TH[style][0] * INCH) + mm2(BODY_H))
        top = h
    elif kind == 'SM':
        h = SM[style] * INCH + SM_BODY_TOP
        order, text = '%s-%02d-%s-T-S-VS' % (series, n, style), 'surface mount, %.2fmm height' % h
        top = h
    else:
        h = RA[style][3] * INCH + BODY_X
        order, text = '%s-%02d-%s-T-S-RA' % (series, n, style), 'right angle, %.2fmm pin length from pad center' % h
        top = BODY_H + RA[style][1] * INCH + PIN / 2
    # TH name: sum of Samtec's rounded values, e.g. 20.55 + 3.18 = 23.73 (exact 23.724)
    label = mm2(TH[style][0] * INCH) + mm2(BODY_H) if kind == 'TH' else h
    return dict(series=series, kind=kind, style=style, n=n, h=h, top=top,
                name='SAM-%s-%02d-%s-%.2f' % (series, n, kind, label),
                desc='Samtec %s power header, 3.96mm pitch, %d pin, %s' % (order, n, text))


def side(i):
    """SMD foot direction: pin 1 (i = 0) to +X, then alternating."""
    return 1 if i % 2 == 0 else -1


# ---------------------------------------------------------------- 3D model
def box_pin(p0, p1):
    """Square post between two points on a vertical axis, chamfered at both ends."""
    a = PIN / 2
    s = Part.makeBox(PIN, PIN, p1.z - p0.z, V(p0.x - a, p0.y - a, p0.z))
    ends = [e for e in s.Edges
            if abs(e.Vertexes[0].Z - e.Vertexes[-1].Z) < 1e-6]
    return s.makeChamfer(CHAMFER, ends)


def bent_pin(start, corner, end):
    """Square post swept along start - corner - end with a rounded bend."""
    a = PIN / 2
    u = (start - corner).normalize()
    w = (end - corner).normalize()
    p1, p2 = corner + u * BEND_R, corner + w * BEND_R
    mid = corner + (u + w) * BEND_R - (u + w).normalize() * BEND_R
    path = Part.Wire([Part.makeLine(start, p1),
                      Part.Arc(p1, mid, p2).toShape(),
                      Part.makeLine(p2, end)])
    prof = Part.makePolygon([start + V(x, y, 0) for x, y in
                             ((-a, -a), (a, -a), (a, a), (-a, a), (-a, -a))])
    s = path.makePipeShell([prof], True, False)
    ends = []
    for e in s.Edges:
        pts = [v.Point for v in e.Vertexes]
        for q, d in ((start, u), (end, w)):
            if len(pts) == 2 and all(abs((p - q).dot(d)) < 1e-6 and (p - q).Length < PIN for p in pts):
                ends.append(e)
    assert len(ends) == 8, len(ends)
    return s.makeChamfer(CHAMFER, ends)


def body_contour(n):
    """Closed contour of the insulator, as a list of points."""
    right = []
    for i in range(n):
        y = -i * PITCH
        up, lo = y + PITCH / 2, y - PITCH / 2
        right += [(BODY_X, up)] if i == 0 else [(NOTCH_X, up), (BODY_X, y + NOTCH_Y)]
        right += [(BODY_X, lo)] if i == n - 1 else [(BODY_X, y - NOTCH_Y)]
    return right + [(-x, y) for x, y in reversed(right)]


def model(v):
    n, kind = v['n'], v['kind']
    z0 = SM_BODY_TOP - BODY_H if kind == 'SM' else 0
    pts = [V(x, y, z0) for x, y in body_contour(n)]
    body = Part.Face(Part.makePolygon(pts + pts[:1])).extrude(V(0, 0, BODY_H))
    pins = []
    for i in range(n):
        y = -i * PITCH
        if kind == 'TH':
            pin = box_pin(V(0, y, -TH[v['style']][1] * INCH), V(0, y, v['h']))
        elif kind == 'SM':
            pin = bent_pin(V(0, y, v['h']), V(0, y, PIN / 2), V(side(i) * SM_FOOT_TIP, y, PIN / 2))
        else:
            _, c, tail, _ = RA[v['style']]
            z = BODY_H + c * INCH
            pin = bent_pin(V(0, y, -tail * INCH), V(0, y, z), V(v['h'], y, z))
        body = body.cut(pin)
        pins.append(pin)
    solids = [body.Solids[0]] + [p.Solids[0] for p in pins]
    assert len(body.Solids) == 1 and all(s.isValid() and s.Volume > 0 for s in solids), v['name']
    return solids


def write_step(v, path):
    solids = model(v)
    Part.makeCompound(solids).exportStep(path)
    t = open(path, encoding='latin1').read()
    t = re.sub(r"'Open CASCADE STEP translator[^']*'", "'%s'" % v['name'], t)
    breps = re.findall(r'(#\d+)\s*=\s*MANIFOLD_SOLID_BREP', t)
    assert len(breps) == len(solids), (len(breps), len(solids))
    ctx = re.search(r"=\s*(?:ADVANCED_BREP_)?SHAPE_REPRESENTATION\s*\([^;]*,\s*(#\d+)\s*\)\s*;", t).group(1)
    k = max(int(x) for x in re.findall(r'^#(\d+)\s*=', t, re.M)) + 1
    out, items = [], []
    insulator = NATURAL if v['series'] == 'HFWJ' else GREY
    for colour, group in ((insulator, breps[:1]), (TIN, breps[1:])):
        out += ["#%d=COLOUR_RGB('',%.4f,%.4f,%.4f);" % ((k,) + tuple(colour)),
                "#%d=FILL_AREA_STYLE_COLOUR('',#%d);" % (k + 1, k),
                "#%d=FILL_AREA_STYLE('',(#%d));" % (k + 2, k + 1),
                "#%d=SURFACE_STYLE_FILL_AREA(#%d);" % (k + 3, k + 2),
                "#%d=SURFACE_SIDE_STYLE('',(#%d));" % (k + 4, k + 3),
                "#%d=SURFACE_STYLE_USAGE(.BOTH.,#%d);" % (k + 5, k + 4),
                "#%d=PRESENTATION_STYLE_ASSIGNMENT((#%d));" % (k + 6, k + 5)]
        psa, k = k + 6, k + 7
        for b in group:
            out.append("#%d=STYLED_ITEM('color',(#%d),%s);" % (k, psa, b))
            items.append('#%d' % k)
            k += 1
    out.append("#%d=MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION('',(%s),%s);"
               % (k, ','.join(items), ctx))
    i = t.rindex('ENDSEC;')
    open(path, 'w', encoding='latin1', newline='\n').write(t[:i] + '\n'.join(out) + '\n' + t[i:])


# ---------------------------------------------------------------- footprint
def rect(x1, y1, x2, y2):
    p = [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]
    return list(zip(p, p[1:] + p[:1]))


def footprint(v):
    """List of ('PAD'|'TRK'|'TXT', ...) with mm values."""
    n, kind, a = v['n'], v['kind'], PIN / 2
    out = []
    contour = body_contour(n)
    outline = list(zip(contour, contour[1:] + contour[:1]))
    outline += [((-NOTCH_X, -(i + .5) * PITCH), (NOTCH_X, -(i + .5) * PITCH)) for i in range(n - 1)]
    overlay = []
    keep = SM_PAD[1] / 2 + PAD_CLEAR + LINE_W / 2
    for (x1, y1), (x2, y2) in outline:
        segs = [((x1, y1), (x2, y2))]
        if kind == 'SM' and abs(x1 - x2) < 1e-9 and abs(abs(x1) - BODY_X) < 1e-9:
            i = min(range(n), key=lambda j: abs(-j * PITCH - (y1 + y2) / 2))
            if side(i) * x1 > 0:
                yc, hi, lo = -i * PITCH, max(y1, y2), min(y1, y2)
                segs = [((x1, hi), (x1, yc + keep)), ((x1, yc - keep), (x1, lo))]
        overlay += segs
    top, bottom = list(outline), []
    if kind == 'RA':            # no body line under the pins
        edge = [s for s in top if abs(s[0][0] - BODY_X) < 1e-9 and abs(s[1][0] - BODY_X) < 1e-9]
        top = [s for s in top if s not in edge]
        for (x, y1), (_, y2) in edge:
            hi, lo = max(y1, y2), min(y1, y2)
            yc = -round(-(hi + lo) / 2 / PITCH) * PITCH
            top += [((x, hi), (x, yc + a)), ((x, yc - a), (x, lo))]
    for i in range(n):
        y = -i * PITCH
        if kind == 'SM':
            s = side(i)
            out.append(('PAD', i + 1, 'TOP', s * SM_PAD_X, y, SM_PAD[0], SM_PAD[1], 0))
            top += rect(-a, y - a, a, y + a) + rect(s * BODY_X, y - a, s * SM_FOOT_TIP, y + a)[:3]
        else:
            out.append(('PAD', i + 1, 'MULTI', 0, y, PAD_TH[0], PAD_TH[1], HOLE))
            top += rect(-a, y - a, v['h'] if kind == 'RA' else a, y + a)
            bottom += rect(-a, y - a, a, y + a)
    for layer, segs in (('M11', top), ('M12', bottom), ('TOVL', overlay)):
        out += [('TRK', layer, p[0], p[1], q[0], q[1], LINE_W) for p, q in segs]
    for layer, y in TEXT_Y.items():
        if kind == 'SM' and layer in ('BOVL', 'M12'):
            continue            # nothing on the bottom side for SMD
        m = 1 if layer in ('TOVL', 'M11') else -1
        out.append(('TXT', layer, -TEXT_CORNER[0], y + m * TEXT_CORNER[1], 0, y, TEXT_H, TEXT_W, '1'))
    return out


def build_step(t):
    v = variant(*t)
    write_step(v, os.path.join(STEP_DIR, v['name'] + '.step'))
    return v['name']


def main():
    todo = [('FWJ', 'TH', '02', 4), ('FWJ', 'RA', '02', 4),
            ('HFWJ', 'TH', '02', 4), ('HFWJ', 'SM', '02', 4), ('HFWJ', 'RA', '02', 4)]
    if '--all' in sys.argv:
        # style -05 is FWJ only according to the catalog
        todo = [(x, 'TH', s, n) for x in ('FWJ', 'HFWJ') for s in TH for n in range(1, 25)
                if (x, s) != ('HFWJ', '05')]
        todo += [(x, 'RA', s, n) for x in ('FWJ', 'HFWJ') for s in RA for n in range(1, 25)]
        todo += [('HFWJ', 'SM', s, n) for s in SM for n in range(2, 25)]
    coord = lambda x: str(round(x / 0.0254 * 10000))    # Altium internal unit, 1/10000 mil
    lines = ['LIB|' + LIB, 'RADIUS|%d' % SM_CORNER]
    for t in todo:
        v = variant(*t)
        step = os.path.join(STEP_DIR, v['name'] + '.step')
        lines.append('|'.join(('CMP', v['name'], v['desc'], coord(v['top']))))
        for p in footprint(v):
            k = 3 if p[0] == 'PAD' else 2
            tail = [p[-1]] if p[0] == 'TXT' else []
            nums = p[k:-1] if tail else p[k:]
            lines.append('|'.join([str(x) for x in p[:k]] + [coord(x) for x in nums] + tail))
        lines.append('STEP|' + step)
        lines.append('END')
        print(v['name'], '-', v['desc'])
    with multiprocessing.Pool(6) as pool:
        for name in pool.imap_unordered(build_step, todo):
            print('model', name, flush=True)
    with open(os.path.join(HERE, 'build_list.txt'), 'w', encoding='ascii', newline='\r\n') as f:
        f.write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
