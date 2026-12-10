"""Translations for text owned by xuLauncher."""

import json
from functools import lru_cache
from pathlib import Path


DEFAULT_LANGUAGE = "en"
LANGUAGES = {"en": "English", "cs": "Čeština", "de": "Deutsch"}
_messages = {}


@lru_cache(maxsize=len(LANGUAGES))
def _catalog(language):
    if language == DEFAULT_LANGUAGE:
        return {}
    path = Path(__file__).with_name("locale") / f"{language}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def set_language(language):
    global _messages
    _messages = _catalog(language if language in LANGUAGES else DEFAULT_LANGUAGE)


def translate(message):
    return _messages.get(message, message)


def weekday_abbreviations():
    return (translate("Mon"), translate("Tue"), translate("Wed"), translate("Thu"), translate("Fri"), translate("Sat"), translate("Sun"))


def format_month(value):
    months = (translate("January"), translate("February"), translate("March"), translate("April"), translate("May"), translate("June"),
              translate("July"), translate("August"), translate("September"), translate("October"), translate("November"), translate("December"))
    return f"{months[value.month - 1]} {value.year}"


def format_clock_date(value, *, short=False):
    if short:
        weekdays = weekday_abbreviations()
        pattern = translate("{weekday} {month}/{day}")
    else:
        weekdays = (translate("Monday"), translate("Tuesday"), translate("Wednesday"), translate("Thursday"), translate("Friday"), translate("Saturday"), translate("Sunday"))
        pattern = translate("{weekday}, {year:04d}-{month:02d}-{day:02d}")
    return pattern.format(weekday=weekdays[value.weekday()], day=value.day, month=value.month, year=value.year)
