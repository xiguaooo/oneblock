# OneBlock Full · v1.0.0

本地协议宿主、Scratch 3 工程编解码器、双目标 `oneblock-cc` 和轻量 VM。Python 3.10+；宿主、编译器、测试客户端和无窗生成物不需要 pip 包。C++ 目标需要带 C++17 标准库和浮点 `to_chars` 的 `g++`。所有命令在 `oneblock-full/` 下执行，本机手动命令用 `python3.13`，其他机器可换成符合版本要求的 `python3`。

## 验收

```sh
./run-tests
```

脚本选择合适的 Python、在工作区生成临时工程、监听临时回环端口、检查真实 30 秒心跳，反复调用 `g++`，分别运行两端并与固定预期比较。无需预先启动服务或下载素材。可设 `PYTHON=/path/to/python3`。详见 [验收记录](REPORT.md)、[开工审计](AUDIT.md)、[决策记录](DECISIONS.md)。

## 工作区和 SB3

```sh
python3.13 -m ob init out/empty
python3.13 -m ob export demo out/demo.sb3
python3.13 -m ob import out/demo.sb3 out/editable
python3.13 -m ob export out/editable out/edited.sb3
```

`init` 和 `import` 要求目标不存在或为空。`project.json` 存索引、扩展和项目头，`assets/<md5>.<ext>` 全项目去重。`sprites/<Name>/sprite.json` 中有 Scratch 目标元数据和用于回写的源块图；**日常编辑 `code.scratchdsl`**，不是修改保真图。未编辑时保留原始 JSON 值、隐藏影子、ID、额外字段与坐标；同构参数/布局编辑尽量原位修补；结构编辑重建相应目标的图。`.oneblock/checkpoints/` 仅用于本地恢复。`demo/` 可直接运行。

```scratchdsl
@pos(40, 60)
@event.when_green_flag() {
  var score = 0;
  custom.add(3);
  looks.say(msg=operator.join(s1=~"score: ", s2=#VARIABLE:"score"));
}

@custom.define add(n) warp {
  control.repeat(~n) {
    data.change_variable_by(variable=#VARIABLE:"score", value=~1);
  }
}
```

IR 使用 UTF-8、LF，支持命名和位置参数，过程调用为 `custom.<名称>(...)`。`@event.when_broadcast_received(broadcast_input=#BROADCAST:"tick")`、`control.if(...) { ... } else { ... }`、`control.repeat_until(...) { ... }`、`control.forever { ... }` 等见 [签名表](ob/ops.py) 和 [程序示例](tests/test_compile.py)。扩展先在工程 `extensions` 声明，再写 `pen.pen_down();`、`music.set_tempo(100);` 或 `@raw("blue_say", {"TEXT":"hello"});`。`script.validate_ir` 为严格模式；导入未知块允许保真存档，不会下载扩展 URL。

## 服务和调用

```sh
export ONEBLOCK_TOKEN="$(python3.13 -c 'import secrets; print(secrets.token_urlsafe(32))')"
export ONEBLOCK_SCOPES=read,write,diff,execute
python3.13 -m ob.server --workspace demo
```

默认只监听 `127.0.0.1:8765`。不设置 `ONEBLOCK_SCOPES` 时仅 `read`。从持有同一令牌的客户端发请求：

```sh
curl -sS http://127.0.0.1:8765/oneblock/v1/script.get_ir \
  -H "Authorization: Bearer $ONEBLOCK_TOKEN" -H 'Content-Type: application/json' \
  -d '{"action":"script.get_ir","params":{"sprite":"Hero"},"echo":42}'
```

写入顺序：`script.get_ir` → `script.validate_ir` → `diff.preview` → `script.apply_ir`，把读取的 `sha256` 放到 `params.base_sha256`；新写入使用新的顶层 `idempotency_key`，默认写前建检查点。`5001` 表示写锁忙；`5002` 必须重读合并；`5005` 表示恢复失败，需停止写入、人工检查磁盘和快照后再重启。`project.open` 只接受 `--base` 下的相对路径，默认根为启动工作区；仅指定 `--base` 可空载启动。导出 `output_path` 相对当前工作区。

|独立授权|规范动作（24）|
|---|---|
|read|`get_status`、`get_version`、`event.subscribe`、`project.get_meta`、`project.get_tree`、`sprite.list`、`asset.list`、`script.get_ir`、`script.validate_ir`、`checkpoint.list`、`vm.get_variables`、`vm.get_state`|
|write|`project.open`、`project.export_sb3`、`sprite.create`、`sprite.delete`、`script.apply_ir`、`checkpoint.create`|
|write **且** diff|`checkpoint.rollback`|
|execute|`vm.start`、`vm.stop`、`vm.broadcast`|
|diff|`diff.preview`、`completion.suggest_ghost`|
|native|不隐含其他权限；24 个动作中没有任意本机 I/O 调用入口|

- `POST /oneblock/v1/assets/upload` 要 `write`，支持 multipart 字段 `file`，或 `Content-Type` + `X-File-Ext` 原始字节；`GET /oneblock/v1/assets/<md5>.<ext>` 要 `read`。JSON 及本实现上传上限 16 MiB。非白名单 Origin 拒绝，无 Origin 的 CLI 仍须令牌。
- 多令牌用 `--tokens tokens.json`，参照 [配置示例](tokens.example.json)，**先替换所有占位秘密**。支持 `expires_at`（Unix 秒或 ISO 时间）、`revoked`、主体 `subject`、`rate_limit`（每主体每秒动作数）、`--audit`。默认无审批；配置 `approval_actions` 后收到 `async` 不能当作写入完成，在宿主终端输入 `approved apr_…` 或 `rejected apr_…`，超时自动拒绝。
- `ws://127.0.0.1:8765/oneblock/v1/ws` 使用 Bearer；浏览器可提供两个子协议 `['bearer', token]`。先接收 `meta.connected`，再用相同信封双向调用。首帧 `seq=1`，30 秒心跳。订阅示例：`{"action":"event.subscribe","params":{"types":["project.*","diff.*","vm.*","approval.*"],"watch_variables":["score"]},"echo":9}`。更新后 `meta.*` 始终保留，变量必须命中 watch。HTTP 订阅作用于同主体已连接会话。客户端遇到 4001/4002/4003 应停止重连。可选反向模式只有配置 `reverse_url`、`reverse_token` 后才启用，令牌必须在本机令牌表中，外部端点须可信。
- `completion.suggest_ghost` 在独立线程池处理：传 `sprite`、`prefix_ir`、`suffix_ir`，`max_blocks` 可选 1–32；当前生成一个候选动作。将返回的 `ir_snippet` 插到前后缀之间校验；无上下文时返回完整事件。依据邻近动作、变量和角色确定性生成，不调用模型。

## 编译、运行与降级

```sh
python3.13 oneblock-cc demo -t python -o out/py
python3.13 out/py/main.py --headless --frames 90
python3.13 oneblock-cc out/demo.sb3 -t cpp -o out/cpp
g++ -std=c++17 -DOB_HEADLESS out/cpp/main.cpp -o out/cpp/game
out/cpp/game --frames 90
```

两个示例均输出 `score: 3`。两端无窗以虚拟 30 Hz 执行（默认 900 帧），支持重复传 `--answer Ada`、`--key a`，以及 `--mouse 12 6 1`、`--loudness 8`、`OB_USERNAME`。问答未预置时无窗从 stdin 读一行。`say`/`think` 每次向 stdout 输出一行，未映射指令诊断走 stderr。Python 产物含独立 `runtime.py` 和 `program.json`，C++ 将指令、资源引用及过程表编进可执行文件，运行无需 Python。保留工程的相对 `assets/` 路径。

**图形模式在本机未验证。** Python 产物按以下方式安装固定版 pygame 后运行。Raylib 使用本机已有的 5.5 源码目录从源码安装，或使用相同版本的系统包；需要 CMake、C++ 工具链、图形/音频开发库和 `pkg-config`。Raylib 构建需启用所用素材格式，尤其 SVG。

```sh
python3.13 -m pip install -r out/py/requirements.txt
python3.13 out/py/main.py
cmake -S "$RAYLIB_55_SOURCE" -B out/raylib-build -DBUILD_EXAMPLES=OFF -DCMAKE_INSTALL_PREFIX="$PWD/out/raylib"
cmake --build out/raylib-build && cmake --install out/raylib-build
export PKG_CONFIG_PATH="$PWD/out/raylib/lib/pkgconfig:${PKG_CONFIG_PATH:-}"
make -C out/cpp gui
out/cpp/game
```

`lowering-report.json` 的 `summary`、`diagnostics` 与 `can_emit_output` 是门禁依据。用独立空目录接收每次构建；BLOCK 退出 2、只写报告，不会清理旧目录中以前的产物。未知扩展会得到显式 4108；要映射到已实现积木，用 `--manifest mappings.example.json`，其中 `slots` 是 Scratch 目标槽 → 源参数。只有 `--native` 加上明确的 `stdout` 契约才启用该本地桥接。没有文件、串口、动态代码或网络执行器。清单示例见 [mappings.example.json](mappings.example.json)。

|覆盖|实现和验证边界|
|---|---|
|运动、外观、声音、事件、控制、侦测、运算、变量、列表|对照 [124 项核心表](tests/reference-opcodes.txt)，121 条命令/帽子/汇报形式，另 3 项是自制积木结构；12 个合成程序覆盖全部注册形式，固定输出比较及部分内部状态断言，不等同于测试了每一种参数组合。|
|过程、调度、克隆、广播|自制积木、参数栈、warp、每帧让出、广播等待、克隆独立局部状态。协议 VM 复用 Python 字节码引擎。|
|pen / music|笔迹、图章快照、颜色/宽度、速度、乐器和鼓点 PCM 合成。无窗验证笔迹、PCM 和音频生命周期，不断言扬声器输出。|
|其他扩展|TTS、翻译、视频、硬件和第三方未映射块走 4108；危险构造 4101–4103、未授权原生 I/O 4106 阻断；精度、深度、状态旗标 4104/4105/4107 明示改写。|

### 已知限制

这是轻量运行时，不是完整 Scratch 编辑器或逐像素复刻。碰撞用造型包围盒，颜色检测用造型代表色及笔迹包围区域；旋转中心、透明像素、图层混色没有逐像素求交。图形特效保留参数，但两种绘制器没有等价实现所有着色器。乐器为本地合成而非 Scratch 音色库；响度由输入值驱动，不读真实麦克风。协议 VM 无交互式问答 UI，生成物可在窗口或 stdin 回答。云变量保留标记及本地值，不连接云服务。处理目标为常规 Scratch 3 项目，不承诺接受损坏 zip、非常规路径或平台私有资源格式；结构重建后不能保证旧块 ID、未暴露的影子及注释绑定完全不变。检查点为内存整树快照，非掉电恢复日志。更详细的验收范围见 [REPORT.md](REPORT.md)。
