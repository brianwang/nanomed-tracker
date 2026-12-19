import csv
import json
import math

import pytest

from nanomed import acceptance


HEADER = ['track_id', 'frame', 'time_s', 'x_px', 'y_px', 'x_um', 'y_um',
          'gap_frames', 'step_px', 'speed_px_s', 'speed_um_s']


def write_tracks(path, rows, *, bom=True, header=HEADER):
    encoding = 'utf-8-sig' if bom else 'utf-8'
    with path.open('w', newline='', encoding=encoding) as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)
    return path


def row(track_id, frame, time_s, x_px, y_px):
    return [track_id, frame, time_s, x_px, y_px, '', '', '', '', '', '']


def assess(path, **changes):
    options = dict(
        start=(10, 10), target=(60, 10), origin=(100, 50), um_per_px=500,
        arrival_radius_mm=3, max_endpoint_error_mm=5,
        max_tracking_loss_pct=10, depart_mm=.5)
    options.update(changes)
    return acceptance.assess_track(path, **options)


def test_straight_line_with_bom_and_motion_start(tmp_path):
    # 500 um/px = 0.5 mm/px; origin (100, 50) px maps to (0, 0) mm.
    path = write_tracks(tmp_path / 'tracks.csv', [
        row(1, 0, 0.0, 120, 70),  # (10, 10) mm
        row(1, 1, 0.1, 120.4, 70),
        row(1, 2, 0.2, 130, 70),  # motion onset
        row(1, 4, 0.4, 150, 70),
        row(1, 6, 0.6, 220, 70),  # (60, 10) mm, arrival
        row(1, 10, 1.0, 220.2, 70),
    ])
    report = assess(path, max_tracking_loss_pct=50)
    assert report['passed'] is True and report['failures'] == []
    assert report['track_id'] == '1' and report['observations'] == 6
    assert report['frame_span_frames'] == 11 and report['missing_frames'] == 5
    assert math.isclose(report['tracking_loss_pct'], 500 / 11)
    assert report['onset_frame'] == 2
    assert report['arrival_frame'] == 6
    assert math.isclose(report['arrival_duration_s'], .4)
    assert report['endpoint_mm'] == [60.1, 10]
    assert math.isclose(report['endpoint_error_mm'], .1)
    assert math.isclose(report['max_lateral_deviation_mm'], 0)


def test_loss_gate_uses_observed_frame_span(tmp_path):
    path = write_tracks(tmp_path / 'tracks.csv', [
        row(1, 0, 0.0, 100, 70),
        row(1, 2, 0.2, 110, 70),
        row(1, 4, 0.4, 120, 70),
        row(1, 6, 0.6, 130, 70),
        row(1, 8, 0.8, 140, 70),
        row(1, 10, 1.0, 150, 70),
        row(1, 12, 1.2, 220, 70),
    ])
    report = assess(path, max_tracking_loss_pct=40, max_endpoint_error_mm=60)
    assert math.isclose(report['tracking_loss_pct'], 100 * 6 / 13)
    assert report['passed'] is False
    assert report['failures'] == ['tracking_loss_exceeds_limit']

    # Exactly at the loss limit passes this gate.
    path2 = write_tracks(tmp_path / 'tracks2.csv', [
        row(1, 0, 0.0, 120, 70),
        row(1, 1, 0.1, 130, 70),
        row(1, 3, 0.3, 220, 70),
    ])
    report2 = assess(path2, max_tracking_loss_pct=25)
    assert math.isclose(report2['tracking_loss_pct'], 25)
    assert report2['passed'] is True


def test_multiple_track_ids_fail_without_guessing(tmp_path):
    path = write_tracks(tmp_path / 'tracks.csv', [
        row(1, 0, 0.0, 100, 50),
        row(1, 1, 0.1, 150, 50),
        row(1, 2, 0.2, 220, 50),
        row(2, 0, 0.0, 100, 80),
        row(2, 1, 0.1, 150, 80),
        row(2, 2, 0.2, 220, 80),
    ])
    report = assess(path)
    assert report['passed'] is False
    assert report['failures'] == ['multiple_track_ids']
    assert report['track_ids'] == ['1', '2']
    assert report['track_id'] is None
    assert report['endpoint_mm'] is None


def test_endpoint_and_lateral_gates(tmp_path):
    # 1000 um/px = 1 mm/px.
    path = write_tracks(tmp_path / 'tracks.csv', [
        row(1, 0, 0.0, 100, 50),  # start (0, 0) mm
        row(1, 1, 0.1, 105, 52),  # (5, 2) mm -> 2 mm lateral
        row(1, 2, 0.2, 110, 50),  # (10, 0) mm; exact endpoint
    ])
    base = dict(start=(0, 0), target=(10, 0), origin=(100, 50),
                um_per_px=1000, max_tracking_loss_pct=10)
    report = assess(path, arrival_radius_mm=1, max_lateral_deviation_mm=1,
                    max_endpoint_error_mm=0, **base)
    assert report['endpoint_error_mm'] == 0
    assert report['max_lateral_deviation_mm'] == 2
    assert report['failures'] == ['lateral_deviation_exceeds_limit']

    path2 = write_tracks(tmp_path / 'tracks2.csv', [
        row(1, 0, 0.0, 100, 50),
        row(1, 1, 0.1, 104, 50),
        row(1, 2, 0.2, 113, 54),  # endpoint (13, 4) mm -> error 5 mm
    ])
    report2 = assess(path2, max_endpoint_error_mm=5, arrival_radius_mm=5,
                     **base)
    assert math.isclose(report2['endpoint_error_mm'], 5)
    assert report2['passed'] is True  # inclusive limits
    assert report2['arrival_frame'] == 2

    report3 = assess(path2, max_endpoint_error_mm=4.999,
                     arrival_radius_mm=5, **base)
    assert report3['passed'] is False
    assert report3['failures'] == ['endpoint_error_exceeds_limit']

    report4 = assess(path2, max_endpoint_error_mm=5, arrival_radius_mm=1,
                     **base)
    assert report4['passed'] is False
    assert report4['failures'] == ['target_not_reached']


def test_no_onset_and_insufficient_observations(tmp_path):
    still = write_tracks(tmp_path / 'still.csv', [
        row(1, 0, 0.0, 120, 70),
        row(1, 1, 0.1, 120.2, 70),
    ])
    report = assess(still, max_endpoint_error_mm=60)
    assert report['passed'] is False
    assert report['onset_frame'] is None
    assert report['arrival_frame'] is None
    assert report['arrival_duration_s'] is None
    assert report['failures'] == ['motion_onset_not_detected',
                                  'target_not_reached']

    one = write_tracks(tmp_path / 'one.csv', [row(1, 0, 0.0, 120, 70)])
    report = assess(one)
    assert report['passed'] is False
    assert report['failures'] == ['insufficient_observations']


@pytest.mark.parametrize('rows,message', [
    ([], 'no data rows'),
    ([row(1, 0, 0.0, 100, float('nan'))], 'finite'),
    ([row(1, 0, 'x', 100, 50)], 'finite'),
    ([row(1, 0, 0.0, 100, 50), row(1, 0, 0.1, 101, 50)], 'duplicate'),
    ([row(1, 0, 0.2, 100, 50), row(1, 1, 0.1, 101, 50)], 'increase'),
])
def test_malformed_tracks_raise(tmp_path, rows, message):
    path = write_tracks(tmp_path / 'bad.csv', rows)
    with pytest.raises(ValueError, match=message):
        assess(path)


def test_missing_columns_and_invalid_settings(tmp_path):
    path = write_tracks(tmp_path / 'bad.csv', [[1, 0, 0.0, 100, 50]],
                        header=['track_id', 'frame', 'time_s', 'x_px'])
    with pytest.raises(ValueError, match='missing columns'):
        assess(path)

    good = write_tracks(tmp_path / 'good.csv', [
        row(1, 0, 0.0, 120, 70),
        row(1, 1, 0.1, 220, 70),
    ])
    for changes in ({'um_per_px': 0}, {'um_per_px': float('inf')},
                    {'origin': (float('nan'), 0)}, {'target': (10, 10)},
                    {'arrival_radius_mm': 0},
                    {'max_tracking_loss_pct': -1}):
        with pytest.raises(ValueError):
            assess(good, **changes)


def test_cli_exit_codes_and_json(tmp_path, capsys):
    path = write_tracks(tmp_path / 'tracks.csv', [
        row(1, 0, 0.0, 120, 70),
        row(1, 1, 0.1, 125, 70),
        row(1, 3, 0.3, 220, 70),
        row(1, 4, 0.4, 220, 70),
    ])
    base = [str(path), '--start', '10', '10', '--target', '60', '10',
            '--origin', '100', '50', '--um-per-px', '500',
            '--arrival-mm', '3', '--max-endpoint-mm', '5',
            '--max-loss-pct', '20']
    assert acceptance.main(base) == 0
    report = json.loads(capsys.readouterr().out)
    assert report['passed'] is True

    assert acceptance.main(base + ['--max-endpoint-mm', '-1']) == 2
    assert 'error' in capsys.readouterr().err.lower()

    assert acceptance.main(base + ['--max-loss-pct', '0']) == 1
    report = json.loads(capsys.readouterr().out)
    assert report['passed'] is False
    assert 'tracking_loss_exceeds_limit' in report['failures']
