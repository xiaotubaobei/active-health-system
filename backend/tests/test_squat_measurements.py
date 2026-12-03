import math
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ai_services.pose.squat_analysis import analyze_squat, angle


def sequence(depths, step=100):
    frames=[]
    for i,d in enumerate(depths):
        p=[[.5,.2,2] for _ in range(17)]
        for hip,knee,ankle,x in [(11,13,15,.4),(12,14,16,.6)]:
            p[hip]=[x,.4+d,2];p[knee]=[x,.65,2];p[ankle]=[x,.9,2]
        frames.append({'t_ms':i*step,'keypoints':sum(p,[]),'confidence':[.95]*17,'person_count':1})
    return {'frame_meta':{'width':640,'height':480,'duration_sec':len(depths)*step/1000},'sample_hz':1000/step,'coco17_frames':frames}


def cycle():
    return [0]*5 + [i*.02 for i in range(1,11)] + [.2]*3 + [i*.02 for i in range(9,-1,-1)] + [0]*5


def test_full_cycles_and_aspect_correct_angle():
    result=analyze_squat(sequence(cycle()*2),'深蹲')
    assert result['rep_count']==2
    assert len(result['key_times_sec'])==6
    for rep in result['rep_intervals']:
        assert rep['start_sec'] < rep['bottom_sec'] < rep['end_sec']
        assert rep['descent_sec'] > 0 and rep['ascent_sec'] > 0
    assert math.isclose(angle((0,0),(1,0),(1,1)),90)


def test_stationary_and_shallow_noise_not_reps():
    assert analyze_squat(sequence([.005*(i%2) for i in range(60)]),'squat')['rep_count']==0


def test_partial_cycle_not_counted():
    result=analyze_squat(sequence([0]*5+[i*.02 for i in range(1,11)]+[.2]*5),'squat')
    assert result['rep_count']==0
    assert result['incomplete_candidates']==1


def test_missing_confidence_or_multiple_people_never_counted():
    for change in ['missing','multiple','nan']:
        pose=sequence(cycle())
        for f in pose['coco17_frames']:
            if change=='missing': f.pop('confidence')
            elif change=='multiple': f['person_count']=2
            else: f['confidence']=[float('nan')]*17
        result=analyze_squat(pose,'squat')
        assert result['rep_count'] is None and result['valid_frames']==0


def test_gap_breaks_cycle_and_low_coverage_is_partial():
    pose=sequence(cycle())
    for f in pose['coco17_frames'][17:]: f['t_ms']+=1500
    pose['frame_meta']['duration_sec'] += 1.5
    result = analyze_squat(pose,'squat')
    assert result['detected_complete_cycles'] == 0
    assert result['rep_count'] is None  # Missing interval also reduces whole-video coverage.
    assert result['quality']['max_valid_gap_sec'] > .5
    assert any('断点' in text for text in result['capture_guidance'])
    pose=sequence(cycle());pose['frame_meta']['duration_sec']=100
    result=analyze_squat(pose,'squat')
    assert result['status']=='partial' and result['rep_count'] is None


def test_unsupported_exercise_does_not_get_squat_count():
    assert analyze_squat(sequence(cycle()),'开合跳')['status']=='unsupported'


def test_high_total_coverage_does_not_hide_a_missing_cycle_or_boundary():
    for placement in ('middle', 'leading', 'trailing'):
        pose = sequence(cycle()*5)
        start = 40 if placement == 'middle' else 0 if placement == 'leading' else len(pose['coco17_frames'])-8
        for frame in pose['coco17_frames'][start:start+8]:
            frame['confidence'] = [0]*17
        result = analyze_squat(pose, 'squat')
        assert result['valid_ratio'] > .9
        assert result['rep_count'] is None and result['status'] == 'partial'
        assert result['detected_complete_cycles'] > 0
        assert any('断点' in s or '开头或结尾' in s for s in result['capture_guidance'])


def test_rejection_reasons_and_missing_pose_are_separate_and_actionable():
    pose = sequence(cycle())
    pose['coco17_frames'][0]['person_count'] = 2
    pose['coco17_frames'][1]['confidence'][11] = 0
    pose['coco17_frames'][1]['confidence'][12] = 0
    pose['coco17_frames'][2]['t_ms'] = 999999
    pose['coco17_frames'][3]['keypoints'] = []
    pose['coco17_frames'].pop(4)
    result = analyze_squat(pose, '深蹲')
    quality = result['quality']
    assert quality['rejection_reasons'] == {
        'multiple_people': 1, 'leg_keypoints': 1, 'invalid_timestamp': 1, 'invalid_frame': 1}
    assert quality['missing_pose_frames'] == 1
    assert result['rejected_frames'] == 4
    assert result['valid_frames'] + result['rejected_frames'] + quality['missing_pose_frames'] == quality['expected_frames']
    assert any('多人' in text for text in result['capture_guidance'])
    assert any('髋、膝或踝' in text for text in result['capture_guidance'])


def test_degenerate_leg_is_not_a_valid_angle_and_other_side_is_retained():
    pose = sequence(cycle())
    for frame in pose['coco17_frames']:
        frame['keypoints'][13*3:13*3+3] = frame['keypoints'][11*3:11*3+3]
    result = analyze_squat(pose, 'squat')
    assert result['rep_count'] == 1
    assert result['measurement_summary']['left_knee_deg'] is None
    assert all(row['left_knee_deg'] is None for row in result['curve'])
    assert result['measurement_summary']['right_knee_deg']['samples'] == len(cycle())
    for frame in pose['coco17_frames']:
        frame['keypoints'][14*3:14*3+3] = frame['keypoints'][12*3:12*3+3]
    result = analyze_squat(pose, 'squat')
    assert result['rep_count'] is None and result['valid_frames'] == 0
    assert result['quality']['rejection_reasons']['leg_geometry'] == len(cycle())


def test_whole_sequence_summary_includes_all_cycles_not_only_model_list():
    pose = sequence(cycle()*41)
    result = analyze_squat(pose, 'squat')
    assert result['rep_count'] == 41
    for key in ('descent_sec', 'ascent_sec', 'hip_drop_leg_ratio'):
        stats = result['cycle_summary'][key]
        assert stats['samples'] == 41
        assert stats['min'] <= stats['median'] <= stats['max']
    for key in ('left_knee_deg', 'right_knee_deg', 'trunk_tilt_deg'):
        stats = result['measurement_summary'][key]
        assert stats['samples'] == result['valid_frames']
        assert stats['min'] <= stats['median'] <= stats['max']


def test_short_leg_does_not_discard_sound_side_or_shift_trunk_center():
    pose = sequence([0]*10)
    for frame in pose['coco17_frames']:
        for index, point in [(11, [.4,.8,2]), (13, [.4,.85,2]), (5, [.7,.2,2]), (6, [.7,.2,2])]:
            frame['keypoints'][index*3:index*3+3] = point
    result = analyze_squat(pose, 'squat')
    assert result['valid_frames'] == 10
    assert result['measurement_summary']['left_knee_deg'] is None
    expected = angle((0,-1), (0,0), (.2*640, -.4*480))
    assert math.isclose(result['curve'][0]['trunk_tilt_deg'], expected, abs_tol=.001)


def test_bad_metadata_never_produces_counts_or_nonfinite_json():
    import json
    for key, value in [('width', float('nan')), ('height', -1), ('duration_sec', float('inf')),
                       ('duration_sec', None)]:
        pose = sequence(cycle())
        pose['frame_meta'][key] = value
        result = analyze_squat(pose, 'squat')
        assert result['status'] == 'insufficient_evidence' and result['rep_count'] is None
        assert result['capture_guidance']
        json.dumps(result, allow_nan=False)


def test_quality_summary_survives_too_few_valid_frames():
    pose = sequence([0]*10)
    for frame in pose['coco17_frames'][3:]:
        frame['person_count'] = 2
    result = analyze_squat(pose, 'squat')
    assert result['rep_count'] is None and result['valid_frames'] == 3
    assert result['quality']['rejection_reasons']['multiple_people'] == 7
    assert result['measurement_summary']['left_knee_deg']['samples'] == 3
    assert len(result['curve']) == 3
    assert all(row['hip_drop_leg_ratio'] is None for row in result['curve'])
    assert result['capture_guidance']
