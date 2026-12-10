"""Validate one simulation attempt against its typed spec (base Python: numpy + cv2).

Evidence sources are kept separate:
  measured  - CARLA world snapshots logged per rendered frame (events.json)
  rendered  - pixels decoded from video.mp4 (projected boxes, colours, image motion)
  provenance- status.json / file hashes
A trajectory is never validated by comparing the plan with itself: motion checks
use snapshot poses, and appearance/visibility checks use decoded video pixels.

Usage:
  validate_run.py --spec generated_experiments/executable_specs.json \
      --experiment-id experiment_03 --sim-dir <attempt dir> --out-dir <validation dir>
Exit code 0 if validation ran (whatever the verdict); 2 if inputs are unusable.
"""
import argparse
import hashlib
import json
import math
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sim_checks as sc  # noqa: E402
from sim_checks import PASS, FAIL, NEEDS_REVIEW, BLOCKED  # noqa: E402

KEY_TIMES = (0.0, 2.0, 3.0, 4.0, 8.0)


def sha256_file(path):
    h = hashlib.sha256()
    with open(str(path), 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


# ----------------------------------------------------------------------------- video
def decode_video(path):
    cap = cv2.VideoCapture(str(path))
    frames = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frames.append(frame)
    fps = cap.get(cv2.CAP_PROP_FPS)
    cap.release()
    return frames, fps


def ffprobe(path):
    out = subprocess.run(['ffprobe', '-v', 'error', '-count_frames', '-select_streams', 'v:0',
                          '-show_entries', 'stream=nb_read_frames,width,height,r_frame_rate:format=duration',
                          '-of', 'json', str(path)], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         universal_newlines=True, timeout=120)
    if out.returncode != 0:
        return None
    d = json.loads(out.stdout)
    st = d['streams'][0]
    return {'duration_s': float(d['format']['duration']), 'frames': int(st['nb_read_frames']),
            'width': st['width'], 'height': st['height'], 'r_frame_rate': st['r_frame_rate']}


# ------------------------------------------------------------------------ geometry
def pose_xyyaw(p):
    return (p['x'], p['y'], p['yaw'])


def box_world_vertices(pose, bbox):
    """8 world vertices of an actor bbox from its logged pose (yaw/pitch/roll)."""
    cx, cy, cz = bbox['center']
    ex, ey, ez = bbox['extent']
    yaw, pitch, roll = (math.radians(pose[k]) for k in ('yaw', 'pitch', 'roll'))
    cyw, syw, cp, sp, cr, sr = math.cos(yaw), math.sin(yaw), math.cos(pitch), math.sin(pitch), math.cos(roll), math.sin(roll)
    # Unreal rotation matrix (same as carla.Transform.transform)
    R = np.array([[cp * cyw, cyw * sp * sr - syw * cr, -cyw * sp * cr - syw * sr],
                  [cp * syw, syw * sp * sr + cyw * cr, -syw * sp * cr + cyw * sr],
                  [sp, -cp * sr, cp * cr]])
    local = np.array([[cx + sx * ex, cy + sy * ey, cz + sz * ez]
                      for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)])
    return local.dot(R.T) + np.array([pose['x'], pose['y'], pose['z']])


def project(points_world, cam_inv, cam_static):
    """Project world points; returns (uv Nx2, depth N)."""
    W, H, fov = cam_static['width'], cam_static['height'], cam_static['fov_deg']
    f = W / (2.0 * math.tan(math.radians(fov) / 2.0))
    P = np.hstack([points_world, np.ones((len(points_world), 1))])
    local = P.dot(np.array(cam_inv).T)[:, :3]  # x fwd, y right, z up
    depth = local[:, 0]
    with np.errstate(divide='ignore', invalid='ignore'):
        u = W / 2.0 + f * local[:, 1] / depth
        v = H / 2.0 - f * local[:, 2] / depth
    return np.stack([u, v], axis=1), depth


def box_region(points_world, cam_inv, cam_static):
    """Clipped pixel rectangle of projected points; visibility fraction & area."""
    W, H = cam_static['width'], cam_static['height']
    uv, depth = project(points_world, cam_inv, cam_static)
    if np.any(depth <= 0.3):
        return None
    x0, y0 = uv.min(axis=0)
    x1, y1 = uv.max(axis=0)
    full = max(1e-6, (x1 - x0) * (y1 - y0))
    cx0, cy0, cx1, cy1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    if cx1 <= cx0 or cy1 <= cy0:
        return {'rect': None, 'inside_fraction': 0.0, 'area_px': 0.0, 'depth_m': float(depth.mean())}
    area = (cx1 - cx0) * (cy1 - cy0)
    return {'rect': [int(cx0), int(cy0), int(math.ceil(cx1)), int(math.ceil(cy1))],
            'inside_fraction': float(area / full), 'area_px': float(area),
            'height_px': float(cy1 - cy0), 'depth_m': float(depth.mean())}


def crop(frame, rect, pad=0):
    x0, y0, x1, y1 = rect
    h, w = frame.shape[:2]
    return frame[max(0, y0 - pad):min(h, y1 + pad), max(0, x0 - pad):min(w, x1 + pad)]


def color_fractions(img):
    if img.size == 0:
        return {}
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0].astype(int), hsv[..., 1].astype(int), hsv[..., 2].astype(int)
    n = float(h.size)
    return {
        'blue': float(((h >= 100) & (h <= 130) & (s >= 90) & (v >= 40)).sum() / n),
        'orange': float(((h >= 5) & (h <= 24) & (s >= 120) & (v >= 90)).sum() / n),
        'white': float(((s <= 40) & (v >= 200)).sum() / n),
        'white_paint': float(((s <= 45) & (v >= 160)).sum() / n),
        'black': float((v <= 55).sum() / n),
        'red': float((((h <= 6) | (h >= 170)) & (s >= 110) & (v >= 70)).sum() / n),
        'red_lit': float((((h <= 8) | (h >= 168)) & (s >= 90) & (v >= 150)).sum() / n),
        'green_lit': float(((h >= 40) & (h <= 95) & (s >= 70) & (v >= 140)).sum() / n),
    }


def hue_share(img, color):
    """Share of saturated pixels whose hue matches color; and saturated-pixel fraction."""
    if img.size == 0:
        return 0.0, 0.0
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0].astype(int), hsv[..., 1].astype(int), hsv[..., 2].astype(int)
    sat = (s >= 80) & (v >= 40)
    n = int(sat.sum())
    if n == 0:
        return 0.0, 0.0
    match = ((h >= 100) & (h <= 130)) if color == 'blue' else ((h <= 8) | (h >= 165))
    return float((match & sat).sum()) / n, n / float(h.size)


# ------------------------------------------------------------------------ validator
class Validator(object):
    def __init__(self, spec, sim_dir, out_dir):
        self.spec, self.sim_dir, self.out_dir = spec, Path(sim_dir), Path(out_dir)
        self.results, self.notes = [], []
        self.status = json.loads((self.sim_dir / 'status.json').read_text())
        self.events = json.loads((self.sim_dir / 'events.json').read_text())
        self.video = self.sim_dir / 'video.mp4'
        self.ms = self.events['measurements']
        self.static = self.events['static']
        self.cam = self.static['camera']
        self.fps = spec['fps']
        self.frames, self.decoded_fps = decode_video(self.video)
        self.probe = ffprobe(self.video)
        self.cache = {}

    # helpers ---------------------------------------------------------------
    def add(self, rid, check, status, evidence, source='measured'):
        self.results.append(sc.check(rid, status, evidence, check, source))

    def pts(self, frames=None, who='ego'):
        frames = self.ms if frames is None else frames
        if who == 'ego':
            return [pose_xyyaw(m['ego']) for m in frames]
        return [pose_xyyaw(m['actors'][who]) for m in frames]

    def actor_region(self, name, k):
        m = self.ms[k]
        verts = box_world_vertices(m['actors'][name], self.static['actors'][name]['bbox'])
        return box_region(verts, m['camera_inverse_matrix'], self.cam)

    def rel(self, name, k):
        return sc.relative_position(pose_xyyaw(self.ms[k]['ego']),
                                    (self.ms[k]['actors'][name]['x'], self.ms[k]['actors'][name]['y']))

    def ego_front(self):
        b = self.static['ego']['bbox']
        return b['center'][0] + b['extent'][0]

    # checks ----------------------------------------------------------------
    def c_video_decodable(self, r):
        ok = self.probe is not None and len(self.frames) == len(self.ms) and len(self.frames) > 0
        self.add(r['id'], 'video_decodable', PASS if ok else FAIL,
                 {'decoded_frames': len(self.frames), 'logged_frames': len(self.ms), 'ffprobe': self.probe},
                 'rendered')

    def c_video_duration(self, r):
        d = self.probe['duration_s'] if self.probe else None
        ok = d is not None and abs(d - r['params']['duration_s']) <= 1.0 / self.fps + 1e-6
        self.add(r['id'], 'video_duration', PASS if ok else FAIL,
                 {'duration_s': d, 'expected_s': r['params']['duration_s']}, 'rendered')

    def c_frame_count(self, r):
        n = r['params']['frames']
        got = self.probe['frames'] if self.probe else None
        ok = got == n and len(self.ms) == n
        self.add(r['id'], 'frame_count', PASS if ok else FAIL,
                 {'ffprobe_frames': got, 'logged_frames': len(self.ms), 'expected': n}, 'rendered')

    def c_frame_alignment(self, r):
        bad = []
        for k, m in enumerate(self.ms):
            if abs(m['video_time_s'] - k / float(self.fps)) > 1e-6:
                bad.append(('video_time', k))
            if abs(m['image_timestamp_s'] - m['sim_time_s']) > 1e-3:
                bad.append(('image_vs_snapshot_time', k))
            if k and m['carla_frame'] != self.ms[k - 1]['carla_frame'] + 1:
                bad.append(('carla_frame_gap', k))
            if k and abs(m['sim_time_s'] - self.ms[k - 1]['sim_time_s'] - 1.0 / self.fps) > 2e-3:
                bad.append(('sim_dt', k))
        self.add(r['id'], 'frame_alignment', PASS if not bad else FAIL,
                 {'violations': bad[:10], 'timing_model': self.events.get('timing_model')})

    def c_no_teleport(self, r):
        ego_max = sc.max_step(self.pts())
        cam = [(m['camera']['x'], m['camera']['y'], m['camera']['yaw']) for m in self.ms]
        cam_max = sc.max_step(cam)
        lim = r['params'].get('max_step_m', 1.6)
        ok = ego_max <= lim and cam_max <= lim + 0.2
        self.add(r['id'], 'no_teleport', PASS if ok else FAIL,
                 {'max_ego_step_m': round(ego_max, 3), 'max_camera_step_m': round(cam_max, 3), 'limit_m': lim})

    def c_image_continuity(self, r):
        g = [cv2.cvtColor(cv2.resize(f, (160, 90)), cv2.COLOR_BGR2GRAY).astype(np.float32) for f in self.frames]
        diffs = [float(np.abs(a - b).mean()) for a, b in zip(g[:-1], g[1:])]
        if not diffs:
            return self.add(r['id'], 'image_continuity', FAIL, {'error': 'no frames'}, 'rendered')
        worst = max(diffs)
        k = int(np.argmax(diffs))
        status = FAIL if worst > 60 else (NEEDS_REVIEW if worst > 35 else PASS)
        self.add(r['id'], 'image_continuity', status,
                 {'max_mean_abs_diff': round(worst, 2), 'at_frame': k + 1,
                  'median_diff': round(float(np.median(diffs)), 2),
                  'thresholds': {'review': 35, 'fail': 60}}, 'rendered')

    def c_weather_clear(self, r):
        w = self.static['weather']
        ok = (w['precipitation'] == 0 and w['cloudiness'] <= 30 and w['fog_density'] <= 10
              and w['sun_altitude_angle'] >= 15 and w['wetness'] == 0)
        self.add(r['id'], 'weather_clear', PASS if ok else FAIL, w)

    def c_weather_rain(self, r):
        w = self.static['weather']
        self.add(r['id'], 'weather_rain', PASS if w['precipitation'] >= 30 else FAIL, w)

    def c_weather_night(self, r):
        w = self.static['weather']
        self.add(r['id'], 'weather_night', PASS if w['sun_altitude_angle'] < 0 else FAIL, w)

    def _direction(self, r, sign, name):
        p = r['params']
        seg = sc.interval_frames(self.ms, p['start_s'], p['end_s'])
        # frame k's speed is (s_k - s_{k-1}) * fps: the first frame measures the previous interval
        seg_v = [m for m in seg if m['video_time_s'] > p['start_s'] + 1e-6] or seg
        v = [m['signed_speed_mps'] for m in seg_v]
        good = sum(1 for x in v if sign * x > 0.05)
        wrong = sum(1 for x in v if sign * x < -0.05)
        first = seg[0]['ego'] if seg else None
        last = seg[-1]['ego'] if seg else None
        disp = 0.0
        if first and last:
            fx, fy = sc.forward_vec(first['yaw'])
            disp = (last['x'] - first['x']) * fx + (last['y'] - first['y']) * fy
        frac = good / float(len(v)) if v else 0.0
        ok = frac >= 0.8 and wrong == 0 and sign * disp >= 1.0
        self.add(r['id'], name, PASS if ok else FAIL,
                 {'interval_s': [p['start_s'], p['end_s']], 'frames': len(v),
                  'fraction_in_direction': round(frac, 3), 'frames_opposite': wrong,
                  'displacement_along_heading_m': round(disp, 3),
                  'speed_source': 'snapshot transform differences', 'motion_mode': self.events['motion_mode']})

    def c_motion_forward(self, r):
        self._direction(r, 1, 'motion_forward')

    def c_motion_reverse(self, r):
        self._direction(r, -1, 'motion_reverse')

    def _turn(self, r, want):
        p = r['params']
        ta, tb = p['start_s'], p['end_s']
        k0, k1 = sc.frame_index(ta, self.fps), min(len(self.ms) - 1, sc.frame_index(tb, self.fps))
        a, b = self.ms[k0]['ego'], self.ms[k1]['ego']
        d = sc.yaw_delta(a['yaw'], b['yaw'])
        direction = sc.turn_direction(a['yaw'], b['yaw'], (a['x'], a['y']), (b['x'], b['y']))
        tol = p.get('timing_tolerance_s', 1.0)
        outside = 0.0
        for m0, m1 in zip(self.ms[:-1], self.ms[1:]):
            if m1['video_time_s'] < ta - tol or m0['video_time_s'] > tb + tol:
                outside += abs(sc.yaw_delta(m0['ego']['yaw'], m1['ego']['yaw']))
        ok = direction == want and 65 <= abs(d) <= 115 and outside <= 10.0
        self.add(r['id'], 'motion_turn_' + want, PASS if ok else FAIL,
                 {'yaw_before_deg': a['yaw'], 'yaw_after_deg': b['yaw'], 'yaw_delta_deg': round(d, 2),
                  'classified_direction': direction, 'yaw_change_outside_interval_deg': round(outside, 2),
                  'convention': 'CARLA yaw clockwise from above: +delta = right; cross-checked '
                                'with lateral displacement along initial right vector'})

    def c_motion_turn_right(self, r):
        self._turn(r, 'right')

    def c_motion_turn_left(self, r):
        self._turn(r, 'left')

    def c_turn_visual_direction(self, r):
        """Independent rendered evidence: during a right turn image content moves LEFT."""
        p = r['params']
        k0, k1 = sc.frame_index(p['start_s'], self.fps), sc.frame_index(p['end_s'], self.fps)
        g = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).astype(np.float32) for f in self.frames]
        top = slice(0, int(self.cam['height'] * 0.45))  # buildings/sky: rotation dominates
        win = cv2.createHanningWindow((self.cam['width'], top.stop), cv2.CV_32F)
        shifts = []
        for k in range(max(1, k0 + 1), min(len(g), k1 + 1)):
            (dx, _), resp = cv2.phaseCorrelate(g[k - 1][top], g[k][top], win)
            shifts.append(dx)
        total = float(sum(shifts))
        want = p['action'].split('_')[1]
        expected_sign = -1 if want == 'right' else 1
        ok = expected_sign * total > 0.15 * self.cam['width']
        neg = sum(1 for s in shifts if expected_sign * s > 0)
        self.add(r['id'], 'turn_visual_direction', PASS if ok else NEEDS_REVIEW,
                 {'summed_horizontal_image_shift_px': round(total, 1),
                  'frames_shifting_expected_way': neg, 'frames': len(shifts),
                  'expected': 'negative (content moves left) for a right turn'}, 'rendered')

    def c_lane_membership(self, r):
        off = [k for k, m in enumerate(self.ms) if not m['lane'].get('on_driving_lane')]
        far = [k for k, m in enumerate(self.ms) if m['lane'].get('on_driving_lane') and
               not m['lane']['is_junction'] and m['lane']['center_offset_m'] > 0.65]
        self.add(r['id'], 'lane_membership', PASS if not off and not far else FAIL,
                 {'frames_off_driving_lane': off[:10], 'frames_far_from_lane_center': far[:10],
                  'lane_sequence': self._lane_sequence()})

    def _lane_sequence(self):
        seq = []
        for m in self.ms:
            L = m['lane']
            key = (L.get('road_id'), L.get('lane_id'), L.get('is_junction'))
            if not seq or seq[-1] != key:
                seq.append(key)
        return seq

    def c_stop_time(self, r):
        p = r['params']
        tol = p.get('timing_tolerance_s', 1.0)
        window = [m for m in self.ms if m['video_time_s'] < p['end_s'] - 1e-6]
        t_stop = sc.first_stop_time(window, p['start_s'] - tol)
        ok = t_stop is not None and abs(t_stop - p['start_s']) <= tol
        self.add(r['id'], 'stop_time', PASS if ok else FAIL,
                 {'requested_stop_s': p['start_s'], 'measured_stop_s': t_stop, 'tolerance_s': tol,
                  'threshold_mps': 0.1})

    def c_stationary_hold(self, r):
        p = r['params']
        end = p['end_s'] + (1 if p['end_s'] >= self.spec['duration_s'] - 1e-6 else 0)
        seg = sc.interval_frames(self.ms, p['start_s'] + p.get('timing_tolerance_s', 1.0), end)
        disp = sc.max_displacement(self.pts(seg))
        vmax = max([abs(m['signed_speed_mps']) for m in seg] or [0])
        ok = bool(seg) and disp <= 0.05 and vmax <= 0.05
        self.add(r['id'], 'stationary_hold', PASS if ok else FAIL,
                 {'window_s': [p['start_s'] + 1.0, p['end_s']], 'max_displacement_m': round(disp, 4),
                  'max_speed_mps': round(vmax, 4)})

    def c_camera_rigid(self, r):
        rel = []
        for m in self.ms:
            e, c = m['ego'], m['camera']
            lon, lat = sc.relative_position(pose_xyyaw(e), (c['x'], c['y']))
            rel.append((lon, lat, c['z'] - e['z'], sc.yaw_delta(e['yaw'], c['yaw'])))
        arr = np.array(rel)
        spread = arr.max(axis=0) - arr.min(axis=0)
        ok = spread[0] <= 0.02 and spread[1] <= 0.02 and spread[2] <= 0.02 and spread[3] <= 0.1
        self.add(r['id'], 'camera_rigid', PASS if ok else FAIL,
                 {'camera_offset_in_ego_frame_m': [round(x, 3) for x in arr.mean(axis=0)[:3]],
                  'spread_lon_lat_z_m_yaw_deg': [round(float(x), 4) for x in spread]})

    def c_no_heading_change(self, r):
        yaws = [m['ego']['yaw'] for m in self.ms]
        rng = max(abs(sc.yaw_delta(yaws[0], y)) for y in yaws)
        lim = r['params'].get('max_heading_change_deg', 2.0)
        self.add(r['id'], 'no_heading_change', PASS if rng <= lim else FAIL,
                 {'max_heading_change_deg': round(rng, 3), 'limit_deg': lim})

    def c_no_other_dynamic_actors(self, r):
        a, b = self.static.get('other_dynamic_actors_start'), self.static.get('other_dynamic_actors_end')
        ok = a == [] and b == []
        self.add(r['id'], 'no_other_dynamic_actors', PASS if ok else FAIL,
                 {'start': a, 'end': b, 'note': 'Parked level meshes are scenery, not actors'})

    def _light_dist(self, k):
        L = self.static['traffic_light']['location']
        e = self.ms[k]['ego']
        return math.hypot(L['x'] - e['x'], L['y'] - e['y']), sc.relative_position(pose_xyyaw(e), (L['x'], L['y']))

    def c_start_near_signal(self, r):
        d, (lon, lat) = self._light_dist(0)
        ok = d <= r['params'].get('max_start_distance_m', 35.0) and lon > 0
        self.add(r['id'], 'start_near_signal', PASS if ok else FAIL,
                 {'distance_m': round(d, 2), 'longitudinal_m': round(lon, 2), 'lateral_m': round(lat, 2)})

    def c_moving_away_from_signal(self, r):
        rev = [a for a in self.spec['timeline'] if a['action'] == 'reverse']
        k1 = sc.frame_index(rev[0]['end'], self.fps) if rev else len(self.ms) - 1
        d0, _ = self._light_dist(0)
        d1, _ = self._light_dist(min(k1, len(self.ms) - 1))
        ok = d1 - d0 >= 1.0
        self.add(r['id'], 'moving_away_from_signal', PASS if ok else FAIL,
                 {'distance_start_m': round(d0, 2), 'distance_after_reverse_m': round(d1, 2)})

    def expected_signal(self, t):
        state = None
        for e in self.spec['environment_events']:
            if e['time_s'] <= t + 1e-6:
                state = e['state']
        return state

    def c_signal_state_log(self, r):
        lag_ok = 0.2
        mism = [(m['video_time_s'], m['traffic_light_state'], self.expected_signal(m['video_time_s']))
                for m in self.ms if m['traffic_light_state'] != self.expected_signal(m['video_time_s'])]
        changes = [e['time_s'] for e in self.spec['environment_events'][1:]]
        bad = [x for x in mism if not any(0 <= x[0] - t < lag_ok - 1e-6 for t in changes)]
        lags = []
        for e in self.spec['environment_events'][1:]:
            first = next((m['video_time_s'] for m in self.ms
                          if m['video_time_s'] >= e['time_s'] - 1e-6 and m['traffic_light_state'] == e['state']), None)
            lags.append({'state': e['state'], 'scheduled_s': e['time_s'], 'first_logged_s': first,
                         'lag_s': None if first is None else round(first - e['time_s'], 3)})
        self.add(r['id'], 'signal_state_log', PASS if not bad else FAIL,
                 {'measured_transitions': lags, 'allowed_application_lag_s': lag_ok, 'mismatches_outside_lag': bad[:10],
                  'executed': self.events['environment_events_executed'],
                  'note': 'Simulator state only; see signal_color_rendered for video evidence'})
        return
        self.add(r['id'], 'signal_state_log', PASS if not bad else FAIL,
                 {'mismatches': bad[:10], 'executed': self.events['environment_events_executed'],
                  'note': 'Simulator state only; see signal_color_rendered for video evidence'})

    def _signal_frames(self):
        if 'signal' in self.cache:
            return self.cache['signal']
        boxes = self.static['traffic_light']['light_boxes_world_vertices']
        out = []
        for k, m in enumerate(self.ms):
            best = None
            for bi, verts in enumerate(boxes):
                reg = box_region(np.array(verts), m['camera_inverse_matrix'], self.cam)
                if not reg or not reg['rect'] or reg['inside_fraction'] < 0.99:
                    continue
                fr = color_fractions(crop(self.frames[k], reg['rect'], pad=1))
                lit = fr.get('red_lit', 0) + fr.get('green_lit', 0)
                cand = dict(reg, box=bi, colors=fr, lit=lit)
                if best is None or (lit, reg['area_px']) > (best['lit'], best['area_px']):
                    best = dict(cand, max_head_height_px=max(reg['height_px'], (best or {}).get('max_head_height_px', 0)))
                else:
                    best['max_head_height_px'] = max(best['max_head_height_px'], reg['height_px'])
            out.append(best)
        self.cache['signal'] = out
        return out

    def _signal_window(self, sf):
        """Frames before the ego front reaches the stop line (a crossing car passes under the light)."""
        line = (self.static.get('path') or {}).get('stop_line_s')
        if line is None or self.ms[0].get('path_s') is None:
            return sf, None
        fs = self._front_s()
        k = next((i for i, f in enumerate(fs) if f >= line), len(sf))
        return sf[:k], (k / float(self.fps) if k < len(sf) else None)

    def c_signal_in_view(self, r):
        sf, cut = self._signal_window(self._signal_frames())
        inview = [s for s in sf if s is not None]
        hmin = min([s['max_head_height_px'] for s in inview] or [0])
        if len(inview) < len(sf):
            status = FAIL
        elif hmin >= 20:
            status = PASS
        elif hmin >= 10:
            status = NEEDS_REVIEW
        else:
            status = FAIL
        self.add(r['id'], 'signal_in_view', status,
                 {'frames_with_light_head_fully_in_view': len(inview), 'frames': len(sf),
                  'checked_until_s': cut,
                  'min_light_head_height_px': round(hmin, 1),
                  'thresholds_px': {'pass': 20, 'review': 10}}, 'rendered')

    def is_night(self):
        return self.static.get('weather', {}).get('sun_altitude_angle', 45) < 0

    @staticmethod
    def lamp_scores_night(img):
        """At night lit lamps are saturated and the housing is dark: red top, yellow middle, green bottom."""
        if img.size == 0 or img.shape[0] < 6:
            return 0.0, 0.0, 0.0
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        h, s, v = hsv[..., 0].astype(int), hsv[..., 1].astype(int), hsv[..., 2].astype(int)
        n = h.shape[0]
        top, mid, bot = slice(0, n * 2 // 5), slice(n // 3, n * 2 // 3), slice(n * 3 // 5, n)
        red = float((((h[top] <= 8) | (h[top] >= 165)) & (s[top] >= 100) & (v[top] >= 120)).mean())
        yel = float(((h[mid] >= 18) & (h[mid] <= 35) & (s[mid] >= 100) & (v[mid] >= 120)).mean())
        grn = float(((h[bot] >= 40) & (h[bot] <= 95) & (s[bot] >= 80) & (v[bot] >= 100)).mean())
        return red, yel, grn

    @staticmethod
    def lamp_scores(img):
        """Position-aware lamp scores for a vertical head (red lamp top, green bottom).

        Calibrated on Town10HD at ClearNoon: lit lamps render desaturated (pink-orange
        top lamp / pale green-white bottom lamp) against the yellow housing.
        """
        c = img.astype(int)
        if c.size == 0 or c.shape[0] < 6:
            return 0.0, 0.0
        B, G, R = c[..., 0], c[..., 1], c[..., 2]
        h = c.shape[0]
        top, bot = slice(0, h * 2 // 5), slice(h * 3 // 5, h)
        red = float(((R[top] >= 200) & (R[top] - G[top] >= 35) & (B[top] >= 95)).mean())
        green = float(((G[bot] >= 215) & (G[bot] >= R[bot] - 3) & (B[bot] >= 150)).mean())
        return red, green

    def rendered_signal(self, k, s):
        if s is None:
            return None, (0.0, 0.0)
        if self.is_night():
            red, yel, grn = self.lamp_scores_night(crop(self.frames[k], s['rect']))
            best = max((red, 'Red'), (yel, 'Yellow'), (grn, 'Green'))
            return (best[1] if best[0] >= 0.03 else None), (red, grn)
        red, green = self.lamp_scores(crop(self.frames[k], s['rect']))
        if red >= 0.04 and red > 2 * green:
            return 'Red', (red, green)
        if green >= 0.02 and green > red:
            return 'Green', (red, green)
        return None, (red, green)

    def c_signal_color_rendered(self, r):
        sf, _cut = self._signal_window(self._signal_frames())
        events = self.spec['environment_events']
        tol = 1.0
        seen_all, phases, rows = [], {}, []
        for k, (m, s) in enumerate(zip(self.ms, sf)):
            exp = self.expected_signal(m['video_time_s'])
            seen, sc_ = self.rendered_signal(k, s)
            seen_all.append(seen)
            # frames just after a scheduled change are judged by the transition-time check
            settling = any(0 < m['video_time_s'] - e['time_s'] < 0.5 for e in events[1:])
            if not settling and (exp != 'Yellow' or self.is_night()):
                ph = phases.setdefault(exp, [0, 0])
                ph[0] += int(seen == exp)
                ph[1] += 1
            if k % 10 == 0 or settling:
                rows.append((m['video_time_s'], exp, seen, round(sc_[0], 3), round(sc_[1], 3)))
        transitions = []
        yellow = any(e['state'] == 'Yellow' for e in events) and not self.is_night()
        for e in events[1:]:
            if e['state'] == 'Yellow' and not self.is_night():
                transitions.append({'state': 'Yellow', 'scheduled_s': e['time_s'], 'first_rendered_s': None,
                                    'within_tolerance': None, 'note': 'not auto-classifiable (yellow housing)'})
                continue
            k_req = sc.frame_index(e['time_s'], self.fps)
            k_seen = next((k for k in range(max(0, k_req - int(tol * self.fps)), len(seen_all))
                           if all(x == e['state'] for x in seen_all[k:k + 3])), None)
            t_seen = k_seen / float(self.fps) if k_seen is not None else None
            transitions.append({'state': e['state'], 'scheduled_s': e['time_s'], 'first_rendered_s': t_seen,
                                'within_tolerance': t_seen is not None and abs(t_seen - e['time_s']) <= tol})
        phase_ok = all(n and a / float(n) >= 0.9 for a, n in phases.values())
        trans_ok = all(t['within_tolerance'] for t in transitions if t['within_tolerance'] is not None)
        agree = sum(a for a, _ in phases.values())
        total = sum(n for _, n in phases.values())
        status = PASS if phase_ok and trans_ok else (NEEDS_REVIEW if total and agree / float(total) >= 0.5 else FAIL)
        if status == PASS and yellow:
            status = NEEDS_REVIEW  # yellow phases need human confirmation
        self.add(r['id'], 'signal_color_rendered', status,
                 {'per_phase_agreement': {k: '%d/%d' % tuple(v) for k, v in phases.items()},
                  'transitions': transitions,
                  'samples_time_expected_seen_redscore_greenscore': rows[:40],
                  'method': 'lamp-position colour scores inside projected light-head box',
                  'caveat': 'Lit lamps render desaturated at noon; low contrast. See signal_zoom.png.'},
                 'rendered')

    def signal_zoom(self):
        sf = self._signal_frames()
        tiles = []
        for t in (0.0, 5.0, 10.9, 11.0, 11.1, 11.5, 12.0, self.spec['duration_s'] - 0.1):
            k = min(len(sf) - 1, sc.frame_index(t, self.fps))
            if sf[k] is None:
                continue
            img = cv2.resize(crop(self.frames[k], sf[k]['rect'], pad=2), (60, 90), interpolation=cv2.INTER_NEAREST)
            cv2.putText(img, '%.1f' % t, (2, 86), cv2.FONT_HERSHEY_SIMPLEX, 0.35, (255, 255, 255), 1)
            tiles.append(img)
        if tiles:
            cv2.imwrite(str(self.out_dir / 'signal_zoom.png'), np.hstack(tiles))

    def _actor(self, r):
        return r['params']['actor']

    def c_actor_present(self, r):
        a = self._actor(r)
        present = a in self.static['actors'] and all(a in m['actors'] for m in self.ms)
        info = self.static['actors'].get(a, {})
        self.add(r['id'], 'actor_present', PASS if present else FAIL,
                 {'actor': a, 'type_id': info.get('type_id'), 'logged_every_frame': present})

    def c_actor_stationary(self, r):
        a = self._actor(r)
        if a not in self.static['actors']:
            return self.add(r['id'], 'actor_stationary', FAIL, {'actor': a, 'error': 'missing'})
        p = self.pts(who=a)
        self.add(r['id'], 'actor_stationary', PASS if sc.is_stationary(p) else FAIL,
                 {'actor': a, 'max_displacement_m': round(sc.max_displacement(p), 4)})

    def c_actor_ahead_same_lane(self, r):
        a = self._actor(r)
        lon, lat = self.rel(a, 0)
        ok = lon > 0 and abs(lat) <= 0.75
        self.add(r['id'], 'actor_ahead_same_lane', PASS if ok else FAIL,
                 {'actor': a, 'longitudinal_m': round(lon, 2), 'lateral_m': round(lat, 2)})

    def _final_crop(self, a):
        k = len(self.ms) - 1
        reg = self.actor_region(a, k)
        if not reg or not reg['rect']:
            return reg, None
        return reg, crop(self.frames[k], reg['rect'])

    def c_actor_color_rendered(self, r):
        a = self._actor(r)
        reg, img = self._final_crop(a)
        if img is None:
            return self.add(r['id'], 'actor_color_rendered', FAIL, {'actor': a, 'error': 'not in final frame'},
                            'rendered')
        fr = color_fractions(img)
        color = r['params'].get('color')
        if color in ('blue', 'red'):
            share, sat = hue_share(img, color)
            ok = share >= 0.6 and sat >= 0.08
            ev = {'%s_share_of_saturated_pixels' % color: round(share, 3), 'saturated_fraction': round(sat, 3),
                  'thresholds': {'share': 0.6, 'saturated_fraction': 0.08}}
        elif color == 'black':
            ok = fr['black'] >= 0.20
            ev = {'black_fraction': round(fr['black'], 3), 'threshold': 0.20}
        elif color == 'white':
            ok = fr['white_paint'] >= 0.20
            ev = {'white_fraction': round(fr['white_paint'], 3), 'threshold': 0.20}
        elif color == 'orange':  # plain orange cone
            ok = fr['orange'] >= 0.08
            ev = {'orange_fraction': round(fr['orange'], 3), 'threshold': 0.08}
        else:  # cone: need both orange and white
            ok = fr['orange'] >= 0.10 and fr['white'] >= 0.05
            ev = {'orange_fraction': round(fr['orange'], 3), 'white_fraction': round(fr['white'], 3),
                  'thresholds': {'orange': 0.10, 'white': 0.05}}
        ev.update({'actor': a, 'final_frame_rect': reg['rect'],
                   'requested': r['params'].get('color') or r['params'].get('asset')})
        self.add(r['id'], 'actor_color_rendered', PASS if ok else FAIL, ev, 'rendered')

    def c_asset_appearance(self, r):
        res = self.static.get('asset_resolution') or {}
        if res.get('substitute'):
            return self.add(r['id'], 'asset_appearance', BLOCKED,
                            {'requested': res.get('requested'), 'used': res.get('blueprint_used'),
                             'blocker': res.get('blocker')}, 'provenance')
        self.add(r['id'], 'asset_appearance', PASS, res, 'provenance')

    def _visible(self, a, k, min_area):
        reg = self.actor_region(a, k)
        return bool(reg and reg['rect'] and reg['inside_fraction'] >= 0.5 and reg['area_px'] >= min_area), reg

    def c_actor_visible(self, r):
        a = self._actor(r)
        vis = [self._visible(a, k, 300)[0] for k in range(len(self.ms))]
        frac = sum(vis) / float(len(vis))
        need = r['params'].get('min_visible_fraction', 0.6)
        self.add(r['id'], 'actor_visible', PASS if frac >= need else FAIL,
                 {'actor': a, 'visible_fraction': round(frac, 3), 'required': need,
                  'method': 'projected 3D bbox >=50% inside image and >=300 px; occlusion not modelled'},
                 'rendered')

    def c_actor_visible_final(self, r):
        a = self._actor(r)
        ok, reg = self._visible(a, len(self.ms) - 1, 150)
        evidence = {'actor': a, 'final_region': reg}
        if ok:
            fr = color_fractions(crop(self.frames[-1], reg['rect']))
            spec_actor = [x for x in self.spec.get('actors', []) if x['id'] == a]
            color = ((spec_actor[0].get('appearance') or {}).get('color') if spec_actor else None) or 'blue'
            if a != 'cone' and color in ('blue', 'red'):
                share, sat = hue_share(crop(self.frames[-1], reg['rect']), color)
                evidence.update({'%s_share_of_saturated_pixels' % color: round(share, 3), 'saturated_fraction': round(sat, 3)})
                ok = share >= 0.6 and sat >= 0.05
            else:
                key = {'white': 'white_paint'}.get(color, color) if a != 'cone' else 'orange'
                evidence['%s_fraction' % key] = round(fr[key], 3)
                ok = fr[key] >= (0.08 if a == 'cone' else 0.10)  # object pixels really rendered (not occluded)
        self.add(r['id'], 'actor_visible_final', PASS if ok else FAIL, evidence, 'rendered')

    def c_roadside_placement(self, r):
        lead = 'lead_vehicle'
        a = self._actor(r)
        e0 = pose_xyyaw(self.ms[0]['actors'][lead])
        lon, lat = sc.relative_position(e0, (self.ms[0]['actors'][a]['x'], self.ms[0]['actors'][a]['y']))
        ok = lat >= 2.5
        self.add(r['id'], 'roadside_placement', PASS if ok else FAIL,
                 {'relative_to_lead_longitudinal_m': round(lon, 2), 'lateral_right_m': round(lat, 2)})

    def _moving_end(self):
        stops = [a for a in self.spec['timeline'] if a['action'] == 'stop']
        return float(stops[0]['start']) if stops else self.spec['duration_s']

    def c_approach_decreasing_distance(self, r):
        a = self._actor(r)
        t_end = self._moving_end()
        dist = [math.hypot(m['actors'][a]['x'] - m['ego']['x'], m['actors'][a]['y'] - m['ego']['y'])
                for m in self.ms]
        k_end = min(len(dist) - 1, sc.frame_index(t_end, self.fps))
        # approach phase = after the last turn (if any) until the stop
        turns = [x for x in self.spec['timeline'] if x['action'].startswith('turn')]
        k_start = sc.frame_index(float(turns[-1]['end']), self.fps) if turns else 0
        if r['params'].get('approach_window_s'):
            w0, w1 = r['params']['approach_window_s']
            k_start, k_end = sc.frame_index(w0, self.fps), min(len(dist) - 1, sc.frame_index(w1, self.fps))
            t_end = w1
        seg = dist[k_start:k_end + 1]
        increases = sum(1 for x, y in zip(seg[:-1], seg[1:]) if y > x + 0.05)
        ok = seg[0] - seg[-1] >= 3.0 and increases == 0
        self.add(r['id'], 'approach_decreasing_distance', PASS if ok else FAIL,
                 {'actor': a, 'window_s': [k_start / float(self.fps), t_end],
                  'distance_start_m': round(seg[0], 2), 'distance_end_m': round(seg[-1], 2),
                  'frames_with_increase': increases})

    def c_front_clearance(self, r):
        a = self._actor(r)
        tgt = self.static['actors'][a]['bbox']['extent'][0]
        k_stop = sc.frame_index(self._moving_end(), self.fps)
        k_last = len(self.ms)
        if r['params'].get('clearance_window_s'):
            c0, c1 = r['params']['clearance_window_s']
            k_stop, k_last = sc.frame_index(c0, self.fps), min(len(self.ms), sc.frame_index(c1, self.fps))
        gaps = []
        for k in range(min(k_stop, len(self.ms) - 1), k_last):
            lon, _ = self.rel(a, k)
            gaps.append(sc.front_clearance(lon, self.ego_front(), tgt))
        # also: never passed it at any time after the turn
        g_min = min(gaps)
        lo, hi = r['params'].get('min_clearance_m', 0.5), r['params'].get('max_clearance_m', 10.0)
        ok = lo <= g_min and (hi is None or max(gaps) <= hi)
        self.add(r['id'], 'front_clearance', PASS if ok else FAIL,
                 {'actor': a, 'min_gap_m': round(g_min, 3), 'final_gap_m': round(gaps[-1], 3),
                  'allowed_m': [lo, hi], 'definition': 'ego front bumper to actor bbox rear face, along ego heading'})

    def c_remains_ahead(self, r):
        a = self._actor(r)
        k_from = sc.frame_index(self._moving_end(), self.fps)
        if r['params'].get('remains_ahead_from_s') is not None:
            k_from = sc.frame_index(r['params']['remains_ahead_from_s'], self.fps)
        bad = []
        for k in range(min(k_from, len(self.ms) - 1), len(self.ms)):
            lon, lat = self.rel(a, k)
            if not (lon > self.ego_front() and abs(lat) <= 1.75):
                bad.append((self.ms[k]['video_time_s'], round(lon, 2), round(lat, 2)))
        self.add(r['id'], 'remains_ahead', PASS if not bad else FAIL,
                 {'actor': a, 'from_s': k_from / float(self.fps), 'violations': bad[:10]})

    def c_centered_in_lane(self, r):
        cl = self.static.get('cone_lane') or {}
        chain = self.static.get('cone_lane_chain') or []
        final_lane = self.ms[-1]['lane']
        final_key = [final_lane.get('road_id'), final_lane.get('section_id'), final_lane.get('lane_id')]
        cone_key = [cl.get('road_id'), cl.get('section_id'), cl.get('lane_id')]
        lim = r['params'].get('max_lateral_offset_m', 0.35)
        _, lat = self.rel(self._actor(r), len(self.ms) - 1)
        ok = (cl.get('on_driving_lane') and cl.get('center_offset_m', 99) <= lim and
              bool(chain) and chain[0] == final_key and cone_key in chain and abs(lat) <= lim + 0.2)
        self.add(r['id'], 'centered_in_lane', PASS if ok else FAIL,
                 {'cone_lane': cl, 'ego_final_lane': final_key, 'successor_chain_route_end_to_cone': chain,
                  'cone_lateral_offset_from_ego_axis_m': round(lat, 3), 'limit_m': lim})

    def _gap(self, a, k):
        lon, _ = self.rel(a, k)
        return sc.front_clearance(lon, self.ego_front(), self.static['actors'][a]['bbox']['extent'][0])

    def c_initial_gap(self, r):
        a, want = self._actor(r), r['params']['initial_gap_m']
        g = self._gap(a, 0)
        tol = max(1.5, 0.15 * want)
        self.add(r['id'], 'initial_gap', PASS if abs(g - want) <= tol else FAIL,
                 {'actor': a, 'measured_m': round(g, 2), 'requested_m': want, 'tolerance_m': round(tol, 2)})

    def c_final_gap(self, r):
        a, want = self._actor(r), r['params']['final_gap_m']
        c0, c1 = r['params']['clearance_window_s']
        ks = range(sc.frame_index(c0, self.fps), min(len(self.ms), sc.frame_index(c1, self.fps)))
        g = min(self._gap(a, k) for k in ks)
        tol = max(1.5, 0.15 * want)
        self.add(r['id'], 'final_gap', PASS if abs(g - want) <= tol else FAIL,
                 {'actor': a, 'measured_min_gap_in_stop_m': round(g, 2), 'requested_m': want,
                  'tolerance_m': round(tol, 2), 'window_s': [c0, c1]})

    def _front_s(self):
        return [m['path_s'] + self.ego_front() for m in self.ms]

    def c_no_spawned_obstacles(self, r):
        a = self.static.get('actors', {})
        self.add(r['id'], 'no_spawned_obstacles', PASS if not a else FAIL, {'spawned_actors_besides_ego': list(a)})

    def c_level_vehicles_hidden(self, r):
        n = self.static.get('level_vehicles_hidden')
        self.add(r['id'], 'level_vehicles_hidden', PASS if n else FAIL,
                 {'map_parked_vehicles_hidden': n, 'note': 'Town10HD level-placed vehicles disabled for the clip'})

    def c_no_signal_events(self, r):
        ex = self.events.get('environment_events_executed', [])
        rq = self.events.get('environment_events_requested', [])
        self.add(r['id'], 'no_signal_events', PASS if not ex and not rq else FAIL,
                 {'requested': rq, 'executed': ex, 'note': 'map traffic lights run their normal cycle'})

    def c_stop_line_not_crossed(self, r):
        line = (self.static.get('path') or {}).get('stop_line_s')
        if line is None:
            return self.add(r['id'], 'stop_line_not_crossed', FAIL, {'error': 'no stop line logged'})
        fs = self._front_s()
        if r['params'].get('window_s'):
            w0, w1 = r['params']['window_s']
            fs = [f for f, m in zip(fs, self.ms) if w0 - 1e-6 <= m['video_time_s'] < w1 - 1e-6]
        mx = max(fs)
        self.add(r['id'], 'stop_line_not_crossed', PASS if mx < line else FAIL,
                 {'stop_line_s_m': round(line, 2), 'max_front_bumper_s_m': round(mx, 2),
                  'margin_m': round(line - mx, 2)})

    def c_start_to_stop_line(self, r):
        line = (self.static.get('path') or {}).get('stop_line_s')
        want = r['params']['start_to_stop_line_m']
        got = None if line is None else line - self.ms[0]['path_s']
        ok = got is not None and abs(got - want) <= 1.5
        self.add(r['id'], 'start_to_stop_line', PASS if ok else FAIL,
                 {'requested_m': want, 'measured_m': got, 'tolerance_m': 1.5,
                  'definition': 'ego origin to stop line along the lane at t=0'})

    def c_stop_line_crossed(self, r):
        line = (self.static.get('path') or {}).get('stop_line_s')
        if line is None:
            return self.add(r['id'], 'stop_line_crossed', FAIL, {'error': 'no stop line logged'})
        mx = max(self._front_s())
        self.add(r['id'], 'stop_line_crossed', PASS if mx > line + 0.5 else FAIL,
                 {'stop_line_s_m': round(line, 2), 'max_front_bumper_s_m': round(mx, 2)})

    def c_crosses_junction(self, r):
        a, b = r['params']['interval_s']
        tol = r['params'].get('timing_tolerance_s', 1.0)
        jf = [m['video_time_s'] for m in self.ms if m['lane'].get('is_junction')]
        ok = bool(jf) and jf[0] >= a - tol and jf[0] <= a + tol and jf[-1] <= b + tol and jf[-1] >= b - tol - 1.0
        yaws = [m['ego']['yaw'] for m in self.ms]
        straight = max(abs(sc.yaw_delta(yaws[0], y)) for y in yaws) <= 12
        self.add(r['id'], 'crosses_junction', PASS if ok and straight else FAIL,
                 {'requested_interval_s': [a, b], 'in_junction_first_s': jf[0] if jf else None,
                  'in_junction_last_s': jf[-1] if jf else None, 'heading_stays_straight': straight})

    # ---------------------------------------------------------------------------------
    def evidence_images(self):
        dur = self.spec['duration_s']
        times = sorted(set([t for t in KEY_TIMES if t < dur] + [dur / 2.0, dur - 2.0, dur - 1.0 / self.fps]))
        tiles = []
        for t in times:
            k = min(len(self.frames) - 1, sc.frame_index(t, self.fps))
            img = self.frames[k].copy()
            for name in self.static.get('actors', {}):
                reg = self.actor_region(name, k)
                if reg and reg['rect']:
                    x0, y0, x1, y1 = reg['rect']
                    cv2.rectangle(img, (x0, y0), (x1, y1), (0, 255, 255), 1)
            if 'traffic_light' in self.static:
                s = self._signal_frames()[k]
                if s:
                    x0, y0, x1, y1 = s['rect']
                    cv2.rectangle(img, (x0 - 2, y0 - 2), (x1 + 2, y1 + 2), (255, 0, 255), 1)
            m = self.ms[k]
            label = 't=%.1fs %s v=%.1f yaw=%.0f' % (m['video_time_s'], m['command'], m['signed_speed_mps'],
                                                     m['ego']['yaw'])
            cv2.putText(img, label, (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 3)
            cv2.putText(img, label, (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
            cv2.imwrite(str(self.out_dir / ('frame_%05.1fs.png' % t)), img)
            tiles.append(cv2.resize(img, (320, 180)))
        while len(tiles) % 4:
            tiles.append(np.zeros_like(tiles[0]))
        rows = [np.hstack(tiles[i:i + 4]) for i in range(0, len(tiles), 4)]
        cv2.imwrite(str(self.out_dir / 'contact_sheet.png'), np.vstack(rows))
        return [round(t, 2) for t in times]

    def run(self):
        self.out_dir.mkdir(parents=True, exist_ok=True)
        for r in self.spec['requirements']:
            for c in r['checks']:
                fn = getattr(self, 'c_' + c, None)
                if fn is None:
                    self.add(r['id'], c, BLOCKED, {'error': 'check not implemented'}, 'validator')
                    continue
                try:
                    fn(r)
                except Exception as exc:  # a crashing check is a FAIL with evidence, never a PASS
                    self.add(r['id'], c, FAIL, {'error': '%s: %s' % (type(exc).__name__, exc)}, 'validator')
        per_req = []
        for r in self.spec['requirements']:
            rs = [x for x in self.results if x['requirement_id'] == r['id']]
            statuses = [x['status'] for x in rs]
            if r['status'] == 'blocked':
                st = BLOCKED
            elif r['status'] == 'review':
                st = NEEDS_REVIEW
            elif not rs:
                st = BLOCKED
            elif FAIL in statuses:
                st = FAIL
            elif BLOCKED in statuses:
                st = BLOCKED
            elif NEEDS_REVIEW in statuses:
                st = NEEDS_REVIEW
            else:
                st = PASS
            entry = {'requirement_id': r['id'], 'text': r['text'], 'status': st,
                     'checks': [x['check'] + ':' + x['status'] for x in rs]}
            if r.get('blocker'):
                entry['blocker'] = r['blocker']
            per_req.append(entry)
        return per_req


def apply_reviews(per_req, review_file, exp_id):
    """Human visual-review decisions resolve NEEDS_REVIEW; waivers are recorded, never silent."""
    if not review_file or not Path(review_file).exists():
        return per_req, []
    data = json.loads(Path(review_file).read_text()).get(exp_id, {})
    applied = []
    for e in per_req:
        d = data.get(e['requirement_id'])
        if not d:
            continue
        if e['status'] == NEEDS_REVIEW and d.get('decision') in (PASS, FAIL):
            applied.append(dict(d, requirement_id=e['requirement_id'], previous=e['status']))
            e['status'] = d['decision']
            e['review'] = d
        elif e['status'] in (FAIL, BLOCKED) and d.get('decision') == 'WAIVED' and d.get('reason'):
            applied.append(dict(d, requirement_id=e['requirement_id'], previous=e['status']))
            e['status'] = 'WAIVED'
            e['review'] = d
    return per_req, applied


def validate(spec, sim_dir, out_dir, review_file=None):
    sim_dir, out_dir = Path(sim_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    status_path = sim_dir / 'status.json'
    base = {'experiment_id': spec['id'], 'sim_dir': str(sim_dir.resolve()),
            'validator_sha256': sha256_file(__file__)}
    if not status_path.exists():
        report = dict(base, verdict='INVALID', reason='No status.json: run did not finish (partial/failed)')
    else:
        st = json.loads(status_path.read_text())
        problems = []
        if st.get('outcome') != 'completed':
            problems.append('simulation outcome=%s: %s' % (st.get('outcome'), st.get('error')))
        for name in ('video.mp4', 'events.json'):
            rec = st.get('outputs', {}).get(name)
            p = sim_dir / name
            if not rec or not p.exists():
                problems.append('missing ' + name)
            elif sha256_file(p) != rec['sha256']:
                problems.append('%s changed after the run (hash mismatch): stale or replaced file' % name)
        if (sim_dir / 'video.partial.mp4').exists():
            problems.append('partial video present')
        if problems:
            report = dict(base, verdict='INVALID', reason='; '.join(problems), provenance=st)
        else:
            v = Validator(spec, sim_dir, out_dir)
            per_req = v.run()
            per_req, applied = apply_reviews(per_req, review_file, spec['id'])
            statuses = [e['status'] for e in per_req]
            if any(s in (FAIL, BLOCKED) for s in statuses):
                verdict = 'INVALID'
            elif NEEDS_REVIEW in statuses:
                verdict = 'NEEDS_REVIEW'
            elif 'WAIVED' in statuses:
                verdict = 'VALID_WITH_WAIVERS'
            else:
                verdict = 'VALID'
            sheet_times = v.evidence_images()
            if 'traffic_light' in v.static:
                v.signal_zoom()
            report = dict(base, verdict=verdict,
                          eligible_for_model_evaluation=verdict == 'VALID',
                          provenance={k: st.get(k) for k in ('script', 'script_sha256', 'spec_sha256',
                                                              'map', 'carla_server_version', 'started_utc',
                                                              'ended_utc', 'outputs')},
                          video={'path': str((sim_dir / 'video.mp4').resolve()),
                                 'sha256': sha256_file(sim_dir / 'video.mp4'), 'ffprobe': v.probe},
                          motion_mode=v.events.get('motion_mode'),
                          runner_notes=v.events.get('runner_notes'),
                          requirements=per_req, reviews_applied=applied,
                          checks=v.results, evidence_images={'contact_sheet': str(out_dir / 'contact_sheet.png'),
                                                             'key_frame_times_s': sheet_times},
                          visual_verification='Automated pixel checks only. Human review of '
                                              'contact_sheet.png / video still recommended.')
    (out_dir / 'validation.json').write_text(json.dumps(report, indent=2, default=float))
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--spec', required=True)
    ap.add_argument('--experiment-id', required=True)
    ap.add_argument('--sim-dir', required=True)
    ap.add_argument('--out-dir', required=True)
    ap.add_argument('--reviews', help='JSON with human review decisions / waivers')
    args = ap.parse_args()
    specs = {s['id']: s for s in json.loads(Path(args.spec).read_text())['experiments']}
    rep = validate(specs[args.experiment_id], args.sim_dir, args.out_dir, args.reviews)
    print(args.experiment_id, 'VERDICT:', rep['verdict'], rep.get('reason', ''))
    for e in rep.get('requirements', []):
        print('  %-7s %-13s %s' % (e['requirement_id'], e['status'], ', '.join(
            c for c in e['checks'] if not c.endswith(':PASS')) or ''))


if __name__ == '__main__':
    main()
