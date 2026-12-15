"""M1 tabletop model. Distances in mm, time in seconds; no hardware interface."""
from math import hypot

START = (26, 72)
WIDTH, HEIGHT = 160, 100
HZ = 60


def simulate(x, y, diameter, limit):
    """Return [time, x, y, speed, distance to target] at fixed intervals."""
    radius = diameter / 2
    if not (6 <= diameter <= 16 and 10 <= limit <= 60 and
            radius <= x <= WIDTH - radius and radius <= y <= HEIGHT - radius):
        raise ValueError('Invalid experiment or target outside the usable surface')
    dx, dy = x - START[0], y - START[1]
    distance = hypot(dx, dy)
    remaining, speed = distance, 0.0
    samples = [[0, *START, 0, round(distance, 6)]]
    # Critically damped target response, capped drive; coefficients are illustrative.
    omega = 4.0
    for i in range(1, 30 * HZ + 1):
        if remaining <= 0.05 and speed <= 0.1:
            return samples
        drive = min(omega**2 * remaining, 2 * omega * limit)
        speed += (drive - 2 * omega * speed) / HZ
        remaining -= speed / HZ
        fraction = 1 - remaining / distance
        row = (i / HZ, START[0] + dx * fraction, START[1] + dy * fraction, speed, remaining)
        samples.append([round(value, 6) for value in row])
    raise RuntimeError('Simulation did not settle within 30 seconds')
