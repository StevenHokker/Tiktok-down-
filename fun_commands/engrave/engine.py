"""EngravingEngine: штихель в коде. Контурная и перекрёстная штриховка, пуантилизм, рваные тени, трещины, сколы."""
import math

from fun_commands.engrave.core import (BLACK, Rng, bbox, catmull, clip_line, dist, in_poly, lerp, normals, resample)


class EngravingEngine:
    """Все приёмы гравёра на одной сцене. Каждый приём это цикл, который кладёт в сцену десятки штрихов."""

    def __init__(self, scene, seed=1):
        self.sc = scene
        self.rng = Rng(int(seed) * 7919 + 13)

    # ───────── один штрих ─────────
    def burin(self, pts, w, color, op=1.0, prof="lens", wob=0.0, w1=None):
        """Штрих резца по ломаной pts: толщина меняется, линия чуть дрожит (wob, пикс)."""
        if len(pts) < 2:
            return
        if len(pts) < 4:
            pts = catmull(pts, 4) if len(pts) == 3 else [pts[0], lerp(pts[0], pts[1], 0.5), pts[1]]
        if wob:
            r = self.rng
            pts = [(x + r.j(wob), y + r.j(wob)) for x, y in pts]
        self.sc.taper(pts, w, color, op, prof, w1)

    def stroke_between(self, a, b, w, color, op=1.0, bow=0.0, prof="lens", wob=0.4, w1=None):
        """Прямой штрих от a к b, с лёгким прогибом bow (в пикселях)."""
        L = dist(a, b)
        if L < 1.5:
            return
        n = max(3, int(L / 7))
        nx, ny = (b[1] - a[1]) / L, -(b[0] - a[0]) / L
        pts = []
        for i in range(n + 1):
            t = i / n
            k = math.sin(math.pi * t) * bow
            pts.append((a[0] + (b[0] - a[0]) * t + nx * k, a[1] + (b[1] - a[1]) * t + ny * k))
        self.burin(pts, w, color, op, prof, wob, w1)

    # ───────── контурная штриховка ─────────
    def contour_hatch(self, A, B, n, color, w=(0.9, 2.2), cut=(0.0, 0.18), wob=0.8, op=1.0, bias=1.0, prof="lens"):
        """Штрихи, повторяющие форму: n линий между кромками A и B (ломаные одной длины).
        Линия k идёт по доле s=(k/n)**bias между кромками. cut это доля, которую резец недорезает в начале и в конце."""
        r = self.rng
        m = min(len(A), len(B))
        for k in range(n):
            s = ((k + 0.5) / n) ** bias
            t0 = r.uniform(0.0, cut[1])
            t1 = 1.0 - r.uniform(cut[0], cut[1])
            i0, i1 = int(t0 * (m - 1)), max(int(t0 * (m - 1)) + 2, int(t1 * (m - 1)))
            line = [lerp(A[i], B[i], s) for i in range(i0, min(m, i1 + 1))]
            if len(line) >= 2:
                self.burin(line, r.between(w), color, op, prof, wob)

    def ribs(self, A, B, step, color, w=(1.2, 2.6), bow=(0.0, 3.0), op=1.0, skew=0.0, cut=(0.0, 0.1), prof="lens"):
        """Поперечные штрихи-рёбра между кромками (кольца на роге, швы кости): по линии от A[i] к B[i+skew]."""
        r = self.rng
        m = min(len(A), len(B))
        i = int(step / 2)
        while i < m - 1:
            j = min(m - 1, max(0, i + int(skew * m)))
            a, b = A[i], B[j]
            f0, f1 = r.uniform(*cut), 1 - r.uniform(*cut)
            self.stroke_between(lerp(a, b, f0), lerp(a, b, f1), r.between(w), color, op, r.between(bow), prof)
            i += max(1, int(step * r.uniform(0.8, 1.25)))

    # ───────── перекрёстная штриховка ─────────
    def hatch_polygon(self, poly, angle, spacing, color, w=(0.8, 1.7), jitter=0.9, op=1.0, skip=0.0, bow=1.2,
                      density=None, prof="lens"):
        """Параллельные штрихи под углом angle (градусы), обрезанные по многоугольнику.
        density(x, y) → 0..1: вероятность штриха в этой точке (для плавного перехода света в тень)."""
        r = self.rng
        x0, y0, x1, y1 = bbox(poly)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        R = math.hypot(x1 - x0, y1 - y0) / 2 + 4
        ca, sa = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        off = -R
        while off <= R:
            ox, oy = cx - sa * off, cy + ca * off
            p = (ox - ca * R, oy - sa * R)
            q = (ox + ca * R, oy + sa * R)
            for a, b in clip_line(p, q, poly):
                if dist(a, b) < 3:
                    continue
                if skip and r.chance(skip):
                    continue
                if density is not None:
                    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
                    if not r.chance(density(mx, my)):
                        continue
                self.stroke_between(a, b, r.between(w), color, op, r.j(bow), prof, jitter)
            off += spacing * r.uniform(0.85, 1.2)

    def cross_hatch(self, poly, spacing, color, angles=(38, -38), w=(0.8, 1.6), op=1.0, density=None, skip=0.05):
        """Перекрёстная штриховка: две системы штрихов, вторая реже."""
        self.hatch_polygon(poly, angles[0], spacing, color, w, op=op, density=density, skip=skip)
        self.hatch_polygon(poly, angles[1], spacing * 1.25, color, (w[0] * 0.8, w[1] * 0.85), op=op,
                           density=density, skip=skip + 0.1)

    # ───────── пуантилизм ─────────
    def stipple(self, poly, n, color, r=(0.6, 1.7), op=1.0, bias=None):
        """n точек-проколов в многоугольнике. bias(x, y) → 0..1 принимает точку с такой вероятностью."""
        x0, y0, x1, y1 = bbox(poly)
        rnd = self.rng
        tries, done = 0, 0
        while done < n and tries < n * 12:
            tries += 1
            x, y = rnd.uniform(x0, x1), rnd.uniform(y0, y1)
            if not in_poly(x, y, poly):
                continue
            if bias is not None and not rnd.chance(bias(x, y)):
                continue
            a = rnd.uniform(0, math.pi)
            L = rnd.uniform(*r)
            self.sc.taper([(x - math.cos(a) * L, y - math.sin(a) * L), (x, y), (x + math.cos(a) * L, y + math.sin(a) * L)],
                          L * 1.1, color, op)
            done += 1

    def grain_box(self, box, n, color, r=(0.5, 1.3), op=1.0):
        x0, y0, x1, y1 = box
        rnd = self.rng
        for _ in range(int(n)):
            x, y = rnd.uniform(x0, x1), rnd.uniform(y0, y1)
            self.sc.dot(x, y, rnd.uniform(*r), color, op)

    # ───────── рваные края ─────────
    def ragged(self, pts, amp=2.5, step=9.0, notch=0.12, closed=True, spike=1.0):
        """Рваный контур: точки по краю, смещённые пилой, с выколотыми зубцами. Имитирует скол резца."""
        r = self.rng
        n = len(pts)
        segs = n if closed else n - 1
        out = []
        sign = 1
        for i in range(segs):
            a, b = pts[i], pts[(i + 1) % n]
            L = dist(a, b)
            if L < 1e-6:
                continue
            nx, ny = (b[1] - a[1]) / L, -(b[0] - a[0]) / L
            k = max(1, int(L / step))
            for j in range(k):
                t = j / k
                off = r.uniform(0.2, 1.0) * amp * sign * spike
                if r.chance(notch):
                    off += r.choice((-1, 1)) * amp * r.uniform(1.4, 2.6)
                sign = -sign
                out.append((a[0] + (b[0] - a[0]) * t + nx * off, a[1] + (b[1] - a[1]) * t + ny * off))
        if not closed:
            out.append(pts[-1])
        return out

    def jagged_shadow(self, poly, light=(-0.7, -0.7), depth=22.0, color=BLACK, step=8.0, drops=8, chips=10, op=1.0,
                      thresh=0.15, hole=None):
        """Рваная тень по краю многоугольника на стороне, противоположной свету.
        Граница между светом и тенью зубчатая: пила, вырезанные капли и сколы за ней. hole(x, y) → True: там тень не нужна."""
        r = self.rng
        edge = resample(list(poly) + [poly[0]], step)
        nr = normals(edge)
        area_sign = 1 if sum((edge[i][0] * edge[(i + 1) % len(edge)][1] - edge[(i + 1) % len(edge)][0] * edge[i][1])
                             for i in range(len(edge))) > 0 else -1
        inward, outer = [], []
        runs = []
        cur = []
        for i, (p, nv) in enumerate(zip(edge, nr)):
            nx, ny = nv[0] * area_sign, nv[1] * area_sign          # наружная нормаль
            shade = -(nx * light[0] + ny * light[1])               # >0: край смотрит от света, значит в тени
            if shade > thresh and not (hole and hole(*p)):
                d = depth * min(1.0, shade) * r.uniform(0.35, 1.25) * (0.55 if i % 2 else 1.0)
                cur.append((p, (p[0] - nx * d, p[1] - ny * d), (nx, ny), d))
            elif cur:
                runs.append(cur)
                cur = []
        if cur:
            runs.append(cur)
        for run in runs:
            if len(run) < 3:
                continue
            outer = [q[0] for q in run]
            inner = [q[1] for q in run]
            pts = [(outer[0][0] - run[0][2][0] * 2, outer[0][1] - run[0][2][1] * 2)] + outer + \
                  [(outer[-1][0] - run[-1][2][0] * 2, outer[-1][1] - run[-1][2][1] * 2)] + list(reversed(inner))
            self.sc.fill(pts, color, op, smooth=False)
            for _ in range(drops):                                  # капли за рваной границей
                q = r.choice(run)
                if q[3] < depth * 0.3:
                    continue
                d = q[3] + r.uniform(3, 11)
                cx, cy = q[0][0] - q[2][0] * d, q[0][1] - q[2][1] * d
                ln = r.uniform(5, 13)
                a = math.atan2(q[2][1], q[2][0]) + math.pi + r.j(0.7)
                self.sc.taper([(cx, cy), (cx + math.cos(a) * ln * 0.5, cy + math.sin(a) * ln * 0.5),
                               (cx + math.cos(a) * ln, cy + math.sin(a) * ln)], r.uniform(2.2, 4.4), color, op, "ramp")
            for _ in range(chips):                                  # мелкие сколы
                q = r.choice(run)
                d = q[3] * r.uniform(0.9, 1.4) + 1
                cx, cy = q[0][0] - q[2][0] * d, q[0][1] - q[2][1] * d
                s = r.uniform(1.5, 4.0)
                a = r.uniform(0, 6.28)
                self.sc.fill([(cx + math.cos(a + k * 2.1) * s * r.uniform(0.6, 1.3),
                               cy + math.sin(a + k * 2.1) * s * r.uniform(0.6, 1.3)) for k in range(3)], color, op, smooth=False)

    # ───────── трещины ─────────
    def crack(self, x, y, ang, length, color, w=1.8, branch=0.35, depth=0, op=1.0, roughness=0.5, gap=None):
        """Трещина: ломаная случайного блуждания с ветвлением, тоньше к концу."""
        r = self.rng
        pts = [(x, y)]
        step = r.uniform(7, 13)
        L = 0.0
        while L < length:
            ang += r.j(roughness) + (r.choice((-1, 1)) * 0.6 if r.chance(0.12) else 0.0)
            x += math.cos(ang) * step
            y += math.sin(ang) * step
            pts.append((x, y))
            L += step
            if depth < 2 and r.chance(branch * 0.25):
                self.crack(x, y, ang + r.choice((-1, 1)) * r.uniform(0.5, 1.1), (length - L) * r.uniform(0.35, 0.7),
                           color, w * 0.7, branch * 0.6, depth + 1, op, roughness)
        if len(pts) >= 3:
            self.sc.taper(pts, w, color, op, "ramp")

    def chips_along(self, pts, color, n, size=(2.0, 5.0), op=1.0, closed=True):
        """Микро-сколы по краю линии: маленькие треугольные выемки."""
        r = self.rng
        m = len(pts)
        for _ in range(n):
            i = r.randrange(m if closed else m - 1)
            a, b = pts[i], pts[(i + 1) % m]
            p = lerp(a, b, r.random())
            L = dist(a, b) or 1
            nx, ny = (b[1] - a[1]) / L, -(b[0] - a[0]) / L
            s = r.uniform(*size)
            d = r.choice((-1, 1))
            self.sc.fill([(p[0] - (b[0] - a[0]) / L * s, p[1] - (b[1] - a[1]) / L * s),
                          (p[0] + nx * s * 1.5 * d, p[1] + ny * s * 1.5 * d),
                          (p[0] + (b[0] - a[0]) / L * s, p[1] + (b[1] - a[1]) / L * s)], color, op, smooth=False)

    # ───────── рамочные линии ─────────
    def carved_line(self, pts, color, w=1.6, op=1.0, tick=0.0, tick_len=5.0, wob=0.5):
        """Линия-резка с засечками: сплошной штрих с короткими поперечными зарубками (tick: шаг в пикселях)."""
        if len(pts) < 2:
            return
        self.burin(pts, w, color, op, "blunt", wob)
        if tick:
            pr = resample(pts, tick)
            nr = normals(pr)
            r = self.rng
            for p, nv in zip(pr[1:-1], nr[1:-1]):
                tl = tick_len * r.uniform(0.6, 1.2)
                self.sc.taper([(p[0] - nv[0] * tl / 2, p[1] - nv[1] * tl / 2), p, (p[0] + nv[0] * tl / 2, p[1] + nv[1] * tl / 2)],
                              w * 0.9, color, op)

    def rect_pts(self, x0, y0, x1, y1, step=14.0):
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
