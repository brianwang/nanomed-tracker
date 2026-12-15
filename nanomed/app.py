"""Local-only research UI. Start with python run.py."""
from pathlib import Path
from uuid import uuid4
import json, os, shutil, zipfile
from fastapi import FastAPI, File, Form, UploadFile, HTTPException, Body
from . import __version__
from .simulation import simulate
from .navigation import Scene, compare
from .vision import VisionScene, simulate_vision
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from .core import Settings, generate_synthetic, analyze, benchmark, browser_video

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get('NANOMED_DATA', str(ROOT.parent / 'runs'))).resolve()
DATA.mkdir(parents=True, exist_ok=True)
app = FastAPI(title='NanoMed Tracker', version=__version__, docs_url=None, redoc_url=None)
app.mount('/static', StaticFiles(directory=ROOT/'static'), name='static')
ALLOWED = {'synthetic.mp4','ground_truth.csv','tracks.csv','track_summary.csv','trajectories.png','annotated.mp4','metrics.json','results.zip'}

@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    try:
        return await request_validation_exception_handler(request, exc)
    except ValueError:
        # An overflowing JSON number cannot be echoed in the validation response.
        return JSONResponse(status_code=422, content={'detail': '请使用有效范围内的有限数值。'})

@app.get('/')
def home(): return FileResponse(ROOT/'static'/'index.html')

@app.get('/m1')
def m1(): return FileResponse(ROOT/'static'/'m1.html')

@app.get('/vision')
@app.get('/navigation')
def navigation(): return FileResponse(ROOT/'static'/'navigation.html')

@app.post('/api/vision')
def vision_experiment(scene: VisionScene):
    try:
        return simulate_vision(scene)
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from exc

@app.post('/api/navigation')
def navigation_experiment(scene: Scene):
    try:
        return compare(scene)
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from exc

@app.post('/api/m1')
def experiment(x: float = Body(...), y: float = Body(...),
               diameter: float = Body(...), limit: float = Body(...)):
    try:
        return {'samples': simulate(x, y, diameter, limit)}
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from exc

def complete(d, source, s, synthetic=False):
    result=analyze(source,d,s)
    if synthetic:
        browser_video(source,d/'synthetic.mp4')
        result['benchmark']=benchmark(d/'ground_truth.csv',d/'tracks.csv')
    result['job_id']=d.name
    result['synthetic']=synthetic
    (d/'metrics.json').write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    files=sorted(f.name for f in d.iterdir() if f.name in ALLOWED-{'results.zip'})
    with zipfile.ZipFile(d/'results.zip','w',zipfile.ZIP_DEFLATED) as z:
        for name in files: z.write(d/name,name)
    result['files']=files+['results.zip']
    return result

def job():
    d=DATA/uuid4().hex; d.mkdir(); return d

@app.post('/api/demo')
def demo(particles:int=Form(6), frames:int=Form(120), fps:float=Form(20), seed:int=Form(42), noise:float=Form(5), polarity:str=Form('bright'), um_per_px:float=Form(0)):
    d=job()
    try:
        s=Settings(polarity=polarity,um_per_px=um_per_px); s.validate()
        source=generate_synthetic(d,particles,frames,fps,seed,noise,polarity)
        return complete(d,source,s,True)
    except Exception as exc:
        shutil.rmtree(d,ignore_errors=True)
        raise HTTPException(400,detail=str(exc)) from exc

@app.post('/api/analyze')
def uploaded(video:UploadFile=File(...), polarity:str=Form('bright'), threshold:int=Form(0), min_area:int=Form(12), max_area:int=Form(400), max_step:float=Form(18), max_gap:int=Form(3), min_length:int=Form(5), um_per_px:float=Form(0), fps_override:float=Form(0)):
    d=job()
    try:
        ext=Path(video.filename or '').suffix.lower()
        if ext not in {'.avi','.mp4','.mov','.mkv','.webm'}: raise ValueError('Use AVI, MP4, MOV, MKV or WebM.')
        source=d/('input'+ext)
        total=0
        with source.open('wb') as f:
            while chunk:=video.file.read(1024*1024):
                total+=len(chunk)
                if total>100*1024*1024: raise ValueError('Video exceeds 100 MiB.')
                f.write(chunk)
        s=Settings(polarity,threshold,min_area,max_area,max_step,max_gap,min_length,um_per_px,fps_override)
        return complete(d,source,s)
    except Exception as exc:
        shutil.rmtree(d,ignore_errors=True)
        raise HTTPException(400,detail=str(exc)) from exc
    finally: video.file.close()

@app.get('/api/files/{job_id}/{name}')
def artifact(job_id:str,name:str):
    if len(job_id)!=32 or any(c not in '0123456789abcdef' for c in job_id) or name not in ALLOWED: raise HTTPException(404)
    path=DATA/job_id/name
    if not path.is_file(): raise HTTPException(404)
    return FileResponse(path,filename=name if path.suffix in {'.csv','.zip','.json'} else None)
