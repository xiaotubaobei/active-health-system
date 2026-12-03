"""Conservative 2D squat measurements; thresholds are engineering heuristics, not grading rules."""
import math
from statistics import median


def measurement_stats(values):
    values = [v for v in values if v is not None and math.isfinite(v)]
    return {'samples': len(values), 'min': round(min(values), 3),
            'max': round(max(values), 3), 'median': round(median(values), 3)} if values else None


def capture_guidance(quality):
    reasons = quality['rejection_reasons']
    advice = []
    if reasons.get('multiple_people'):
        advice.append('画面中检测到多人，请只保留本次训练者，避免其他人经过镜头。')
    if quality['missing_pose_frames'] or reasons.get('no_person'):
        advice.append('部分时刻未取得人体姿态，请让训练者全身持续留在画面内，并检查光照和遮挡。')
    if reasons.get('leg_keypoints') or reasons.get('leg_geometry'):
        advice.append('部分髋、膝或踝关键点不可信，请让腿部完整入画、减少遮挡，避免距离镜头过远。')
    if reasons.get('invalid_timestamp') or reasons.get('invalid_frame'):
        advice.append('部分姿态记录或时间戳无效，请重新上传原始视频；若仍出现，请联系维护者检查推理结果。')
    if quality['max_valid_gap_sec'] > .5:
        advice.append('有效姿态中间存在超过 0.5 秒的断点，跨断点的动作不能合并计次；请连续拍摄完整动作。')
    if max(quality.get('leading_unobserved_sec', 0), quality.get('trailing_unobserved_sec', 0)) > .5:
        advice.append('视频开头或结尾有较长时段缺少可信姿态，无法确认整段动作次数；请让训练者从开始到结束持续入画。')
    return advice


def angle(a, b, c):
    u, v = (a[0]-b[0], a[1]-b[1]), (c[0]-b[0], c[1]-b[1])
    norm = math.hypot(*u)*math.hypot(*v)
    return math.degrees(math.acos(max(-1, min(1, sum(x*y for x,y in zip(u,v))/norm)))) if norm > 1e-6 else None


def analyze_squat(pose, exercise):
    result = {"version": "squat2d-v3", "source": "server_pose_sequence", "status": "unsupported",
              "rep_count": None, "rep_intervals": [], "curve": [], "key_times_sec": [],
              "limitations": ["二维投影角度不是真实三维关节角度；不评估受力、核心收紧或动作安全。",
                               "计次阈值尚未用专家标注数据校准，结果为试用测量。"]}
    if 'squat' not in exercise.lower() and '深蹲' not in exercise:
        return result
    meta = pose.get('frame_meta', {})
    frames = pose.get('coco17_frames', [])
    result.update(status='insufficient_evidence', total_frames=len(frames), valid_frames=0)
    try:
        w, h = float(meta.get('width', 0)), float(meta.get('height', 0))
        duration, hz = float(meta.get('duration_sec', 0)), float(pose.get('sample_hz', 6))
        if not all(math.isfinite(v) and v > 0 for v in (w, h, duration, hz)):
            raise ValueError('invalid metadata')
    except (ValueError, TypeError):
        result['reason'] = '视频尺寸、时长或采样频率缺失或无效，无法核对时间和覆盖率'
        result['capture_guidance'] = ['请重新上传可正常播放的原始视频；若仍出现，请检查姿态服务返回的视频元信息。']
        return result
    result['duration_sec'] = duration
    rows, reasons = [], {}
    def reject(reason):
        reasons[reason] = reasons.get(reason, 0) + 1
    for f in frames:
        try:
            t = float(f['t_ms'])/1000
            if not math.isfinite(t) or not 0 <= t < duration or (rows and t <= rows[-1]['time_sec']):
                reject('invalid_timestamp')
                continue
            if f.get('person_count', 1) != 1:
                reject('no_person' if f.get('person_count') == 0 else 'multiple_people')
                continue
            kp, scores = f['keypoints'], [float(v) for v in f.get('confidence', [])]
            if len(scores) < 17:
                reject('leg_keypoints')
                continue
            points = [(float(kp[i*3])*w, float(kp[i*3+1])*h) for i in range(17)]
            good = lambda i: math.isfinite(scores[i]) and scores[i] >= .5 and all(math.isfinite(v) for v in points[i]) and 0 <= points[i][0] <= w and 0 <= points[i][1] <= h
            sides = [(hip,knee,ankle) for hip,knee,ankle in [(11,13,15),(12,14,16)] if all(good(i) for i in (hip,knee,ankle))]
            if not sides:
                reject('leg_keypoints')
                continue
            # A coincident hip/knee/ankle cannot form a measurable leg, even if
            # the other segment is long. Keep a sound side when the other fails.
            sides = [(a,b,c) for a,b,c in sides
                     if min(math.dist(points[a],points[b]), math.dist(points[b],points[c])) >= h*.03
                     and math.dist(points[a],points[b])+math.dist(points[b],points[c]) >= h*.12]
            if not sides:
                reject('leg_geometry')
                continue
            lengths = [math.dist(points[a],points[b])+math.dist(points[b],points[c]) for a,b,c in sides]
            angles = {name: angle(points[a],points[b],points[c]) if (a,b,c) in sides else None for name,a,b,c in [('left_knee_deg',11,13,15),('right_knee_deg',12,14,16)]}
            hip_y = median([points[a][1] for a,_,_ in sides])
            ankle_y = median([points[c][1] for _,_,c in sides])
            trunk = angle((0,-1),(0,0),(median([points[i][0] for i in (5,6)])-median([points[i][0] for i in (11,12)]), median([points[i][1] for i in (5,6)])-median([points[i][1] for i in (11,12)]))) if all(good(i) for i in (5,6,11,12)) else None
            rows.append(dict(time_sec=t, hip_y=hip_y, ankle_y=ankle_y, leg_length=median(lengths), trunk_tilt_deg=trunk, **angles))
        except (KeyError, ValueError, TypeError, IndexError):
            reject('invalid_frame')
    expected = max(len(frames), math.ceil(duration*hz))
    ratio = len(rows)/max(1, expected)
    quality = {'expected_frames': expected, 'missing_pose_frames': max(0, expected-len(frames)),
               'rejection_reasons': reasons,
               'leading_unobserved_sec': round(rows[0]['time_sec'] if rows else duration, 3),
               'trailing_unobserved_sec': round(max(0, duration - 1/hz - rows[-1]['time_sec']) if rows else duration, 3),
               'max_valid_gap_sec': round(max((b['time_sec']-a['time_sec'] for a,b in zip(rows, rows[1:])), default=0), 3)}
    result.update(valid_frames=len(rows), valid_ratio=round(min(1,ratio),3), rejected_frames=sum(reasons.values()),
                  quality=quality, capture_guidance=capture_guidance(quality),
                  measurement_summary={key: measurement_stats(r[key] for r in rows)
                                       for key in ('left_knee_deg','right_knee_deg','trunk_tilt_deg')})
    if len(rows) < 6:
        result['reason'] = '可信腿部关键点不足；需要原始置信度和完整髋膝踝'
        result['curve'] = [{**{k:round(v,3) if v is not None else None for k,v in r.items()
                              if k not in ('hip_y','ankle_y','leg_length')}, 'hip_drop_leg_ratio':None} for r in rows]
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
    result['cycle_summary'] = {key: measurement_stats(rep[key] for rep in reps)
                               for key in ('descent_sec','ascent_sec','hip_drop_leg_ratio')}
    continuous = max(quality['max_valid_gap_sec'], quality['leading_unobserved_sec'], quality['trailing_unobserved_sec']) <= .5
    reliable_count = ratio >= .7 and continuous
    result.update(status='ok' if reliable_count else 'partial', rep_count=len(reps) if reliable_count else None, detected_complete_cycles=len(reps), rep_intervals=reps, incomplete_candidates=partial,
                  key_times_sec=sorted({t for rep in reps for t in (rep['start_sec'],rep['bottom_sec'],rep['end_sec'])}),
                  method='髋相对踝的纵向位移 / 可见腿链长度；两帧站立确认、滞回和断点重置',
                  thresholds={'standing':.08,'departure':.12,'minimum_drop':.22,'max_gap_sec':.5,'minimum_duration_sec':.7,
                              'min_confidence':.5,'min_segment_height_ratio':.03,'min_leg_chain_height_ratio':.12},
                  reason='已对完整有效序列分析；未闭合或过浅候选不计入完整周期。' if reliable_count else '有效姿态存在较长断点，仅列出可信片段中的完整周期，不给出整段次数。' if not continuous else '有效覆盖不足，仅列出可信片段中的完整周期，不给出整段次数。')
    return result
