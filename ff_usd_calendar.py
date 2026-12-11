#!/usr/bin/env python3
"""
ForexFactory USD News -> Apple-Kalender-Abo (.ics)

Lädt den öffentlichen ForexFactory-Wochenfeed, behält nur USD-Events mit
High Impact (Red Folder) und Medium Impact (Orange Folder) und schreibt
daraus die Datei ff_usd.ics, die man auf dem iPhone abonnieren kann.

Vergangene Wochen bleiben über events.json erhalten (die letzten 60 Tage).
Nur Python-Standardbibliothek, keine Installation nötig.
"""

import hashlib
import json
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

FEED_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
STORE_FILE = Path("events.json")
ICS_FILE = Path("ff_usd.ics")
KEEP_DAYS = 60
EVENT_DURATION = timedelta(minutes=15)
CALENDAR_NAME = "USD News (ForexFactory)"
REMINDER_MINUTES = 10  # Erinnerung vor dem Event; 0 = keine Erinnerung

# Impact-Stufe -> Symbol im Titel. Low (Yellow) und Holiday werden ignoriert.
IMPACT_SYMBOL = {
    "High": "🔴",
    "Medium": "🟠",
}


def fetch_feed():
    request = urllib.request.Request(
        FEED_URL,
        headers={"User-Agent": "Mozilla/5.0 (ff-usd-calendar)"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        raw = response.read().decode("utf-8")
    data = json.loads(raw)
    if not isinstance(data, list):
        raise ValueError("Feed hat ein unerwartetes Format")
    return data


def load_store():
    if STORE_FILE.exists():
        return json.loads(STORE_FILE.read_text(encoding="utf-8"))
    return []


def save_store(events):
    STORE_FILE.write_text(
        json.dumps(events, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def parse_date(value):
    # Beispiel: "2026-12-10T08:30:00-05:00" -> UTC
    return datetime.fromisoformat(value).astimezone(timezone.utc)


def make_uid(title, start_utc):
    digest = hashlib.sha1(f"{title}|{start_utc}".encode("utf-8")).hexdigest()[:16]
    return f"{digest}@ff-usd-calendar"


def escape_text(text):
    return (
        text.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


def fold_line(line):
    # ICS-Zeilen dürfen max. 75 Bytes lang sein; längere werden umgebrochen.
    result = []
    current = ""
    for char in line:
        limit = 75 if not result else 74
        if len((current + char).encode("utf-8")) > limit:
            result.append(current)
            current = char
        else:
            current += char
    result.append(current)
    return "\r\n ".join(result)


def build_ics(events):
    now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//ff-usd-calendar//DE",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{escape_text(CALENDAR_NAME)}",
        "REFRESH-INTERVAL;VALUE=DURATION:PT6H",
        "X-PUBLISHED-TTL:PT6H",
    ]
    for event in sorted(events, key=lambda e: e["start"]):
        start = datetime.fromisoformat(event["start"])
        end = start + EVENT_DURATION
        lines += [
            "BEGIN:VEVENT",
            f"UID:{event['uid']}",
            f"DTSTAMP:{now}",
            f"DTSTART:{start.strftime('%Y%m%dT%H%M%SZ')}",
            f"DTEND:{end.strftime('%Y%m%dT%H%M%SZ')}",
            f"SUMMARY:{escape_text(event['title'])}",
            "TRANSP:TRANSPARENT",
        ]
        if REMINDER_MINUTES > 0:
            lines += [
                "BEGIN:VALARM",
                "ACTION:DISPLAY",
                f"DESCRIPTION:{escape_text(event['title'])}",
                f"TRIGGER:-PT{REMINDER_MINUTES}M",
                "END:VALARM",
            ]
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(fold_line(line) for line in lines) + "\r\n"


def main():
    try:
        feed = fetch_feed()
    except Exception as error:
        # Feed nicht erreichbar oder Rate-Limit: Kalender aus gespeicherten
        # Events schreiben, damit ff_usd.ics in jedem Fall existiert.
        print(f"Feed konnte nicht geladen werden: {error}")
        feed = []

    if not feed:
        stored = load_store()
        save_store(stored)
        ICS_FILE.write_text(build_ics(stored), encoding="utf-8", newline="")
        print(f"Keine neuen Daten, Kalender mit {len(stored)} gespeicherten Events geschrieben.")
        return 0

    # Zeitraum, den der aktuelle Feed abdeckt (alle Währungen).
    feed_dates = [parse_date(item["date"]) for item in feed if item.get("date")]
    window_start = min(feed_dates)
    window_end = max(feed_dates)

    new_events = []
    for item in feed:
        if item.get("country") != "USD":
            continue
        symbol = IMPACT_SYMBOL.get(item.get("impact"))
        if not symbol:
            continue
        start = parse_date(item["date"])
        title = f"{symbol} {item.get('title', '').strip()}"
        new_events.append(
            {
                "uid": make_uid(title, start.isoformat()),
                "title": title,
                "start": start.isoformat(),
            }
        )

    # Gespeicherte Events dieser Woche durch den aktuellen Stand ersetzen
    # (so werden verschobene oder gestrichene Events korrekt aktualisiert),
    # ältere Wochen behalten, sehr alte Einträge aufräumen.
    cutoff = datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)
    kept = []
    for event in load_store():
        start = datetime.fromisoformat(event["start"])
        if window_start <= start <= window_end:
            continue
        if start < cutoff:
            continue
        kept.append(event)

    all_events = kept + new_events
    save_store(all_events)
    ICS_FILE.write_text(build_ics(all_events), encoding="utf-8", newline="")

    print(f"{len(new_events)} USD-Events diese Woche, {len(all_events)} insgesamt im Kalender.")
    return 0


if __name__ == "__main__":
    sys.exit(main())