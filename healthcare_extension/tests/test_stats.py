import math

import pytest

from securefl_agent import stats


def test_mean_sd_hand_computed():
    values = [2.0, 4.0, 4.0, 4.0, 5.0, 5.0, 7.0, 9.0]
    assert stats.mean(values) == 5.0
    assert stats.sd(values) == pytest.approx(math.sqrt(32 / 7))
    assert stats.sd([1.0]) is None


def test_t_interval_hand_computed():
    low, high = stats.t_interval([1.0, 2.0, 3.0])
    half = 4.302652729749 * 1.0 / math.sqrt(3)
    assert (low, high) == pytest.approx((2 - half, 2 + half))


def test_exact_sign_flip_all_positive():
    # all 2^n patterns: only the identity and its full negation reach |mean| -> 2/2^n
    assert stats.exact_sign_flip_p([1.0, 2.0, 3.0, 4.0]) == pytest.approx(2 / 16)
    assert stats.exact_sign_flip_p([1.0] * 10) == pytest.approx(2 / 1024)


def test_exact_sign_flip_hand_enumerated():
    # diffs (1, -2): patterns give means 0.5*(±1 ±2): |-0.5|, |1.5|, |-1.5|, |0.5| ; observed 0.5
    assert stats.exact_sign_flip_p([1.0, -2.0]) == 1.0
    # diffs (3, 1): |means| = 2, 1, 1, 2 ; observed 2 -> 2/4
    assert stats.exact_sign_flip_p([3.0, 1.0]) == 0.5


def test_exact_sign_flip_limits():
    assert stats.exact_sign_flip_p([1.0] * 17) is None
    with pytest.raises(ValueError):
        stats.exact_sign_flip_p([1.0, float("nan")])


def test_holm_matches_definition():
    p = [0.01, 0.04, 0.03, 0.2]
    # sorted: 0.01*4=0.04, 0.03*3=0.09, 0.04*2=0.08->max 0.09, 0.2*1=0.2
    assert stats.holm(p) == pytest.approx([0.04, 0.09, 0.09, 0.2])
    assert stats.holm([0.5, 0.6]) == [1.0, 1.0]


def test_cohens_dz_and_paired_summary():
    diffs = [1.0, 2.0, 3.0]
    assert stats.cohens_dz(diffs) == pytest.approx(2.0)
    assert stats.cohens_dz([1.0, 1.0]) is None
    s = stats.paired_summary(diffs)
    assert s["n"] == 3 and s["n_positive"] == 3 and s["mean_diff_pp"] == 2.0
    assert s["p_exact_signflip"] == pytest.approx(0.25)
