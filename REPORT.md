# 验收报告 · OneBlock v1.0.0

**自动验收：`./run-tests` 返回 0；35 项通过，0 失败、0 跳过，85.860 秒。** 这是本工作区实测的 headless 结果，不是对图形、设备或所有 Scratch 工程的兼容性认证。原始合并输出另存 [acceptance.log](acceptance.log)。

## 证据与判定

|验收项|实际执行|结果|
|---|---|---|
|C-01–C-14|`tests/test_protocol.py` 逐项复现 `dev/conformance.md`：真实 HTTP 与独立实现握手/掩码、碎片、Ping/Pong、Close 的 WS 客户端。全权限与只读令牌均启用。没有安装 pytest、httpx、websockets，未直接执行文档的第三方库版本。|14/14 通过，首帧 seq=1，另测真实心跳 30.13 秒。|
|动作、安全、事件|24 项都有成功 RPC；逐 scope 负例、WS 4001–4003、2006/403、双上传/下载、请求大小、限流、echo、订阅、审批三种裁决、反向 WS 双头、VM 广播变量和错误。|通过。事件按表 15 项，含错误和断开；4108 stderr 来自故意使用的未映射块。|
|并发/恢复|4 请求并发同键只建一个检查点；跨 Host 非阻塞锁 5001、5002 版本、VM 重载被禁用 I/O 阻断后原盘/原 VM 保留；临时目录插入真实符号链接使恢复失败，断言 5005 和后续拒写。|通过。补全在写锁持有时仍可返回；取消路径用已置位的取消信号验证。|
|往返|3 份独立组装 zip，完整 project.json 比较、二进制内容比较、再次导入、格式化幂等、两端执行。样例含 shadow 4–13、舞台全局量/列表、广播、坐标、监视器、`%s/%b/warp`、背景/造型共用资产、WAV、未知扩展、额外字段。另做同构改写与从零生成。|通过。改写 9→11 仍保留 primitive 6、原块 ID 和过程 mutation。|
|编译|12 个带固定预期的程序分别产生独立 Python、C++ 工程，实际执行 `g++ -std=c++17 -DOB_HEADLESS ...` 并运行二进制；对 stdout 做全字符串比较（包括空行、换行、Unicode）。|12/12 两端与预期相同。参考表去重后 124 项；121 个非过程形式加 20 个 pen/music 形式全部出现在测试输入，过程由 SB3 及 warp 另测。输入覆盖不代表所有参数与视觉结果已验证。|
|降级|未映射块 4108 的报告和运行时 stderr；对两后端检查 4101/4102/4103/4106 同时阻断、退出 2，空输出目录中只有报告；数值/嵌套/错误旗标 4104/4105/4107、显式 stdout BRIDGE 和普通清单映射。|通过。没有调用外部模型、网络服务或硬件。|

## 默认端口独立进程复查

另从 `demo` 导出 SB3、导入临时工作区、启动 `python3.13 -m ob.server --workspace <临时工作区>`，在 8765 用随机令牌通过 HTTP 读取版本、启停、查询变量，随后 SIGINT 停止服务；再分别从该 SB3 生成和运行 Python 及 C++。以下为实际输出，最后两行分别来自 Python 和原生程序：

```text
OneBlock listening on 127.0.0.1:8765
get_version {'protocol_version': '1.0.0', 'implementation': {'name': 'oneblock-full', 'version': '1.0.0', 'mode': 'headless'}}
vm.start {'running': True, 'turbo_mode': False}
vm.get_variables {'variables': {'score': 3.0}, 'lists': {}}
vm.stop {'running': False}
score: 3
score: 3
```

## 未完成、降级和未验证项

- 本机 Python 3.13.16，系统 `python3` 为 3.9.6；使用 `g++` 命令实际编译，其驱动为 Apple Clang 17.0.0，不是另装的 GNU GCC。未在其他编译器或操作系统上复验。
- **本机缺 pygame 和 Raylib，未验证窗口、GPU、实机按键鼠标、声卡输出，也未编译非 OB_HEADLESS 分支。** 生成物包含 GUI 路径。Python 安装 `python3.13 -m pip install pygame==2.6.1`。Raylib 5.5 可用 `cmake -S "$RAYLIB_55_SOURCE" -B out/raylib-build -DBUILD_EXAMPLES=OFF -DCMAKE_INSTALL_PREFIX="$PWD/out/raylib"`，再 `cmake --build out/raylib-build && cmake --install out/raylib-build`。设置 `PKG_CONFIG_PATH` 后 `make -C out/cpp gui`，见 [README](README.md)。
- **尚非逐像素/逐采样等价**：包围盒与代表色碰撞、部分图形效果、独立音色合成、输入响度而非麦克风采集。宿主 VM 没有窗口或单独的答题 RPC；交互问答在两个生成物中提供。无云变量同步或硬件驱动。远程 wss 与重连抖动未做外网测试。仅 stdout 有显式原生桥接契约。
- 无编辑往返保留源图；大范围改变栈结构后重新生成的块 ID、阴影细节和注释关联不保证不变。工作区恢复针对运行中的写事务，不提供断电后自动恢复。未知或被阻断扩展不算作可运行实现。所有列出的自动验收项无未通过项目。

## `./run-tests` 完整实录

```text
Python 3.13.16
Apple clang version 17.0.0 (clang-1700.0.13.5)
test_lowering (tests.test_compile.Compile.test_lowering) ... ok
test_memory_and_frame_behavior (tests.test_compile.Compile.test_memory_and_frame_behavior) ... ok
test_programs (tests.test_compile.Compile.test_programs) ...   loops: Python == g++ == '6\n8\n4\n-4\n1\n2\n0\n-1\n100\n5\nNaN\n4\n'
  strings: Python == g++ == 'hello false\n3\n鱼\n\ntrue\ntrue\nfalse\ntrue\nfalse\n-5\ntrue\n0.3333333333333333\n0.000001\n'
  lists: Python == g++ == 'abc\naa\n\n2\ntrue\n2\naa b\n0\n'
  warp: Python == g++ == '4\nparallel\n6\n'
  broadcast: Python == g++ == 'second\nwaited\ndone\nend\n'
  clone: Python == g++ == '12\n5\n'
  ask: Python == g++ == 'Hello, Ada\n'
  pen: Python == g++ == 'true\ntrue\n45\n'
  motion: Python == g++ == 'true\n-90\n5\n2\n1\ntrue\n12\n'
  looks_sound: Python == g++ == '115\ns\nt\nu\ntwo\n1\nb\nbg\nbg\n100\n100\n'
  inputs: Python == g++ == '0\ntrue\n0\n0\ntrue\n8\ntester\ntrue\ntrue\nkey\nclick\nloud\n'
  stage_click: Python == g++ == 'stage\nend\n'
  reached DSL input coverage: 141 registered forms
ok
test_reference_table (tests.test_compile.Compile.test_reference_table) ... ok
test_real_30_second_heartbeat (tests.test_protocol.Heartbeat.test_real_30_second_heartbeat) ... heartbeat after 30.13s
ok
loopback HTTP+WS 127.0.0.1:55952
test_c01_connected (tests.test_protocol.Protocol.test_c01_connected) ... ok
test_c02_auth (tests.test_protocol.Protocol.test_c02_auth) ... ok
test_c03_scopes (tests.test_protocol.Protocol.test_c03_scopes) ... ok
test_c04_origin (tests.test_protocol.Protocol.test_c04_origin) ... ok
test_c05_conflict (tests.test_protocol.Protocol.test_c05_conflict) ... ok
test_c06_mismatch (tests.test_protocol.Protocol.test_c06_mismatch) ... ok
test_c07_envelope (tests.test_protocol.Protocol.test_c07_envelope) ... ok
test_c08_syntax (tests.test_protocol.Protocol.test_c08_syntax) ... ok
test_c09_unknown (tests.test_protocol.Protocol.test_c09_unknown) ... ok
test_c10_optimistic (tests.test_protocol.Protocol.test_c10_optimistic) ... ok
test_c11_rollback (tests.test_protocol.Protocol.test_c11_rollback) ... ok
test_c12_subscribe (tests.test_protocol.Protocol.test_c12_subscribe) ... ok
test_c13_echo (tests.test_protocol.Protocol.test_c13_echo) ... ok
test_c14_vm (tests.test_protocol.Protocol.test_c14_vm) ... ok
test_d_assets_and_actions (tests.test_protocol.Protocol.test_d_assets_and_actions) ... ok
test_e_auth_paths_limits (tests.test_protocol.Protocol.test_e_auth_paths_limits) ... ok
test_f_idempotency_and_lock (tests.test_protocol.Protocol.test_f_idempotency_and_lock) ... ok
test_g_vm_events_and_diff (tests.test_protocol.Protocol.test_g_vm_events_and_diff) ... ok
test_h_approval (tests.test_protocol.Protocol.test_h_approval) ... ok
test_i_reload_rollback_and_error (tests.test_protocol.Protocol.test_i_reload_rollback_and_error) ... 4108: ext_unknown
ok
test_j_reverse (tests.test_protocol.Protocol.test_j_reverse) ... ok
test_k_no_project (tests.test_protocol.Protocol.test_k_no_project) ... ok
test_l_real_fs_failure_and_protection (tests.test_protocol.Protocol.test_l_real_fs_failure_and_protection) ... ok
test_m_concurrent_idempotency (tests.test_protocol.Protocol.test_m_concurrent_idempotency) ... ok
test_n_ghost_cancel_and_warnings (tests.test_protocol.Protocol.test_n_ghost_cancel_and_warnings) ... ok
test_z_all_actions (tests.test_protocol.Protocol.test_z_all_actions) ... 24/24 actions successful over HTTP
ok
test_edit_export (tests.test_roundtrip.Roundtrip.test_edit_export) ... ok
test_errors_and_shadows (tests.test_roundtrip.Roundtrip.test_errors_and_shadows) ... ok
test_scratchdsl_to_sb3 (tests.test_roundtrip.Roundtrip.test_scratchdsl_to_sb3) ... ok
test_three_archives (tests.test_roundtrip.Roundtrip.test_three_archives) ...   sb3 #1: full JSON, assets, re-import, canonical IR and both executables OK
  sb3 #2: full JSON, assets, re-import, canonical IR and both executables OK
  sb3 #3: full JSON, assets, re-import, canonical IR and both executables OK
ok

----------------------------------------------------------------------
Ran 35 tests in 85.860s

OK
```
