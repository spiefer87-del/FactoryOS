"""Prüfmittelgruppen der QS. Der Gruppenrichtwert ist keine verbindliche Frist."""
from __future__ import annotations

from typing import NamedTuple


class Group(NamedTuple):
    name: str
    variant: str
    months: int | None

    @property
    def title(self):
        return self.name + (" · " + self.variant if self.variant else "")


GROUPS = {
    "100": Group("Messschieber", "analog", 24),
    "120": Group("Messschieber", "digital", 24),
    "200": Group("Bügelmessschraube", "analog", 24),
    "220": Group("Bügelmessschraube", "digital", 24),
    "300": Group("Innenmessschraube", "analog", 24),
    "320": Group("Innenmessschraube", "digital", 24),
    "370": Group("Tiefenmessschieber", "digital", 24),
    "400": Group("Prüfstift", "", 60),
    "450": Group("Parallelendmaß", "", 60),
    "500": Group("Höhenreißer", "", 24),
    "600": Group("Keyence-Messsystem", "digital", 60),
    "700": Group("Drehmomentschlüssel", "analog", 24),
    "800": Group("Artikelbezogene Hilfs- und Prüfmittel", "", None),
}
TYPES = tuple(dict.fromkeys([g.name for g in GROUPS.values()] + [
    "Messuhr", "Höhenmessgerät", "Grenzlehrdorn", "Gewindelehre", "Waage",
    "Profilprojektor", "Koordinatenmessgerät", "Sonstiges"]))
SCOPES = {"internal": "Intern", "external": "Extern"}
