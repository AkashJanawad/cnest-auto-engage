"""Read the user's vocabulary workbook without modifying it."""
from pathlib import Path

from openpyxl import load_workbook


WORKBOOK = Path(__file__).resolve().parents[2] / 'Daily_Startup_Words.xlsx'


def load_words(path=WORKBOOK):
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        words = []
        for row in workbook['Daily Startup Words'].iter_rows(min_row=5, values_only=True):
            if not any(value is not None for value in row):
                continue
            day, term, meaning = row[:3]
            if day != len(words) + 1 or not isinstance(term, str) or not isinstance(meaning, str):
                raise ValueError('Workbook must contain sequential Day numbers and text words/meanings')
            if not term.strip() or not meaning.strip():
                raise ValueError(f'Empty startup word or meaning on Day {day}')
            words.append((term.strip(), meaning.strip()))
        if len(words) < 3:
            raise ValueError('At least three startup words are required for the weekly quiz')
        return tuple(words)
    finally:
        workbook.close()
