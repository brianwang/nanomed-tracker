import base64
from math import dist, sqrt

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from nanomed import core
from nanomed.app import app


@pytest.fixture(scope='module')
def client():
    with TestClient(app) as http:
        yield http


def test_vision_workspace(client):
    page = client.get('/vision')
    assert page.status_code == 200 and '/static/navigation.js' in page.text
    assert client.get('/static/vision.js').status_code == 200
    for path in ('/', '/m1', '/navigation'):
        assert 'href="/vision"' in client.get(path).text
        assert f'href="{path}"' in page.text


def experiment(client, **changes):
    scene = dict(waypoints=[[53, 72]], obstacles=[], noise=0, delay=0, loss=0)
    response = client.post('/api/vision', json={**scene, **changes})
    assert response.status_code == 200, response.text[:200]
    return response.json()['runs'][0]


def test_delayed_feedback_from_recorded_pixels(client):
    run = experiment(client, delay=4, obstacles=[[32, 25, 8]])
    assert run['status'] == 'arrived' and run['visited'] == 1
    assert run['samples'][:5] == [[round(i/60, 6), 26, 72, 0, 0] for i in range(5)]
    assert run['samples'][5][1] > 26
    frames, samples = run['frames'], run['samples']
    assert len(frames) == len(samples) == run['detected']
    errors = []
    for i, (frame, row) in enumerate(zip(frames, samples)):
        image = cv2.imdecode(np.frombuffer(base64.b64decode(frame['png']), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        assert image.shape == (200, 320)
        y, x = np.where(image > 128)
        assert frame['center'] == pytest.approx([x.mean()/2, y.mean()/2])
        assert dist(frame['center'], row[1:3]) < .36
        if i < 4:
            assert frame['source'] is None and frame['drive'] == [0, 0]
        else:
            assert frame['source'] == i - 4
            errors.append(dist(frames[i-4]['center'], row[1:3]))
    assert run['feedback_rmse_mm'] == pytest.approx(sqrt(sum(e**2 for e in errors)/len(errors)), abs=2e-6)
    assert run['feedback_rmse_mm'] > run['detection_rmse_mm']
    assert dist(samples[-1][1:3], (53, 72)) <= 1 and samples[-1][3] <= 2


def test_seeded_loss_does_not_invent_observations(client):
    options = dict(seed=91, delay=2, noise=.15, loss=20)
    r = experiment(client, **options)
    assert r == experiment(client, **options)
    assert 0 < r['detected'] < len(r['frames'])
    for i, f in enumerate(r['frames']):
        if i >= 2 and r['frames'][i-2]['center'] is None:
            assert f['drive'] == [0, 0] and f['source'] is None
    assert experiment(client, **{**options, 'seed':92})['samples'] != r['samples']


def test_no_signal_even_at_goal_is_not_arrival(client):
    r = experiment(client, waypoints=[[26, 72]], loss=100, delay=3)
    assert r['status'] == 'lost' and r['visited'] == r['detected'] == 0
    assert r['feedback_rmse_mm'] is r['detection_rmse_mm'] is None
    assert all(s[1:4] == [26, 72, 0] for s in r['samples'])
    assert len(r['frames']) == 63


def test_false_detection_controls_motion_but_cannot_score_arrival(client, monkeypatch):
    # Simulate a misleading centroid at the goal; no true pose may leak into the drive.
    monkeypatch.setattr(core, 'detect', lambda image, settings: np.array([[106., 144.]]))
    r = experiment(client)
    assert r['status'] == 'false_stop' and r['visited'] == 0
    assert all(s[1:4] == [26, 72, 0] for s in r['samples'])
    assert r['detection_rmse_mm'] == 27


def test_stop_just_above_speed_limit_is_not_rounded_to_arrival(client):
    run = experiment(client, waypoints=[[26.5, 72]], drag=1, kp=61.5, ki=.5)
    assert run['declarations'] == [4]
    assert run['status'] == 'false_stop' and run['visited'] == 0
    assert 2 < run['samples'][4][3] < 2.0000005
    assert run['stop_passed'] == [False]


def test_two_stops_and_delayed_collision(client):
    scene = dict(waypoints=[[88, 25], [137, 71]], obstacles=[[56, 52, 12], [115, 46, 11], [85, 76, 8]], noise=.2)
    normal = experiment(client, **scene, delay=2, loss=5)
    assert normal['status'] == 'arrived' and normal['visited'] == 2
    for i, target in zip(normal['declarations'], scene['waypoints'], strict=True):
        assert dist(normal['samples'][i][1:3], target) <= 1
        assert normal['samples'][i][3] <= 2
    late = experiment(client, **scene, delay=30)
    assert late['status'] == 'collision' and late['visited'] == 0
    assert late['frames'][-1]['drive'] == [0, 0]
    assert late['feedback_rmse_mm'] > normal['feedback_rmse_mm']


def test_blocked_map_skips_camera(client):
    r = client.post('/api/vision', json={'waypoints': [[115, 70]], 'obstacles': [[70, 25, 25], [70, 75, 25]]})
    assert r.status_code == 200 and r.json() == {'blocked_leg': 1, 'route': [], 'runs': []}


@pytest.mark.parametrize('change', [dict(loss=-1), dict(loss=101), dict(delay=-1),
                                    dict(delay=31), dict(delay=2.5), dict(waypoints=[[0, 10]]),
                                    dict(obstacles=[[26, 72, 4]]), dict(noise='nan')])
def test_invalid_camera_settings(client, change):
    scene = dict(waypoints=[[85, 12]], obstacles=[])
    assert client.post('/api/vision', json={**scene, **change}).status_code == 422
