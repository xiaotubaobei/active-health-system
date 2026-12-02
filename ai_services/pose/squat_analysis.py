"""Conservative 2D squat measurements; thresholds are engineering heuristics, not grading rules."""
import math
from statistics import median


def angle(a, b, c):
    u, v = (a[0]-b[0], a[1]-b[1]), (c[0]-b[0], c[1]-b[1])
    norm = math.hypot(*u)*math.hypot(*v)
    return math.degrees(math.acos(max(-1, min(1, sum(x*y for x,y in zip(u,v))/norm)))) if norm > 1e-6 else None


def analyze_squat(pose, exercise):
    result = {"version": "squat2d-v1", "source": "server_pose_sequence", "status": "unsupported",
              "rep_count": None, "rep_intervals": [], "curve": [], "key_times_sec": [],
              "limitations": ["二维投影角度不是真实三维关节角度；不评估受力、核心收紧或动作安全。",
                               "计次阈值尚未用专家标注数据校准，结果为试用测量。"]}
    if 'squat' not in exercise.lower() and '深蹲' not in exercise:
        return result
    meta = pose.get('frame_meta', {})
    w, h = meta.get('width', 0), meta.get('height', 0)
    frames = pose.get('coco17_frames', [])
    result.update(status='insufficient_evidence', total_frames=len(frames), valid_frames=0)
    if not w or not h or not frames:
        result['reason'] = '缺少画面尺寸或姿态序列'
        return result
    rows, rejected = [], 0
    for f in frames:
        try:
            kp, scores = f['keypoints'], f['confidence']
            points = [(float(kp[i*3])*w, float(kp[i*3+1])*h) for i in range(17)]
            good = lambda i: math.isfinite(scores[i]) and scores[i] >= .5 and all(math.isfinite(v) for v in points[i]) and 0 <= points[i][0] <= w and 0 <= points[i][1] <= h
            sides = [(hip,knee,ankle) for hip,knee,ankle in [(11,13,15),(12,14,16)] if all(good(i) for i in (hip,knee,ankle))]
            if not sides or f.get('person_count', 1) != 1:
                rejected += 1
                continue
            lengths = [math.dist(points[a],points[b])+math.dist(points[b],points[c]) for a,b,c in sides]
            if min(lengths) < h*.12:
                rejected += 1
                continue
            t = float(f['t_ms'])/1000
            if not math.isfinite(t) or t < 0 or (rows and t <= rows[-1]['time_sec']):
                rejected += 1
                continue
            angles = {name: angle(points[a],points[b],points[c]) if all(good(i) for i in (a,b,c)) else None for name,a,b,c in [('left_knee_deg',11,13,15),('right_knee_deg',12,14,16)]}
            hip_y = median([points[a][1] for a,_,_ in sides])
            ankle_y = median([points[c][1] for _,_,c in sides])
            trunk = angle((0,-1),(0,0),(median([points[i][0] for i in (5,6)])-median([points[i][0] for i in (11,12)]), median([points[i][1] for i in (5,6)])-hip_y)) if all(good(i) for i in (5,6,11,12)) else None
            rows.append(dict(time_sec=t, hip_y=hip_y, ankle_y=ankle_y, leg_length=median(lengths), trunk_tilt_deg=trunk, **angles))
        except (KeyError, ValueError, TypeError, IndexError):
            rejected += 1
    duration = float(meta.get('duration_sec', 0))
    expected = max(len(frames), round(duration*pose.get('sample_hz', 6)))
    ratio = len(rows)/max(1, expected)
    result.update(valid_frames=len(rows), valid_ratio=round(min(1,ratio),3), rejected_frames=rejected)
    if len(rows) < 6:
        result['reason'] = '可信腿部关键点不足；需要原始置信度和完整髋膝踝'
        return result
    scale = median([r['leg_length'] for r in rows])
    # Relative to ankles reduces translation; the standing baseline is only a candidate until a full cycle returns.
    heights = [r['hip_y']-r['ankle_y'] for r in rows]
    baseline = sorted(heights)[max(0,int(len(heights)*.1)-1)]
    smooth = []
    for i,r in enumerate(rows):
        neighborhood = [heights[j] for j in range(max(0,i-1),min(len(rows),i+2)) if abs(rows[j]['time_sec']-r['time_sec']) <= .4]
        smooth.append((median(neighborhood)-baseline)/scale)
    reps, armed, start, peak, partial = [], 0, None, None, 0
    previous = None
    for i,(r,depth) in enumerate(zip(rows,smooth)):
        gap = previous is not None and (r['time_sec']-previous['time_sec'] > .5 or abs(r['hip_y']-previous['hip_y'])/scale > .35 or abs(r['ankle_y']-previous['ankle_y'])/scale > .18)
        if gap:
            partial += int(start is not None)
            armed, start, peak = 0, None, None
        if start is None:
            if depth <= .08:
                armed += 1
            elif depth >= .12 and armed >= 2:
                start = max(0,i-1)
                peak = i
                armed = 0
        else:
            if depth > smooth[peak]:
                peak = i
            elapsed = r['time_sec']-rows[start]['time_sec']
            if elapsed > 12:
                partial += 1
                start,peak,armed = None,None,0
            elif depth <= .08:
                if smooth[peak] >= .22 and .7 <= elapsed <= 12 and rows[peak]['time_sec'] > rows[start]['time_sec']:
                    segment = rows[start:i+1]
                    rep = dict(start_sec=rows[start]['time_sec'], bottom_sec=rows[peak]['time_sec'], end_sec=r['time_sec'], descent_sec=rows[peak]['time_sec']-rows[start]['time_sec'], ascent_sec=r['time_sec']-rows[peak]['time_sec'], hip_drop_leg_ratio=round(smooth[peak],3))
                    for key in ('left_knee_deg','right_knee_deg','trunk_tilt_deg'):
                        values = [s[key] for s in segment if s[key] is not None]
                        rep[key] = {'min':round(min(values),1),'max':round(max(values),1)} if values else None
                    reps.append(rep)
                else:
                    partial += 1
                start,peak,armed = None,None,1
        previous = r
        result['curve'].append({**{k:round(v,3) if v is not None else None for k,v in r.items() if k not in ('hip_y','ankle_y','leg_length')}, 'hip_drop_leg_ratio':round(depth,3)})
    partial += int(start is not None)
    result.update(status='ok' if ratio >= .7 else 'partial', rep_count=len(reps) if ratio >= .7 else None, detected_complete_cycles=len(reps), rep_intervals=reps, incomplete_candidates=partial,
                  key_times_sec=sorted({t for rep in reps for t in (rep['start_sec'],rep['bottom_sec'],rep['end_sec'])}),
                  method='髋相对踝的纵向位移 / 可见腿链长度；两帧站立确认、滞回和断点重置',
                  thresholds={'standing':.08,'departure':.12,'minimum_drop':.22,'max_gap_sec':.5,'minimum_duration_sec':.7},
                  reason='已对完整有效序列分析；未闭合或过浅候选不计入完整周期。' if ratio >= .7 else '有效覆盖不足，仅列出可信片段中的完整周期，不给出整段次数。')
    return result
