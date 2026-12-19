# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

NanoMed Tracker 是本地运行的二维微粒视频分析原型，仅限非临床科研。禁止导入患者数据或用于人体治疗。服务没有身份认证，保持监听回环地址。

## 开发与测试

在项目根目录使用 Python 3.10–3.13（README 推荐）。以下为 macOS / Linux 命令，Windows PowerShell 将 `.venv/bin/python` 换成 `.\.venv\Scripts\python.exe`。

```bash
python -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python run.py
```

打开 http://127.0.0.1:8501 ，按 Ctrl+C 停止。端口占用时可用 `.venv/bin/python -m uvicorn nanomed.app:app --host 127.0.0.1 --port 8502`。开发依赖已包含 `requirements.txt`。FastAPI 直接提供原生 HTML、CSS 和 JS，项目没有独立构建步骤或配置好的 lint 命令。

```bash
.venv/bin/python -m pytest -q
.venv/bin/python -m pytest -q tests/test_tracker.py::test_gap_speed_and_units
.venv/bin/python -m pytest -q tests/test_tracker.py::test_http_endpoints
```

`test_http_endpoints` 用 FastAPI TestClient 和临时目录测试合成、上传、视频转码和下载，无需预先启动服务。`test_synthetic` 用 `render=False` 跳过标注视频生成，仍会写出 CSV 和轨迹 PNG。

## 从表单到结果

- `nanomed/static/app.js` 将 `index.html` 的表单作为 `FormData` 提交。`nanomed/app.py` 中的 `/api/demo` 生成视频和真值，`/api/analyze` 保存上传文件，两者调用 `complete()` 同步执行 `nanomed/core.py` 的 `analyze()`。修改追踪参数时核对表单 `name`、FastAPI 参数和 `Settings` 字段顺序，上传接口按位置构造 `Settings`。
- `nanomed.app` 在导入时读取 `NANOMED_DATA` 并创建目录，默认是项目根目录下的 `runs/`。每次请求使用独立的任务目录，失败时删除，成功后保留原始输入和结果。`ALLOWED` 同时控制 ZIP 内容和下载路由，原始上传文件和中间 AVI 留在本地。`complete()` 先写 `metrics.json`，再把 `files` 加到 HTTP 响应中。
- 网页从响应读取汇总数据，另行下载 `tracks.csv` 绘制速度曲线。修改列名时同步检查 `core.py` 的 `OBS_FIELDS`、`measurements()`、`benchmark()` 和 `app.js` 的 `chart()`。新增可下载文件时检查 `ALLOWED` 和 `app.js` 的 `names`。

## 追踪与计量

`analyze()` 逐帧调用 `detect()` 提取连通域质心（阈值 0 启用 Otsu）。`Linker.update()` 用恒速预测、距离门限和匈牙利匹配关联观测。过滤短于 `min_length` 的轨迹后，`measurements()` 计算逐帧数据和轨迹汇总。生成标注视频时会再次解码源视频，再由 `imageio-ffmpeg` 将 MJPEG AVI 转成 H.264 MP4。

- 按恒定帧率计算，`fps_override` 非零时优先于容器帧率。丢帧不补点，`gap_frames` 是两次观测的帧索引差，相邻帧为 1。速度为 `step_px * fps / gap_frames`，全局平均速度为总路径长度除以各轨迹持续时间之和。
- `um_per_px=0` 表示未标定，物理单位列留空，界面使用 px/s。只有具备实际空间标定时才使用 μm/s。
- 仅合成任务用 `benchmark()` 将 `ground_truth.csv` 与 `tracks.csv` 按帧一对一匹配，默认门限为 5 px。位置误差只涵盖匹配点，需结合精确率和召回率解读。合成轨迹彼此分离，无法验证交叉或严重遮挡场景。

`nanomed/acceptance.py` 是实物试跑的离线验收 CLI，按台面原点和 μm/px 标定把单条轨迹换算为 mm，判定终点误差、横向偏差、追踪丢失比例等门限。它只读 `tracks.csv`，不访问相机或硬件；多个 `track_id` 直接判失败，丢失比例只覆盖轨迹首末帧范围，失耦和碰边仍须人工记录。
