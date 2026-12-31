import os
import sys
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))
with mock.patch('boto3.client'):
    import telegram_notifier as tn

BASE = {
    'orderId': 'TKOT-ATQXT',
    'orderDate': '2026-12-30T19:00:14.123456-05:00',
    'items': [{'quantity': 1, 'name': 'Volcano Roll'}],
    'total': 32.74,
    'paymentDetails': {'brand': 'visa', 'last4': '8567'},
}


def test_asap_order_unchanged():
    text = tn._format_order(dict(BASE, orderStatus='PENDING_KITCHEN'))
    assert 'SCHEDULED' not in text
    assert 'Kitchen ticket' not in text


def test_scheduled_today():
    order = dict(BASE, orderStatus='SCHEDULED',
                 pickupAt='2026-12-30T20:30:00-05:00',
                 releaseAt='2026-12-30T20:10:00-05:00')
    text = tn._format_order(order)
    assert '\u23F0 SCHEDULED: pickup Today 8:30 PM' in text
    assert 'Kitchen ticket prints 8:10 PM' in text


def test_scheduled_tomorrow_release_clamped_to_opening():
    order = dict(BASE, orderStatus='SCHEDULED',
                 pickupAt='2026-12-31T12:00:00-05:00',
                 releaseAt='2026-12-31T11:50:00-05:00')
    text = tn._format_order(order)
    assert 'SCHEDULED: pickup Tomorrow 12:00 PM' in text
    assert 'Kitchen ticket prints 11:50 AM' in text


def test_utc_times_shown_in_toronto():
    order = dict(BASE, orderStatus='SCHEDULED',
                 pickupAt='2026-12-31T01:30:00+00:00',
                 releaseAt='2026-12-31T01:10:00+00:00')
    text = tn._format_order(order)
    assert 'pickup Today 8:30 PM' in text
    assert 'Kitchen ticket prints 8:10 PM' in text


def test_bad_pickup_does_not_break_alert():
    text = tn._format_order(dict(BASE, orderStatus='SCHEDULED', pickupAt='nonsense'))
    assert 'NEW PAID TAKEOUT ORDER' in text
    assert 'SCHEDULED' not in text
