from scripts.classify import (
    BE_EXPENSIVE,
    BE_HIGH_UV_HIGH_CPUV,
    BE_INSUFFICIENT,
    BE_LOW_CPUV_HIGH_UV,
    BE_LOW_CPUV_WEAK_UV,
    CONCL_BE_WIN_FE_FIX,
    CONCL_DOUBLE_WIN,
    CONCL_FE_WIN_BE_FIX,
    CONCL_HIGH_RISK,
    CONCL_VOLUME_COST_FIX,
    FE_BORDER_HIGH_CTR,
    FE_EXPENSIVE,
    FE_HIGH_CTR_HIGH_CPC,
    FE_INSUFFICIENT,
    FE_LOW_CPC_HIGH_CTR,
    FE_LOW_CPC_WEAK_CTR,
    Thresholds,
    combine,
    diagnose_row,
    score_backend,
    score_frontend,
)


THRESHOLDS = Thresholds(
    ctr=0.06,
    cpc=1.30,
    jd_uv_t7=0.05,
    jd_cpuv_t7=12.0,
    tm_uv_t7=0.05,
    tm_cpuv_t7=12.0,
)


def test_score_frontend_double_win():
    assert score_frontend(ctr=0.09, cpc=1.10, ctr_threshold=0.06, cpc_threshold=1.30) == FE_LOW_CPC_HIGH_CTR


def test_score_frontend_border_high_ctr():
    # cpc within ±10% of threshold and ctr high
    assert score_frontend(ctr=0.09, cpc=1.35, ctr_threshold=0.06, cpc_threshold=1.30) == FE_BORDER_HIGH_CTR


def test_score_frontend_expensive():
    assert score_frontend(ctr=0.03, cpc=1.80, ctr_threshold=0.06, cpc_threshold=1.30) == FE_EXPENSIVE


def test_score_frontend_low_cpc_weak_ctr():
    assert score_frontend(ctr=0.03, cpc=1.00, ctr_threshold=0.06, cpc_threshold=1.30) == FE_LOW_CPC_WEAK_CTR


def test_score_frontend_high_ctr_high_cpc():
    assert score_frontend(ctr=0.09, cpc=1.60, ctr_threshold=0.06, cpc_threshold=1.30) == FE_HIGH_CTR_HIGH_CPC


def test_score_frontend_insufficient_missing_ctr():
    assert score_frontend(ctr=None, cpc=1.0, ctr_threshold=0.06, cpc_threshold=1.30) == FE_INSUFFICIENT


def test_score_backend_double_win():
    assert score_backend(uv_t7=0.08, cpuv_t7=8.0, uv_threshold=0.05, cpuv_threshold=12.0) == BE_LOW_CPUV_HIGH_UV


def test_score_backend_high_uv_high_cpuv():
    assert score_backend(uv_t7=0.08, cpuv_t7=18.0, uv_threshold=0.05, cpuv_threshold=12.0) == BE_HIGH_UV_HIGH_CPUV


def test_score_backend_low_cpuv_weak_uv():
    assert score_backend(uv_t7=0.02, cpuv_t7=8.0, uv_threshold=0.05, cpuv_threshold=12.0) == BE_LOW_CPUV_WEAK_UV


def test_score_backend_expensive():
    assert score_backend(uv_t7=0.02, cpuv_t7=18.0, uv_threshold=0.05, cpuv_threshold=12.0) == BE_EXPENSIVE


def test_score_backend_zero_uv_is_low_not_missing():
    # explicit zero with CPUV present should NOT be 样本不足
    result = score_backend(uv_t7=0.0, cpuv_t7=18.0, uv_threshold=0.05, cpuv_threshold=12.0)
    assert result == BE_EXPENSIVE


def test_score_backend_missing_threshold():
    assert score_backend(uv_t7=0.08, cpuv_t7=8.0, uv_threshold=None, cpuv_threshold=12.0) == BE_INSUFFICIENT


def test_combine_double_win():
    concl, top, desc = combine(FE_LOW_CPC_HIGH_CTR, BE_LOW_CPUV_HIGH_UV)
    assert concl == CONCL_DOUBLE_WIN
    assert "参考样本" in desc


def test_combine_fe_win_be_fix():
    concl, _, _ = combine(FE_LOW_CPC_HIGH_CTR, BE_HIGH_UV_HIGH_CPUV)
    assert concl == CONCL_FE_WIN_BE_FIX


def test_combine_be_win_fe_fix():
    concl, _, _ = combine(FE_EXPENSIVE, BE_LOW_CPUV_HIGH_UV)
    assert concl == CONCL_BE_WIN_FE_FIX


def test_combine_volume_cost_fix():
    concl, _, _ = combine(FE_BORDER_HIGH_CTR, BE_HIGH_UV_HIGH_CPUV)
    assert concl == CONCL_VOLUME_COST_FIX


def test_combine_high_risk():
    concl, _, _ = combine(FE_EXPENSIVE, BE_EXPENSIVE)
    assert concl == CONCL_HIGH_RISK


def test_diagnose_row_end_to_end():
    row = {
        "ctr": 0.09, "cpc": 1.10,
        "jd_uv_t7": 0.08, "jd_cpuv_t7": 8.0,
        "tm_uv_t7": None, "tm_cpuv_t7": None,
    }
    diag = diagnose_row(row, THRESHOLDS, "jd")
    assert diag.conclusion == CONCL_DOUBLE_WIN
    assert diag.platform == "JD"


def test_diagnose_row_invalid_platform():
    row = {"ctr": 0.09, "cpc": 1.10, "jd_uv_t7": 0.08, "jd_cpuv_t7": 8.0}
    raised = False
    try:
        diagnose_row(row, THRESHOLDS, "xyz")
    except ValueError:
        raised = True
    assert raised, "expected ValueError for invalid platform"
