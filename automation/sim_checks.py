"""Pure-Python helpers shared by the CARLA runner (Python 3.7) and the validator.

No carla / numpy imports: this module must import under both carla37 and base.

Conventions (verified against CARLA 0.9.15, Unreal left-handed frame):
  * x forward, y right, z up. Yaw is measured clockwise seen from above.
  * A POSITIVE yaw change is a RIGHT turn; right vector = (cos(yaw+90), sin(yaw+90)).
  * Timing model: video frame k (0-based) is encoded at presentation time k/FPS.
    The command/pose for time t_k = k/FPS is applied BEFORE world.tick(); the
    image returned for that tick shows the state after the tick. Kinematic poses
    are therefore shown exactly at t_k. Physics commands become visible after one
    simulation step (1/FPS), well inside the 1-second evaluation tolerance.
"""
import math

SUPPORTED_ACTIONS = ('forward', 'reverse', 'stop', 'turn_right', 'turn_left')
SUPPORTED_SIGNAL_STATES = ('Red', 'Yellow', 'Green')
TIME_EPS = 1e-3

PASS, FAIL, NEEDS_REVIEW, BLOCKED = 'PASS', 'FAIL', 'NEEDS_REVIEW', 'BLOCKED'

# Rendered and inspected on this server (CARLA 0.9.15 binary release):
#   trafficcone02    -> thin white delineator post
#   trafficcone01    -> orange/white striped channelizer DRUM (not a cone)
#   constructioncone -> plain orange traffic cone, no white band; its material
#                       ignores world.apply_color_texture_to_object (tested).
ASSET_CATALOG = {
    'orange_and_white_traffic_cone': {
        'blueprint': None,
        'diagnostic_substitute': 'static.prop.constructioncone',
        'blocker': ('No installed CARLA 0.9.15 asset is an orange-and-white traffic cone: '
                    'trafficcone02 is a white post, trafficcone01 is a striped drum, '
                    'constructioncone is plain orange and its material is not runtime-'
                    'texturable. A custom asset needs the Unreal editor/source build.'),
    },
    'blue_sedan': {'blueprint': 'vehicle.tesla.model3', 'color': '0,0,255'},
    # Derived rounds: stationary sedan in a requested colour; plain orange cone.
    'sedan_blue': {'blueprint': 'vehicle.tesla.model3', 'color': '0,0,255'},
    'sedan_red': {'blueprint': 'vehicle.tesla.model3', 'color': '200,0,0'},
    'sedan_white': {'blueprint': 'vehicle.tesla.model3', 'color': '240,240,240'},
    'sedan_black': {'blueprint': 'vehicle.tesla.model3', 'color': '15,15,15'},
    'traffic_cone': {'blueprint': 'static.prop.constructioncone'},  # plain orange traffic cone
    'roadside_sedan': {'blueprint': 'vehicle.audi.a2'},
    'ego_vehicle': {'blueprint': 'vehicle.audi.a2'},
}


def yaw_delta(a, b):
    """Signed b - a in degrees, wrapped to [-180, 180). Positive = right turn."""
    return (b - a + 180.0) % 360.0 - 180.0


def forward_vec(yaw_deg):
    r = math.radians(yaw_deg)
    return (math.cos(r), math.sin(r))


def right_vec(yaw_deg):
    r = math.radians(yaw_deg + 90.0)
    return (math.cos(r), math.sin(r))


def turn_direction(yaw_before, yaw_after, p_before, p_after, min_deg=45.0):
    """Classify a turn from heading AND position (two independent signals).

    Returns 'right', 'left', or 'none'/'inconsistent'.
    """
    d = yaw_delta(yaw_before, yaw_after)
    rx, ry = right_vec(yaw_before)
    lateral = (p_after[0] - p_before[0]) * rx + (p_after[1] - p_before[1]) * ry
    if abs(d) < min_deg:
        return 'none'
    by_heading = 'right' if d > 0 else 'left'
    by_position = 'right' if lateral > 0 else 'left'
    return by_heading if by_heading == by_position else 'inconsistent'


def validate_timeline(actions, duration, events=None, fps=10):
    """Return a list of error strings (empty list = valid)."""
    errors = []
    try:
        duration = float(duration)
    except (TypeError, ValueError):
        return ['duration is not numeric']
    if not (math.isfinite(duration) and duration > 0):
        return ['duration must be finite and positive']
    if abs(duration * fps - round(duration * fps)) > TIME_EPS:
        errors.append('duration is not a whole number of frames')
    if not actions:
        return errors + ['no actions']
    for i, a in enumerate(actions):
        try:
            s, e = float(a['start']), float(a['end'])
        except (KeyError, TypeError, ValueError):
            errors.append('action %d has non-numeric start/end' % i)
            continue
        if not (math.isfinite(s) and math.isfinite(e)):
            errors.append('action %d has non-finite time' % i)
            continue
        if a.get('action') not in SUPPORTED_ACTIONS:
            errors.append('action %d unsupported: %r' % (i, a.get('action')))
        if e <= s:
            errors.append('action %d has non-positive duration' % i)
        for name, v in (('start', s), ('end', e)):
            if abs(v * fps - round(v * fps)) > TIME_EPS:
                errors.append('action %d %s=%s is not frame-aligned' % (i, name, v))
        if i == 0 and abs(s) > TIME_EPS:
            errors.append('first action does not start at 0')
        if i > 0:
            prev_end = float(actions[i - 1]['end'])
            if abs(prev_end - s) > TIME_EPS:
                errors.append('gap/overlap between action %d and %d' % (i - 1, i))
    try:
        if abs(float(actions[-1]['end']) - duration) > TIME_EPS:
            errors.append('actions do not end at duration')
    except (KeyError, TypeError, ValueError):
        pass
    for j, ev in enumerate(events or []):
        try:
            t = float(ev['time_s'])
        except (KeyError, TypeError, ValueError):
            errors.append('event %d has non-numeric time' % j)
            continue
        if not (math.isfinite(t) and 0 <= t < duration):
            errors.append('event %d outside [0, duration)' % j)
        if abs(t * fps - round(t * fps)) > TIME_EPS:
            errors.append('event %d not frame-aligned' % j)
        if ev.get('type') != 'traffic_light_state':
            errors.append('event %d unsupported type %r' % (j, ev.get('type')))
        elif ev.get('state') not in SUPPORTED_SIGNAL_STATES:
            errors.append('event %d unsupported state %r' % (j, ev.get('state')))
    if events:
        times = [float(e['time_s']) for e in events if 'time_s' in e]
        if times != sorted(times):
            errors.append('events not sorted by time')
    return errors


def command_at(actions, t):
    for a in actions:
        if float(a['start']) - TIME_EPS <= t < float(a['end']) - TIME_EPS:
            return a['action']
    raise ValueError('No action scheduled at %.3fs' % t)


def frame_time(k, fps):
    """Presentation time of video frame k (also the commanded time for that frame)."""
    return k / float(fps)


def frame_index(t, fps):
    return int(round(t * fps))


def interval_frames(measurements, start, end, margin=0.0):
    """Frames whose video_time_s lies in [start+margin, end-margin)."""
    return [m for m in measurements
            if start + margin - TIME_EPS <= m['video_time_s'] < end - margin - TIME_EPS]


def speeds_from_positions(points, fps):
    """Signed speed (m/s) from consecutive (x, y, yaw) samples.

    Used for kinematic motion where CARLA physics velocity is meaningless.
    Element 0 is None (no previous sample).
    """
    out = [None]
    for a, b in zip(points[:-1], points[1:]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        fx, fy = forward_vec(b[2])
        out.append((dx * fx + dy * fy) * fps)
    return out


def first_stop_time(measurements, after, speed_key='signed_speed_mps', thresh=0.1):
    """First video time >= after from which |speed| stays below thresh."""
    times = [m for m in measurements if m['video_time_s'] >= after - TIME_EPS]
    for i, m in enumerate(times):
        if all(abs(x[speed_key] or 0.0) < thresh for x in times[i:]):
            return m['video_time_s']
    return None


def max_displacement(points):
    if not points:
        return 0.0
    x0, y0 = points[0][0], points[0][1]
    return max(math.hypot(p[0] - x0, p[1] - y0) for p in points)


def is_stationary(points, tol_m=0.05, tol_deg=0.5):
    if not points:
        return False
    x0, y0, yaw0 = points[0][0], points[0][1], points[0][2]
    return all(math.hypot(p[0] - x0, p[1] - y0) <= tol_m and
               abs(yaw_delta(yaw0, p[2])) <= tol_deg for p in points)


def relative_position(ego_xyyaw, target_xy):
    """(longitudinal, lateral) of target in ego frame; lateral > 0 is to the right."""
    fx, fy = forward_vec(ego_xyyaw[2])
    rx, ry = right_vec(ego_xyyaw[2])
    dx, dy = target_xy[0] - ego_xyyaw[0], target_xy[1] - ego_xyyaw[1]
    return dx * fx + dy * fy, dx * rx + dy * ry


def front_clearance(longitudinal, ego_front_extent, target_rear_extent):
    """Bumper-to-object gap along ego forward axis (positive = not touching)."""
    return longitudinal - ego_front_extent - target_rear_extent


def max_step(points):
    return max([math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(points[:-1], points[1:])] or [0.0])


def aggregate(results):
    """Overall simulation status from per-requirement results.

    VALID only if every result is PASS (or explicitly WAIVED by the user).
    """
    statuses = [r['status'] for r in results]
    if any(s in (FAIL, BLOCKED) for s in statuses):
        return 'INVALID'
    if any(s == NEEDS_REVIEW for s in statuses):
        return 'NEEDS_REVIEW'
    return 'VALID'


def check(req_id, status, evidence, check_id=None, source='measured'):
    assert status in (PASS, FAIL, NEEDS_REVIEW, BLOCKED), status
    return {'requirement_id': req_id, 'check': check_id or req_id, 'status': status,
            'evidence_source': source, 'evidence': evidence}
