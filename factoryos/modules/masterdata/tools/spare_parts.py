"""Category names shared by spare part forms and the data upgrade."""

ANNUAL_STAMP = "Jahresstempel"
CATEGORIES = (ANNUAL_STAMP, "Auswerfer", "Dichtungen", "Heißkanal",
              "Einsätze", "Führungen", "Sonstiges")


def canonical_category(value):
    value = value.strip()
    compact = "".join(value.casefold().replace("-", " ").split())
    if compact in ("jahresstempel", "datumsstempel", "datumstempel"):
        return ANNUAL_STAMP
    return value
