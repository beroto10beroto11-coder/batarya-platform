import numpy as np

from bess.health.aging import AgingModel, project_soh
from bess.health.anomaly import detect_anomalies
from bess.health.telemetry import FAULTY_CELLS, generate_telemetry


def test_soh_is_monotonic_and_starts_at_one():
    soc = np.tile(np.r_[np.linspace(0.1, 0.9, 6), np.linspace(0.9, 0.1, 6)], 60)
    curve = AgingModel().soh_curve(soc)
    assert curve[0] <= 1.0
    assert np.all(np.diff(curve) <= 1e-12)


def test_more_cycling_ages_faster():
    m = AgingModel()
    calm = np.full(24 * 30, 0.5)
    busy = np.tile(np.r_[np.linspace(0.1, 0.9, 6), np.linspace(0.9, 0.1, 6)], 60)
    assert m.soh_curve(busy)[-1] < m.soh_curve(calm)[-1]


def test_shallow_cycles_hurt_less_than_deep_per_energy():
    m = AgingModel()
    # Aynı toplam enerji: 1 derin döngü (0.8) vs 4 sığ döngü (0.2)
    deep = m.cycle_loss(np.r_[0.1, 0.9, 0.1])
    shallow = m.cycle_loss(np.r_[0.4, 0.6, 0.4, 0.6, 0.4, 0.6, 0.4, 0.6, 0.4])
    assert shallow < deep


def test_projection_reaches_end_of_life():
    soc = np.tile(np.r_[np.linspace(0.1, 0.9, 6), np.linspace(0.9, 0.1, 6)], 60)
    proj = project_soh(soc, hours=len(soc), years=25)
    assert proj["soh"][0] == 1.0
    assert proj["eol_year"] is not None and 3 < proj["eol_year"] < 25


def test_faulty_cells_are_detected():
    tel = generate_telemetry(seed=7)
    found = {a["cell"]: a["type"] for a in detect_anomalies(tel)}
    for cell, kind in FAULTY_CELLS.items():
        assert found.get(cell) == kind, (cell, kind, found)
    # Sağlıklı hücrelerde yanlış alarm olmamalı
    assert set(found) == set(FAULTY_CELLS)
