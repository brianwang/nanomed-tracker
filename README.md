# NanoMed Tracker · 2D Particle Tracking

**English** · [简体中文](README.zh-CN.md)

![Recommended Python 3.10–3.13](https://img.shields.io/badge/Python-3.10%E2%80%933.13-3776AB) ![FastAPI](https://img.shields.io/badge/API-FastAPI-00897B) ![OpenCV](https://img.shields.io/badge/Vision-OpenCV-5C3EE8) [![Tests with pytest](https://img.shields.io/badge/Tests-pytest-0A7494)](tests/test_tracker.py)

NanoMed Tracker v0.4 runs locally. Track particles in a video, check detections against known synthetic positions or simulate a passive spherical robot moving across a tabletop.

**New in v0.4 · [Visual feedback](http://127.0.0.1:8501/vision)** · [Preview](docs/vision.png). Replay what the virtual camera saw and what the controller received, then check whether the sphere actually stopped at each waypoint.

**[Navigation experiments](http://127.0.0.1:8501/navigation)** · [Preview](docs/navigation.png). Edit obstacles and waypoints, then compare P and PID on one planned route.

**[M1 robot design and tabletop build guide](docs/M1.md)** · [Magnetic tabletop prototype checklist (Chinese)](docs/M1-bench-checklist.zh-CN.md) · [Workbench preview](docs/m1.png). After startup, open [the M1 workbench](http://127.0.0.1:8501/m1) to rotate and separate the parts, set a target, inspect the speed curve and export samples. The 3D view uses locally bundled [Three.js r180](nanomed/static/three/LICENSE) and WebGL 2. Without WebGL, the 2D simulation still works. No hardware commands are sent.

![Six synthetic particles moving along separate paths, each with a numbered trail](examples/tracking.gif)

*Six seconds of synthetic footage. The preview uses 10 fps and a simplified background. [Source video](examples/synthetic.mp4) · [Full 20 fps annotated video](examples/annotated.mp4)*

> **Non-clinical research only.** Do not import patient data or use this prototype for diagnosis or treatment. It does not control magnetic fields or simulate blood flow.

## Run locally

Use 64-bit Python 3.10–3.13 (recommended). From the project root, create a virtual environment with `python -m venv .venv`, then run the commands for your platform. Installation needs internet access; analysis runs offline.

**macOS / Linux**

```bash
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run.py
```

**Windows PowerShell**

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py
```

Open **[127.0.0.1:8501](http://127.0.0.1:8501)**. The interface is in Chinese. Keep the server on loopback: it has no authentication. If port 8501 is busy, use the command for your platform below and open [127.0.0.1:8502](http://127.0.0.1:8502).

- macOS / Linux: `.venv/bin/python -m uvicorn nanomed.app:app --host 127.0.0.1 --port 8502`
- Windows PowerShell: `.\.venv\Scripts\python.exe -m uvicorn nanomed.app:app --host 127.0.0.1 --port 8502`

1. **Try the demo.** Choose **合成实验** (synthetic experiment) → **生成视频并追踪** (generate and track). The defaults use six particles, 120 frames, 20 fps and seed 42. Compare the numbered trails with the full paths below.
2. **Analyze a video.** Choose **导入视频** (import video). MP4, AVI, MOV, MKV and WebM support depends on the codec. Select bright or dark particles, then adjust the area range, maximum displacement and allowed missed frames. Threshold `0` selects Otsu’s automatic threshold.
3. **Set the units.** Leave `μm/px` at `0` for pixel speeds unless you have a traceable spatial calibration. The tracker assumes constant frame rate. Override the file’s fps only when you know the true frame rate.
4. **Export results.** Download the annotated MP4, paths PNG, CSVs and metrics JSON individually or as a ZIP. Successful jobs retain inputs and results under `runs/`. Stop with Ctrl+C before manually removing job directories.

## Visual feedback experiment

Open `/vision` and choose **运行视觉闭环** to run one simulated PID trial. Pause at frame 220 in the default example. The camera shows frame 220, while the cross on the map marks the position delivered from frame 218. Select **下一次漏检** to jump to a missed detection, then advance the timeline two frames to see its effect on the drive.

The virtual camera renders a 320 × 200 grayscale image at 60 Hz and 2 px/mm. OpenCV extracts the bright sphere’s centroid. The controller uses only delivered centroids to estimate velocity, steer, switch turns and declare stops. Without a reading it applies zero drive, so the sphere can coast. After the initial delay, 60 consecutive missing readings end the trial.

**Try changing only the delay from 2 to 10 frames.** Each row is one run on the default map with seed 42, per-axis jitter σ = 0.2 mm and a 5% chance of hiding the sphere in each image. Both runs declared two stops. These simulations cannot establish a success rate or physical accuracy.

| Delay | Verified stops | Elapsed | Detected / frames | Received / frames | Detection RMSE | Feedback RMSE | Path RMSE |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 2/2 | 11.917 s | 686/716 | 684/716 | 0.336 mm | 0.703 mm | 0.174 mm |
| 10 | 0/2 | 19.767 s | 1132/1187 | 1122/1187 | 0.346 mm | 2.703 mm | 0.742 mm |

Detection RMSE compares a centroid with the sphere’s position **at capture**. Feedback RMSE compares it with the position **at delivery**. Each uses only valid observations. Path RMSE measures the sphere’s distance from the active route segment over all samples.

The controller declares a stop after five consecutive readings within 0.75 mm at an estimated speed ≤ 2 mm/s. The evaluator checks the unrounded simulated position and speed at each declaration against limits of 1 mm and 2 mm/s. The exported `stop_passed` list records the verdict for each frame in `declarations`. At 10 frames of delay, both declarations failed that check (`false_stop`).

Choose **导出实验 JSON** to save the scene, route, samples and camera frames. Each frame includes a base64 PNG, detected `center` in mm, zero-based feedback `source` index and `drive`. Missing detections or sources are `null`. To reproduce the run, send only the exported `scene` object as JSON to `POST /api/vision`. No physical camera or robot is connected.

[Camera, controller and scoring](nanomed/vision.py) · [Tests](tests/test_vision.py)

## Navigation experiment

Open `/navigation` and press **运行对比**. Click the map or edit the numbers to set up to 8 ordered waypoints and 16 circular obstacles (mm, origin at top left). Change the sphere diameter, speed cap, drag, position noise, gains or initial seed to run another comparison. The timeline and round selector replay results; **导出实验 JSON** saves all six runs, including failures. Send the exported `scene` object alone to `POST /api/navigation` to repeat the simulation. The API does not create video jobs.

**Example, not a hardware benchmark.** The default scene uses two stops, three obstacles and seeds 42–44. Each pair uses identical per-axis Gaussian position noise draws (σ = 0.2 mm). These three paired trials are too few to establish a general ranking.

| Controller | Completed | Mean successful time | Mean path RMSE, all trials |
| --- | ---: | ---: | ---: |
| P | 3/3 | 7.228 s | 0.677 mm |
| PID | 3/3 | 8.039 s | 0.179 mm |

[Planner and controller implementation](nanomed/navigation.py) · [Tests](tests/test_navigation.py)

- A* connects each pair of stops on a 2 mm grid, then removes unnecessary turns. Obstacles are expanded by the sphere radius, first with 2 mm extra clearance and then without if needed. Every segment is checked, not just its endpoints. No grid route does not prove that no continuous path exists. Invalid placements return 422; a blocked leg produces no trials.
- At 60 Hz the simulated acceleration is the drive (capped at 240 mm/s²) minus linear drag. P uses position error; PID adds a bounded integral and subtracts a filtered measurement derivative. Both use the same Kp. The simulator uses true position for turn switching and scoring, not for the noisy error signal. This is not a camera or a hardware control loop.
- Each stop requires a center error ≤1 mm and speed ≤2 mm/s. Contact with an obstacle, leaving the table or a 60 s timeout ends a trial. Path RMSE uses the true center distance to the active planned segment, through the terminal sample. Compare it alongside completion counts: a short failed trial can have a low RMSE.

## Synthetic benchmark

![All six numbered trajectories over the first frame of the synthetic video](examples/trajectories.png)

The bundled 640 × 400 sample has six separated particles across 120 frames. For each frame, the evaluator pairs predictions with ground truth one-to-one within 5 pixels. The benchmark uses the full sample, not the preview GIF.

| Metric | Bundled sample |
| --- | ---: |
| Precision · matches / predictions | 720 / 720 (100%) |
| Recall · matches / ground-truth points | 720 / 720 (100%) |
| Position RMSE · 720 matched points | 0.096 px |
| ID switches across 6 reference paths | 0 |

RMSE excludes unmatched points, so read it alongside precision and recall. This sample does **not** test crossings, crowding, heavy occlusion or real microscope footage. The synthetic motion is not a physical model. A track ID labels a software trajectory, not a biological identity.

[Ground truth](examples/ground_truth.csv) · [Per-frame observations](examples/tracks.csv) · [Track summaries](examples/track_summary.csv) · [Metrics JSON](examples/metrics.json)

## How tracking works

```mermaid
flowchart TD
    UI[Local browser] --> API[FastAPI]
    API --> Demo[Synthetic video and ground truth]
    API --> Upload[Uploaded video]
    Demo --> Detect[OpenCV segmentation and centroids]
    Upload --> Detect
    Detect --> Link[Motion prediction and Hungarian matching]
    Link --> Measure[Filter short tracks and measure speeds]
    Measure --> Results[CSV, PNG and annotated MP4]
    Demo -->|Ground truth| Check[Synthetic benchmark only]
    Measure -->|Synthetic tracks| Check
    Results --> Export[Local results and ZIP]
    Check --> Export
```

[FastAPI](nanomed/app.py) serves the browser UI and runs each request synchronously. The [tracking pipeline](nanomed/core.py) smooths frames, thresholds them and finds connected-component centroids. A constant-velocity prediction and distance limits constrain SciPy’s Hungarian assignment. Tracks stay eligible for matching across short gaps. A second video pass draws the trails, and `imageio-ffmpeg` converts the result to H.264 MP4.

- **Missed frames:** `gap_frames` is the difference between observed frame indices. Adjacent frames have a gap of 1. Speed is `step_px × fps / gap_frames`. No positions are inserted. The straight line across a gap can underestimate the actual path.
- **Mean speed:** Each track’s path length is divided by its elapsed time. The overall mean divides total path length by the sum of track durations. Without calibration, speeds stay in px/s and physical-unit CSV fields stay empty.
- **Limits:** 100 MiB per upload, 1,200 frames, 2,073,600 pixels per frame and 300 detections per frame. Only optically resolvable 2D particles can be tracked. Real experiments may require drift correction, retuning and independent annotations.

## Tests

Using the virtual environment’s Python, run these commands from the project root. The development requirements include the runtime dependencies. The HTTP test uses a temporary directory and does not need a running server.

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
.venv/bin/python -m pytest -q tests/test_tracker.py::test_http_endpoints
```

On Windows, replace `.venv/bin/python` with `.\.venv\Scripts\python.exe`. The [test suite](tests/test_tracker.py) covers bright and dark particles, speed across gaps, calibration, validation and HTTP uploads and downloads.

Third-party dependencies retain their own licenses. Review those terms, data rights and applicable regulations before commercial distribution.
