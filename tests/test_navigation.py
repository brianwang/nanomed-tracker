from math import dist, sqrt

import pytest
from fastapi.testclient import TestClient

from nanomed.app import app


@pytest.fixture(scope='module')
def client():
    with TestClient(app) as http:
        yield http


def test_workbench(client):
    page = client.get('/navigation')
    assert page.status_code == 200
    for path in ('/', '/m1'):
        assert 'href="/navigation"' in client.get(path).text
        assert f'href="{path}"' in page.text
    for path in ('/static/navigation.css', '/static/navigation.js'):
        assert path in page.text and client.get(path).status_code == 200


def experiment(client, **changes):
    scene = dict(waypoints=[[130, 72]], obstacles=[], noise=0, seed=42)
    response = client.post('/api/navigation', json={**scene, **changes})
    assert response.status_code == 200, response.text[:200]
    return response.json()


def test_detour_and_order(client):
    goals = [[128.5, 72], [110, 18]]
    result = experiment(client, obstacles=[[80, 72, 12]], waypoints=goals)
    route = result['route']
    assert route[0] == [26, 72] and route[-1] == goals[-1]
    assert route.index(goals[0]) > 1
    for a, b in zip(route, route[1:]):
        for i in range(101):
            x, y = (u + (v - u) * i / 100 for u, v in zip(a, b))
            assert 5 <= x <= 155 and 5 <= y <= 95
            assert dist((x, y), (80, 72)) > 17
    for run in result['runs']:
        assert run['status'] == 'arrived' and run['visited'] == 2
        samples = run['samples']
        assert samples[0][:4] == [0, 26, 72, 0]
        assert any(dist(s[1:3], goals[0]) <= 1 for s in samples)
        assert dist(samples[-1][1:3], goals[1]) <= 1 and samples[-1][3] <= 2
        for i, (t, x, y, speed, error) in enumerate(samples):
            assert t == pytest.approx(i / 60, abs=1e-6)
            assert 0 <= speed <= 30 and dist((x, y), (80, 72)) > 17
            if i:
                assert dist((x, y), samples[i-1][1:3]) * 60 == pytest.approx(speed, abs=.0002)
        assert run['time_s'] == samples[-1][0]
        assert run['rmse_mm'] == pytest.approx(sqrt(sum(s[4]**2 for s in samples) / len(samples)), abs=2e-6)


def test_off_grid_stop_allows_retracing_clear_route(client):
    scene = dict(obstacles=[[79.5, 22.5, 12]], waypoints=[[81.5, 5], [26, 72]])
    result = experiment(client, **scene)
    assert result['blocked_leg'] is None
    assert [81.5, 5] in result['route'] and result['route'][-1] == [26, 72]


def test_reuse_each_reported_seed_at_upper_bound(client):
    runs = experiment(client, seed=999999, noise=.2)['runs']
    assert len({r['seed'] for r in runs}) == 3
    for run in runs[::2]:
        replay = experiment(client, seed=run['seed'], noise=.2)
        assert replay['runs'][0] == run


def test_narrow_passage_depends_on_footprint(client):
    wall = [[80, 15, 15], [80, 41, 15], [80, 82, 15], [80, 95, 5]]
    # A single 11 mm gap. The second leg crosses the wall.
    opts = dict(obstacles=wall, waypoints=[[35, 72], [130, 72]])
    assert experiment(client, diameter=6, **opts)['route']
    blocked = experiment(client, diameter=16, **opts)
    assert blocked['blocked_leg'] == 2 and blocked['runs'] == [] and blocked['route'] == []


def test_overflowing_number_returns_validation_error(client):
    response = client.post('/api/navigation', headers={'Content-Type': 'application/json'},
                           content='{"waypoints":[[20,20]],"obstacles":[],"noise":1e400}')
    assert response.status_code == 422


def test_matched_seeds_and_metrics(client):
    result = experiment(client, noise=.25, ki=0, kd=0)
    assert result == experiment(client, noise=.25, ki=0, kd=0)
    runs = result['runs']
    assert len(runs) == 6
    for seed in range(42, 45):
        pair = {r['controller']: r for r in runs if r['seed'] == seed}
        assert pair['P']['samples'] == pair['PID']['samples']
        for row in pair['P']['samples']:
            assert row[4] == pytest.approx(dist(row[1:3], (min(130, max(26, row[1])), 72)), abs=2e-6)
    assert runs[0]['samples'] != runs[2]['samples']
    baseline = experiment(client)['runs']
    assert baseline[0]['samples'] != baseline[1]['samples']
    assert baseline[0]['samples'] != experiment(client, drag=10)['runs'][0]['samples']


def test_repeated_stationary_goals(client):
    for r in experiment(client, waypoints=[[26, 72], [26, 72]])['runs']:
        assert r['status'] == 'arrived' and r['visited'] == 2
        assert r['samples'] == [[0, 26, 72, 0, 0]]


def test_collision_terminates_trial(client):
    result = experiment(client, waypoints=[[150, 72]], limit=60, drag=1, kp=100)
    run = result['runs'][0]
    assert run['controller'] == 'P' and run['status'] == 'collision' and not run['visited']
    assert run['samples'][-2][1] <= 155 < run['samples'][-1][1]


def test_swept_contact_between_clear_endpoints():
    from nanomed.navigation import Scene, clear
    scene = Scene(waypoints=[[130, 72]], obstacles=[[80, 50, 5]])
    a, b = (79.5, 60), (80.5, 60)
    assert clear(a, a, scene) and clear(b, b, scene)
    assert not clear(a, b, scene)


def test_timeout_does_not_count_unvisited_goals(client):
    result = experiment(client, limit=10, waypoints=[[150, 72], [10, 72]] * 3)
    for r in result['runs']:
        assert r['status'] == 'timeout' and r['time_s'] == 60 and r['visited'] < 6


@pytest.mark.parametrize('change', [
    dict(waypoints=[]), dict(waypoints=[[2, 40]]), dict(waypoints=[[6, 40]], diameter=16),
    dict(waypoints=[[30, 25]] * 9), dict(waypoints=[[90, 50]], obstacles=[[80, 50, 6]]),
    dict(obstacles=[[26, 72, 3]]), dict(obstacles=[[80, 0, 9]]), dict(obstacles=[[20, 20, -1]]),
    dict(obstacles=[[80, 30, 5]] * 17), dict(drag=-1), dict(noise='NaN'), dict(seed=2.5),
    dict(kp=0), dict(diameter=17), dict(limit=61), dict(ki=-1), dict(kd=1000),
])
def test_invalid_scene(client, change):
    scene = dict(waypoints=[[120, 50]], obstacles=[])
    assert client.post('/api/navigation', json={**scene, **change}).status_code == 422
