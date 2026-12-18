"""Non-destructive overlays in normalized original-image coordinates."""
from io import BytesIO
from math import atan2, cos, sin
from PIL import Image, ImageDraw, ImageFont
from factoryos.extensions import db
from factoryos.core.measurement_defaults import QUICK_MEASUREMENT
from ..models import QualityInspectionCharacteristic as Measure
from .builder_service import numeric, text, changed
from .instruments import selection

COLORS = ('#c51928', '#1458cf', '#137849', '#111827')


def unlink_marker(char):
    for snippet in char.section.snippets:
        data = snippet.annotations
        if data and any(i.get('id') == char.id for i in data['items']):
            snippet.annotations = dict(data, items=[i for i in data['items'] if i.get('id') != char.id])


def validate(condition):
    if not condition:
        raise ValueError('Ungültige Markierung. Bitte Ausschnitt prüfen.')


def coords(values):
    validate(isinstance(values, list) and len(values) == 4)
    validate(all(type(v) in (float, int) and 0 <= v <= 1 for v in values))
    return values


def new_measure(section, fields, number):
    validate(fields is None or isinstance(fields, dict))
    values = QUICK_MEASUREMENT.copy()
    if fields is not None:
        errors = {}
        for key, limit in [('name',200), ('target_value',50), ('unit',20),
                           ('tolerance_minus',50), ('tolerance_plus',50)]:
            validate(isinstance(fields.get(key,''), str))
            values[key] = text(fields, key, 'Prüfmaß', limit, errors, key != 'name')
        for key in ('tolerance_minus','tolerance_plus'):
            numeric(values[key], key, 'Toleranz', errors)
        if errors:
            raise ValueError(next(iter(errors.values())))
        validate(isinstance(fields.get('gauge_id',''), str))
        values['gauge_id'] = selection(fields.get('gauge_id'), 'dimension')
    point = Measure(section=section, sort_order=number, **values)
    db.session.add(point)
    db.session.flush()
    return point.id


def update(snippet, data):
    section = snippet.section
    validate(section.section_type == 'dimension' and isinstance(data, dict))
    desc = data.get('description')
    validate(isinstance(desc, str) and len(desc) <= 300)
    crop = coords(data.get('crop'))
    validate(crop[2]-crop[0] >= .02 and crop[3]-crop[1] >= .02)
    items = data.get('items')
    validate(isinstance(items, list) and len(items) <= 150)
    numbers = {c.id:c.sort_order for c in section.characteristics}
    number = max([v or 0 for v in numbers.values()] + [0])
    clean = []
    for shape in items:
        validate(isinstance(shape, dict))
        kind = shape.get('kind')
        validate(kind in ('marker','circle','arrow'))
        color = shape.get('color')
        validate(color in COLORS)
        points = coords(shape.get('p'))
        item = dict(kind=kind, color=color, p=points)
        if kind == 'marker':
            angle = shape.get('angle')
            validate(type(angle) is int and 0 <= angle < 360)
            ident = shape.get('id')
            if ident == 'new':
                number += 1
                ident = new_measure(section, shape.get('fields'), number)
            else:
                validate(type(ident) is int and ident in numbers)
            item.update(id=ident, angle=angle)
        clean.append(item)
    snippet.description = desc.strip()
    snippet.annotations = dict(items=clean, crop=crop)
    changed(section.version,'EDIT_SNIPPET',f'Zeichnungsausschnitt {snippet.id} bearbeitet')


def illustrated(path, snippet):
    data = snippet.annotations
    if not data:
        return str(path)
    numbers = {c.id:c.sort_order for c in snippet.section.characteristics}
    with Image.open(path) as src:
        im = src.convert('RGB')
    w,h = im.size
    x0,y0,x1,y1 = data['crop']
    box = (int(w*x0), int(h*y0), min(w,max(int(w*x0)+1,round(w*x1))),
           min(h,max(int(h*y0)+1,round(h*y1))))
    im = im.crop(box)
    scale = min(6, max(1, 1500/max(im.size)))
    if scale > 1:
        im = im.resize(tuple(round(i*scale) for i in im.size),Image.Resampling.LANCZOS)
    draw = ImageDraw.Draw(im)
    r = max(6, max(im.size)*.019)
    stroke = max(1,round(r*.16))
    try:
        font = ImageFont.truetype('DejaVuSans-Bold.ttf', round(r))
    except OSError:
        font = ImageFont.load_default()
    for item in data['items']:
        a,b,c,d = item['p']
        x,y,u,v = (a*w-box[0])*scale,(b*h-box[1])*scale,(c*w-box[0])*scale,(d*h-box[1])*scale
        color = item['color']
        if item['kind'] == 'circle':
            draw.ellipse((min(x,u),min(y,v),max(x,u),max(y,v)),outline=color,width=stroke)
        elif item['kind'] == 'arrow':
            angle = atan2(v-y,u-x)
            draw.line((x,y,u,v),fill=color,width=stroke)
            draw.polygon([(u,v)]+[(u-r*cos(angle+i),v-r*sin(angle+i)) for i in (-.43,.43)],fill=color)
        elif item['id'] in numbers:
            angle = item['angle']*3.141592653589793/180
            draw.polygon([(x+2*r*cos(angle),y+2*r*sin(angle))]+
                         [(x+r*cos(angle+i),y+r*sin(angle+i)) for i in (-.72,.72)],fill=color)
            draw.ellipse((x-r,y-r,x+r,y+r),fill='white',outline=color,width=stroke)
            draw.text((x,y),str(numbers[item['id']]),font=font,fill=color,anchor='mm')
    output = BytesIO()
    im.save(output,format='PNG')
    output.seek(0)
    return output
