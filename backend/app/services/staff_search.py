"""The search box of the staff lists: accounts, answers, audit log, unanswered questions, renewals."""
from .catalog import normalize_catalog


def containing(text, columns, *, postgres):
    """A condition and its parameters for the rows where one of `columns` holds `text`.

    LIKE tells capitals apart on PostgreSQL. There both sides are folded, so "thu vien" also finds "Thư viện".
    """
    folded = '{}'
    if postgres:
        plain = normalize_catalog(text)
        folded, text = ('fold_catalog({})', plain) if plain else ('lower({})', text.lower())
    needle = text.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
    clause = ' OR '.join(f"{folded.format(name)} LIKE ? ESCAPE '\\'" for name in columns)
    return f'({clause})', [f'%{needle}%'] * len(columns)
