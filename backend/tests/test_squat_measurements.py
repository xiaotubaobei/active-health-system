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
    assert analyze_squat(pose,'squat')['rep_count']==0
    pose=sequence(cycle());pose['frame_meta']['duration_sec']=100
    result=analyze_squat(pose,'squat')
    assert result['status']=='partial' and result['rep_count'] is None


def test_unsupported_exercise_does_not_get_squat_count():
    assert analyze_squat(sequence(cycle()),'开合跳')['status']=='unsupported'
