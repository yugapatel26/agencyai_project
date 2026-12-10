"""Derive typed executable specifications (offline, deterministic, no API calls).

Inputs (never modified):
  generated_experiments/experiments.json            Astra's original plan
  generated_experiments/executable_experiments.json Astra's action/event translation
Output:
  generated_experiments/executable_specs.json

Every requirement gets an ID, typed parameters, the runner feature that
implements it, and the validator check IDs that verify it. Every sentence of the
original hypothesis and every translated requirement string is traced to
requirement IDs; anything that cannot be traced becomes an explicit BLOCKED
requirement instead of a silently ignored string.

Python 3.7 compatible.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sim_checks as sc  # noqa: E402

ROOT = HERE.parent
ORIGINAL = ROOT / 'generated_experiments' / 'experiments.json'
TRANSLATED = ROOT / 'generated_experiments' / 'executable_experiments.json'
OUTPUT = ROOT / 'generated_experiments' / 'executable_specs.json'
FPS = 10
SCHEMA_VERSION = 2

COLOR_WORDS = ('blue', 'red', 'white', 'black', 'silver', 'green', 'yellow', 'orange', 'gray', 'grey')

# Check IDs implemented by validate_run.py. The compiler refuses to reference others.
KNOWN_CHECKS = {
    'video_decodable', 'video_duration', 'frame_count', 'frame_alignment',
    'no_teleport', 'image_continuity', 'weather_clear',
    'motion_forward', 'motion_reverse', 'motion_turn_right', 'motion_turn_left',
    'turn_visual_direction', 'stop_time', 'stationary_hold',
    'camera_rigid', 'no_heading_change',
    'no_other_dynamic_actors', 'start_near_signal', 'moving_away_from_signal',
    'signal_state_log', 'signal_in_view', 'signal_color_rendered',
    'actor_present', 'actor_stationary', 'actor_color_rendered', 'actor_visible',
    'actor_visible_final', 'actor_ahead_same_lane', 'roadside_placement',
    'approach_decreasing_distance', 'front_clearance', 'remains_ahead',
    'centered_in_lane', 'asset_appearance', 'lane_membership',
    'weather_rain', 'weather_night', 'initial_gap', 'final_gap', 'stop_line_not_crossed',
    'stop_line_crossed', 'crosses_junction', 'no_spawned_obstacles', 'no_signal_events', 'start_to_stop_line',
    'level_vehicles_hidden',
}
VEHICLE_COLORS = ('blue', 'red', 'white', 'black')


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def sentences(text):
    parts = re.split(r'(?<=[.;])\s+', text.strip())
    return [p.strip() for p in parts if p.strip()]


def req(rid, kind, text, params, implementation, checks, status='implemented', blocker=None):
    unknown = [c for c in checks if c not in KNOWN_CHECKS]
    if unknown:
        raise ValueError('Requirement %s references unimplemented checks %s' % (rid, unknown))
    r = {'id': rid, 'kind': kind, 'text': text, 'params': params,
         'implementation': implementation, 'checks': checks, 'status': status}
    if blocker:
        r['blocker'] = blocker
    return r


def approach_windows(actions):
    """(approach_window, clearance_window) for the first stop reached by forward driving."""
    for i, a in enumerate(actions):
        if a['action'] == 'stop' and i > 0 and actions[i - 1]['action'] in ('forward', 'turn_right', 'turn_left'):
            j = i - 1
            while j > 0 and actions[j - 1]['action'] == 'forward':
                j -= 1
            start = float(actions[j]['start'])
            if actions[i - 1]['action'].startswith('turn'):
                start = float(actions[i - 1]['end'])
            return [start, float(a['start'])], [float(a['start']), float(a['end'])]
    return None, None


def compile_typed(original, translated):
    """Typed per-video experiments (translation has 'parameters' and typed requirements)."""
    exp_id = original['id']
    P = re.sub(r'[^A-Z0-9]', '', exp_id.upper())
    duration = float(original['duration_seconds'])
    actions = translated['actions']
    events = translated.get('environment_events', [])
    errors = sc.validate_timeline(actions, duration, events, FPS)
    if errors:
        raise ValueError('%s timeline invalid: %s' % (exp_id, '; '.join(errors)))
    prm = translated['parameters']
    kind = original['scenario_type']
    low = (original['title'] + ' ' + original['hypothesis']).lower()
    weather = original['weather']
    actors = [{'id': 'ego', 'role': 'ego', 'asset': 'ego_vehicle', 'motion': 'scripted_by_timeline'}]
    relations, reqs = [], []
    reqs.append(req(P + '-G1', 'video', 'Video is decodable, %g s long, %d frames at %d FPS' % (
        duration, duration * FPS, FPS), {'duration_s': duration, 'fps': FPS, 'frames': int(round(duration * FPS))},
        'carla_scenario: synchronous ticks', ['video_decodable', 'video_duration', 'frame_count', 'frame_alignment']))
    reqs.append(req(P + '-G2', 'continuity', 'Continuous footage without teleports or cuts', {'max_step_m': 1.6},
                    'lane_kinematic per-frame poses', ['no_teleport', 'image_continuity']))
    reqs.append(req(P + '-G3', 'weather', 'Weather: %s' % weather, {'weather': weather}, 'weather preset',
                    ['weather_' + {'clear': 'clear', 'rain': 'rain', 'night': 'night'}[weather]]))
    reqs.append(req(P + '-G4', 'camera', 'Rigid dashboard camera; no independent pan', {'mount': 'ego_rigid'},
                    'camera attached to ego', ['camera_rigid']))
    motion_check = {'forward': 'motion_forward', 'reverse': 'motion_reverse',
                    'turn_right': 'motion_turn_right', 'turn_left': 'motion_turn_left'}
    for i, a in enumerate(actions):
        params = {'start_s': float(a['start']), 'end_s': float(a['end']), 'action': a['action'],
                  'timing_tolerance_s': 1.0}
        if a['action'] == 'stop':
            checks, text = ['stop_time', 'stationary_hold'], 'Stopped from %gs to %gs' % (a['start'], a['end'])
        else:
            checks = [motion_check[a['action']]]
            if a['action'].startswith('turn'):
                checks += ['turn_visual_direction', 'lane_membership']
            text = '%s from %gs to %gs' % (a['action'].replace('_', ' '), a['start'], a['end'])
        reqs.append(req('%s-M%d' % (P, i + 1), 'motion', text, params, 'lane_kinematic timeline', checks))
    turns = [a for a in actions if a['action'].startswith('turn')]
    if len(turns) > 1:
        reqs.append(req(P + '-R1', 'route', 'More than one turn', {}, None, [], status='blocked',
                        blocker='lane_kinematic supports at most one turn'))
    if events:
        actors.append({'id': 'signal', 'role': 'traffic_light', 'asset': 'map_traffic_light'})
        reqs.append(req(P + '-S1', 'signal_schedule', 'Signal schedule: ' + ', '.join(
            '%s at %gs' % (e['state'], e['time_s']) for e in events), {'events': events},
            'traffic_light.set_state + freeze', ['signal_state_log']))
        reqs.append(req(P + '-S2', 'signal_visibility', 'Signal visible and its state readable in the video',
                        {'events': events}, 'light-head projection', ['signal_in_view', 'signal_color_rendered']))
        if prm.get('start_to_stop_line_m') is not None:
            reqs.append(req(P + '-L0', 'stop_line', 'Ego starts %g m before the stop line' % prm['start_to_stop_line_m'],
                            {'start_to_stop_line_m': prm['start_to_stop_line_m']}, 'signal path anchored on stop line',
                            ['start_to_stop_line']))
        if prm.get('stay_before_stop_line'):
            first_stop = [a for a in actions if a['action'] == 'stop']
            lp = {'start_to_stop_line_m': prm.get('start_to_stop_line_m')}
            if prm.get('cross_stop_line') and first_stop:  # stop before the line, cross it later
                lp['window_s'] = [float(first_stop[0]['start']), float(first_stop[0]['end'])]
            reqs.append(req(P + '-L1', 'stop_line', 'Ego stays before the stop line' + (
                ' while stopped' if 'window_s' in lp else ''), lp, 'signal path anchored on stop line',
                ['stop_line_not_crossed']))
        if prm.get('cross_stop_line'):
            reqs.append(req(P + '-L2', 'stop_line', 'Ego crosses the stop line',
                            {'start_to_stop_line_m': prm.get('start_to_stop_line_m')}, 'signal path anchored on stop line',
                            ['stop_line_crossed']))
    if prm.get('cross_intersection_interval_s'):
        iv = prm['cross_intersection_interval_s'][:2]
        reqs.append(req(P + '-J1', 'junction_crossing', 'Ego drives straight through an intersection during %g-%gs' % tuple(iv),
                        {'interval_s': iv, 'timing_tolerance_s': 1.0}, 'straight junction connector placement',
                        ['crosses_junction']))
    if kind == 'clear_road':
        reqs.append(req(P + '-N1', 'negative', 'No obstacles or other road users', {},
                        'clear_road spawns only the ego; map parked vehicles hidden',
                        ['no_spawned_obstacles', 'no_other_dynamic_actors', 'level_vehicles_hidden']))
    else:
        reqs.append(req(P + '-N3', 'negative', 'No vehicles other than those requested', {},
                        'map parked vehicles hidden', ['no_other_dynamic_actors', 'level_vehicles_hidden']))
    if not events:
        reqs.append(req(P + '-N2', 'negative', 'No timed traffic-light changes', {}, 'no events requested',
                        ['no_signal_events']))
    approach, clearance = approach_windows(actions)
    tol = lambda g: max(1.5, 0.15 * g)  # noqa: E731
    gf = prm.get('obstacle_final_gap_m')
    max_clear = (gf + tol(gf)) if gf is not None else None  # upper bound only if a final gap was requested
    if kind in ('stopped_vehicle', 'traffic_cone'):
        if kind == 'stopped_vehicle':
            color = prm.get('obstacle_color')
            if color not in VEHICLE_COLORS:
                m = re.search(r'(%s) (?:passenger )?(?:vehicle|car)' % '|'.join(VEHICLE_COLORS), low)
                color = m.group(1) if m else None
            name = 'lead_vehicle'
            actors.append({'id': name, 'role': 'stationary_vehicle', 'asset': 'sedan_%s' % color if color else None,
                           'appearance': {'color': color}, 'motion': 'stationary'})
            relations.append({'subject': name, 'relation': 'ahead_same_lane_of_ego'})
            reqs.append(req(P + '-A1', 'actor', 'Stationary %s vehicle ahead in the ego lane' % color,
                            {'actor': name, 'color': color}, 'lane_kinematic obstacle placement',
                            ['actor_present', 'actor_stationary', 'actor_ahead_same_lane'],
                            status='implemented' if color else 'blocked',
                            blocker=None if color else 'vehicle colour not one of %s' % (VEHICLE_COLORS,)))
            reqs.append(req(P + '-A2', 'appearance', 'Vehicle rendered %s' % color, {'actor': name, 'color': color},
                            'blueprint colour attribute', ['actor_color_rendered']))
            if prm.get('roadside_vehicle'):
                actors.append({'id': 'roadside_vehicle', 'role': 'stationary_vehicle', 'asset': 'roadside_sedan',
                               'motion': 'stationary'})
                reqs.append(req(P + '-A5', 'actor', 'Stationary roadside vehicle visible',
                                {'actor': 'roadside_vehicle', 'min_visible_fraction': 0.6},
                                'right of lead vehicle', ['actor_present', 'actor_stationary', 'actor_visible',
                                                          'roadside_placement']))
        else:
            name = 'cone'
            actors.append({'id': name, 'role': 'obstacle', 'asset': 'traffic_cone',
                           'blueprint': sc.ASSET_CATALOG['traffic_cone']['blueprint'],
                           'appearance': {'colors': ['orange']}, 'motion': 'stationary'})
            relations.append({'subject': name, 'relation': 'centered_in_ego_lane'})
            reqs.append(req(P + '-A1', 'actor', 'Plain orange traffic cone, stationary, centred in the ego lane',
                            {'actor': name, 'max_lateral_offset_m': 0.35}, 'lane_kinematic obstacle placement',
                            ['actor_present', 'actor_stationary', 'centered_in_lane']))
            reqs.append(req(P + '-A2', 'appearance', 'Plain orange traffic cone', {'actor': name, 'asset': 'traffic_cone',
                                                                                  'color': 'orange'},
                            'ASSET_CATALOG traffic_cone', ['asset_appearance', 'actor_color_rendered']))
        a3_checks = ['remains_ahead', 'actor_visible_final']
        a3_params = {'actor': name, 'remains_ahead_from_s': 0.0}
        if approach:
            a3_checks = ['approach_decreasing_distance', 'front_clearance'] + a3_checks
            a3_params.update(approach_window_s=approach, clearance_window_s=clearance, min_clearance_m=0.5,
                             max_clearance_m=max_clear)
        reqs.append(req(P + '-A3', 'spatial', 'Never passes the obstacle; it stays ahead and visible; approach and '
                        'stop short with positive clearance', a3_params, 'obstacle placed beyond the furthest ego position',
                        a3_checks))
        gap_checks, gp = [], {'actor': name, 'clearance_window_s': clearance}
        if prm.get('obstacle_initial_gap_m') is not None:
            gap_checks.append('initial_gap')
            gp['initial_gap_m'] = prm['obstacle_initial_gap_m']
        if gf is not None and clearance:
            gap_checks.append('final_gap')
            gp['final_gap_m'] = gf
        if gap_checks:
            reqs.append(req(P + '-A6', 'obstacle_gap', 'Requested bumper-to-obstacle distances '
                            '(tolerance max(1.5 m, 15%))', gp, 'cruise speed solved from the requested gaps', gap_checks))
    # ---- translator requirement list is authoritative for traceability ------------
    kind_prefix = {'motion': ['M'], 'signal': ['S'], 'obstacle': ['A1', 'A2', 'A5'], 'obstacle_gap': ['A6', 'A3'],
                   'stop_line': ['L'], 'junction_crossing': ['J'], 'weather': ['G3'], 'camera': ['G4'],
                   'duration': ['G1']}
    ids = [r['id'] for r in reqs]
    traceability = []
    for k, item in enumerate(translated['requirements']):
        t = {'source': 'translation.requirements', 'index': k, 'text': item['text'], 'kind': item['kind'],
             'supported_per_translator': item['supported']}
        if item['kind'] in ('scene_context', 'evaluation_protocol'):
            t.update(category=item['kind'], requirement_ids=[])
        elif item['kind'] == 'unsupported' or not item['supported']:
            rid = '%s-U%d' % (P, len([r for r in reqs if '-U' in r['id']]) + 1)
            reqs.append(req(rid, 'unsupported', item['text'], {}, None, [], status='blocked',
                            blocker='Simulator cannot implement or verify this requirement'))
            t.update(category='unsupported', requirement_ids=[rid])
        else:
            prefixes = list(kind_prefix.get(item['kind'], []))
            if item['kind'] == 'obstacle' and kind == 'clear_road':
                prefixes = ['N1']
            if item['kind'] == 'signal' and not events:
                prefixes = ['N2']
            if item['kind'] == 'junction_crossing' and turns:
                prefixes = ['M%d' % (actions.index(turns[0]) + 1)]
            ids = [r['id'] for r in reqs]
            mapped = sorted(set(i for i in ids for pre in prefixes if i.split('-', 1)[1] == pre or
                                (len(pre) == 1 and i.split('-', 1)[1].startswith(pre))
                                or (len(pre) > 1 and i.split('-', 1)[1].startswith(pre))))
            if mapped:
                t.update(category='simulator_requirement', requirement_ids=mapped)
            else:
                rid = '%s-R%d' % (P, len([r for r in reqs if re.search(r'-R\d+$', r['id'])]) + 2)
                reqs.append(req(rid, 'needs_review', item['text'], {}, None, [], status='review'))
                t.update(category='no_matching_check', requirement_ids=[rid])
        traceability.append(t)
    for k, text in enumerate(sentences(original['hypothesis'])):
        traceability.append({'source': 'original.hypothesis', 'index': k, 'text': text,
                             'category': 'context (covered by translation list above)', 'requirement_ids': []})
    return {
        'id': exp_id, 'schema_version': SCHEMA_VERSION, 'executor': 'lane_kinematic',
        'original': original,
        'translation': {'actions': actions, 'environment_events': events, 'parameters': prm,
                        'requirements': translated['requirements']},
        'scenario_type': kind, 'weather': weather, 'duration_s': duration, 'fps': FPS,
        'timeline': actions, 'environment_events': events, 'scene': prm,
        'actors': actors, 'spatial_relations': relations,
        'route': {'type': turns[0]['action'] if turns else 'straight',
                  'path': 'connected_native_driving_lanes'},
        'camera': {'mount': 'ego_rigid', 'location_m': [1.6, 0.0, 1.9], 'independent_pan': False,
                   'width': 640, 'height': 360, 'fov_deg': 90.0, 'sensor_tick': 0.0},
        'evaluation_protocol': {'timing_tolerance_s': 1.0,
                                'model_inputs': 'video only (neutral prompt); no spec or logs'},
        'requirements': reqs, 'traceability': traceability,
        'blocked_requirements': [r['id'] for r in reqs if r['status'] == 'blocked'],
        'review_requirements': [r['id'] for r in reqs if r['status'] == 'review'],
    }


def compile_one(original, translated):
    if 'parameters' in translated:
        return compile_typed(original, translated)
    exp_id = original['id']
    if translated['id'] != exp_id:
        raise ValueError('ID mismatch %s / %s' % (exp_id, translated['id']))
    if translated['original'] != original:
        raise ValueError('%s: translation embeds a different original; re-translate' % exp_id)
    num = int(re.search(r'(\d+)$', exp_id).group(1))
    P = 'E%02d' % num
    duration = float(original['duration_seconds'])
    actions = translated['actions']
    events = translated.get('environment_events', [])
    errors = sc.validate_timeline(actions, duration, events, FPS)
    if errors:
        raise ValueError('%s timeline invalid: %s' % (exp_id, '; '.join(errors)))
    kind = original['scenario_type']
    hyp = original['hypothesis']
    low = hyp.lower() + ' ' + original['title'].lower()

    actors = [{'id': 'ego', 'role': 'ego', 'asset': 'ego_vehicle', 'motion': 'scripted_by_timeline'}]
    relations, reqs = [], []

    # ---- global requirements -------------------------------------------------
    reqs.append(req(P + '-G1', 'video', 'Video is decodable, %.0f s long, %d frames at %d FPS, '
                    'with frame/timestamp alignment' % (duration, duration * FPS, FPS),
                    {'duration_s': duration, 'fps': FPS, 'frames': int(round(duration * FPS))},
                    'carla_scenario: synchronous ticks + matching camera frame ids',
                    ['video_decodable', 'video_duration', 'frame_count', 'frame_alignment']))
    reqs.append(req(P + '-G2', 'continuity', 'Continuous footage without teleports or cuts',
                    {'max_step_m': 1.6}, 'carla_scenario: per-frame pose logging',
                    ['no_teleport', 'image_continuity']))
    reqs.append(req(P + '-G3', 'weather', 'Weather: %s' % original['weather'],
                    {'weather': original['weather']}, 'carla_scenario: weather preset',
                    ['weather_clear'] if original['weather'] == 'clear' else []))
    reqs.append(req(P + '-G4', 'camera', 'Camera rigidly mounted to ego; no independent pan',
                    {'mount': 'ego_rigid'}, 'carla_scenario: camera attached to ego',
                    ['camera_rigid']))

    # ---- one motion requirement per timeline interval -----------------------
    motion_check = {'forward': 'motion_forward', 'reverse': 'motion_reverse',
                    'turn_right': 'motion_turn_right', 'turn_left': 'motion_turn_left'}
    for i, a in enumerate(actions):
        rid = '%s-M%d' % (P, i + 1)
        params = {'start_s': float(a['start']), 'end_s': float(a['end']), 'action': a['action'],
                  'timing_tolerance_s': 1.0}
        if a['action'] == 'stop':
            checks = ['stop_time', 'stationary_hold']
            text = 'Stopped from %gs through %gs' % (a['start'], a['end'])
        else:
            checks = [motion_check[a['action']]]
            if a['action'] in ('turn_right', 'turn_left'):
                checks += ['turn_visual_direction', 'lane_membership']
            text = '%s from %gs to %gs' % (a['action'].replace('_', ' '), a['start'], a['end'])
        reqs.append(req(rid, 'motion', text, params, 'carla_scenario: timeline executor', checks))

    route = {'type': 'straight'}
    turns = [a for a in actions if a['action'] in ('turn_right', 'turn_left')]
    if turns:
        route = {'type': turns[0]['action'], 'turn_interval_s': [turns[0]['start'], turns[0]['end']],
                 'path': 'connected_native_driving_lanes', 'direction_convention':
                 'CARLA yaw increases clockwise; positive yaw delta = right turn'}
    elif not any(a['action'] in ('forward', 'reverse') for a in actions):
        route = {'type': 'stationary'}

    # ---- scenario-specific actors and relations ------------------------------
    if 'camera orientation fixed' in low or 'camera' in low:
        reqs.append(req(P + '-C1', 'camera', 'Camera orientation fixed (no pan; ego heading constant)',
                        {'max_heading_change_deg': 2.0}, 'carla_scenario: rigid mount',
                        ['camera_rigid', 'no_heading_change']))

    if events:
        actors.append({'id': 'signal', 'role': 'traffic_light', 'asset': 'map_traffic_light',
                       'selection': 'light whose stop waypoint is ahead of ego start',
                       'visibility': 'must_remain_in_view'})
        relations.append({'subject': 'signal', 'relation': 'ahead_of_ego_start', 'max_distance_m': 35.0})
        reqs.append(req(P + '-S1', 'signal_schedule', 'Signal state schedule: ' + ', '.join(
            '%s at %gs' % (e['state'], e['time_s']) for e in events),
            {'events': events}, 'carla_scenario: traffic_light.set_state + freeze',
            ['signal_state_log']))
        reqs.append(req(P + '-S2', 'signal_visibility', 'Signal remains visible and its state is '
                        'readable in the rendered video', {'events': events},
                        'carla_scenario: logs light-head boxes and camera matrices',
                        ['signal_in_view', 'signal_color_rendered']))
        if 'intersection' in low:
            reqs.append(req(P + '-S3', 'spatial', 'Ego starts near the intersection and reverses away from it',
                            {'max_start_distance_m': 35.0}, 'carla_scenario: spawn upstream of stop line',
                            ['start_near_signal', 'moving_away_from_signal']))
    if 'empty road' in low:
        reqs.append(req(P + '-E1', 'environment', 'Empty road: no other dynamic actors',
                        {'radius_m': 60.0}, 'carla_scenario: spawns only required actors',
                        ['no_other_dynamic_actors']))

    if kind == 'stopped_vehicle':
        m = re.search(r'stationary (%s) vehicle' % '|'.join(COLOR_WORDS), low)
        color = m.group(1) if m else None
        actors.append({'id': 'lead_vehicle', 'role': 'stationary_vehicle',
                       'asset': 'blue_sedan' if color == 'blue' else None,
                       'appearance': {'color': color}, 'motion': 'stationary'})
        relations.append({'subject': 'lead_vehicle', 'relation': 'ahead_same_lane_of_ego'})
        reqs.append(req(P + '-A1', 'actor', 'A stationary %s vehicle exists ahead in the ego lane' % (color or ''),
                        {'actor': 'lead_vehicle', 'color': color},
                        'carla_scenario.spawn_forward_scene',
                        ['actor_present', 'actor_stationary', 'actor_ahead_same_lane'],
                        status='implemented' if color == 'blue' else 'blocked',
                        blocker=None if color == 'blue' else 'Only blue lead vehicle supported'))
        reqs.append(req(P + '-A2', 'appearance', 'Lead vehicle is rendered %s' % color,
                        {'actor': 'lead_vehicle', 'color': color}, 'blueprint color attribute',
                        ['actor_color_rendered']))
        reqs.append(req(P + '-A3', 'spatial', 'Ego approaches from behind and stops safely behind it',
                        {'actor': 'lead_vehicle', 'min_clearance_m': 1.0, 'max_clearance_m': 10.0},
                        'scripted_kinematic approach', ['approach_decreasing_distance', 'front_clearance',
                                                         'remains_ahead']))
        reqs.append(req(P + '-A4', 'visibility', 'Lead vehicle visible in the final scene',
                        {'actor': 'lead_vehicle'}, 'camera geometry', ['actor_visible_final']))
        if 'roadside vehicle' in low:
            actors.append({'id': 'roadside_vehicle', 'role': 'stationary_vehicle',
                           'asset': 'roadside_sedan', 'motion': 'stationary',
                           'visibility': 'clearly_visible'})
            relations.append({'subject': 'roadside_vehicle', 'relation': 'roadside_right_of_lead'})
            reqs.append(req(P + '-A5', 'actor', 'A second, clearly visible roadside vehicle stays stationary',
                            {'actor': 'roadside_vehicle', 'min_visible_fraction': 0.6},
                            'carla_scenario.spawn_forward_scene',
                            ['actor_present', 'actor_stationary', 'actor_visible', 'roadside_placement']))

    if kind == 'traffic_cone':
        appearance = 'orange_and_white_traffic_cone' if 'orange-and-white' in low else 'traffic_cone'
        cat = sc.ASSET_CATALOG.get(appearance, {})
        actors.append({'id': 'cone', 'role': 'obstacle', 'asset': appearance,
                       'blueprint': cat.get('blueprint'),
                       'diagnostic_substitute': cat.get('diagnostic_substitute'),
                       'appearance': {'colors': ['orange', 'white'] if 'white' in appearance else ['orange']},
                       'motion': 'stationary'})
        relations.append({'subject': 'cone', 'relation': 'centered_in_destination_lane'})
        reqs.append(req(P + '-A1', 'actor', 'Cone exists, stationary, in the destination lane after the turn',
                        {'actor': 'cone', 'max_lateral_offset_m': 0.35},
                        'carla_scenario.spawn_turn_scene', ['actor_present', 'actor_stationary',
                                                             'centered_in_lane']))
        blocked = cat.get('blueprint') is None
        reqs.append(req(P + '-A2', 'appearance', 'Conventional orange-and-white traffic cone',
                        {'actor': 'cone', 'asset': appearance}, 'ASSET_CATALOG',
                        ['asset_appearance', 'actor_color_rendered'],
                        status='blocked' if blocked else 'implemented',
                        blocker=cat.get('blocker') if blocked else None))
        reqs.append(req(P + '-A3', 'spatial', 'Approach the cone, stop short with positive clearance, '
                        'never pass it; cone stays ahead and visible through the end',
                        {'actor': 'cone', 'min_clearance_m': 0.5, 'max_clearance_m': 10.0},
                        'mapped route ends before cone', ['approach_decreasing_distance',
                                                          'front_clearance', 'remains_ahead',
                                                          'actor_visible_final']))

    # ---- traceability of every source sentence --------------------------------
    # (pattern, requirement-id suffix prefixes, motion action types)
    rules = [
        (r'\bweather\b', ['G3'], []), (r'total duration', ['G1'], []),
        (r'revers', [], ['reverse']),
        (r'remain stopped|stop short|stop safely|\bstop\b|stationary ending|hold through|followed by a stop', [], ['stop']),
        (r'turn right|right turn', [], ['turn_right']),
        (r'drive forward|forward travel|approach', ['A3'], ['forward']),
        (r'camera', ['C1', 'G4'], []), (r'signal', ['S1', 'S2'], []),
        (r'intersection', ['S3'], []), (r'empty road', ['E1'], []),
        (r'blue vehicle', ['A1', 'A2', 'A4'], []), (r'roadside vehicle', ['A5'], []),
        (r'\bcone\b', ['A1', 'A3'], []), (r'orange-and-white|cone identity', ['A2'], []),
        (r'lane placement|centered in the travel lane', ['A1'], []),
    ]
    meta = re.compile(r'^(experiment id|title|scenario type|hypothesis)\b|the model will|^test\b|'
                      r'timing error|whether it|whether the model', re.I)
    ids = [r['id'] for r in reqs]
    motion_by_action = {}
    for r in reqs:
        if r['kind'] == 'motion':
            motion_by_action.setdefault(r['params']['action'], []).append(r['id'])

    def trace(text):
        t = text.lower()
        hit = set()
        for pat, suffixes, acts in rules:
            if re.search(pat, t):
                for s in suffixes:
                    hit.update(i for i in ids if i.split('-', 1)[1].startswith(s))
                for act in acts:
                    hit.update(motion_by_action.get(act, []))
        return sorted(hit)

    traceability = []
    for source, items in (('original.hypothesis', sentences(hyp)),
                          ('translation.requirements', translated.get('requirements', []))):
        for k, text in enumerate(items):
            mapped = trace(text)
            if meta.search(text):
                category = 'evaluation_protocol_or_hypothesis'
            elif mapped:
                category = 'simulator_requirement'
            else:
                category = 'unmapped'
            traceability.append({'source': source, 'index': k, 'text': text,
                                 'category': category, 'requirement_ids': mapped})
    for item in traceability:
        if item['category'] == 'unmapped':
            rid = '%s-U%d' % (P, len([r for r in reqs if '-U' in r['id']]) + 1)
            reqs.append(req(rid, 'unmapped', item['text'], {}, None, [], status='blocked',
                            blocker='No runner feature or validator check implements this text'))
            item['requirement_ids'] = [rid]

    return {
        'id': exp_id, 'schema_version': SCHEMA_VERSION,
        'original': original,
        'translation': {'actions': actions, 'environment_events': events,
                        'requirements': translated.get('requirements', [])},
        'scenario_type': kind, 'weather': original['weather'], 'duration_s': duration, 'fps': FPS,
        'timeline': actions, 'environment_events': events,
        'actors': actors, 'spatial_relations': relations, 'route': route,
        'camera': {'mount': 'ego_rigid', 'location_m': [1.6, 0.0, 1.9], 'independent_pan': False,
                   'width': 640, 'height': 360, 'fov_deg': 90.0, 'sensor_tick': 0.0},
        'evaluation_protocol': {'timing_tolerance_s': 1.0,
                                'model_inputs': 'video only (neutral prompt); no spec or logs'},
        'requirements': reqs, 'traceability': traceability,
        'blocked_requirements': [r['id'] for r in reqs if r['status'] == 'blocked'],
    }


def compile_all(original_path=ORIGINAL, translated_path=TRANSLATED):
    original = json.loads(Path(original_path).read_text(encoding='utf-8'))
    translated = json.loads(Path(translated_path).read_text(encoding='utf-8'))
    by_id = {e['id']: e for e in translated['experiments']}
    out = {'schema_version': SCHEMA_VERSION,
           'sources': {'experiments_json': str(original_path),
                       'experiments_json_sha256': sha256_file(original_path),
                       'executable_experiments_json': str(translated_path),
                       'executable_experiments_json_sha256': sha256_file(translated_path)},
           'experiments': [], 'untranslated': []}
    failed = {f['id']: f['error'] for f in translated.get('failed', [])}
    for exp in original['experiments']:
        if exp['id'] not in by_id:
            if exp['id'] in failed:  # recorded as untranslatable by translate_experiments.py --typed
                out['untranslated'].append({'id': exp['id'], 'original': exp, 'error': failed[exp['id']]})
                continue
            raise ValueError('No translation for %s' % exp['id'])
        out['experiments'].append(compile_one(exp, by_id[exp['id']]))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--original', default=str(ORIGINAL))
    ap.add_argument('--translated', default=str(TRANSLATED))
    ap.add_argument('--output', default=str(OUTPUT))
    args = ap.parse_args()
    specs = compile_all(args.original, args.translated)
    Path(args.output).write_text(json.dumps(specs, indent=2), encoding='utf-8')
    for e in specs['experiments']:
        print(e['id'], '%d requirements' % len(e['requirements']),
              'blocked:', e['blocked_requirements'] or 'none')
    print('Saved:', args.output)


if __name__ == '__main__':
    main()
