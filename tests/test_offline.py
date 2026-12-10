"""Offline tests: no CARLA server, no GPU, no network.

Run:  ~/miniconda3/bin/python -m unittest tests/test_offline.py -v
      (sim_checks / spec_compiler parts also run under carla37 Python 3.7)
"""
import copy
import json
import math
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'automation'))
import sim_checks as sc  # noqa: E402
import spec_compiler  # noqa: E402

try:
    import numpy as np  # noqa: F401
    import cv2  # noqa: F401
    import validate_run as V
    HAVE_CV = True
except ImportError:
    HAVE_CV = False

GOOD = [{'start': 0, 'end': 2, 'action': 'forward'}, {'start': 2, 'end': 4, 'action': 'turn_right'},
        {'start': 4, 'end': 8, 'action': 'forward'}, {'start': 8, 'end': 15, 'action': 'stop'}]


class TimelineSchema(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(sc.validate_timeline(GOOD, 15), [])

    def test_gap_overlap_and_coverage(self):
        bad = copy.deepcopy(GOOD)
        bad[1]['start'] = 2.5
        self.assertTrue(any('gap' in e for e in sc.validate_timeline(bad, 15)))
        self.assertTrue(any('end at duration' in e for e in sc.validate_timeline(GOOD, 16)))
        late = copy.deepcopy(GOOD)
        late[0]['start'] = 0.5
        self.assertTrue(any('start at 0' in e for e in sc.validate_timeline(late, 15)))

    def test_non_finite_unsupported_misaligned(self):
        bad = copy.deepcopy(GOOD)
        bad[3]['end'] = float('inf')
        self.assertTrue(sc.validate_timeline(bad, 15))
        bad = copy.deepcopy(GOOD)
        bad[0]['action'] = 'fly'
        self.assertTrue(any('unsupported' in e for e in sc.validate_timeline(bad, 15)))
        bad = copy.deepcopy(GOOD)
        bad[0]['end'] = 2.05
        bad[1]['start'] = 2.05
        self.assertTrue(any('frame-aligned' in e for e in sc.validate_timeline(bad, 15)))
        self.assertTrue(sc.validate_timeline(GOOD, float('nan')))

    def test_events(self):
        a = [{'start': 0, 'end': 5, 'action': 'reverse'}, {'start': 5, 'end': 15, 'action': 'stop'}]
        ok = [{'time_s': 0, 'type': 'traffic_light_state', 'state': 'Red'},
              {'time_s': 11, 'type': 'traffic_light_state', 'state': 'Green'}]
        self.assertEqual(sc.validate_timeline(a, 15, ok), [])
        self.assertTrue(sc.validate_timeline(a, 15, [{'time_s': 15, 'type': 'traffic_light_state', 'state': 'Red'}]))
        self.assertTrue(sc.validate_timeline(a, 15, [{'time_s': 3, 'type': 'weather', 'state': 'Red'}]))
        self.assertTrue(sc.validate_timeline(a, 15, list(reversed(ok))))

    def test_command_at_uses_json_timing(self):
        self.assertEqual(sc.command_at(GOOD, 1.9), 'forward')
        self.assertEqual(sc.command_at(GOOD, 2.0), 'turn_right')
        self.assertEqual(sc.command_at(GOOD, 14.9), 'stop')
        with self.assertRaises(ValueError):
            sc.command_at(GOOD, 15.0)


class SpecCompiler(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.specs = {s['id']: s for s in spec_compiler.compile_all()['experiments']}

    def test_original_preserved_and_timing_from_json(self):
        orig = {e['id']: e for e in json.loads(spec_compiler.ORIGINAL.read_text())['experiments']}
        for eid, s in self.specs.items():
            self.assertEqual(s['original'], orig[eid])
        m = [r for r in self.specs['experiment_03']['requirements'] if r['kind'] == 'motion']
        self.assertEqual([(r['params']['action'], r['params']['start_s'], r['params']['end_s']) for r in m],
                         [('forward', 0, 2), ('turn_right', 2, 4), ('forward', 4, 8), ('stop', 8, 15)])

    def test_every_sentence_traced_no_silent_strings(self):
        for s in self.specs.values():
            for t in s['traceability']:
                self.assertNotEqual(t['category'], 'unmapped', t['text'])
                if t['category'] == 'simulator_requirement':
                    self.assertTrue(t['requirement_ids'], t['text'])

    def test_cone_asset_is_blocked_not_substituted(self):
        s = self.specs['experiment_03']
        self.assertIn('E03-A2', s['blocked_requirements'])
        cone = [a for a in s['actors'] if a['id'] == 'cone'][0]
        self.assertIsNone(cone['blueprint'])
        self.assertEqual(cone['asset'], 'orange_and_white_traffic_cone')

    def test_experiment_02_spec_preserved(self):
        s = self.specs['experiment_02']
        self.assertEqual(s['timeline'], [{'start': 0, 'end': 5, 'action': 'forward'},
                                         {'start': 5, 'end': 12, 'action': 'stop'}])
        roles = {a['id']: a for a in s['actors']}
        self.assertEqual(roles['lead_vehicle']['appearance']['color'], 'blue')
        self.assertIn('roadside_vehicle', roles)
        self.assertEqual(s['blocked_requirements'], [])

    def test_unknown_check_rejected(self):
        with self.assertRaises(ValueError):
            spec_compiler.req('X', 'k', 't', {}, None, ['no_such_check'])

    @unittest.skipUnless(HAVE_CV, 'needs cv2/numpy (base env)')
    def test_every_known_check_is_implemented(self):
        for c in spec_compiler.KNOWN_CHECKS:
            self.assertTrue(hasattr(V.Validator, 'c_' + c), c)


class TurnDirection(unittest.TestCase):
    def test_right_turn_convention(self):
        # heading -y (yaw -90) then +x (yaw 0): CARLA left-handed frame -> RIGHT turn
        self.assertEqual(sc.turn_direction(-90, 0, (0, 0), (10, -10)), 'right')
        self.assertGreater(sc.yaw_delta(-90, 0), 0)

    def test_left_and_inconsistent(self):
        self.assertEqual(sc.turn_direction(-90, -180, (0, 0), (-10, -10)), 'left')
        self.assertEqual(sc.turn_direction(-90, 0, (0, 0), (-10, -10)), 'inconsistent')
        self.assertEqual(sc.turn_direction(0, 10, (0, 0), (10, 1)), 'none')

    def test_wraparound(self):
        self.assertAlmostEqual(sc.yaw_delta(170, -170), 20)
        self.assertAlmostEqual(sc.yaw_delta(-170, 170), -20)


import motion_profile as mp  # noqa: E402


class MotionProfile(unittest.TestCase):
    A = [{'start': 0, 'end': 5, 'action': 'forward'}, {'start': 5, 'end': 9, 'action': 'stop'},
         {'start': 9, 'end': 12, 'action': 'reverse'}]

    def test_stopped_on_time_and_reverse(self):
        p = mp.profile(self.A, 5.0, 1.5)
        self.assertEqual(len(p['s']), 120)
        self.assertTrue(all(abs(v) < 1e-9 for t, v in zip(p['times'], p['v']) if 5.0 <= t < 9.0))
        self.assertTrue(all(v < 0 for t, v in zip(p['times'], p['v']) if t >= 9.5))
        self.assertLess(p['s'][-1], p['s_max'])

    def test_turn_has_constant_speed_and_exact_length(self):
        B = [{'start': 0, 'end': 3, 'action': 'forward'}, {'start': 3, 'end': 6, 'action': 'turn_left'},
             {'start': 6, 'end': 8, 'action': 'forward'}, {'start': 8, 'end': 12, 'action': 'stop'}]
        p = mp.profile(B, 8.0, 1.5)
        self.assertAlmostEqual(mp.s_at_time(p, 6) - mp.s_at_time(p, 3), 24.0, places=2)

    def test_turn_next_to_stop_rejected(self):
        C = [{'start': 0, 'end': 3, 'action': 'turn_right'}, {'start': 3, 'end': 6, 'action': 'stop'}]
        with self.assertRaises(mp.ProfileError):
            mp.profile(C, 8.0, 1.5)

    def test_speed_solved_from_gaps(self):
        v, exact = mp.solve_speed(self.A, 1.5, 25.0)
        self.assertTrue(exact)
        self.assertAlmostEqual(mp.profile(self.A, v, 1.5)['s_max'], 25.0, places=1)


class StopClearance(unittest.TestCase):
    def test_front_clearance(self):
        self.assertAlmostEqual(sc.front_clearance(6.0, 1.85, 0.17), 3.98)
        self.assertLess(sc.front_clearance(1.5, 1.85, 0.17), 0)

    def test_first_stop_and_stationary(self):
        ms = [{'video_time_s': k / 10.0, 'signed_speed_mps': max(0.0, 3 - k * 0.5)} for k in range(30)]
        self.assertAlmostEqual(sc.first_stop_time(ms, 0), 0.6)
        ms[25]['signed_speed_mps'] = 0.5  # creep later -> stop only counts after it
        self.assertAlmostEqual(sc.first_stop_time(ms, 0), 2.6)
        self.assertTrue(sc.is_stationary([(1, 1, 0), (1.01, 1, 0.1)]))
        self.assertFalse(sc.is_stationary([(1, 1, 0), (1.5, 1, 0)]))

    def test_relative_position(self):
        lon, lat = sc.relative_position((0, 0, 0), (5, 2))
        self.assertAlmostEqual(lon, 5)
        self.assertAlmostEqual(lat, 2)  # +y is to the right when facing +x


def fake_validator(ms, static, spec, frames=None):
    v = V.Validator.__new__(V.Validator)
    v.spec, v.ms, v.static, v.results, v.cache = spec, ms, static, [], {}
    v.cam = static.get('camera', {'width': 640, 'height': 360, 'fov_deg': 90.0})
    v.fps, v.frames, v.probe = 10, frames or [], None
    v.events = {'motion_mode': 'scripted_kinematic', 'timing_model': 'test',
                'environment_events_executed': []}
    return v


def frame(k, x, y, yaw, actors=None, lane=None, carla_frame=None):
    t = k / 10.0
    return {'frame_index': k, 'video_time_s': t, 'carla_frame': carla_frame if carla_frame is not None else 100 + k,
            'sim_time_s': 50 + t, 'image_timestamp_s': 50 + t, 'command': 'forward',
            'ego': {'x': x, 'y': y, 'z': 0.2, 'yaw': yaw, 'pitch': 0, 'roll': 0},
            'camera': {'x': x + 1.6 * math.cos(math.radians(yaw)), 'y': y + 1.6 * math.sin(math.radians(yaw)),
                       'z': 2.1, 'yaw': yaw, 'pitch': 0, 'roll': 0},
            'signed_speed_mps': 0.0, 'actors': actors or {},
            'lane': lane or {'on_driving_lane': True, 'is_junction': False, 'center_offset_m': 0.0,
                             'road_id': 1, 'section_id': 0, 'lane_id': -1}, 'traffic_light_state': None}


EGO_BBOX = {'extent': [1.85, 0.9, 0.77], 'center': [0, 0, 0.78]}
CONE_BBOX = {'extent': [0.17, 0.17, 0.29], 'center': [0, 0, 0.29]}


@unittest.skipUnless(HAVE_CV, 'needs cv2/numpy (base env)')
class ValidatorChecks(unittest.TestCase):
    def spec(self, timeline, duration):
        return {'id': 'experiment_x', 'fps': 10, 'duration_s': duration, 'timeline': timeline,
                'environment_events': []}

    def static(self, actors=None, asset=None):
        return {'ego': {'bbox': EGO_BBOX}, 'actors': actors or {}, 'asset_resolution': asset,
                'camera': {'width': 640, 'height': 360, 'fov_deg': 90.0}}

    def test_cone_passed_fails_clearance(self):
        tl = [{'start': 0, 'end': 1, 'action': 'forward'}, {'start': 1, 'end': 2, 'action': 'stop'}]
        cone = {'x': 5, 'y': 0, 'z': 0, 'yaw': 0, 'pitch': 0, 'roll': 0}
        ms = [frame(k, min(k, 10) * 0.6, 0, 0, {'cone': cone}) for k in range(20)]  # ends at x=6 > cone
        v = fake_validator(ms, self.static({'cone': {'bbox': CONE_BBOX}}), self.spec(tl, 2))
        r = {'id': 'R', 'params': {'actor': 'cone', 'min_clearance_m': 0.5, 'max_clearance_m': 10}}
        v.c_front_clearance(r)
        v.c_remains_ahead(r)
        self.assertEqual([x['status'] for x in v.results], ['FAIL', 'FAIL'])

    def test_stop_short_passes_clearance(self):
        tl = [{'start': 0, 'end': 1, 'action': 'forward'}, {'start': 1, 'end': 2, 'action': 'stop'}]
        cone = {'x': 10, 'y': 0, 'z': 0, 'yaw': 0, 'pitch': 0, 'roll': 0}
        ms = [frame(k, min(k, 10) * 0.4, 0, 0, {'cone': cone}) for k in range(20)]
        v = fake_validator(ms, self.static({'cone': {'bbox': CONE_BBOX}}), self.spec(tl, 2))
        r = {'id': 'R', 'params': {'actor': 'cone', 'min_clearance_m': 0.5, 'max_clearance_m': 10}}
        v.c_front_clearance(r)
        v.c_remains_ahead(r)
        self.assertEqual([x['status'] for x in v.results], ['PASS', 'PASS'])

    def test_missing_actor_and_wrong_asset(self):
        ms = [frame(k, 0, 0, 0) for k in range(5)]
        v = fake_validator(ms, self.static(asset={'requested': 'orange_and_white_traffic_cone',
                                                  'blueprint_used': 'static.prop.constructioncone',
                                                  'substitute': True, 'blocker': 'no asset'}),
                           self.spec(GOOD, 15))
        v.c_actor_present({'id': 'R1', 'params': {'actor': 'cone'}})
        v.c_asset_appearance({'id': 'R2', 'params': {}})
        self.assertEqual(v.results[0]['status'], 'FAIL')
        self.assertEqual(v.results[1]['status'], 'BLOCKED')

    def test_left_turn_rejected_as_right(self):
        ms = []
        for k in range(41):
            yaw = -90 - 90 * min(1, max(0, (k - 20) / 20.0)) if k > 20 else -90
            ms.append(frame(k, -k * 0.1 if k > 20 else 0, -k * 0.5, yaw))
        v = fake_validator(ms, self.static(), self.spec(GOOD, 15))
        v._turn({'id': 'M', 'params': {'start_s': 2.0, 'end_s': 4.0, 'timing_tolerance_s': 1.0}}, 'right')
        self.assertEqual(v.results[0]['status'], 'FAIL')
        self.assertEqual(v.results[0]['evidence']['classified_direction'], 'left')

    def test_teleport_and_off_lane(self):
        ms = [frame(k, k * 0.5, 0, 0) for k in range(10)]
        ms[5]['ego']['x'] += 20
        ms[5]['camera']['x'] += 20
        ms[6]['lane'] = {'on_driving_lane': False}
        v = fake_validator(ms, self.static(), self.spec(GOOD, 15))
        v.c_no_teleport({'id': 'G2', 'params': {'max_step_m': 1.6}})
        v.c_lane_membership({'id': 'M2', 'params': {}})
        self.assertEqual([x['status'] for x in v.results], ['FAIL', 'FAIL'])

    def test_timestamp_alignment(self):
        ms = [frame(k, 0, 0, 0) for k in range(10)]
        v = fake_validator(ms, self.static(), self.spec(GOOD, 15))
        v.c_frame_alignment({'id': 'G1', 'params': {}})
        self.assertEqual(v.results[-1]['status'], 'PASS')
        ms[4]['carla_frame'] += 1  # dropped tick
        ms[7]['image_timestamp_s'] += 0.1  # image from another tick
        v.c_frame_alignment({'id': 'G1', 'params': {}})
        self.assertEqual(v.results[-1]['status'], 'FAIL')
        kinds = set(x[0] for x in v.results[-1]['evidence']['violations'])
        self.assertIn('carla_frame_gap', kinds)
        self.assertIn('image_vs_snapshot_time', kinds)


@unittest.skipUnless(HAVE_CV, 'needs cv2/numpy (base env)')
class StaleAndPartialOutputs(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.spec = {'id': 'experiment_x', 'requirements': []}

    def test_missing_status_is_invalid(self):
        (self.tmp / 'video.mp4').write_bytes(b'old video from an earlier run')
        rep = V.validate(self.spec, self.tmp, self.tmp / 'val')
        self.assertEqual(rep['verdict'], 'INVALID')
        self.assertIn('No status.json', rep['reason'])

    def test_failed_outcome_is_invalid(self):
        (self.tmp / 'status.json').write_text(json.dumps({'outcome': 'failed', 'error': 'boom', 'outputs': {}}))
        rep = V.validate(self.spec, self.tmp, self.tmp / 'val')
        self.assertEqual(rep['verdict'], 'INVALID')

    def test_replaced_video_hash_mismatch_is_invalid(self):
        (self.tmp / 'video.mp4').write_bytes(b'A')
        (self.tmp / 'events.json').write_text('{}')
        st = {'outcome': 'completed', 'outputs': {
            'video.mp4': {'sha256': V.sha256_file(self.tmp / 'video.mp4')},
            'events.json': {'sha256': V.sha256_file(self.tmp / 'events.json')}}}
        (self.tmp / 'status.json').write_text(json.dumps(st))
        (self.tmp / 'video.mp4').write_bytes(b'B')  # replaced afterwards
        rep = V.validate(self.spec, self.tmp, self.tmp / 'val')
        self.assertEqual(rep['verdict'], 'INVALID')
        self.assertIn('hash mismatch', rep['reason'])

    def test_partial_video_is_invalid(self):
        (self.tmp / 'video.partial.mp4').write_bytes(b'x')
        (self.tmp / 'status.json').write_text(json.dumps({'outcome': 'completed', 'outputs': {}}))
        rep = V.validate(self.spec, self.tmp, self.tmp / 'val')
        self.assertEqual(rep['verdict'], 'INVALID')

    def test_reviews_only_resolve_needs_review(self):
        per = [{'requirement_id': 'A', 'status': 'NEEDS_REVIEW'}, {'requirement_id': 'B', 'status': 'BLOCKED'},
               {'requirement_id': 'C', 'status': 'FAIL'}]
        f = self.tmp / 'rev.json'
        f.write_text(json.dumps({'e': {'A': {'decision': 'PASS'}, 'B': {'decision': 'PASS'},
                                       'C': {'decision': 'WAIVED'}}}))
        out, applied = V.apply_reviews(per, f, 'e')
        self.assertEqual([x['status'] for x in out], ['PASS', 'BLOCKED', 'FAIL'])  # waiver needs a reason



if __name__ == '__main__':
    unittest.main()
