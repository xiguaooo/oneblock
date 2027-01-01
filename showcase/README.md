# Ember Bay · 灯火湾

![五个播放器的第 60 帧](evidence/comparison.png)

你是开小船接灯的狐狸。接满 **12 盏金灯**点亮海湾；漏掉一盏或碰到红刺雷会损失一颗心，三颗心用完即失败。开场第一盏在正中，不动能接住；接着向左追第二盏。雷可以直接放过。海面上方显示灯数和剩余生命。

**← / → 或 A / D** 驾船；也可按住鼠标或触屏拖动（浏览器），向指针方向靠拢。**P** 暂停或继续，**R** 重新开始。桌面窗口用 Esc 或关闭按钮退出；网页关闭标签页即可。浏览器首次点击或按键前可能静音。结束后按 R 再来一局。

## 一条命令运行

从本目录执行；最简单的是双击 [js/index.html](js/index.html)，不需要服务器或网络。所有产物都从 [EmberBay.sb3](EmberBay.sb3) 生成；[可编辑工作区](EmberBay/)中的 `sprites/*/code.scratchdsl` 才是游戏逻辑，五种语言没有硬编码关卡。

|目标|启动|环境|
|---|---|---|
|浏览器|双击 `js/index.html`|现代浏览器，Canvas / WebAudio，脚本与素材离线加载|
|Python|`cd python && python3 main.py`|pygame 2.6.1；本机有项目内安装。拷到新机器先执行 `python3 -m pip install -r requirements.txt`。|
|C++|`./cpp/game`|本机 macOS x86_64 可执行文件，静态链接 Raylib 5.5；保留同目录 program.ob 与 assets。其他平台用系统 Raylib 5.5 和 pkg-config 运行 `make -C cpp gui`。|
|Rust|`cd rust && cargo run --locked`|Cargo、C++17 编译器；默认用随附的 macOS x86_64 Raylib 5.5 静态库和头文件。其他机器请设置 `RAYLIB_DIR` 指向同版本本机 `.a` 和头文件。无需 crates 下载。|
|Java|`cd java && ./play`|JDK 17+，只用标准库。脚本优先使用本工作区临时 JDK，否则调用 `java Main.java`。|

### 验证与重建

在 `oneblock/` 执行 `./showcase/build.sh`（可设 `PYTHON`，默认 `python3.13`），从工作区重新导出 sb3、生成五个目录并编译 C++ GUI。编译器需 [图像依赖](../requirements.txt)。Rust、Java 在启动时构建。`cpp/headless` 用 `make -C showcase/cpp headless` 另建。不要把 GUI 可执行文件当作无窗程序使用。

无窗在相应目录跑：`python3 main.py --headless --frames 240`、`./headless --frames 240`、`node main.js --frames 240`、`cargo run --locked --no-default-features -- --headless --frames 240`、`./play --headless --frames 240`。可附加 `--key d` 或 `--mouse -100 0 1`。不操作时预期 [五端 stdout](evidence/headless.log) 最后一行都是 `FINAL 2`，这是一次失败局，不是胜利演示。胜局由 `tests/test_pixels.py` 的真实逐帧操作路径回归。

### 画面和音频

[Python](evidence/python.png) · [C++](evidence/cpp.png) · [浏览器](evidence/js.png) · [Rust](evidence/rust.png) · [Java](evidence/java.png)。这是已开窗播放器的 480×360 游戏区截图，不是系统桌面截图。浏览器另有 [整页](evidence/browser.png)。

- 逻辑按 30 Hz 推进，机器负载会影响墙钟帧率。造型、字体、分数与生命图标都是原创像素素材；笔迹端点、半透明混合、亚像素取整在不同绘制库上有差别。不同平台的普通 say 字体和混音器并不相同。
- 游戏使用两段原创 WAV 短音效，不依赖在线音源。声音 API 播放不等同于人耳确认；Java 标准音频不保证支持其他项目的 MP3。完整实测和局限见 [REPORT](../REPORT.md)。
