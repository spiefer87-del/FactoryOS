"""One classification for editor, marker API, validation and release."""
import re
from factoryos.extensions import db
from factoryos.modules.quality.gauges.calibration_service import usable
from factoryos.modules.quality.gauges.models import Gauge
from factoryos.modules.quality.gauges.groups import DEFAULT_GROUPS


def usage(device):
    if not device:
        return None
    if device.plan_usage in ('dimension', 'gauge'):
        return device.plan_usage
    # Prefer the stored type. Descriptive names are only a fallback for legacy
    # records or generic groups, e.g. article-specific test pins.
    default = DEFAULT_GROUPS.get(device.group_code)
    for value in (device.gauge_type, default.name if default else None, device.name):
        term = re.sub(r'[\s_-]+', '', (value or '').casefold()).replace('ue', 'ü')
        if 'schieblehre' in term:
            return 'dimension'
        if any(word in term for word in ('lehre', 'lehrdorn', 'lehrring', 'lehrstift',
                                         'prüfstift', 'grenzdorn', 'prüfdorn', 'grenzring',
                                         'lehrschraube', 'rachenlehr', 'prüfring')):
            return 'gauge'
        if any(word in term for word in ('messschieber', 'messschraube', 'messuhr',
                                         'messgerät', 'messsystem', 'höhenreisser',
                                         'höhenanreisser', 'mikrometer', 'endmass',
                                         'profilprojektor', 'messtaster',
                                         'messmaschine', 'waage', 'drehmomentschlüssel')):
            return 'dimension'
    return None


def suitable(device, kind):
    return (usage(device) == kind and usable(device) and
            not device.internal_failed and not device.external_failed)


def choices():
    result = {'dimension': [], 'gauge': []}
    for device in Gauge.query.filter_by(status='active').order_by(Gauge.gauge_no):
        kind = usage(device)
        if kind in result and suitable(device, kind):
            result[kind].append(device)
    return result


def selection(raw, kind):
    if kind == 'dimension' and raw in (None, ''):
        return None
    key = str(raw)
    if re.fullmatch(r'[1-9][0-9]{0,17}', key):
        device = db.session.get(Gauge, int(key), populate_existing=True)
        if suitable(device, kind):
            return device.id
    item = 'eine aktive Lehre' if kind == 'gauge' else 'ein aktives Messmittel'
    raise ValueError(f'Bitte {item} mit gültigem Kalibriertermin auswählen.')
