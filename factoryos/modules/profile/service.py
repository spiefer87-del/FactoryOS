from factoryos.extensions import db
from .models import UserPreference

ARTICLE_COLUMNS = ("article_no", "article_name", "customer", "material", "tools", "status", "sampling", "actions")
TOOL_COLUMNS = ("tool_no", "external_tool_no", "name", "article_no", "article_name", "location", "status", "built_by", "build_year", "shot_counter", "cavities", "core_pulls", "hotrunner_zones", "weight", "dimensions", "description", "actions")
TOOL_DEFAULTS = {key: key in ("tool_no", "external_tool_no", "name", "article_no", "article_name", "location", "status", "actions") for key in TOOL_COLUMNS}
DEFAULTS = {"articles.columns": {key: True for key in ARTICLE_COLUMNS},
            "tools.columns": TOOL_DEFAULTS,
            "appearance": {"density": "comfortable", "accent": "blue"}}
from factoryos.core.dashboard_service import DEFAULT_TILES
DEFAULTS['dashboard']={'tiles':DEFAULT_TILES}


class PreferenceConflict(Exception):
    pass


def packed(record, section, user_id=None):
    values = dict(DEFAULTS[section])
    if record:
        values.update({k: v for k, v in (record.values or {}).items() if k in values})
    if section=='dashboard':
        from factoryos.core.dashboard_service import permitted
        choices={tile['key'] for tile in permitted(user_id if user_id is not None else record.user_id)}
        values['tiles']=[key for key in values['tiles'] if key in choices]
    return {"values": values, "version": record.version if record else 0}


def preference_records(user_id):
    return {r.section: r for r in UserPreference.query.filter_by(user_id=user_id).all()}


def all_preferences(user_id, *, records=None):
    if records is None:
        records = preference_records(user_id)
    return {key: packed(records.get(key), key,user_id) for key in DEFAULTS}


def validate(section, values):
    if section not in DEFAULTS or not isinstance(values, dict) or not values or set(values) - set(DEFAULTS[section]):
        raise ValueError("Ungültiger Einstellungsbereich oder unbekannte Einstellung.")
    if section=='dashboard':
        from factoryos.core.dashboard_service import CATALOG
        tiles=values.get('tiles')
        known={row[0] for row in CATALOG}
        if not isinstance(tiles,list) or len(tiles)>len(known) or any(type(key) is not str or key not in known for key in tiles) or len(set(tiles))!=len(tiles):
            raise ValueError('Ungültige oder doppelte Dashboard-Kacheln.')
    elif section == "appearance":
        if "density" in values and values["density"] not in ("comfortable", "compact"):
            raise ValueError("Ungültige Tabellendichte.")
        if "accent" in values and values["accent"] not in ("blue", "teal", "violet"):
            raise ValueError("Ungültige Akzentfarbe.")
    elif any(type(value) is not bool for value in values.values()):
        raise ValueError("Spaltensichtbarkeit muss Ja oder Nein sein.")
    required = ("article_no",) if section == "articles.columns" else ("tool_no", "actions") if section == "tools.columns" else ()
    if any(values.get(key) is False for key in required):
        raise ValueError("Identifikation und erforderliche Aktionen bleiben sichtbar.")


def save_preferences(user_id, section, values, version):
    validate(section, values)
    if section=='dashboard':
        from factoryos.core.dashboard_service import permitted
        keys={tile['key'] for tile in permitted(user_id)}
        if any(key not in keys for key in values['tiles']):raise ValueError('Eine Kachel ist nicht mehr berechtigt. Bitte neu laden.')
    if type(version) is not int or version < 0:
        raise ValueError("Ungültige Einstellungs-Version.")
    record = db.session.get(UserPreference, (user_id, section))
    if (record.version if record else 0) != version:
        raise PreferenceConflict()
    merged = packed(record, section,user_id)["values"]
    merged.update(values)
    if record is None:
        record = UserPreference(user_id=user_id, section=section, values=merged)
        db.session.add(record)
    else:
        record.values = merged
    db.session.commit()
    return packed(record, section,user_id)
