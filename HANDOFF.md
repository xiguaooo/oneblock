# OneBlock 第二轮交接

## 1. 当前总目标与验收标准
从一个可玩的 Scratch 游戏产生 Python、C++、JS、Rust、Java，验证固定预期、样本往返、真实开窗五端证据；未测不得报通过。

## 2. 已完成改动清单
- `ob/compiler.py` TARGETS / binary / emit、`ob/raster.py` decode、`ob/ir.py` order、`ob/project.py` Decoder.scripts / from_sb3：五目标、RGBA、动态菜单、安全目录别名、重复定义。
- `ob/runtime.py` Actor.pixel / touching / display，`ob/ob_runtime.hpp` Actor::pixel / World::render；`ob/targets/` 的 pixels.hpp、loader.hpp、main.cpp、Makefile、Main.java、runtime.js、index.html、rust/Cargo.toml、Cargo.lock、build.rs、bridge.cpp、src/main.rs。Rust 静态链接共享核心。
- `showcase/EmberBay/` 源积木与原画、`showcase/EmberBay.sb3`、`showcase/{python,cpp,js,rust,java}`、build.sh、README.md、evidence/。`tests/test_compile.py`、test_roundtrip.py、test_pixels.py、real_projects.py、compare_showcase.py、window_browser.py、window_macos.py，`run-tests`、requirements.txt、.gitignore、README.md、DECISIONS.md、REPORT.md、acceptance.log。

## 3. 已运行验证与真实结果
基线 35 OK；17 组固定预期五端 + 像素/通关/样本回归。`./run-tests` 本次全套 OK：是；`python3.13 -m tests.real_projects` 已记录 15/15。精确耗时、stderr 标记、图像差异及键鼠未确认项以 `REPORT.md`、`showcase/evidence/` 为准。系统 Java 启动器曾报 `Unable to locate a Java Runtime`，已解压项目内 JDK。`showcase/java/play` 和 run-tests 优先选本地安装。

## 4. 未完成事项与下一步第一条指令
1. 在 `oneblock/` 先看 `tail -15 acceptance.log`、`wc -l showcase/evidence/fixtures.jsonl`、`cat showcase/evidence/windows.log`；若后台样本仍在运行不要重复启动。若缺完整日志，再按报告中的命令复核。
2. 优先验证未取得事件回执的桌面键鼠和声音：实际按 D、拖鼠标、P 暂停、R 重开、Esc 退出。标准为可见船位变化、有声音、可正常退出；不要把模拟派发等同于收到事件。
3. 继续 4108 样本的长帧分析、Java MP3 与图形耗时优化。`./showcase/build.sh` 重建；`./run-tests` 不得跳过工具链。

## 5. 关键约束与已排雷结论
只在当前工作区；不改 oneblock-docs、不提交推送、不复制用户样本到展示目录。项目内临时依赖在 `.tmp`，保留。`showcase/README.md` 有启动命令。用 `. .tmp/env` 激活本机环境；浏览器另设 `PLAYWRIGHT_BROWSERS_PATH="$PWD/.tmp/browser"`。Raylib 5.5 二进制仅 macOS Intel；其他平台重建。SB3 原图是保真数据，不是执行源。3 帧不是完整兼容性证明；不要将 API 状态写成人耳验证。
