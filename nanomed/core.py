"""Synthetic microscopy and offline 2-D particle tracking. No clinical control."""
from __future__ import annotations
import csv
import math
import subprocess
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
import cv2
import numpy as np
from scipy.optimize import linear_sum_assignment

MAX_FRAMES = 1200
MAX_PIXELS = 1920 * 1080
COLORS = [(70, 220, 160), (90, 175, 255), (255, 185, 95), (240, 130, 210), (110, 220, 245), (230, 220, 120), (215, 145, 120), (150, 160, 255)]  # BGR

@dataclass
class Settings:
    polarity: str = 'bright'
    threshold: int = 0  # 0 = per-frame Otsu
    min_area: int = 12
    max_area: int = 400
    max_step: float = 18.0  # pixels per frame
    max_gap: int = 3  # missing frames tolerated
    min_length: int = 5
    um_per_px: float = 0.0  # 0 = uncalibrated
    fps_override: float = 0.0

    def validate(self):
        if self.polarity not in ('bright', 'dark') or not 0 <= self.threshold <= 255:
            raise ValueError('Invalid polarity or threshold')
        if not 1 <= self.min_area <= self.max_area <= 100000:
            raise ValueError('Area must satisfy 1 <= min <= max <= 100000')
        if not 0 < self.max_step <= 500 or not 0 <= self.max_gap <= 30 or not 1 <= self.min_length <= MAX_FRAMES:
            raise ValueError('Invalid tracking settings')
        if not math.isfinite(self.um_per_px) or not math.isfinite(self.fps_override) or not 0 <= self.um_per_px <= 10000 or not 0 <= self.fps_override <= 1000:
            raise ValueError('Invalid calibration or fps')


def write_csv(path, rows, fields):
    with Path(path).open('w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader(); w.writerows(rows)


def video_writer(path, fps, width, height):
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*'MJPG'), fps, (width, height))
    if not w.isOpened():
        w.release(); raise RuntimeError('Cannot create MJPEG video')
    return w


def browser_video(source, target):
    """Transcode with bundled ffmpeg; no system ffmpeg required."""
    import imageio_ffmpeg
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), '-nostdin', '-y', '-loglevel', 'error', '-i', str(source), '-an', '-c:v', 'libx264', '-preset', 'fast', '-crf', '21', '-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(target)]
    subprocess.run(cmd, check=True, capture_output=True, timeout=180)


def generate_synthetic(directory, particles=6, frames=150, fps=20.0, seed=42, noise=5.0, polarity='bright'):
    """Separated trajectories for a reproducible baseline, not physical nanoscale dynamics."""
    if not 1 <= particles <= 12 or not 10 <= frames <= 400 or not 1 <= fps <= 60 or not 0 <= noise <= 35 or polarity not in ('bright','dark'):
        raise ValueError('Invalid synthetic parameters')
    d = Path(directory); d.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    width, height = 640, 400
    # Separate tiles avoid ambiguous identity during baseline tests.
    cols = min(particles, 4); rows = math.ceil(particles / cols)
    cw, ch = width / cols, height / rows
    motions = []
    for j in range(particles):
        cx, cy = (j % cols + .5) * cw, (j // cols + .5) * ch
        ax, ay = cw * rng.uniform(.22, .35), ch * rng.uniform(.19, .34)
        motions.append((cx, cy, ax, ay, rng.uniform(.025,.055), rng.uniform(0,2*math.pi), rng.uniform(.02,.045), rng.uniform(0,2*math.pi), int(rng.integers(5,8))))
    yy, xx = np.mgrid[:height,:width].astype(np.float32)
    background = 26 + 9 * (xx / width) + 5 * np.sin(yy / 36)
    truth = []
    path = d / 'synthetic.avi'
    writer = video_writer(path, fps, width, height)
    try:
        for f in range(frames):
            img = np.clip(background + rng.normal(0,noise,(height,width)),0,255).astype(np.uint8)
            for j,(cx,cy,ax,ay,wx,px,wy,py,r) in enumerate(motions):
                x = cx + ax * math.sin(wx*f+px); y = cy + ay * math.cos(wy*f+py)
                # Subpixel centers using fixed-point OpenCV coordinates.
                cv2.circle(img, (round(x*16),round(y*16)),r*16,220+j%3*10,-1,lineType=cv2.LINE_AA,shift=4)
                truth.append(dict(frame=f,time_s=f/fps,particle_id=j+1,x_px=round(x,6),y_px=round(y,6)))
            img = cv2.GaussianBlur(img,(3,3),.6)
            if polarity == 'dark': img = 255-img
            writer.write(cv2.cvtColor(img,cv2.COLOR_GRAY2BGR))
    finally:
        writer.release()
    write_csv(d/'ground_truth.csv',truth,['frame','time_s','particle_id','x_px','y_px'])
    return path


def detect(frame, s):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    gray = cv2.GaussianBlur(gray, (3,3),0)
    mode = cv2.THRESH_BINARY if s.polarity == 'bright' else cv2.THRESH_BINARY_INV
    if s.threshold == 0: mode |= cv2.THRESH_OTSU
    _, mask = cv2.threshold(gray,s.threshold,255,mode)
    # Components are intensity-independent after segmentation.
    n, _, stats, centers = cv2.connectedComponentsWithStats(mask,8)
    valid = np.flatnonzero((stats[1:,cv2.CC_STAT_AREA]>=s.min_area)&(stats[1:,cv2.CC_STAT_AREA]<=s.max_area))+1
    if len(valid) > 300:
        raise ValueError('Too many detections (>300/frame). Adjust polarity, threshold or area.')
    return centers[valid].astype(float)


class Linker:
    """Constant-velocity prediction, gated Hungarian matching, bounded gap memory."""
    def __init__(self,s):
        self.s=s; self.tracks={}; self.active={}; self.next_id=1

    def update(self,frame,detections):
        for tid,last in list(self.active.items()):
            if frame-last > self.s.max_gap+1: del self.active[tid]
        ids=list(self.active); used=set()
        if ids and len(detections):
            predictions=[]; previous=[]; limits=[]
            for tid in ids:
                h=self.tracks[tid]; f,p=h[-1]; dt=frame-f
                v=(p-h[-2][1])/(f-h[-2][0]) if len(h)>1 else np.zeros(2)
                predictions.append(p+v*dt); previous.append(p); limits.append(self.s.max_step*dt)
            cost=np.linalg.norm(np.asarray(predictions)[:,None,:]-detections[None,:,:],axis=2)
            step=np.linalg.norm(np.asarray(previous)[:,None,:]-detections[None,:,:],axis=2)
            lim=np.asarray(limits)[:,None]
            valid=(step<=lim)&(cost<=2*lim)
            # Invalid edges cannot displace valid assignments (large finite penalty).
            rr,cc=linear_sum_assignment(np.where(valid,cost,1e9))
            for r,c in zip(rr,cc):
                if valid[r,c]:
                    tid=ids[r]; self.tracks[tid].append((frame,detections[c].copy())); self.active[tid]=frame; used.add(int(c))
        for i,p in enumerate(detections):
            if i in used: continue
            tid=self.next_id; self.next_id+=1
            self.tracks[tid]=[(frame,p.copy())]; self.active[tid]=frame


OBS_FIELDS=['track_id','frame','time_s','x_px','y_px','x_um','y_um','gap_frames','step_px','speed_px_s','speed_um_s']
SUMMARY_FIELDS=['track_id','observations','first_frame','last_frame','duration_s','path_px','net_displacement_px','mean_speed_px_s','path_um','net_displacement_um','mean_speed_um_s']


def measurements(tracks,fps,scale):
    observations=[]; summaries=[]
    def r(x): return round(float(x),6)
    for tid,h in sorted(tracks.items()):
        path=0.0; prev=None
        for f,p in h:
            gap=step=speed=None
            if prev is not None:
                gap=f-prev[0]; step=float(np.linalg.norm(p-prev[1])); path+=step; speed=step*fps/gap
            observations.append(dict(track_id=tid,frame=f,time_s=r(f/fps),x_px=r(p[0]),y_px=r(p[1]),x_um=r(p[0]*scale) if scale else '',y_um=r(p[1]*scale) if scale else '',gap_frames=gap if gap is not None else '',step_px=r(step) if step is not None else '',speed_px_s=r(speed) if speed is not None else '',speed_um_s=r(speed*scale) if speed is not None and scale else ''))
            prev=(f,p)
        duration=(h[-1][0]-h[0][0])/fps; net=float(np.linalg.norm(h[-1][1]-h[0][1])); avg=path/duration if duration else None
        summaries.append(dict(track_id=tid,observations=len(h),first_frame=h[0][0],last_frame=h[-1][0],duration_s=r(duration),path_px=r(path),net_displacement_px=r(net),mean_speed_px_s=r(avg) if avg is not None else '',path_um=r(path*scale) if scale else '',net_displacement_um=r(net*scale) if scale else '',mean_speed_um_s=r(avg*scale) if scale and avg is not None else ''))
    observations.sort(key=lambda x:(x['frame'],x['track_id']))
    return observations,summaries


def _draw_paths(img,tracks,frame=None):
    for tid,h in tracks.items():
        pts=[(f,p) for f,p in h if frame is None or f<=frame]
        if not pts: continue
        color=COLORS[(tid-1)%len(COLORS)]
        for (f1,p1),(f2,p2) in zip(pts,pts[1:]):
            a,b=tuple(np.rint(p1).astype(int)),tuple(np.rint(p2).astype(int))
            if f2-f1==1: cv2.line(img,a,b,color,1,cv2.LINE_AA)
            else: # gaps are not observed; draw endpoints only
                cv2.circle(img,a,2,color,1); cv2.circle(img,b,2,color,1)
        f,p=pts[-1]; pos=tuple(np.rint(p).astype(int))
        if frame is None or f==frame:
            cv2.circle(img,pos,8,color,1,cv2.LINE_AA)
            cv2.putText(img,f'#{tid}',(pos[0]+9,max(12,pos[1]-7)),cv2.FONT_HERSHEY_SIMPLEX,.4,color,1,cv2.LINE_AA)


def analyze(source,directory,settings=None,render=True):
    s=settings or Settings(); s.validate(); d=Path(directory); d.mkdir(parents=True,exist_ok=True)
    cap=cv2.VideoCapture(str(source))
    if not cap.isOpened(): cap.release(); raise ValueError('Cannot open video. Try a constant-frame-rate MP4 or AVI.')
    fps=s.fps_override or cap.get(cv2.CAP_PROP_FPS)
    if not math.isfinite(fps) or not 0<fps<=1000: cap.release(); raise ValueError('Missing/invalid fps; supply fps override.')
    linker=Linker(s); f=0; first=None; last=None
    try:
        while True:
            ok,img=cap.read()
            if not ok: break
            if f>=MAX_FRAMES: raise ValueError(f'Video exceeds {MAX_FRAMES} frames; trim first.')
            if img.shape[0]*img.shape[1]>MAX_PIXELS: raise ValueError('Video exceeds 1920x1080 pixel budget.')
            if first is None: first=img.copy()
            if img.shape != first.shape: raise ValueError('Variable frame dimensions not supported.')
            last=img
            linker.update(f,detect(img,s)); f+=1
    finally: cap.release()
    if f==0: raise ValueError('No decodable frames')
    tracks={tid:h for tid,h in linker.tracks.items() if len(h)>=s.min_length}
    obs,summaries=measurements(tracks,fps,s.um_per_px)
    write_csv(d/'tracks.csv',obs,OBS_FIELDS); write_csv(d/'track_summary.csv',summaries,SUMMARY_FIELDS)
    h,w=first.shape[:2]
    canvas=cv2.convertScaleAbs(first,alpha=.42,beta=8)
    _draw_paths(canvas,tracks)
    cv2.putText(canvas,'NanoMed Tracker | full trajectories',(10,20),cv2.FONT_HERSHEY_SIMPLEX,.5,(240,240,240),1,cv2.LINE_AA)
    if not cv2.imwrite(str(d/'trajectories.png'),canvas): raise RuntimeError('Cannot write trajectory PNG')
    if render:
        cap=cv2.VideoCapture(str(source)); writer=video_writer(d/'annotated.avi',fps,w,h)
        # Draw a short trailing history per active track, so complexity remains bounded.
        per_frame=defaultdict(list)
        for tid,history in tracks.items():
            for i,(fr,p) in enumerate(history): per_frame[fr].append((tid,history[max(0,i-35):i+1]))
        try:
            for k in range(f):
                ok,img=cap.read()
                if not ok: raise ValueError('Video could not be decoded consistently.')
                _draw_paths(img,dict(per_frame[k]),k)
                cv2.putText(img,f'Frame {k} | t={k/fps:.2f}s',(8,18),cv2.FONT_HERSHEY_SIMPLEX,.46,(100,250,240),1,cv2.LINE_AA)
                writer.write(img)
        finally: cap.release(); writer.release()
        browser_video(d/'annotated.avi',d/'annotated.mp4')
    speeds=[row['mean_speed_px_s'] for row in summaries if row['mean_speed_px_s']!='']
    total_duration=sum(row['duration_s'] for row in summaries)
    mean=sum(row['path_px'] for row in summaries)/total_duration if total_duration else None
    return dict(frames=f,fps=fps,width=w,height=h,tracks=len(tracks),observations=len(obs),mean_speed=round(mean*(s.um_per_px or 1),4) if mean is not None else None,unit='μm/s' if s.um_per_px else 'px/s',um_per_px=s.um_per_px,summaries=summaries,discarded_tracks=len(linker.tracks)-len(tracks))


def benchmark(truth_csv,tracks_csv,gate=5):
    """Framewise one-to-one association; measures positional and identity errors separately."""
    true=defaultdict(list); pred=defaultdict(list)
    for path,bucket,idkey in [(truth_csv,true,'particle_id'),(tracks_csv,pred,'track_id')]:
        with Path(path).open(encoding='utf-8-sig') as file:
            for row in csv.DictReader(file): bucket[int(row['frame'])].append((int(row[idkey]),float(row['x_px']),float(row['y_px'])))
    errors=[]; switches=0; last_id={}; tp=0; speed_errors=[]; prev={}
    for f in sorted(set(true)|set(pred)):
        a,b=true[f],pred[f]
        if not a or not b: continue
        aa=np.asarray([x[1:] for x in a]); bb=np.asarray([x[1:] for x in b]); cost=np.linalg.norm(aa[:,None]-bb[None,:],axis=2)
        rr,cc=linear_sum_assignment(np.where(cost<=gate,cost,1e9))
        for r,c in zip(rr,cc):
            if cost[r,c]>gate: continue
            tid,pid=a[r][0],b[c][0]; tp+=1; errors.append(float(cost[r,c]))
            if tid in last_id and last_id[tid]!=pid: switches+=1
            if tid in prev:
                pf,pa,pb,oldpid=prev[tid]
                if f==pf+1 and pid==oldpid: speed_errors.append(abs(float(np.linalg.norm(aa[r]-pa)-np.linalg.norm(bb[c]-pb))))
            prev[tid]=(f,aa[r],bb[c],pid); last_id[tid]=pid
    nt=sum(map(len,true.values())); npred=sum(map(len,pred.values()))
    return dict(truth_observations=nt,estimated_observations=npred,matched=tp,precision=tp/npred if npred else 0,recall=tp/nt if nt else 0,position_mae_px=float(np.mean(errors)) if errors else None,position_rmse_px=float(np.sqrt(np.mean(np.square(errors)))) if errors else None,position_p95_px=float(np.percentile(errors,95)) if errors else None,id_switches=switches,step_distance_mae_px=float(np.mean(speed_errors)) if speed_errors else None,gate_px=gate)
