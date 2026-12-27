"""Generate STEP models and the Altium build list for Samtec HPM headers.

  "C:\\Program Files\\FreeCAD 1.1\\bin\\python.exe" samtec_hpm.py          review samples
  "C:\\Program Files\\FreeCAD 1.1\\bin\\python.exe" samtec_hpm.py --all    full set

Origin is the post of pin 1, further pins run towards -Y, Z = 0 is the PCB surface.
All dimensions in mm, taken from the Samtec drawings HPM-XX-XX-XX-X-XX-X (rev Y) and its FOOTPRINT (rev A). The
right-angle pin length "E" and the SMD foot span "G" are only in the catalogue page (F-226).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, '.claude', 'skills', 'altium-part-series', 'scripts'))
import altium_common as ac

STEP_DIR = os.path.join(ROOT, 'STEP')
LIB = os.path.join(ROOT, 'PCB', 'Samtec_HPM.PcbLib')

INCH = 25.4
PITCH = 0.200 * INCH
BODY_X = 0.250 * INCH / 2       # half width of the insulator
BODY_H = 0.100 * INCH
PIN = 0.045 * INCH              # square post

HOLE = 1.75                     # .069
PAD_TH = (HOLE + 2 * 0.5, HOLE + 2 * 0.2)

SM_BODY_TOP = 0.200 * INCH
SM_PAD_W = 0.065 * INCH
SM_PAD_OUT = 0.340 * INCH / 2 + 0.5             # Samtec's pad, extended outwards by 0.5 for a toe fillet
SM_PAD_IN = 0.340 * INCH / 2 - 0.218 * INCH     # inner edge, beyond the centre line

# scaled from the drawing
FLAT_Y = 0.0775 * INCH          # insulator: half length of the straight side per pin
NOTCH = (0.0994 * INCH, 0.0394 * INCH)          # V notch between the pins: shoulder and tip, from the centre line
CHANNEL = (0.075 * INCH, 0.020 * INCH)          # groove under the insulator: half width, depth
BEND_R = 1.2                    # centre line bend radius
CHAMFER = 0.3

TEXT_Y = {'TOVL': 3.1, 'M11': 3.1, 'BOVL': 1.5, 'M12': 1.5}
PAD_CLEAR = 0.2                 # overlay to SMD pad
NATURAL = (0.87, 0.80, 0.66)    # insulator of the SMD version, as in Samtec_FWJ

# lead style: (post above body, tail below body), inches
TH = {'01': (.470, .180), '02': (.520, .180), '04': (.829, .161), '05': (.150, .180), '06': (1.070, .180)}
# lead style: (bend height above body, tail, tip from body edge)
RA = {'02': (.100, .175, .318), '04': (.195, .156, .544)}
# lead style: (post above body, foot span)
SM = {'01': (.422, .340), '02': (.482, .330)}


def variant(kind, style, n):
    v = dict(kind=kind, style=style, n=n)
    if kind == 'TH':
        h = v['height'] = TH[style][0] * INCH + BODY_H
        suffix, text = '', 'through hole, %.2fmm height' % h
    elif kind == 'SM':
        h = v['height'] = SM[style][0] * INCH + SM_BODY_TOP
        suffix, text = '-VS', 'surface mount, %.2fmm height' % h
    else:
        h = v['length'] = RA[style][2] * INCH + BODY_X
        v['height'] = BODY_H + RA[style][0] * INCH + PIN / 2
        suffix, text = '-RA', 'right angle, %.2fmm pin length from pad center' % h
    v['name'] = 'SAM-HPM-%02d-%s-%.2f' % (n, kind, h)
    v['step'] = os.path.join(STEP_DIR, v['name'] + '.step')
    v['desc'] = 'Samtec HPM-%02d-%s-T-S%s power header, 5.08mm pitch, %d pin, %s' % (n, style, suffix, n, text)
    return v


def side(i):
    """SMD foot direction: pin 1 (i = 0) to +X, then alternating."""
    return 1 if i % 2 == 0 else -1


def body_contour(n):
    """Closed contour of the insulator, as a list of points."""
    right = [(BODY_X, PITCH / 2)]
    for i in range(n - 1):
        y = -i * PITCH
        right += [(BODY_X, y - FLAT_Y), (NOTCH[0], y - FLAT_Y), (NOTCH[1], y - PITCH / 2),
                  (NOTCH[0], y - PITCH + FLAT_Y), (BODY_X, y - PITCH + FLAT_Y)]
    right.append((BODY_X, -(n - .5) * PITCH))
    return right + [(-x, y) for x, y in reversed(right)]


# ---------------------------------------------------------------- 3D model
def model(v):
    import FreeCAD      # makes Part importable
    import Part
    from FreeCAD import Vector as V
    a = PIN / 2

    def box_pin(y, z1, z2):
        s = Part.makeBox(PIN, PIN, z2 - z1, V(-a, y - a, z1))
        return s.makeChamfer(CHAMFER, [e for e in s.Edges if abs(e.Vertexes[0].Z - e.Vertexes[-1].Z) < 1e-6])

    def bent_pin(start, corner, end):
        """Square post swept along start - corner - end with a rounded bend."""
        u, w = (start - corner).normalize(), (end - corner).normalize()
        p1, p2 = corner + u * BEND_R, corner + w * BEND_R
        mid = corner + (u + w) * BEND_R - (u + w).normalize() * BEND_R
        path = Part.Wire([Part.makeLine(start, p1), Part.Arc(p1, mid, p2).toShape(), Part.makeLine(p2, end)])
        prof = Part.makePolygon([start + V(x, y, 0) for x, y in ((-a, -a), (a, -a), (a, a), (-a, a), (-a, -a))])
        s = path.makePipeShell([prof], True, False)
        ends = []
        for e in s.Edges:
            pts = [q.Point for q in e.Vertexes]
            for q, d in ((start, u), (end, w)):
                if len(pts) == 2 and all(abs((p - q).dot(d)) < 1e-6 and (p - q).Length < PIN for p in pts):
                    ends.append(e)
        assert len(ends) == 8, len(ends)
        return s.makeChamfer(CHAMFER, ends)

    n, kind, style = v['n'], v['kind'], v['style']
    z0 = SM_BODY_TOP - BODY_H if kind == 'SM' else 0
    pts = [V(x, y, z0) for x, y in body_contour(n)]
    body = Part.Face(Part.makePolygon(pts + pts[:1])).extrude(V(0, 0, BODY_H))
    pins = []
    for i in range(n):
        y = -i * PITCH
        if kind == 'TH':
            pins.append(box_pin(y, -TH[style][1] * INCH, v['height']))
        elif kind == 'SM':
            pins.append(bent_pin(V(0, y, v['height']), V(0, y, a), V(side(i) * SM[style][1] * INCH / 2, y, a)))
        else:
            z = BODY_H + RA[style][0] * INCH
            pins.append(bent_pin(V(0, y, -RA[style][1] * INCH), V(0, y, z), V(v['length'], y, z)))
    groove = Part.makeBox(2 * CHANNEL[0], n * PITCH, CHANNEL[1], V(-CHANNEL[0], -(n - .5) * PITCH, z0))
    body = body.cut([groove] + pins).removeSplitter()
    assert len(body.Solids) == 1, v['name']
    colour = NATURAL if kind == 'SM' else ac.GREY
    return ac.write_step(v['step'], [(body.Solids[0], colour)] + [(p.Solids[0], ac.TIN) for p in pins])


# ---------------------------------------------------------------- footprint
def cut_line(seg, y, keep):
    """Remove y +- keep from a line parallel to Y."""
    (x, a), (_, b) = seg
    hi, lo = max(a, b), min(a, b)
    return [((x, hi), (x, y + keep)), ((x, y - keep), (x, lo))]


def footprint(v):
    n, kind, a = v['n'], v['kind'], PIN / 2
    out, bottom = [], []
    contour = body_contour(n)
    outline = list(zip(contour, contour[1:] + contour[:1]))
    top, overlay = [], []
    for seg in outline:
        i = round(-(seg[0][1] + seg[1][1]) / 2 / PITCH)         # nearest pin
        x = seg[0][0]
        long_side = x == seg[1][0] and abs(x) == BODY_X
        # no body line under the right-angle pins, no overlay on the SMD pads
        top += cut_line(seg, -i * PITCH, a) if kind == 'RA' and long_side and x > 0 else [seg]
        overlay += (cut_line(seg, -i * PITCH, SM_PAD_W / 2 + PAD_CLEAR + ac.LINE_W / 2)
                    if kind == 'SM' and long_side and x * side(i) > 0 else [seg])
    for i in range(n):
        y = -i * PITCH
        if kind == 'SM':
            s = side(i)
            out.append(ac.pad(i + 1, 'TOP', s * (SM_PAD_OUT + SM_PAD_IN) / 2, y, SM_PAD_OUT - SM_PAD_IN, SM_PAD_W))
            top += ac.rect(-a, y - a, a, y + a)
            top += ac.rect(s * BODY_X, y - a, s * SM[v['style']][1] * INCH / 2, y + a)[:3]
        else:
            out.append(ac.pad(i + 1, 'MULTI', 0, y, PAD_TH[0], PAD_TH[1], HOLE))
            top += ac.rect(-a, y - a, v['length'] if kind == 'RA' else a, y + a)
            bottom += ac.rect(-a, y - a, a, y + a)
    out += ac.tracks('M11', top) + ac.tracks('M12', bottom) + ac.tracks('TOVL', overlay)
    return out + [ac.pin1_text(layer, 0, y) for layer, y in TEXT_Y.items()
                  if kind != 'SM' or layer in ('TOVL', 'M11')]          # nothing on the bottom side for SMD


def main():
    if '--all' in sys.argv:
        todo = [('TH', s, n) for s in TH for n in range(1, 21)]
        todo += [('RA', s, n) for s in RA for n in range(1, 21)]
        todo += [('SM', s, n) for s in SM for n in range(2, 21)]
    else:
        todo = [('TH', '02', 4), ('RA', '02', 4), ('SM', '02', 4)]
    variants = [variant(*t) for t in todo]
    for v in variants:
        v['prims'] = footprint(v)
    ac.write_steps(model, variants)
    ac.write_list(os.path.join(HERE, 'build_list.txt'), LIB, variants)


if __name__ == '__main__':
    main()