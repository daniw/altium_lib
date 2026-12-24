"""Generate STEP models and the Altium build list for Samtec FHP sockets.

Run with FreeCAD's Python (it provides the FreeCAD and Part modules):
  "C:\\Program Files\\FreeCAD 1.1\\bin\\python.exe" samtec_fhp.py          review samples
  "C:\\Program Files\\FreeCAD 1.1\\bin\\python.exe" samtec_fhp.py --all    full set

Then run BuildSamtecFHP.pas in Altium, which reads build_list.txt.

Origin is the mating centre of contact 1, further contacts run towards -Y, Z = 0 is
the PCB surface. Placed at the same coordinates, FHP and FWJ line up. The solder tails
are offset along the row, so the pads are not at Y = 0.
All dimensions in mm, taken from the Samtec drawings FHP-XX-XX-XX-S-XX-XX-X-XX (rev AV),
FHP-TH (rev A) and FHP-SM FOOTPRINT (rev F).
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
LIB = os.path.join(ROOT, 'PCB', 'Samtec_FHP.PcbLib')

INCH = 25.4
PITCH = 0.156 * INCH
BODY_X = 0.200 * INCH / 2       # half width of the insulator
BODY_Y = PITCH / 2              # contact centre to body end
BODY_H = 0.350 * INCH
TAIL_Y = 0.0065 * INCH          # solder tail offset from the mating centre, note 15
TAIL_W = 0.045 * INCH           # along the row
TAIL_T = 0.018 * INCH           # thickness

TH_X = 0.097 * INCH / 2
TH_TAIL = 0.102 * INCH          # below the body
HOLE = 1.35                     # .053 REF
PAD_OUT, PAD_IN, PAD_ALONG = 0.5, 0.2, 0.2      # pad beyond the hole edge

SM_BODY_Z = 0.018 * INCH        # the body stands on the feet
SM_FOOT_TIP = 0.280 * INCH / 2
SM_PAD_Y = 0.010 * INCH         # pads to mating centre: (.156 / 2) - (.156 - .088)
SM_PAD_W = 0.085 * INCH
SM_PAD_L = {'SM': 0.135 * INCH, 'SMPT': 0.098 * INCH}
SM_SPAN = 0.315 * INCH          # over both pad rows
SM_CORNER = 25                  # corner radius of the SMD pads in percent
PASS_HOLE = 1.91                # .075, centred on the mating axis (Samtec: in line with the pads)
OPTION_HOLE = {'A': 1.10, 'LC': 1.17}           # .043 / .046, not plated

# 3D model only, partly scaled from the drawing
RECESS = 0.025 * INCH           # body bottom between the standoffs
STANDOFF = 0.100 * INCH         # along the row, one per contact on both sides
STANDOFF_X = 0.020 * INCH
OPENING = 0.055 * INCH          # square opening for the post
FUNNEL = (0.084 * INCH, 0.025 * INCH)           # lead-in: width at the top, depth
BEND_R = 0.020 * INCH
EMBED = 1.0                     # tail hidden in the body
PIN_A = (0.040 * INCH, 0.047 * INCH)            # alignment pin: diameter, length below the PCB surface
MARKER = (0.030 * INCH, 0.060 * INCH, 0.2)      # pin 1 triangle: width, height, depth (Samtec: 0.05 deep)
CLIP = (0.009 * INCH, 0.023 * INCH, 0.010 * INCH, 0.042 * INCH)     # leg from, to, thickness, length below

LINE_W = 0.2
TEXT_H = 2.0
TEXT_W = 0.254
TEXT_Y = {'TOVL': 2.5, 'M11': 2.5, 'BOVL': 1.5, 'M12': 1.5}   # centre of the "1", as in Samtec_FWJ.PcbLib
TEXT_CORNER = (0.6431, 0.2358)  # centre to corner of an Arial "1" of 2 mm, rotated 270 deg
PAD_CLEAR = 0.2                 # overlay to pad

GREY = (67 / 255,) * 3
TIN = (0.72, 0.72, 0.74)


def variant(kind, option, n):
    """kind: TH, SM or SMPT; option: '', A or LC."""
    h = BODY_H + (0 if kind == 'TH' else SM_BODY_Z)
    opt = '-' + option if option else ''
    name = 'SAM-FHP-%02d-%s%s-%.2f' % (n, kind, opt, h)
    text = {'TH': 'through hole', 'SM': 'surface mount', 'SMPT': 'surface mount, pass-through'}[kind]
    text += {'': '', 'A': ', alignment pin', 'LC': ', locking clip'}[option]
    return dict(kind=kind, option=option, n=n, h=h, name=name,
                step=name.replace('-SMPT', '-SM'),      # same part, same model
                desc='Samtec FHP-%02d-%s-T-S%s power socket, 3.96mm pitch, %d pin, %s, %.2fmm height'
                     % (n, '01' if kind == 'TH' else '02', opt, n, text, h))


def option_y(n):
    """Positions of the alignment pins or clips: .156 from both body ends, one only for 2 pins."""
    return sorted({-0.5, -(n - 1.5)}, reverse=True)


# ---------------------------------------------------------------- 3D model
def box(x1, x2, y1, y2, z1, z2):
    return Part.makeBox(x2 - x1, y2 - y1, z2 - z1, V(x1, y1, z1))


def foot(s, y):
    """SMD tail: down from the body, rounded bend, outwards on the PCB. s is the side."""
    x, z, t, w = s * TH_X, TAIL_T / 2, TAIL_T / 2, TAIL_W / 2
    top = SM_BODY_Z + RECESS + EMBED
    p1, p2 = V(x, y, z + BEND_R), V(x + s * BEND_R, y, z)
    c = 1 - 0.5 ** 0.5
    path = Part.Wire([Part.makeLine(V(x, y, top), p1),
                      Part.Arc(p1, V(x + s * BEND_R * c, y, z + BEND_R * c), p2).toShape(),
                      Part.makeLine(p2, V(s * SM_FOOT_TIP, y, z))])
    prof = Part.makePolygon([V(x + a, y + b, top) for a, b in ((-t, -w), (t, -w), (t, w), (-t, w), (-t, -w))])
    return path.makePipeShell([prof], True, False)


def model(v):
    """Body first, then the metal parts."""
    n, kind = v['n'], v['kind']
    z0 = 0 if kind == 'TH' else SM_BODY_Z
    end = -(n - 1) * PITCH
    body = box(-BODY_X, BODY_X, end - BODY_Y, BODY_Y, z0 + RECESS, z0 + BODY_H)
    add, cut, metal = [], [], []
    for i in range(n):
        y = -i * PITCH
        for s in (1, -1):
            x1, x2 = sorted((s * BODY_X, s * (BODY_X - STANDOFF_X)))
            add.append(box(x1, x2, y - STANDOFF / 2, y + STANDOFF / 2, z0, z0 + RECESS))
            if kind == 'TH':
                metal.append(box(s * TH_X - TAIL_T / 2, s * TH_X + TAIL_T / 2, y + TAIL_Y - TAIL_W / 2,
                                 y + TAIL_Y + TAIL_W / 2, -TH_TAIL, RECESS + EMBED))
            else:
                metal.append(foot(s, y + TAIL_Y))
        a, b, top = OPENING / 2, FUNNEL[0] / 2, z0 + BODY_H
        cut.append(box(-a, a, y - a, y + a, z0, top))
        sq = lambda r, z: Part.makePolygon([V(p, y + q, z) for p, q in ((-r, -r), (r, -r), (r, r), (-r, r), (-r, -r))])
        cut.append(Part.makeLoft([sq(a, top - FUNNEL[1]), sq(b, top)], True, True))
    # pin 1 triangle at the top edge of the logo side, which is -X with pin 1 up
    w, h, d = MARKER
    tri = [V(-BODY_X, w / 2, z0 + BODY_H), V(-BODY_X, -w / 2, z0 + BODY_H), V(-BODY_X, 0, z0 + BODY_H - h)]
    cut.append(Part.Face(Part.makePolygon(tri + tri[:1])).extrude(V(d, 0, 0)))
    for k in option_y(n) if v['option'] else []:
        y = k * PITCH
        if v['option'] == 'A':
            d, l = PIN_A
            add.append(Part.makeCylinder(d / 2, l + z0 + RECESS, V(0, y, -l)))
        else:
            x1, x2, t, l = CLIP
            metal += [box(min(s * x1, s * x2), max(s * x1, s * x2), y - t / 2, y + t / 2, -l, z0 + RECESS + EMBED)
                      for s in (1, -1)]
    body = body.fuse(add).cut(cut + metal).removeSplitter()
    solids = [body.Solids[0]] + [m.Solids[0] for m in metal]
    assert len(body.Solids) == 1 and all(s.isValid() and s.Volume > 0 for s in solids), v['name']
    return solids


def write_step(v):
    path = os.path.join(STEP_DIR, v['step'] + '.step')
    solids = model(v)
    Part.makeCompound(solids).exportStep(path)
    t = open(path, encoding='latin1').read()
    t = re.sub(r"'Open CASCADE STEP translator[^']*'", "'%s'" % v['step'], t)
    breps = re.findall(r'(#\d+)\s*=\s*MANIFOLD_SOLID_BREP', t)
    assert len(breps) == len(solids), (len(breps), len(solids))
    ctx = re.search(r"=\s*(?:ADVANCED_BREP_)?SHAPE_REPRESENTATION\s*\([^;]*,\s*(#\d+)\s*\)\s*;", t).group(1)
    k = max(int(x) for x in re.findall(r'^#(\d+)\s*=', t, re.M)) + 1
    out, items = [], []
    for colour, group in ((GREY, breps[:1]), (TIN, breps[1:])):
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
    return v['step']


# ---------------------------------------------------------------- footprint
def rect(x1, y1, x2, y2):
    p = [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]
    return list(zip(p, p[1:] + p[:1]))


def footprint(v):
    """List of ('PAD'|'TRK'|'TXT', ...) with mm values. PAD x, y is the hole, the last value the pad offset in X."""
    n, kind = v['n'], v['kind']
    out, bottom = [], []
    y1, y2 = BODY_Y, -(n - 1) * PITCH - BODY_Y
    top = rect(-BODY_X, y1, BODY_X, y2)
    w = TAIL_W / 2
    if kind == 'TH':
        size = (HOLE + PAD_OUT + PAD_IN, HOLE + 2 * PAD_ALONG)
        shift = (PAD_OUT - PAD_IN) / 2
        edge = TH_X + HOLE / 2 + PAD_OUT + PAD_CLEAR + LINE_W / 2       # keeps the line off the pads
        overlay = rect(-edge, y1, edge, y2)
    else:
        size = (SM_PAD_L[kind], SM_PAD_W)
        keep = SM_PAD_W / 2 + PAD_CLEAR + LINE_W / 2
        ys = [y1]
        for i in range(n):
            yc = -i * PITCH + SM_PAD_Y
            ys += [yc + keep, yc - keep]
        ys.append(y2)
        overlay = [((-BODY_X, y), (BODY_X, y)) for y in (y1, y2)]
        overlay += [((x, a), (x, b)) for x in (BODY_X, -BODY_X) for a, b in zip(ys[::2], ys[1::2])]
    for i in range(n):
        y = -i * PITCH
        o = OPENING / 2         # pin opening without the lead-in chamfer
        top += rect(-o, y - o, o, y + o)
        for s in (1, -1):
            if kind == 'TH':
                out.append(('PAD', i + 1, 'MULTI', s * TH_X, y + TAIL_Y, size[0], size[1], HOLE, s * shift))
                bottom += rect(s * TH_X - TAIL_T / 2, y + TAIL_Y - w, s * TH_X + TAIL_T / 2, y + TAIL_Y + w)
            else:
                out.append(('PAD', i + 1, 'TOP', s * (SM_SPAN - size[0]) / 2, y + SM_PAD_Y, size[0], size[1], 0, 0))
                top += rect(s * BODY_X, y + TAIL_Y - w, s * SM_FOOT_TIP, y + TAIL_Y + w)[:3]
        if kind == 'SMPT':
            out.append(('PAD', 'M', 'MULTI', 0, y, 0, 0, PASS_HOLE, 0))
    for k in option_y(n) if v['option'] else []:
        out.append(('PAD', 'M', 'MULTI', 0, k * PITCH, 0, 0, OPTION_HOLE[v['option']], 0))
    for layer, segs in (('M11', top), ('M12', bottom), ('TOVL', overlay)):
        out += [('TRK', layer, p[0], p[1], q[0], q[1], LINE_W) for p, q in segs]
    for layer, y in TEXT_Y.items():
        if kind != 'TH' and layer in ('BOVL', 'M12'):
            continue            # nothing on the bottom side for SMD
        m = 1 if layer in ('TOVL', 'M11') else -1
        out.append(('TXT', layer, -TEXT_CORNER[0], y + m * TEXT_CORNER[1], 0, y, TEXT_H, TEXT_W, '1'))
    return out


def main():
    todo = [('TH', '', 4), ('SM', '', 4), ('SM', 'A', 4), ('SM', 'LC', 4),
            ('SMPT', '', 4), ('SMPT', 'A', 4), ('SMPT', 'LC', 4)]
    if '--all' in sys.argv:
        todo = [('TH', '', n) for n in range(2, 25)]
        todo += [(k, o, n) for k in ('SM', 'SMPT') for o in ('', 'A', 'LC') for n in range(2, 25)]
    variants = [variant(*t) for t in todo]
    coord = lambda x: str(round(x / 0.0254 * 10000))    # Altium internal unit, 1/10000 mil
    lines = ['LIB|' + LIB, 'RADIUS|%d' % SM_CORNER]
    for v in variants:
        lines.append('|'.join(('CMP', v['name'], v['desc'], coord(v['h']))))
        for p in footprint(v):
            k = 3 if p[0] == 'PAD' else 2
            tail = [p[-1]] if p[0] == 'TXT' else []
            nums = p[k:-1] if tail else p[k:]
            lines.append('|'.join([str(x) for x in p[:k]] + [coord(x) for x in nums] + tail))
        lines.append('STEP|' + os.path.join(STEP_DIR, v['step'] + '.step'))
        lines.append('END')
        print(v['name'], '-', v['desc'])
    models = list({v['step']: v for v in variants}.values())
    with multiprocessing.Pool(min(6, len(models))) as pool:
        for name in pool.imap_unordered(write_step, models):
            print('model', name, flush=True)
    with open(os.path.join(HERE, 'build_list.txt'), 'w', encoding='ascii', newline='\r\n') as f:
        f.write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
