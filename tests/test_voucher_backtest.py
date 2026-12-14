import numpy as np

from gaworld.research.voucher_backtest import paired


def test_discount_expiry_and_paired_payment_identity():
    spending = np.full((5, 2), 1000, dtype=np.int64)
    sample = spending, np.zeros((5, 2)), np.array([0.1, 0.9]), np.array([0, 1])
    config = {
        "face_cents": 5000,
        "shift_lag_days": 1,
        "shift_fraction": 0.15,
        "reference": {"claims": 1, "awards": 2},
    }
    daily, control, policy, redeemed = paired(sample, config, 1, 1, 1, 0.25)
    assert 0 < redeemed[0] < config["face_cents"] and redeemed[1] == 0
    assert daily[1:, 2].sum() == 0
    assert daily[0, 4] == daily[1, 5] > 0
    assert np.array_equal(daily[:, 1], daily[:, 2] + daily[:, 3])
    assert (policy - control).tolist() == [round(0.25 * redeemed[0]), 0]
    zero = paired(sample, config, 0, 1, 1, 0.25)
    np.testing.assert_array_equal(zero[1], zero[2])
    assert zero[3].sum() == 0
