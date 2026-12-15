"""Bounded, seeded tabletop navigation experiments. Units are mm and s."""
from heapq import heappop, heappush
from math import dist, floor, sqrt
from random import Random

from pydantic import BaseModel, ConfigDict, Field, StrictFloat

from .simulation import HEIGHT, HZ, START, WIDTH


class Scene(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    waypoints: list[tuple[StrictFloat, StrictFloat]] = Field(min_length=1, max_length=8)
    obstacles: list[tuple[StrictFloat, StrictFloat, StrictFloat]] = Field(max_length=16)
    diameter: StrictFloat = Field(10, ge=6, le=16)
    limit: StrictFloat = Field(30, ge=10, le=60)
    drag: StrictFloat = Field(5, ge=1, le=12)
    noise: StrictFloat = Field(.2, ge=0, le=2)
    seed: int = Field(42, strict=True, ge=0, le=999999)
    kp: StrictFloat = Field(28, ge=1, le=100)
    ki: StrictFloat = Field(2, ge=0, le=20)
    kd: StrictFloat = Field(5, ge=0, le=20)


def segment_distance(point, a, b):
    x, y = point[0] - a[0], point[1] - a[1]
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx*dx + dy*dy
    t = max(0, min(1, (x*dx + y*dy) / length2)) if length2 else 0
    return dist((x, y), (t*dx, t*dy))


def clear(a, b, scene, margin=0):
    # The usable rectangle is convex and a was checked at the previous step.
    radius = scene.diameter / 2
    if not (radius <= b[0] <= WIDTH-radius and radius <= b[1] <= HEIGHT-radius):
        return False
    return all(segment_distance(c, a, b) > c[2] + radius + margin for c in scene.obstacles)


def plan_leg(start, goal, scene, margin):
    """A* on a 2 mm lattice with exact endpoints and line-of-sight simplification."""
    if not clear(start, start, scene, margin) or not clear(goal, goal, scene, margin):
        return None
    if clear(start, goal, scene, margin):
        return [goal]
    queue = [(dist(start, goal), 0, start)]
    costs, parent = {start: 0}, {}
    while queue:
        _, cost, point = heappop(queue)
        if cost > costs[point]:
            continue
        if point == goal:
            path = [goal]
            while path[-1] != start:
                path.append(parent[path[-1]])
            result = []
            while len(path) > 1:
                origin = path.pop()
                i = next(i for i, p in enumerate(path) if clear(origin, p, scene, margin))
                result.append(path[i])
                del path[i+1:]
            return result
        x, y = (floor(v/2)*2 for v in point)
        # An off-grid departure must reach every lattice point that could enter it.
        offsets = (-2, 0, 2, 4) if point == start else (-2, 0, 2)
        neighbors = [(x+i, y+j) for i in offsets for j in offsets
                     if point != start or dist(point, (x+i, y+j)) <= 3]
        if dist(point, goal) <= 3:
            neighbors.append(goal)
        for nxt in neighbors:
            new = cost + dist(point, nxt)
            if new >= costs.get(nxt, float('inf')) or not clear(point, nxt, scene, margin):
                continue
            costs[nxt], parent[nxt] = new, point
            heappush(queue, (new + dist(nxt, goal), new, nxt))
    return None


def capped(vector, limit):
    return vector * (limit / abs(vector)) if abs(vector) > limit else vector


def advance(scene, position, velocity, drive):
    velocity += (capped(drive, 240) - scene.drag * velocity) / HZ
    velocity = capped(velocity, scene.limit)
    return position + velocity / HZ, velocity


def trial(scene, route, stops, controller, seed):
    # Complex numbers encode 2D vectors. Both controllers draw the same noise per tick.
    rng = Random(seed)
    position = previous = complex(*START)
    velocity = integral = derivative = 0j
    samples = [[0, *START, 0, 0]]
    index, visited = 1, 0
    status = 'timeout'
    for step in range(60 * HZ + 1):
        point = (position.real, position.imag)
        # The evaluator uses true positions. Feedback below sees noisy measurements.
        while index < len(route) and dist(point, route[index]) <= 1:
            if index in stops:
                if abs(velocity) > 2:
                    break
                visited += 1
            index += 1
            integral = 0j
        if index == len(route):
            status = 'arrived'
            break
        if step == 60 * HZ:
            break
        measured = position + complex(rng.gauss(0, scene.noise), rng.gauss(0, scene.noise))
        error = complex(*route[index]) - measured
        drive = scene.kp * error
        if controller == 'PID':
            integral = capped(integral + error / HZ, 2)
            # Filter the measurement derivative to avoid setpoint kicks at turns.
            derivative += .2 * ((measured - previous) * HZ - derivative)
            previous = measured
            drive += scene.ki * integral - scene.kd * derivative
        position, velocity = advance(scene, position, velocity, drive)
        nxt = (position.real, position.imag)
        deviation = segment_distance(nxt, route[index-1], route[index])
        samples.append([round(v, 6) for v in ((step+1)/HZ, *nxt, abs(velocity), deviation)])
        if not clear(point, nxt, scene):
            status = 'collision'
            break
    return dict(controller=controller, seed=seed, status=status, visited=visited,
                time_s=samples[-1][0], samples=samples,
                rmse_mm=round(sqrt(sum(s[4]**2 for s in samples) / len(samples)), 6))


def plan(scene):
    for i, (x, y, r) in enumerate(scene.obstacles, 1):
        if not (2 <= r <= 30 and r <= x <= WIDTH-r and r <= y <= HEIGHT-r):
            raise ValueError(f'障碍 {i} 超出桌面或半径不在 2–30 mm 内。')
    for i, point in enumerate([START, *scene.waypoints]):
        if not clear(point, point, scene):
            name = f'航点 {i}' if i else '起点'
            raise ValueError(f'{name} 处球体越界或接触障碍，请调整坐标或直径。')
    route, stops = [START], set()
    for i, goal in enumerate(scene.waypoints, 1):
        # Prefer extra clearance for tracking error, but allow narrow passages.
        leg = plan_leg(route[-1], goal, scene, 2) or plan_leg(route[-1], goal, scene, 0)
        if not leg:
            return [], set(), i
        route.extend(leg)
        stops.add(len(route)-1)
    return route, stops, None


def compare(scene):
    route, stops, blocked = plan(scene)
    if blocked:
        return dict(blocked_leg=blocked, route=[], runs=[])
    runs = [trial(scene, route, stops, controller, (scene.seed + i) % 1_000_000)
            for i in range(3) for controller in ('P', 'PID')]
    return dict(blocked_leg=None, route=route, runs=runs)
