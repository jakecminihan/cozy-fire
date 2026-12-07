"""Procedural cozy fireplace renderer.

Emits raw RGB24 frames on demand. Uses a heat-propagation fire with a
scrolling cooling map (gives the licking flame "tongues"), a glowing
ember bed, silhouetted logs and the occasional rising spark.
"""
import numpy as np

W, H = 320, 180  # internal resolution; ffmpeg upscales


def _smooth_noise(h, w, rng, passes=6):
    n = rng.random((h, w)).astype(np.float32)
    for _ in range(passes):
        n = (n + np.roll(n, 1, 0) + np.roll(n, -1, 0) + np.roll(n, 1, 1) + np.roll(n, -1, 1)) / 5
    n -= n.min()
    n /= n.max()
    return n


def _palette():
    # heat 0..255 -> colour, black -> ember red -> orange -> yellow -> warm white
    stops = [
        (0, (0, 0, 0)),
        (40, (40, 4, 0)),
        (90, (150, 22, 2)),
        (140, (225, 80, 8)),
        (190, (255, 160, 30)),
        (230, (255, 220, 110)),
        (255, (255, 248, 215)),
    ]
    lut = np.zeros((256, 3), np.float32)
    for (a, ca), (b, cb) in zip(stops, stops[1:]):
        t = np.linspace(0, 1, b - a + 1)[:, None]
        lut[a:b + 1] = np.array(ca) * (1 - t) + np.array(cb) * t
    return lut


class Fireplace:
    def __init__(self, seed=None):
        self.rng = np.random.default_rng(seed)
        self.heat = np.zeros((H, W), np.float32)
        n = self.rng.random((H * 2, W)).astype(np.float32)
        for _ in range(3):  # smooth horizontally a little, vertically a lot -> tall streaks
            n = (n + np.roll(n, 1, 1) + np.roll(n, -1, 1)) / 3
        for _ in range(12):
            n = (n + np.roll(n, 1, 0) + np.roll(n, -1, 0)) / 3
        n = (n - n.min()) / (n.max() - n.min())
        self.cool = n ** 2.2
        self.cool_off = 0
        self.lut = _palette()
        self.t = 0
        self.sparks = []  # [x, y, vx, vy, life]

        ys, xs = np.mgrid[0:H, 0:W].astype(np.float32)
        self.xs, self.ys = xs, ys
        cx = W / 2
        # where fuel sits: a soft bell across the hearth
        self.side_cool = (np.abs(xs - cx) / (W * 0.5)) ** 2 * 6
        self.fuel = np.clip(1 - ((np.arange(W) - cx) / (W * 0.30)) ** 2, 0, 1) ** 0.7

        # logs: list of (x0, y0, x1, y1, thickness)
        logs = [
            (W * 0.22, H - 12, W * 0.70, H - 22, 9),
            (W * 0.30, H - 24, W * 0.80, H - 11, 8.5),
            (W * 0.40, H - 15, W * 0.60, H - 30, 7),
        ]
        mask = np.zeros((H, W), np.float32)
        edge = np.zeros((H, W), np.float32)
        for x0, y0, x1, y1, r in logs:
            dx, dy = x1 - x0, y1 - y0
            L2 = dx * dx + dy * dy
            t = np.clip(((xs - x0) * dx + (ys - y0) * dy) / L2, 0, 1)
            d = np.hypot(xs - (x0 + t * dx), ys - (y0 + t * dy))
            m = np.clip(r - d, 0, 1)
            mask = np.maximum(mask, m)
            side = (ys - (y0 + t * dy)) / r  # -1 top .. +1 bottom
            edge = np.maximum(edge, m * np.clip(side * 0.8 + 0.3, 0, 1) ** 2)
        self.log_mask = mask
        cracks = _smooth_noise(H, W, self.rng, passes=3)
        self.log_edge = np.clip(edge * 0.8 + np.clip((cracks - 0.55) * 6, 0, 1) * mask * 0.7, 0, 1)
        self.log_tex = _smooth_noise(H, W, self.rng, passes=2) * 0.5 + 0.5

        # warm vignette for the room glow
        r = np.hypot((xs - cx) / W, (ys - H * 0.85) / H)
        self.glow = np.clip(1 - r * 1.6, 0, 1) ** 2

    def frame(self):
        rng, heat = self.rng, self.heat
        self.t += 1

        # slow "breathing" of the whole fire plus per-column flicker
        breath = 0.85 + 0.15 * np.sin(self.t * 0.031) * np.sin(self.t * 0.017 + 1)
        seed = self.fuel * breath * (0.75 + 0.5 * rng.random(W))
        heat[-3:] = np.maximum(heat[-3:], seed * 255)

        # propagate upward several sub-steps per frame
        for _ in range(3):
            self.cool_off = (self.cool_off + 1) % H
            cool = self.cool[self.cool_off:self.cool_off + H]
            up = heat[1:]
            wind = rng.integers(-1, 2)
            avg = (np.roll(up, -1 + wind, 1) + np.roll(up, 1 + wind, 1) + up * 2) / 4
            heat[:-1] = np.clip(avg - cool[:-1] * 9.0 - self.side_cool[:-1] - 0.3, 0, 255)

        # sparks
        if rng.random() < 0.12:
            x = W / 2 + rng.normal(0, W * 0.09)
            self.sparks.append([x, H - 30.0, rng.normal(0, 0.25), -rng.uniform(0.8, 1.8), rng.uniform(40, 90)])
        alive = []
        for s in self.sparks:
            s[0] += s[2] + np.sin(self.t * 0.1 + s[1] * 0.1) * 0.25
            s[1] += s[3]
            s[3] *= 0.995
            s[4] -= 1
            if s[4] > 0 and 0 <= s[0] < W and 0 <= s[1] < H:
                alive.append(s)
        self.sparks = alive

        idx = heat.astype(np.uint8)
        img = self.lut[idx]

        # ambient warm glow on the "back wall", pulsing with the fire
        intensity = heat[-60:].mean() / 255
        img += (self.glow * (12 + 40 * intensity))[..., None] * np.array([1.0, 0.45, 0.15], np.float32)

        # logs: charred wood with glowing undersides and cracks
        under = np.roll(heat, -4, 0) / 255
        pulse = 0.7 + 0.3 * np.sin(self.t * 0.05 + self.xs * 0.15)
        wood = np.stack([22 * self.log_tex, 12 * self.log_tex, 8 * self.log_tex], -1)
        ember = (self.log_edge * np.clip(under * 1.6, 0, 1) * pulse)[..., None] * np.array([255, 85, 10], np.float32)
        m = self.log_mask[..., None]
        img = img * (1 - m) + (wood + ember) * m

        # ember bed
        # hearth floor: dark stone with a bed of flickering coals
        floor = (self.ys >= H - 6)[..., None]
        coal = self.fuel[None, :] * (0.35 + 0.65 * rng.random((H, W)).astype(np.float32) ** 3)
        stone = np.array([14, 9, 7], np.float32) + coal[..., None] * np.array([230, 60, 4], np.float32)
        img = np.where(floor, stone, img)

        for x, y, _, _, life in self.sparks:
            b = min(1.0, life / 40)
            img[int(y), int(x)] = np.maximum(img[int(y), int(x)], np.array([255, 200, 90]) * b)

        return np.clip(img, 0, 255).astype(np.uint8).tobytes()
