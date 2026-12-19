"""Bilingual text search only. A translation never confirms ingredient identity."""
from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parents[3] / "data/catalog"
WORDS = re.compile(r"[^\W_]+")
STOP = {"с", "со", "на", "в", "из", "и", "по", "для", "под", "and", "with", "of", "the"}


def tokens(text: str) -> tuple[str, ...]:
    text = unicodedata.normalize("NFC", text).casefold().replace("\u0451", "е")
    return tuple(WORDS.findall(text))


def terms(text: str) -> tuple[str, ...]:
    words = tokens(text[:300])[:12]
    return tuple(t for t in words if t not in STOP) or words


@lru_cache(maxsize=1)
def glossary():
    index = {}
    for line in (DATA / "search_terms.tsv").read_text(encoding="utf8").splitlines():
        if not line or line.startswith("#"):
            continue
        ru, en = line.split("\t")
        forms, aliases = tuple(ru.split()), tuple(en.split())
        for word in forms:
            if word in index or not all(WORDS.fullmatch(x) for x in aliases):
                raise ValueError(f"Invalid search term: {word}")
            index[word] = forms, aliases
    return index


@lru_cache(maxsize=1)
def verified_names():
    return json.loads((DATA / "verified_titles_ru.json").read_text(encoding="utf8"))


@lru_cache(maxsize=1)
def translated_index():
    # Only title strings of the small bundled sample, never recipe bodies.
    hints = json.loads((DATA / "titles_ru.json").read_text(encoding="utf8"))
    return [(original, terms(label)) for original, label in (hints | verified_names()).items()]


class Search:
    def __init__(self, query: str):
        self.words = terms(query)
        self.ru = any(re.search("[а-я]", word) for word in self.words)
        self.groups = [glossary().get(w, ((w,), ())) for w in self.words]

    def expression(self) -> str:
        # Prefix on typed text only. English translations use complete words
        # so "яйцо" does not retrieve eggplant and "чай" does not retrieve teaspoons.
        clauses = []
        for word, (_, aliases) in zip(self.words, self.groups):
            variants = [f'"{word}"*', *(f'"{alias}"' for alias in aliases)]
            clauses.append("(" + " OR ".join(variants) + ")")
        return " AND ".join(clauses)

    def matches(self, words):
        for forms, aliases in self.groups:
            if aliases:
                if not any(w in forms or w in aliases for w in words):
                    return False
            elif not any(w.startswith(forms[0]) for w in words):
                return False
        return True

    def translated_titles(self):
        if not self.ru:
            return []
        return [title for title, words in translated_index() if self.matches(words)]

    def grade(self, title: str) -> int:
        """Lower is better. Called for name hits only, before pagination."""
        original = terms(title)
        verified = terms(verified_names().get(title, "")) if self.ru else ()
        if self.words == original or self.words == verified:
            return 0
        for words in (original, verified):
            if len(words) == len(self.groups) and all(
                w in forms or w in aliases for w, (forms, aliases) in zip(words, self.groups)
            ):
                return 1
        if any(all(any(w in forms or w in aliases for w in words)
                   for forms, aliases in self.groups) for words in (original, verified)):
            return 2
        return 3
