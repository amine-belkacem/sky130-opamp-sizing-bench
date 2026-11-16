"""Seeds drawn from a master seed."""

import pytest

from opamp_bench.seeds import draw_seeds


def test_same_master_gives_same_seeds():
    a, b = draw_seeds(2026, 50), draw_seeds(2026, 50)
    assert a == b, f"ECHEC reproductibilite: obtenu={b[:3]}..., attendu={a[:3]}..."


def test_seeds_are_distinct_positive_c_ints():
    s = draw_seeds(1, 2000)
    assert len(set(s)) == 2000, f"ECHEC doublons: obtenu {len(set(s))} graines distinctes, attendu 2000"
    assert min(s) >= 1 and max(s) <= 2**31 - 1, f"ECHEC bornes: obtenu [{min(s)}, {max(s)}]"


def test_other_master_gives_other_seeds():
    assert draw_seeds(1, 10) != draw_seeds(2, 10), "ECHEC: deux graines maitres donnent la meme suite"


def test_zero_seeds_is_rejected():
    with pytest.raises(ValueError):
        draw_seeds(1, 0)
