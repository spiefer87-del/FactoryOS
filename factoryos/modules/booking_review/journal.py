"""Sort the complete, already filtered machine-time evaluation before paging."""
import re
from datetime import datetime
from types import SimpleNamespace

COLUMNS = {
    'id': 'Buchung', 'machine': 'Maschine', 'order': 'Auftrag',
    'process': 'Vorgang / Zustand', 'tool': 'Werkzeug',
    'reason': 'Wartegrund / Nachweis', 'start': 'Start', 'end': 'Ende',
}
PROCESSES = {
    'PROD': 'Produktion', 'MUSTER': 'Musterung', 'RUEST': 'Rüsten',
    'ABRUEST': 'Abrüsten', 'PAUSE': 'Pause', 'STOERUNG': 'Störung',
    'WARTUNG': 'Wartung', 'SONSTIG': 'Sonstige Tätigkeit',
}
PAGE_SIZE = 50
UMLAUTS = str.maketrans('äöü', 'aou')


def process_label(row, info):
    name = info['label'] if info else PROCESSES.get(row.process, row.process or '—')
    return name + (' · Storniert' if row.type == 'STORNO' else '')


def _natural(value):
    # Compare digit groups numerically, e.g. D 2 before D 10.
    text = (value or '').casefold().translate(UMLAUTS)
    return tuple(int(part) if i % 2 else part
                 for i, part in enumerate(re.split(r'(\d+)', text)))


def _sort_value(row, info, column):
    if column == 'id':
        return row.id
    if column == 'start':
        return row.start_time
    if column == 'end':
        return row.end_time or datetime.max  # „Läuft“ follows all finished bookings.
    if column == 'machine':
        return _natural(row.machine.machine_no if row.machine else '')
    if column == 'order':
        return _natural(row.order.order_no if row.order else 'Ohne Auftragszuordnung')
    if column == 'process':
        return _natural(process_label(row, info))
    if column == 'tool':
        return _natural(info.get('tool_no') or row.tool_no)
    if not info:
        return _natural(row.comment)
    reason = [info['reason'], info['note'] or ''] if info['waiting'] else []
    return _natural(' '.join([*reason, info['evidence']]))


def journal_page(rows, views, args):
    column = args.get('sort')
    if column not in COLUMNS:
        column = 'start'
    direction = args.get('dir')
    if direction not in ('asc', 'desc'):
        direction = 'desc' if column in ('start', 'end', 'id') else 'asc'
    rows.sort(key=lambda row: (_sort_value(row, views.get(row.id, {}), column), row.id),
              reverse=direction == 'desc')
    pages = max(1, (len(rows) + PAGE_SIZE - 1) // PAGE_SIZE)
    number = min(pages, max(1, args.get('page', 1, type=int)))
    offset = (number - 1) * PAGE_SIZE
    return SimpleNamespace(items=rows[offset:offset + PAGE_SIZE], total=len(rows),
                           page=number, pages=pages, sort=column, direction=direction)
