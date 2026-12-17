"""Offline acceptance checks for real single-ball tabletop recordings.

Reads a tracker-exported tracks.csv and a bench calibration. It never opens a
camera, sends hardware commands or verifies magnetic coupling and rim contact.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

REQUIRED_COLUMNS = {'track_id', 'frame', 'time_s', 'x_px', 'y_px'}


def _number(value, label):
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f'{label} must be finite') from None
    if not math.isfinite(number):
        raise ValueError(f'{label} must be finite')
    return number


def _pair(value, label):
    if len(value) != 2:
        raise ValueError(f'{label} must have two coordinates')
    return _number(value[0], f'{label}[0]'), _number(value[1], f'{label}[1]')


def _round(value):
    return None if value is None else round(float(value), 9)


def _read_groups(path):
    with Path(path).open(newline='', encoding='utf-8-sig') as handle:
        reader = csv.DictReader(handle)
        columns = set(reader.fieldnames or [])
        missing = sorted(REQUIRED_COLUMNS - columns)
        if missing:
            raise ValueError(f"missing columns: {', '.join(missing)}")
        groups = defaultdict(list)
        seen = set()
        total = 0
        for line, raw in enumerate(reader, 2):
            total += 1
            track_id = (raw.get('track_id') or '').strip()
            if not track_id:
                raise ValueError(f'line {line}: track_id is empty')
            try:
                frame = int(raw['frame'])
            except (TypeError, ValueError):
                raise ValueError(f'line {line}: frame must be an integer') from None
            if frame < 0:
                raise ValueError(f'line {line}: frame must be non-negative')
            if (track_id, frame) in seen:
                raise ValueError(f'line {line}: duplicate frame {frame} for track {track_id}')
            seen.add((track_id, frame))
            time_s = _number(raw.get('time_s'), f'line {line}: time_s')
            x_px = _number(raw.get('x_px'), f'line {line}: x_px')
            y_px = _number(raw.get('y_px'), f'line {line}: y_px')
            groups[track_id].append((frame, time_s, x_px, y_px))
        if not total:
            raise ValueError('no data rows')
    for track_id, rows in groups.items():
        rows.sort(key=lambda item: item[0])
        for before, after in zip(rows, rows[1:]):
            if after[1] <= before[1]:
                raise ValueError(
                    f'track {track_id}: time_s values must increase with frame')
    return groups, total


def assess_track(path, *, start, target, origin, um_per_px, arrival_radius_mm,
                 max_endpoint_error_mm, max_tracking_loss_pct,
                 depart_mm=0.5, max_lateral_deviation_mm=None):
    """Assess one single-track tracks.csv file; raise ValueError on bad input."""
    start = _pair(start, 'start')
    target = _pair(target, 'target')
    origin = _pair(origin, 'origin')
    um_per_px = _number(um_per_px, 'um_per_px')
    arrival_radius_mm = _number(arrival_radius_mm, 'arrival_radius_mm')
    max_endpoint_error_mm = _number(max_endpoint_error_mm, 'max_endpoint_error_mm')
    max_tracking_loss_pct = _number(max_tracking_loss_pct, 'max_tracking_loss_pct')
    depart_mm = _number(depart_mm, 'depart_mm')
    if max_lateral_deviation_mm is not None:
        max_lateral_deviation_mm = _number(max_lateral_deviation_mm,
                                           'max_lateral_deviation_mm')
        if max_lateral_deviation_mm < 0:
            raise ValueError('max_lateral_deviation_mm must be non-negative')
    if um_per_px <= 0:
        raise ValueError('um_per_px must be positive')
    if arrival_radius_mm <= 0:
        raise ValueError('arrival_radius_mm must be positive')
    if max_endpoint_error_mm < 0:
        raise ValueError('max_endpoint_error_mm must be non-negative')
    if not 0 <= max_tracking_loss_pct <= 100:
        raise ValueError('max_tracking_loss_pct must be between 0 and 100')
    if depart_mm < 0:
        raise ValueError('depart_mm must be non-negative')
    if math.isclose(start[0], target[0]) and math.isclose(start[1], target[1]):
        raise ValueError('start and target must differ')

    groups, total = _read_groups(path)
    report = {
        'source': str(path),
        'calibration': {'origin_px': list(origin), 'um_per_px': um_per_px},
        'start_mm': list(start),
        'target_mm': list(target),
        'criteria': {
            'arrival_radius_mm': arrival_radius_mm,
            'max_endpoint_error_mm': max_endpoint_error_mm,
            'max_tracking_loss_pct': max_tracking_loss_pct,
            'depart_mm': depart_mm,
            'max_lateral_deviation_mm': max_lateral_deviation_mm,
        },
        'track_ids': sorted(groups),
        'track_id': None,
        'observations': total,
        'frame_span_frames': None,
        'missing_frames': None,
        'tracking_loss_pct': None,
        'onset_frame': None,
        'arrival_frame': None,
        'arrival_duration_s': None,
        'endpoint_mm': None,
        'endpoint_error_mm': None,
        'max_lateral_deviation_mm': None,
        'passed': False,
        'failures': [],
    }
    failures = report['failures']
    if len(groups) > 1:
        failures.append('multiple_track_ids')
        return report

    track_id, rows = next(iter(groups.items()))
    report['track_id'] = track_id
    first_frame, last_frame = rows[0][0], rows[-1][0]
    span = last_frame - first_frame + 1
    missing = span - len(rows)
    loss_pct = 100.0 * missing / span
    report['frame_span_frames'] = span
    report['missing_frames'] = missing
    report['tracking_loss_pct'] = _round(loss_pct)

    scale = um_per_px / 1000.0
    points = [((x - origin[0]) * scale, (y - origin[1]) * scale)
              for _, _, x, y in rows]
    endpoint = points[-1]
    endpoint_error = math.hypot(endpoint[0] - target[0], endpoint[1] - target[1])
    report['endpoint_mm'] = [_round(endpoint[0]), _round(endpoint[1])]
    report['endpoint_error_mm'] = _round(endpoint_error)

    if len(rows) < 2:
        failures.append('insufficient_observations')
        return report

    onset = next((i for i, point in enumerate(points)
                  if math.hypot(point[0] - start[0], point[1] - start[1])
                  > depart_mm), None)
    if onset is None:
        failures.append('motion_onset_not_detected')
        failures.append('target_not_reached')
    else:
        report['onset_frame'] = rows[onset][0]
        arrival = next((i for i in range(onset, len(rows))
                        if math.hypot(points[i][0] - target[0],
                                      points[i][1] - target[1])
                        <= arrival_radius_mm), None)
        if arrival is None:
            failures.append('target_not_reached')
        else:
            report['arrival_frame'] = rows[arrival][0]
            report['arrival_duration_s'] = _round(rows[arrival][1] - rows[onset][1])
        dx, dy = target[0] - start[0], target[1] - start[1]
        length = math.hypot(dx, dy)
        lateral = max(abs((x - start[0]) * dy - (y - start[1]) * dx) / length
                      for x, y in points[onset:])
        report['max_lateral_deviation_mm'] = _round(lateral)
        if (max_lateral_deviation_mm is not None
                and lateral > max_lateral_deviation_mm):
            failures.append('lateral_deviation_exceeds_limit')

    if endpoint_error > max_endpoint_error_mm:
        failures.append('endpoint_error_exceeds_limit')
    if loss_pct > max_tracking_loss_pct:
        failures.append('tracking_loss_exceeds_limit')
    report['passed'] = not failures
    return report


def build_parser():
    parser = argparse.ArgumentParser(
        description='Offline acceptance check for one real tabletop tracks.csv.')
    parser.add_argument('tracks', help='tracker-exported tracks.csv')
    parser.add_argument('--start', nargs=2, type=float, required=True,
                        metavar=('X_MM', 'Y_MM'))
    parser.add_argument('--target', nargs=2, type=float, required=True,
                        metavar=('X_MM', 'Y_MM'))
    parser.add_argument('--origin', nargs=2, type=float, required=True,
                        metavar=('U0_PX', 'V0_PX'))
    parser.add_argument('--um-per-px', type=float, required=True)
    parser.add_argument('--arrival-mm', type=float, required=True,
                        help='target radius used to find arrival time')
    parser.add_argument('--max-endpoint-mm', type=float, required=True)
    parser.add_argument('--max-loss-pct', type=float, required=True)
    parser.add_argument('--depart-mm', type=float, default=0.5,
                        help='distance from start that defines motion onset')
    parser.add_argument('--max-lateral-mm', type=float, default=None,
                        help='optional gate on maximum lateral deviation')
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        report = assess_track(
            args.tracks, start=args.start, target=args.target,
            origin=args.origin, um_per_px=args.um_per_px,
            arrival_radius_mm=args.arrival_mm,
            max_endpoint_error_mm=args.max_endpoint_mm,
            max_tracking_loss_pct=args.max_loss_pct,
            depart_mm=args.depart_mm,
            max_lateral_deviation_mm=args.max_lateral_mm)
    except (ValueError, OSError) as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
