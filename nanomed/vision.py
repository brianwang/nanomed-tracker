"""Single-ball virtual camera loop. Only the renderer and evaluator see the plant state."""
from base64 import b64encode
from math import dist, sqrt
from random import Random

import cv2
import numpy as np
from pydantic import Field

from . import core
from .navigation import Scene, advance, capped, clear, plan, segment_distance
from .simulation import HEIGHT, HZ, START, WIDTH

SCALE = 2  # pixels/mm


class VisionScene(Scene):
    delay: int = Field(2, strict=True, ge=0, le=30)
    loss: int = Field(5, strict=True, ge=0, le=100)


def xy(z):
    return [z.real, z.imag]


class Camera:
    def __init__(self, scene):
        self.scene = scene
        self.rng = Random(scene.seed)
        self.settings = core.Settings(threshold=128, max_area=1200)
        self.background = np.full((HEIGHT*SCALE, WIDTH*SCALE), 22, np.uint8)
        for x, y, radius in scene.obstacles:
            cv2.circle(self.background, (round(x*SCALE), round(y*SCALE)), round(radius*SCALE), 78, -1)

    def capture(self, position):
        image = self.background.copy()
        # Draw jitter even on missing frames so loss changes don't shift future noise.
        center = tuple(round((v + self.rng.gauss(0, self.scene.noise))*SCALE) for v in xy(position))
        if self.rng.random() >= self.scene.loss/100:
            cv2.circle(image, center, round(self.scene.diameter*SCALE/2), 240, -1)
        found = core.detect(cv2.cvtColor(image, cv2.COLOR_GRAY2BGR), self.settings)
        measured = (found[0] / SCALE).tolist() if len(found) == 1 else None
        ok, png = cv2.imencode('.png', image)
        if not ok:
            raise RuntimeError('Camera frame encoding failed')
        return {'png': b64encode(png).decode('ascii'), 'center': measured}


class VisualPID:
    """Steer and declare stops from delivered observations, never plant coordinates."""
    def __init__(self, scene, route, stops):
        self.scene, self.route, self.stops = scene, route, stops
        self.index = 1
        self.previous = None
        self.integral = self.velocity = 0j
        self.stable = self.misses = 0
        self.declarations = []

    def update(self, step, center):
        if center is None:
            self.misses += 1
            self.stable = 0
            return 0j
        measured = complex(*center)
        if self.previous is not None:
            speed = (measured - self.previous) * HZ / (1 + self.misses)
            self.velocity += .1 * (speed - self.velocity)
        self.previous = measured
        self.misses = 0
        error = complex(*self.route[self.index]) - measured
        if self.index in self.stops:
            settled = abs(error) <= .75 and abs(self.velocity) <= 2
            self.stable = self.stable + 1 if settled else 0
            reached = self.stable >= 5
            if reached:
                self.declarations.append(step)
        else:
            reached = abs(error) <= 1
        if reached:
            self.index += 1
            self.stable = 0
            self.integral = 0j
            if self.index == len(self.route):
                return 0j
            error = complex(*self.route[self.index]) - measured
        self.integral = capped(self.integral + error/HZ, 2)
        return capped(self.scene.kp*error + self.scene.ki*self.integral - self.scene.kd*self.velocity, 240)


def rmse(errors):
    return round(sqrt(sum(e*e for e in errors) / len(errors)), 6) if errors else None


def simulate_vision(scene):
    route, stops, blocked = plan(scene)
    if blocked:
        return dict(blocked_leg=blocked, route=[], runs=[])
    camera = Camera(scene)
    pid = VisualPID(scene, route, stops)
    position, velocity = complex(*START), 0j
    samples, frames, detections, feedback = [], [], [], []
    status = 'timeout'
    for step in range(60*HZ + 1):
        point = xy(position)
        deviation = segment_distance(point, route[pid.index-1], route[pid.index])
        # Stop scoring needs the unrounded position and speed at declaration time.
        samples.append([round(step/HZ, 6), *point, abs(velocity), round(deviation, 6)])
        frame = camera.capture(position)
        frames.append(frame)
        if frame['center'] is not None:
            detections.append(dist(frame['center'], point))
        source = step - scene.delay
        center = frames[source]['center'] if source >= 0 else None
        frame.update(source=None, drive=[0, 0])
        if step and not clear(previous_point, point, scene):
            status = 'collision'
            break
        if center is not None:
            frame['source'] = source
            feedback.append(dist(center, point))
        drive = pid.update(step, center) if source >= 0 else 0j
        if pid.index == len(route):
            status = 'arrived'
            break
        if pid.misses >= HZ:
            status = 'lost'
            break
        if step == 60*HZ:
            break
        frame['drive'] = xy(drive)
        previous_point = point
        position, velocity = advance(scene, position, velocity, drive)

    # Score after the controller is finished; a false declaration cannot steer it back.
    stop_passed = [dist(samples[i][1:3], goal) <= 1 and samples[i][3] <= 2
                   for i, goal in zip(pid.declarations, scene.waypoints)]
    visited = sum(stop_passed)
    if status == 'arrived' and visited != len(scene.waypoints):
        status = 'false_stop'
    run = dict(controller='PID', seed=scene.seed, status=status, visited=visited, stop_passed=stop_passed,
               declarations=pid.declarations, time_s=samples[-1][0], samples=samples, frames=frames,
               detected=len(detections), received=len(feedback), detection_rmse_mm=rmse(detections),
               feedback_rmse_mm=rmse(feedback), rmse_mm=rmse([s[4] for s in samples]))
    return dict(blocked_leg=None, route=route, runs=[run])
