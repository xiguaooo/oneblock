# OneBlock 第二轮验收 · Ember Bay

[立即试玩与操作](showcase/README.md) · [五端同帧](showcase/evidence/comparison.png) · [无窗实录](showcase/evidence/headless.log) · [完整验收日志](acceptance.log)

## 自动验收

- 修改前 `./run-tests`：35 项 OK，98.163 s。扩展五端后第一次全套 35 项 OK，474.450 s。独立 `python3.13 -m unittest -v tests.test_pixels`：3 项 OK，39.550 s。新增测试纳入 `./run-tests` 后：**38 项通过，421.157 秒，0 失败、0 跳过**。
- 测试程序从同一 IR 或 sb3 发出五份工程，逐端执行并各自与预先写好的 stdout 完整比较。原 12 例 + 递归嵌套 warp、12 克隆逆序删除、三层等待链、混合类型列表、动态广播 5 例；另有像素例（透明、遮挡、双色、七项特效）、动态菜单/目录别名/重复定义往返和键鼠通关、暂停、失败重开。35 项旧测试的名称没有替代新用例计数。真实 30 秒心跳仍运行。
- 基线和五端对照确实执行了 `g++ -std=c++17 -DOB_HEADLESS`、`cargo build --locked --offline --no-default-features`、`javac`、`java`、`node`、Python。`run-tests` 检查工具链，任何缺失或子进程失败都会报错，不跳过。macOS x86_64：Python 3.13.16、Apple Clang 17、Node v24.22.0、Rust 1.100.0、Cargo 1.100.0、Temurin javac 21.0.13.1。无窗逐帧使用虚拟 30 Hz；`say/think` 打印行。

|目标|执行核心 / 窗口|注册表范围|声音路径|
|---|---|---|---|
|Python|独立 Python VM，pygame|124 核心 + pen 13、music 7|mixer + PCM|
|C++|C++17 OBValue，Raylib 5.5|同上|Raylib + PCM|
|JS|JavaScript VM，Canvas；Node 无窗|同上|WebAudio，仅窗口|
|Rust|Rust CLI、帧循环和键鼠；静态链接 C++ VM 与 Raylib|同上，共享原生语义|共用 Raylib，非纯 Rust|
|Java|JDK 单文件，Swing / Java2D|同上|Java Sound，仅窗口|

124 指 121 个注册形式与 3 个过程结构；测试输入命中 141 个注册形式，不等价于每种参数、每个外设或所有项目均完全支持。未知扩展 4108 明示，不声称已实现。五端均保持 BLOCK 退出 2、只有报告。五个游戏报告均为零诊断。

## 图形实机证据

`./showcase/build.sh` 从 `showcase/EmberBay` 导出 `.sb3` 后统一从 sb3 调用五次 oneblock-cc。实测 `python3 main.py`（系统 3.9.6）、`./game`、Cargo 生成的 debug 可执行文件、`java Main`（先 javac）、有头 Playwright Chromium 161 的本地 `index.html`。Mac 默认 Java 启动器没有 JRE，原 Chromium 启动器指向不存在的目录；改用项目内 Temurin 与 Playwright 浏览器。pygame 2.6.1 经 `python3 -m pip install --target .tmp/py39 pygame==2.6.1`，3.13 的图像和测试包安装到 `.tmp/packages`；Raylib 5.5 从上游 tag 5.5 源码 `make -C .tmp/raylib-5.5/src -j4 PLATFORM=PLATFORM_DESKTOP RAYLIB_LIBTYPE=STATIC` 构建，在 Rust 目录保留头、静态库和许可证。未改系统安装。

窗口启动后读取各渲染表面第 60 帧；不是把 headless 输出拼成假截图。运行 `tests/window_macos.py` 、`tests/window_browser.py`、`tests/compare_showcase.py`（需先完成编译、装 Playwright 和 `PLAYWRIGHT_BROWSERS_PATH`、设置项目内 Python 包路径）。证据见 [窗口日志](showcase/evidence/windows.log)、[RGB 对比](showcase/evidence/pixel-diff.log)。下表只计收到的键鼠事件和声音 API 正回执；派发而未收到是未确认。退出列是进程正常结束/浏览器关闭，含测试定帧退出，不代表每个关闭快捷键已验证。FPS 是开场取样，受并行编译与首次初始化影响，不代表稳定帧率。

|端|实测 FPS|键盘|鼠标|声音 API|退出|与 Python 不同的像素数|
|---|---:|---|---|---|---|---:|
|python|26.39|未确认|未确认|已记录|已记录|0|
|cpp|26.53|未确认|未确认|已记录|已记录|325|
|js|30.00|已记录|已记录|已记录|已记录|343|
|rust|26.35|未确认|未确认|已记录|已记录|325|
|java|9.25|未确认|未确认|已记录|已记录|343|

- [Python](showcase/evidence/python.png)、[C++](showcase/evidence/cpp.png)、[JS](showcase/evidence/js.png)、[Rust](showcase/evidence/rust.png)、[Java](showcase/evidence/java.png) 均为 480×360 游戏区。Web 另存 [浏览器页面](showcase/evidence/browser.png) 与 [输入后页面](showcase/evidence/browser-input.png)。无操作 240 帧五端均打印 LIGHTS 1、HULL 2、LIGHTS 2、HULL 1、HULL 0、FINAL 2。
- 坐标：中心 (240,180)，Y 轴翻转；第一轮交换后取 Raylib 帧发现两个落物差 4px（正好一步），改用当前帧在交换前刷新批次后截取。图层：先舞台、笔迹/图章，再角色按层稳定排序；相同层点击顺序、复杂遮罩未穷举。画笔：线段距离用于碰色，绘制端有端帽、宽度和抗锯齿差。文字：示例 HUD 为同一套像素图，普通问答和气泡依赖各自字体。音色：同一 WAV，不同混音器重采样和声道；浏览器受用户手势限制，Java 标准库不保证 MP3。未用麦克风或扬声器回录，没有听感断言。
- alpha/颜色按舞台像素、旋转中心、缩放、镜像、图层、笔迹合成。ghost 改透明度，brightness 改通道，color 转 HSV，fisheye / whirl 做径向逆采样，pixelate 量化，mosaic 重复 UV；均是离散近似，不是 Scratch GPU 位级复刻。颜色比较用精确 RGB 而非 GPU 容差；极暗色、亚像素边缘、半透明舍入、SVG 字体、超大素材和复杂笔迹仍有差异或性能风险。边缘反弹修正按宽高。空造型沿用简化默认形状。

## 真实项目（独立于合成测试）

`python3.13 -m tests.real_projects` 使用 `../fixtures`，逐个 import → export，比较完整 project.json 对象和按成员名索引的全部资源内容摘要；再逐端 emit、构建与运行 **3 帧**。不传播样本、不保存作品 stdout 明文，记录 [逐端 JSONL](showcase/evidence/fixtures.jsonl) 的摘要、退出码、降级、扩展、监视器、注释、云标记、mutation 与媒体统计。15/15 已记录，15 份 JSON 和全部资产一致，75/75 次无窗进程返回 0，其中 75 次没有 4108 以外的 stderr。

|工程|往返|4108 数（Python 报告）|退出码 Python / C++ / JS / Rust / Java|
|---|---|---:|---|
|(Mobile support) PvZ Scratch edition.sb3|一致|148|0 / 0 / 0 / 0 / 0|
|3D fps test early release (1).sb3|一致|187|0 / 0 / 0 / 0 / 0|
|3Dword .sb3|一致|4|0 / 0 / 0 / 0 / 0|
|Empty Lunar 3D Engine v2.1.1.sb3|一致|120|0 / 0 / 0 / 0 / 0|
|FPS test #1   (Big Modeling Update too).sb3|一致|279|0 / 0 / 0 / 0 / 0|
|Factory Building 3D.sb3|一致|375|0 / 0 / 0 / 0 / 0|
|Grand Theft Auto III - Beta v1.6.sb3|一致|331|0 / 0 / 0 / 0 / 0|
|Ice Mage.sb3|一致|0|0 / 0 / 0 / 0 / 0|
|Minecraft V6.sb3|一致|100|0 / 0 / 0 / 0 / 0|
|Online☁️.sb3|一致|0|0 / 0 / 0 / 0 / 0|
|Raytraced Minecraft (3D).sb3|一致|140|0 / 0 / 0 / 0 / 0|
|Scratch Flight Simulator X - A 3D Flight Simulator.sb3|一致|12|0 / 0 / 0 / 0 / 0|
|Shock wave.sb3|一致|3|0 / 0 / 0 / 0 / 0|
|shockwave2-overhaul-release3.sb3|一致|7|0 / 0 / 0 / 0 / 0|
|元气骑士The Soul Knight.sb3|一致|114|0 / 0 / 0 / 0 / 0|

† 表示有 4108 以外的 stderr。**退出码 0 仅指短帧冒烟，没有证明整局可用**。4108 包括无法执行的扩展或游离块及其子块。没有联网同步云变量、加载扩展 URL、验证所有音轨或实测原版编辑器重建。修复了动态造型/声音引用、路径分隔符角色名、重复过程原型及零尺寸 SVG；回归见 `tests/test_pixels.py`。已知限制与范围详见 [决策](DECISIONS.md)。
