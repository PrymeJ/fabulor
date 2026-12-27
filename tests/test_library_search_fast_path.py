"""The plain-query fast path in _diacritic_aware_find/_startswith must give exactly the answer
of the per-character rule (_diacritic_char_matches) it shortcuts. Checked on random strings
built from plain letters, accented letters and multi-character folds (ligatures)."""
import random

from fabulor.ui.library import (
    _diacritic_aware_find, _diacritic_aware_startswith, _diacritic_char_matches,
)

ALPHABET = list("aeiosnkcz ") + list("áéöšžčė") + ["ﬁ", "½", "ß", "\uffff"]


def _slow_find(query, field):
    if not query:
        return True
    if len(query) > len(field):
        return False
    return any(all(_diacritic_char_matches(query[i], field[s + i]) for i in range(len(query)))
               for s in range(len(field) - len(query) + 1))


def _slow_startswith(query, field):
    if len(query) > len(field):
        return False
    return all(_diacritic_char_matches(query[i], field[i]) for i in range(len(query)))


def test_fast_path_matches_the_per_character_rule():
    rng = random.Random(1224)
    for _ in range(20000):
        field = "".join(rng.choice(ALPHABET) for _ in range(rng.randint(0, 12)))
        if field and rng.random() < 0.5:
            a = rng.randint(0, len(field))
            query = field[a:a + rng.randint(0, 4)]
            # swap some characters for a plain or accented look-alike
            query = "".join(rng.choice([c, c, "s", "š", "o", "ö", "f"]) for c in query)
        else:
            query = "".join(rng.choice(ALPHABET) for _ in range(rng.randint(0, 3)))
        assert _diacritic_aware_find(query, field) == _slow_find(query, field), (query, field)
        assert _diacritic_aware_startswith(query, field) == _slow_startswith(query, field), \
            (query, field)


def test_known_cases():
    assert _diacritic_aware_find("s", "šibenik")          # plain finds accented
    assert not _diacritic_aware_find("š", "sibenik")      # accented finds only itself
    assert _diacritic_aware_find("kristof", "ágota kristóf")
    assert not _diacritic_aware_find("f", "ﬁ")            # a ligature folds to two letters
