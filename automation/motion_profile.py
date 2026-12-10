"""Timeline -> kinematic speed/position profile (pure Python 3.7, no carla).

Used by the generic 'lane_kinematic' executor in carla_scenario.py. Positions are arc length s (m)
along a connected lane path; s(0) = 0, positive = ego forward direction (reverse gives decreasing s).

Rules:
  * target speed per action: forward -> V, turn_* -> V (constant through the turn so the turn
    covers exactly the junction connector), reverse -> -R, stop -> 0.
  * The clip starts already moving at V if the first action is forward/turn (mid-drive start);
    otherwise from rest.
  * Speed changes are linear ramps. Entering a stop: ramp ends at the boundary (stopped on time).
    Leaving a stop: ramp starts at the boundary. Other changes: centred on the boundary.
  * Ramps never enter a turn interval; acceleration grows (<= A_MAX) to fit the available time.
"""
A_DEFAULT = 2.5
A_MAX = 6.0
DT = 0.005


class ProfileError(ValueError):
    pass


def targets(actions, v, r):
    out = []
    for a in actions:
        kind = a['action']
        u = {'forward': v, 'turn_right': v, 'turn_left': v, 'reverse': -r, 'stop': 0.0}[kind]
        out.append((float(a['start']), float(a['end']), u, kind))
    return out


def build(actions, v, r):
    """Return list of ramps [(t0, t1, u0, u1)] plus segment targets; raises ProfileError."""
    segs = targets(actions, v, r)
    ramps = []
    # implicit initial state
    first = segs[0]
    if first[3] == 'reverse':
        segs_prev_u = 0.0
        T = abs(first[2]) / A_DEFAULT
        if T > first[1] - first[0]:
            T = first[1] - first[0]
        ramps.append((first[0], first[0] + T, 0.0, first[2]))
    for i in range(len(segs) - 1):
        a, b = segs[i], segs[i + 1]
        du = b[2] - a[2]
        if abs(du) < 1e-9:
            continue
        t = a[1]
        if a[2] * b[2] < 0:        # direction change: reach zero AT the boundary, then reverse
            for (uu0, uu1, avail, where) in ((a[2], 0.0, a[1] - a[0], 'before'), (0.0, b[2], b[1] - b[0], 'after')):
                acc = max(A_DEFAULT, abs(uu1 - uu0) / max(avail, 1e-6))
                if acc > A_MAX + 1e-9:
                    raise ProfileError('direction change at %.1fs needs %.1f m/s^2' % (t, acc))
                T = abs(uu1 - uu0) / acc
                t0, t1 = (t - T, t) if where == 'before' else (t, t + T)
                for s in segs:
                    if s[3].startswith('turn') and t0 < s[1] - 1e-9 and t1 > s[0] + 1e-9:
                        raise ProfileError('a speed change at %.1fs would overlap a turn' % t)
                ramps.append((t0, t1, uu0, uu1))
            continue
        if b[2] == 0.0:            # entering stop: ramp inside previous segment
            avail, where = a[1] - a[0], 'before'
        elif a[2] == 0.0:          # leaving stop: ramp inside next segment
            avail, where = b[1] - b[0], 'after'
        else:                      # e.g. forward -> reverse: centred
            avail, where = 2 * min(a[1] - a[0], b[1] - b[0]), 'centred'
        acc = max(A_DEFAULT, abs(du) / max(avail, 1e-6))
        if acc > A_MAX + 1e-9:
            raise ProfileError('speed change %.1f->%.1f m/s at %.1fs needs %.1f m/s^2 (>%.1f)'
                               % (a[2], b[2], t, acc, A_MAX))
        T = abs(du) / acc
        t0, t1 = {'before': (t - T, t), 'after': (t, t + T), 'centred': (t - T / 2, t + T / 2)}[where]
        for s in segs:
            if s[3].startswith('turn') and t0 < s[1] - 1e-9 and t1 > s[0] + 1e-9:
                raise ProfileError('a speed change at %.1fs would overlap the turn %.1f-%.1fs '
                                   '(turns must be preceded and followed by forward driving)' % (t, s[0], s[1]))
        ramps.append((t0, t1, a[2], b[2]))
    return segs, ramps


def speed_at(t, segs, ramps):
    for (t0, t1, u0, u1) in ramps:
        if t0 - 1e-9 <= t <= t1 + 1e-9:
            if t1 - t0 < 1e-9:
                return u1
            return u0 + (u1 - u0) * (t - t0) / (t1 - t0)
    for (s0, s1, u, _) in segs:
        if s0 - 1e-9 <= t < s1 - 1e-9:
            return u
    return segs[-1][2]


def profile(actions, v, r, fps=10):
    """Return dict with per-frame times, speeds, positions, plus s at action boundaries."""
    segs, ramps = build(actions, v, r)
    duration = segs[-1][1]
    n = int(round(duration * fps))
    s, t, k = 0.0, 0.0, 0
    frame_s, frame_v = [], []
    boundary = {}
    steps = int(round(duration / DT))
    next_frame = 0
    for i in range(steps + 1):
        t = i * DT
        while next_frame < n and abs(t - next_frame / float(fps)) < DT / 2:
            frame_s.append(s)
            frame_v.append(speed_at(t, segs, ramps))
            next_frame += 1
        for (s0, s1, _, kind) in segs:
            for key, tb in (('%s@%g' % (kind, s0), s0), ('end@%g' % s1, s1)):
                if abs(t - tb) < DT / 2:
                    boundary.setdefault(tb, s)
        u0 = speed_at(t, segs, ramps)
        u1 = speed_at(t + DT, segs, ramps)
        s += 0.5 * (u0 + u1) * DT
    if len(frame_s) != n:
        raise ProfileError('frame sampling error %d != %d' % (len(frame_s), n))
    return {'times': [k / float(fps) for k in range(n)], 's': frame_s, 'v': frame_v,
            's_at': boundary, 's_min': min(frame_s + [s]), 's_max': max(frame_s + [s]),
            'segments': segs, 'ramps': ramps}


def s_at_time(prof, t):
    """Arc length at an exact boundary time (from the fine integration)."""
    best = min(prof['s_at'], key=lambda tb: abs(tb - t))
    if abs(best - t) > 1e-6:
        raise KeyError(t)
    return prof['s_at'][best]


def solve_speed(actions, r, target_s_max, lo=1.5, hi=12.0, fps=10):
    """Cruise speed V such that the furthest forward position equals target_s_max (bisection)."""
    def f(v):
        return profile(actions, v, r, fps)['s_max'] - target_s_max
    flo, fhi = f(lo), f(hi)
    if flo > 0:
        return lo, False
    if fhi < 0:
        return hi, False
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        if f(mid) > 0:
            hi = mid
        else:
            lo = mid
    return 0.5 * (lo + hi), True
