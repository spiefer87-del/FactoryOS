"""Regression tests for the sortable journal, using only the isolated SQLite fixture."""
import re
import runpy
from datetime import datetime, timedelta
from html import unescape
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

fixture = runpy.run_path(str(Path(__file__).with_name('test_sampling_orders.py')))
app = fixture['app']
from factoryos.extensions import db
from factoryos.models.machine import Machine
from factoryos.modules.production.models import TimeBooking, BookingIdleContext
from factoryos.modules.orders.models import Order

URL = '/production/booking/journal'
client = app.test_client()


def get(**params):
    response = client.get(URL, query_string=params)
    assert response.status_code == 200
    return response.text


def ids(html):
    return [int(value) for value in re.findall(r'data-label="Buchung">#(\d+)', html)]


with app.app_context():
    user = db.session.merge(fixture['user'])
    with client.session_transaction() as session:
        session['_user_id'] = str(user.id)
        session['_fresh'] = True
    machines = [Machine(machine_no='J12 ' + str(n), name='Battenfeld', machine_status='aktiv')
                for n in (10, 2)]
    orders = [Order(order_no='J12-' + str(n), target_qty=20) for n in (20, 3)]
    db.session.add_all(machines + orders)
    start = datetime(2026, 9, 30, 20)
    rows = []
    for i in range(54):
        stamp = start + timedelta(minutes=i * 10)
        row = TimeBooking(user_id=user.id, machine=machines[i % 2],
                          order=orders[i % 2], type='START', process='FREI' if i >= 52 else 'RUEST',
                          tool_no='W10' if i % 2 == 0 else 'W2', start_time=stamp,
                          end_time=stamp + timedelta(minutes=5) if i < 52 else None,
                          comment='Test ' + str(i))
        if i == 52:
            row.idle_context = BookingIdleContext(tool_status='mounted', tool_no='W1',
                                                  reason_code='quality', source='transition')
        rows.append(row)
    db.session.add_all(rows)
    db.session.commit()
    count = TimeBooking.query.count()
    assert '<details class="booking-journal" id="journal">' in get()
    filters = dict(q='J12', basis='calendar', von='2026-09-30', bis='2026-10-01')
    default = get(**filters)
    assert ids(default) == [r.id for r in rows[::-1][:50]]
    assert '54 Treffer' in default and 'Seite 1 von 2' in default
    assert default.count('class="journal-sort"') == 8
    for column in ('machine', 'order', 'id', 'start', 'end', 'tool', 'process', 'reason'):
        ascending = get(**filters, sort=column, dir='asc')
        assert 'id="journal" open' in ascending and 'aria-sort="ascending"' in ascending
        link = unescape(re.search(r'href="([^"]+)">Weiter →', ascending).group(1))
        assert urlsplit(link).fragment == 'journal'
        assert parse_qs(urlsplit(link).query) == {
            k:[v] for k,v in dict(filters, sort=column, dir='asc', page='2').items()}
        all_ids = ids(ascending) + ids(client.get(link).text)
        assert sorted(all_ids) == [r.id for r in rows]
        assert ids(get(**filters, sort=column, dir='desc')) == all_ids[::-1][:50]
        if column in ('machine', 'order'):
            assert all_ids[:27] == [r.id for r in rows[1::2]]
        if column in ('id', 'start', 'end'):
            assert all_ids == [r.id for r in rows]
        if column == 'tool':
            assert all_ids[0] == rows[52].id
        if column == 'process':
            assert all_ids[:2] == [rows[52].id, rows[53].id]
        if column == 'reason':
            assert all_ids[:2] == [rows[53].id, rows[52].id]
    assert ids(get(**filters, sort='invalid', dir='invalid', page='-42')) == ids(default)
    assert 'Keine Buchungen gefunden' in get(q='J12-not-found')
    assert TimeBooking.query.count() == count
print('PASS: journal, default fold, 8 sort keys, two directions, all pages, evidence, dates and filters')
