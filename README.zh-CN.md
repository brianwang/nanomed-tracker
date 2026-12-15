# NanoMed Tracker · 二维微粒追踪

[English](README.md) · **简体中文**

![推荐 Python 3.10–3.13](https://img.shields.io/badge/Python-3.10%E2%80%933.13-3776AB) ![FastAPI](https://img.shields.io/badge/API-FastAPI-00897B) ![OpenCV](https://img.shields.io/badge/Vision-OpenCV-5C3EE8) [![使用 pytest 测试](https://img.shields.io/badge/Tests-pytest-0A7494)](tests/test_tracker.py)

从视频中追踪微粒，或模拟无源球形机器人在桌面上运动。NanoMed Tracker v0.3 在本地运行。合成视频实验用于对照已知坐标评估追踪结果；M1 仿真生成参考轨迹，不是实物测量。

**新增：[导航实验](http://127.0.0.1:8501/navigation)** · [界面预览](docs/navigation.png)。编辑障碍与航点，让 P 和 PID 沿同一条规划路线完成对照实验。

**[M1 机器人设计与桌面搭建指南](docs/M1.zh-CN.md)** · [实验台预览](docs/m1.png)。启动后进入 [M1 实验台](http://127.0.0.1:8501/m1)，可旋转和分解模型、点选目标、查看速度曲线并导出采样记录。三维视图使用本地 [Three.js r180](nanomed/static/three/LICENSE) 和 WebGL 2。不支持 WebGL 时仍可运行二维仿真。软件不向硬件发送指令。

![六颗合成微粒沿各自的路径运动，每颗微粒都有编号和彩色尾迹](examples/tracking.gif)

*这段合成视频长 6 秒。动图预览采用 10 FPS，简化了背景色阶。[原始视频](examples/synthetic.mp4) · [完整 20 FPS 标注视频](examples/annotated.mp4)*

> **仅限非临床科研。** 请勿导入患者数据或用于诊断、治疗。本原型不是医疗器械，不控制磁场，也不模拟血液流动。

## 本地运行

建议使用 64 位 Python 3.10–3.13。在项目根目录执行 `python -m venv .venv` 创建虚拟环境，再按操作系统执行以下命令。安装依赖需要联网，视频分析可离线完成。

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

浏览器打开 **[127.0.0.1:8501](http://127.0.0.1:8501)**。服务没有身份认证，请仅监听本机回环地址。如果 8501 端口被占用，请按操作系统选择以下命令，再打开 [127.0.0.1:8502](http://127.0.0.1:8502)。

- macOS / Linux：`.venv/bin/python -m uvicorn nanomed.app:app --host 127.0.0.1 --port 8502`
- Windows PowerShell：`.\.venv\Scripts\python.exe -m uvicorn nanomed.app:app --host 127.0.0.1 --port 8502`

1. **运行示例。** 选择「合成实验」→「生成视频并追踪」。默认使用 6 颗微粒、120 帧、20 FPS 和随机种子 42。可以将视频里的编号尾迹与下方完整轨迹图对照。
2. **分析自己的视频。** 选择「导入视频」。支持 MP4、AVI、MOV、MKV 和 WebM，能否解码取决于编码格式。先选择亮颗粒或暗颗粒，再调整面积范围、最大帧间位移和允许丢失帧数。阈值为 `0` 时使用 Otsu 自动分割。
3. **设置单位。** 没有可溯源的空间标定时，将 `μm/px` 保持为 `0`，仅计算像素速度。追踪器假设帧率恒定，默认读取视频元数据，只有确知真实帧率时才手动覆盖。
4. **导出结果。** 可单独下载标注 MP4、轨迹 PNG、CSV 和指标 JSON，也可下载 ZIP。成功任务的输入和结果会保留在 `runs/`。如需清理，请先按 Ctrl+C 停止服务，再手动删除对应任务目录。

## 导航实验

进入 `/navigation`，点击**运行对比**。点选地图或直接编辑数值，最多设置 8 个有序航点和 16 个圆形障碍（单位 mm，原点在左上角）。调整球径、限速、阻力、位置噪声、增益或起始种子即可重新比较。可切换轮次、拖动时间轴回放；**导出实验 JSON** 会保存全部六次仿真，包括失败记录。把导出文件中的 `scene` 对象单独发给 `POST /api/navigation` 即可复现，不会创建视频任务。

**仿真示例，不是硬件性能测试。** 默认地图有两个航点和三个障碍，种子为 42、43、44。同一轮的两个控制器使用相同的逐轴高斯位置噪声序列（σ = 0.2 mm）。三轮配对样本很少，不能据此判断哪种控制器普遍更好。

| 控制器 | 全程到达 | 成功轮次平均用时 | 全部轮次平均路径 RMSE |
| --- | ---: | ---: | ---: |
| P | 3/3 | 7.228 s | 0.677 mm |
| PID | 3/3 | 8.039 s | 0.179 mm |

[规划与控制实现](nanomed/navigation.py) · [测试用例](tests/test_navigation.py)

- A* 在 2 mm 网格上逐段规划，再去掉不必要的拐点。按球半径扩大障碍，优先再留 2 mm 余量，找不到路线才取消额外余量。碰撞检查覆盖整条线段，不只检查端点。网格上无路不代表连续空间中无路。起点或航点放置不合法返回 422；某段无法规划时不运行控制实验。
- 以 60 Hz 更新，加速度为驱动项（上限 240 mm/s²）减去线性阻力。P 使用位置误差；PID 还加入限幅积分，并减去滤波后的测量微分。两者共用 Kp。切换拐点和评分使用仿真真值，反馈误差使用带噪位置。这不是相机或硬件闭环。
- 球心距航点 ≤1 mm 且速度 ≤2 mm/s 才计为停靠。接触障碍、越界或达到 60 s 时限会结束该轮。路径 RMSE 按真实球心到当前规划线段的距离计算，包含终止帧。提前失败的短轨迹也可能偏差很小，需结合到达次数解读。

## 合成实验结果

![在合成视频首帧上叠加的六条完整轨迹及编号](examples/trajectories.png)

仓库样例分辨率为 640 × 400，共 120 帧，包含 6 颗轨迹彼此分离的微粒。评估时，每帧在 5 像素范围内将预测点与真值点一对一匹配。以下数据来自完整样例，不是降帧后的预览动图。

| 指标 | 仓库样例结果 |
| --- | ---: |
| 精确率 · 匹配数 / 预测点数 | 720 / 720 (100%) |
| 召回率 · 匹配数 / 真值点数 | 720 / 720 (100%) |
| 位置均方根误差（RMSE）· 720 个匹配点 | 0.096 px |
| 6 条真值轨迹上的 ID 切换次数 | 0 |

位置误差不包含未匹配点，需要结合精确率和召回率解读。本样例**未验证**轨迹交叉、密集颗粒、严重遮挡或真实显微视频。合成运动不代表真实物理过程。轨迹 ID 只是软件分配的标识，不代表生物身份。

[真值坐标](examples/ground_truth.csv) · [逐帧观测](examples/tracks.csv) · [轨迹汇总](examples/track_summary.csv) · [指标 JSON](examples/metrics.json)

## 追踪流程

```mermaid
flowchart TD
    UI["本地浏览器"] --> API[FastAPI]
    API --> Demo["合成视频与真值坐标"]
    API --> Upload["上传视频"]
    Demo --> Detect["OpenCV 分割与质心检测"]
    Upload --> Detect
    Detect --> Link["运动预测与匈牙利匹配"]
    Link --> Measure["过滤短轨迹并计算速度"]
    Measure --> Results["CSV、PNG 和标注 MP4"]
    Demo -->|真值坐标| Check["仅合成实验：基准评估"]
    Measure -->|合成视频轨迹| Check
    Results --> Export["本地结果与 ZIP"]
    Check --> Export
```

[FastAPI 服务](nanomed/app.py) 提供网页界面，并在进程内同步处理每个请求。[追踪模块](nanomed/core.py) 对每帧做高斯去噪和阈值分割，提取连通域质心。追踪器用恒速模型预测位置，按距离筛选候选点，再用 SciPy 的匈牙利算法分配匹配关系。短时丢失的轨迹仍可续接。第二次读取视频时绘制尾迹，最后由 `imageio-ffmpeg` 转为 H.264 MP4。

- **丢帧与速度：** `gap_frames` 是两次有效观测的帧索引差，相邻帧的值为 1。速度为 `step_px × fps / gap_frames`。丢失期间不补造坐标，跨间隔的直线距离可能低估实际路程。
- **平均速度：** 单条轨迹的平均速度等于路径长度除以首尾观测时间差。全局平均速度等于全部轨迹的总路径长度除以各轨迹持续时间之和。未标定时使用 px/s，CSV 中的物理单位列留空。
- **处理上限：** 单次上传 100 MiB，最多 1,200 帧，每帧最多 2,073,600 像素和 300 个检测点。只能追踪成像系统可分辨的二维微粒。真实实验可能需要消除漂移、重新调参和独立真值标注。

## 测试

在项目根目录使用虚拟环境中的 Python 执行以下命令。开发依赖已包含运行依赖。HTTP 测试使用临时目录，无需提前启动服务。

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
.venv/bin/python -m pytest -q tests/test_tracker.py::test_http_endpoints
```

Windows 下将 `.venv/bin/python` 换成 `.\.venv\Scripts\python.exe`。[测试用例](tests/test_tracker.py) 覆盖亮暗颗粒、丢帧速度、单位标定、参数验证、HTTP 上传和下载。

第三方依赖遵循各自的许可证。商业分发前请核查相关条款、数据权利和适用法规。
