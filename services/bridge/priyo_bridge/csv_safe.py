"""CSV formula-injection neutralisation for every CSV writer (D-T3, R1).

A text cell whose first *non-whitespace* character is one of
``= + - @`` — or a full-width variant ``＝ ＋ － ＠`` — is prefixed
with a single quote, the standard inert spelling: Excel and Sheets
then show the text instead of running it as a formula. Leading
whitespace (space, tab, CR, LF, …) does not save a cell: spreadsheets
trim it before formula parsing, so ``" =2+5"`` and ``"\\n=2+5"`` are
neutralised exactly like ``"=2+5"`` (OWASP / CWE-1236). Real numbers
are untouched, so a numeric -5 stays numeric; only strings are
prefixed. The frontend writers (label/group/satisfaction/report CSV)
apply the identical rule in their ``cell`` helpers.
"""

# Formula triggers, ASCII + full-width. Tab/CR/LF are whitespace, so
# they are covered by the leading-whitespace skip below rather than
# listed as triggers themselves: "\t=2+5" is caught, "\tplain" is inert
# text and passes through unchanged.
_FORMULA_TRIGGERS = frozenset('=+-@' '＝＋－＠')


def safe_csv_cell(value):
    """One cell, formula-neutralised if it is dangerous text."""
    if isinstance(value, str):
        stripped = value.lstrip()
        if stripped[:1] in _FORMULA_TRIGGERS:
            return "'" + value
    return value


def safe_csv_row(row):
    """A sequence row with every cell neutralised."""
    return [safe_csv_cell(value) for value in row]


def safe_csv_dict(row):
    """A dict row (csv.DictWriter) with every value neutralised."""
    return {key: safe_csv_cell(value) for key, value in row.items()}
