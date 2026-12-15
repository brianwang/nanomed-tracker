import math

import pytest
from fastapi.testclient import TestClient

from nanomed.app import app


@pytest.fixture(scope='module')
def client():
    with TestClient(app) as http:
        yield http


def test_workbench(client):
    assert 'href="/m1"' in client.get('/').text
    page = client.get('/m1')
    assert page.status_code == 200 and '/static/m1.js' in page.text
    for asset in ('m1.js', 'm1.css', 'model.js', 'three/three.module.min.js', 'three/three.core.min.js'):
        assert client.get('/static/' + asset).status_code == 200


@pytest.mark.parametrize('x,y,diameter,limit', [(132, 25, 10, 30), (152, 8, 16, 10), (3, 97, 6, 60), (26, 72, 10, 20)])
def test_run(client, x, y, diameter, limit):
    payload = dict(x=x, y=y, diameter=diameter, limit=limit)
    response = client.post('/api/m1', json=payload)
    assert response.status_code == 200
    rows = response.json()['samples']
    assert rows == client.post('/api/m1', json=payload).json()['samples']
    assert rows[0][:4] == [0, 26, 72, 0]
    assert (len(rows) == 1) == ((x, y) == (26, 72))
    for i, (t, px, py, speed, error) in enumerate(rows):
        assert t == pytest.approx(i / 60, abs=1e-6)
        assert 0 <= speed <= limit
        assert diameter / 2 <= px <= 160 - diameter / 2
        assert diameter / 2 <= py <= 100 - diameter / 2
        assert error == pytest.approx(math.hypot(x - px, y - py), abs=2e-6)
        if i:
            prev = rows[i - 1]
            assert error <= prev[4]
            assert math.hypot(px - prev[1], py - prev[2]) * 60 == pytest.approx(speed, abs=0.0002)
    assert rows[-1][4] <= 0.05 and rows[-1][3] <= 0.1


@pytest.mark.parametrize('invalid', [dict(x=4), dict(y=96), dict(x='NaN'), dict(limit=0),
                                    dict(limit=61), dict(diameter=17), dict(y=94, diameter=16)])
def test_invalid_experiment(client, invalid):
    payload = dict(x=100, y=50, diameter=10, limit=30)
    response = client.post('/api/m1', json={**payload, **invalid})
    assert response.status_code == 422
