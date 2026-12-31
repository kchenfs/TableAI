import json
import os
import urllib.parse
import urllib.request
from datetime import datetime

import boto3

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo('America/Toronto')
except Exception:  # never let a missing tz database stop the alert
    TZ = None

# Fallback alert: fires on every PAID takeout order fanned out from the SNS
# order_events topic (independent of the printer), and DMs the order details to
# a Telegram chat so staff still get the order if the kitchen ticket doesn't print.

_ssm = boto3.client('ssm')
CHAT_ID = os.environ.get('TELEGRAM_CHAT_ID', '')
TOKEN_PARAM = os.environ.get('TELEGRAM_TOKEN_PARAM', '/momotaro/prod/TELEGRAM_BOT_TOKEN')
_TOKEN = None


def _token():
    global _TOKEN
    if _TOKEN is None:
        _TOKEN = _ssm.get_parameter(Name=TOKEN_PARAM, WithDecryption=True)['Parameter']['Value']
    return _TOKEN


def _format_order(order):
    oid = order.get('orderId', 'UNKNOWN')
    when = (order.get('orderDate') or '')[:19].replace('T', ' ')
    lines = ["\U0001F9FE NEW PAID TAKEOUT ORDER", f"Order: {oid}"]
    if when:
        lines.append(f"Time: {when}")
    lines.extend(_schedule_lines(order))
    lines.append("")
    lines.append("Items:")
    for it in order.get('items', []) or []:
        qty = it.get('quantity', 1)
        name = it.get('name', 'Item')
        opts = (it.get('options') or '').strip()
        lines.append(f"  - {qty}x {name}" + (f" ({opts})" if opts else ""))
    try:
        total = float(order.get('total', 0) or 0)
    except (TypeError, ValueError):
        total = 0.0
    lines.append("")
    lines.append(f"TOTAL: ${total:.2f}")
    pd = order.get('paymentDetails') or {}
    if pd.get('last4'):
        lines.append(f"Paid: {pd.get('brand', 'card')} ****{pd.get('last4')}")
    if order.get('receiptEmail'):
        lines.append(f"Customer: {order.get('receiptEmail')}")
    notes = (order.get('notes') or '').strip()
    if notes:
        lines.append(f"Notes: {notes}")
    return "\n".join(lines)


def _parse(raw):
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw))
    except (TypeError, ValueError):
        return None
    if TZ is not None and dt.tzinfo is not None:
        dt = dt.astimezone(TZ)
    return dt


def _clock(dt):
    hour = dt.hour % 12 or 12
    return f"{hour}:{dt.minute:02d} {'PM' if dt.hour >= 12 else 'AM'}"


def _day(dt, ref):
    delta = (dt.date() - ref.date()).days
    if delta == 0:
        return "Today"
    if delta == 1:
        return "Tomorrow"
    return dt.strftime("%a %b ") + str(dt.day)


def _schedule_lines(order):
    """Extra lines for an order booked for a later pickup, so staff know its
    kitchen ticket is held on purpose. Empty for ASAP orders.

    pickupAt is the customer's chosen time. releaseAt is when the fan-out
    actually sends the ticket to the kitchen (20 min before pickup, but never
    before opening), set only when the order is held."""
    if order.get('orderStatus') != 'SCHEDULED':
        return []
    pickup = _parse(order.get('pickupAt'))
    if pickup is None:
        return []
    ref = _parse(order.get('orderDate'))
    if ref is None or ref.tzinfo is None:
        ref = datetime.now(TZ) if TZ is not None else pickup
    lines = [f"\u23F0 SCHEDULED: pickup {_day(pickup, ref)} {_clock(pickup)}"]
    release = _parse(order.get('releaseAt'))
    if release is not None:
        when = _clock(release)
        if release.date() != pickup.date():
            when = f"{_day(release, ref)} {when}"
        lines.append(f"Kitchen ticket prints {when}")
    return lines


def _send(text):
    url = f"https://api.telegram.org/bot{_token()}/sendMessage"
    data = urllib.parse.urlencode({'chat_id': CHAT_ID, 'text': text}).encode()
    req = urllib.request.Request(url, data=data)
    with urllib.request.urlopen(req, timeout=10) as resp:
        return resp.status


def handler(event, context):
    for record in event.get('Records', []):
        try:
            order = json.loads(record['Sns']['Message'])
            status = _send(_format_order(order))
            print(f"Telegram alert sent for {order.get('orderId')}: HTTP {status}")
        except Exception as e:
            # A notification failure must never retry/block the order fan-out.
            print(f"Telegram notify failed: {e}")
    return {'statusCode': 200}
