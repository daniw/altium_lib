"""Generate STEP models and the Altium build list for Samtec HPF sockets.

  "C:\\Program Files\\FreeCAD 1.1\\bin\\python.exe" samtec_hpf.py          review samples
  "C:\\Program Files\\FreeCAD 1.1\\bin\\python.exe" samtec_hpf.py --all    full set

Origin is the mating centre of contact 1, further contacts run towards -Y, Z = 0 is the PCB surface. Placed at the
same coordinates, HPF and HPM line up. The solder tails are offset along the row, so the pads are not at Y = 0.
All dimensions in mm, taken from the Samtec drawings HPF-XX-XX-XX-S-XX-XX-X-XX (rev AR), HPF-TH (rev A) and
HPF-SM (rev D). The alignment pin (-A) is left out: Samtec marks it "not engineering approved".
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, '.claude', 'skills', 'altium-part-series', 'scripts'))
import altium_common as ac

STEP_DIR = os.path.join(ROOT, 'STEP')
LIB = os.path.join(ROOT, 'PCB', 'Samtec_HPF.PcbLib')

INCH = 25.4
PITCH = 0.200 * INCH
BODY_X = 0.200 * INCH / 2       # half width of the insulator
BODY_Y = PITCH / 2              # contact centre to body end
BODY_H = 0.350 * INCH
TAIL_Y = {'TH': 0.0065 * INCH, 'SM': 0.0045 * INCH}     # tail offset from the mating centre, table 1 and note 13
TAIL_W = 0.045 * INCH           # along the row
TAIL_T = 0.018 * INCH           # thickness

TH_X = 0.097 * INCH / 2
TH_TAIL = 0.102 * INCH          # below the body
HOLE = 1.35                     # .053 REF
PAD_OUT, PAD_IN, PAD_ALONG = 0.5, 0.2, 0.2      # pad beyond the hole edge

SM_BODY_Z = 0.018 * INCH        # the body stands on the feet, .368 over all
SM_FOOT_TIP = 0.280 * INCH / 2
SM_PAD = (0.085 * INCH, 0.055 * INCH)
SM_PAD_X = (0.145 * INCH + SM_PAD[0]) / 2       # pads are centred on the feet (Samtec: on the mating axis)
PASS_HOLE = 1.91                # .075, not plated
CLIP_HOLE = 1.20                # .0455 +.003/-0, not plated

# 3D model only, partly scaled from the drawing
RECESS = 0.025 * INCH           # body bottom between the standoffs
STANDOFF = 0.100 * INCH         # along the row, one per contact on both sides
STANDOFF_X = 0.020 * INCH
OPENING = 0.055 * INCH          # square opening for the post
FUNNEL = (0.084 * INCH, 0.026 * INCH)           # lead-in: width at the top, depth
BEND_R = 0.034 * INCH
EMBED = 1.0                     # tail hidden in the body
MARKER = (0.030 * INCH, 0.060 * INCH, 0.2)      # pin 1 triangle: width, height, depth (as in Samtec_FHP)
CLIP = (0.0085 * INCH, 0.0227 * INCH, 0.010 * INCH, 0.050 * INCH)   # leg from, to, thickness, length below

TEXT_Y = {'TOVL': 3.1, 'M11': 3.1, 'BOVL': 1.5, 'M12': 1.5}
PAD_CLEAR = 0.2                 # overlay to pad


def variant(kind, clip, n):
    """kind: TH, SM or SMPT."""
    h = BODY_H + (0 if kind == 'TH' else SM_BODY_Z)
    opt = '-LC' if clip else ''
    name = 'SAM-HPF-%02d-%s%s-%.2f' % (n, kind, opt, h)
    text = {'TH': 'through hole', 'SM': 'surface mount', 'SMPT': 'surface mount, pass-through'}[kind]
    text += ', locking clip' if clip else ''
    return dict(kind=kind, clip=clip, n=n, height=h, name=name, tail=TAIL_Y['TH' if kind == 'TH' else 'SM'],
                step=os.path.join(STEP_DIR, name.replace('-SMPT', '-SM') + '.step'),    # same part, same model
                desc='Samtec HPF-%02d-%s-T-S%s power socket, 5.08mm pitch, %d pin, %s, %.2fmm height'
                     % (n, '01' if kind == 'TH' else '02', opt, n, text, h))


def clip_y(n):
    """Positions of the locking clips: .200 from both body ends, one only for 2 pins."""
    return sorted({-0.5, -(n - 1.5)}, reverse=True)


# ---------------------------------------------------------------- 3D model
def model(v):
    import FreeCAD      # makes Part importable
    import Part
    from FreeCAD import Vector as V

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
                metal.append(box(s * TH_X - TAIL_T / 2, s * TH_X + TAIL_T / 2, y + v['tail'] - TAIL_W / 2,
                                 y + v['tail'] + TAIL_W / 2, -TH_TAIL, RECESS + EMBED))
            else:
                metal.append(foot(s, y + v['tail']))
        a, b, top = OPENING / 2, FUNNEL[0] / 2, z0 + BODY_H
        cut.append(box(-a, a, y - a, y + a, z0, top))
        sq = lambda r, z: Part.makePolygon([V(p, y + q, z) for p, q in ((-r, -r), (r, -r), (r, r), (-r, r), (-r, -r))])
        cut.append(Part.makeLoft([sq(a, top - FUNNEL[1]), sq(b, top)], True, True))
    # pin 1 triangle at the top edge of the logo side, which is -X with pin 1 up
    w, h, d = MARKER
    tri = [V(-BODY_X, w / 2, z0 + BODY_H), V(-BODY_X, -w / 2, z0 + BODY_H), V(-BODY_X, 0, z0 + BODY_H - h)]
    cut.append(Part.Face(Part.makePolygon(tri + tri[:1])).extrude(V(d, 0, 0)))
    for k in clip_y(n) if v['clip'] else []:
        y = k * PITCH
        x1, x2, t, l = CLIP
        metal += [box(min(s * x1, s * x2), max(s * x1, s * x2), y - t / 2, y + t / 2, -l, z0 + RECESS + EMBED)
                  for s in (1, -1)]
    body = body.fuse(add).cut(cut + metal).removeSplitter()
    assert len(body.Solids) == 1, v['name']
    return ac.write_step(v['step'], [(body.Solids[0], ac.GREY)] + [(m.Solids[0], ac.TIN) for m in metal])


# ---------------------------------------------------------------- footprint
def footprint(v):
    n, kind, tail = v['n'], v['kind'], v['tail']
    out, bottom = [], []
    y1, y2 = BODY_Y, -(n - 1) * PITCH - BODY_Y
    top = ac.rect(-BODY_X, y1, BODY_X, y2)
    w = TAIL_W / 2
    if kind == 'TH':            # line moved outwards to keep it off the pads
        edge = TH_X + HOLE / 2 + PAD_OUT + PAD_CLEAR + ac.LINE_W / 2
        overlay = ac.rect(-edge, y1, edge, y2)
    else:                       # line interrupted at the pads
        keep = SM_PAD[1] / 2 + PAD_CLEAR + ac.LINE_W / 2
        ys = [y1]
        for i in range(n):
            ys += [-i * PITCH + tail + keep, -i * PITCH + tail - keep]
        ys.append(y2)
        overlay = [((-BODY_X, y), (BODY_X, y)) for y in (y1, y2)]
        overlay += [((x, a), (x, b)) for x in (BODY_X, -BODY_X) for a, b in zip(ys[::2], ys[1::2])]
    for i in range(n):
        y, o = -i * PITCH, OPENING / 2          # pin opening without the lead-in chamfer
        top += ac.rect(-o, y - o, o, y + o)
        for s in (1, -1):
            if kind == 'TH':
                out.append(ac.pad(i + 1, 'MULTI', s * TH_X, y + tail, HOLE + PAD_OUT + PAD_IN, HOLE + 2 * PAD_ALONG,
                                  HOLE, s * (PAD_OUT - PAD_IN) / 2))
                bottom += ac.rect(s * TH_X - TAIL_T / 2, y + tail - w, s * TH_X + TAIL_T / 2, y + tail + w)
            else:
                out.append(ac.pad(i + 1, 'TOP', s * SM_PAD_X, y + tail, *SM_PAD))
                top += ac.rect(s * BODY_X, y + tail - w, s * SM_FOOT_TIP, y + tail + w)[:3]
        if kind == 'SMPT':
            out.append(ac.pad('M', 'MULTI', 0, y, 0, 0, PASS_HOLE))
    for k in clip_y(n) if v['clip'] else []:
        out.append(ac.pad('M', 'MULTI', 0, k * PITCH, 0, 0, CLIP_HOLE))
    out += ac.tracks('M11', top) + ac.tracks('M12', bottom) + ac.tracks('TOVL', overlay)
    return out + [ac.pin1_text(layer, 0, y) for layer, y in TEXT_Y.items()
                  if kind == 'TH' or layer in ('TOVL', 'M11')]          # nothing on the bottom side for SMD


def main():
    types = [('TH', False), ('SM', False), ('SM', True), ('SMPT', False), ('SMPT', True)]
    variants = [variant(k, c, n) for k, c in types for n in (range(2, 21) if '--all' in sys.argv else (4,))]
    for v in variants:
        v['prims'] = footprint(v)
    ac.write_steps(model, list({v['step']: v for v in variants}.values()))
    ac.write_list(os.path.join(HERE, 'build_list.txt'), LIB, variants)


if __name__ == '__main__':
    main()