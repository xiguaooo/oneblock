# OneBlock Reference Host（最小参考实现）

OneBlock Protocol v1.0.0 的最小可跑参考实现：Python 标准库、零第三方依赖，
本地 HTTP 服务。规范见 xiguaooo/oneblock-docs，本实现只做下面「已实现」清单里的
部分，未实现的如实报错、不声明能力。

## 快速开始

生成 token：

```bash
python3 -m oneblock.server --gen-token
```

用环境变量启动（默认监听 `127.0.0.1:8765`，工作区为示例工作区）：

```bash
ONEBLOCK_TOKEN=<上一步生成的token> ONEBLOCK_SCOPES=read,write,diff \
  python3 -m oneblock.server --workspace example-workspace
```

或用配置文件（多 token、多 scope、Origin 白名单），格式见 `tokens.example.json`：

```bash
python3 -m oneblock.server --workspace example-workspace --tokens tokens.json
```

调用示例：

```bash
curl -s http://127.0.0.1:8765/oneblock/v1/script.get_ir \
  -H "Authorization: Bearer <token>" -H "Content-Type: application/json" \
  -d '{"action":"script.get_ir","params":{"sprite":"Hero"},"echo":1}'
```

## 演示

```bash
python3 demo.py
```

把示例工作区复制到临时目录、起真实服务进程，依次跑
get_status → get_ir → validate_ir → diff.preview → apply_ir（带幂等键）→
get_ir 验证落盘 → checkpoint.rollback → get_ir 验证恢复，全程真实 HTTP。

## 测试

```bash
python3 -m unittest discover -s tests -v
```

覆盖鉴权拒绝、scope 正交隔离、Origin 拒绝、信封/echo 保真、乐观锁冲突、
幂等重放与冲突、diff、检查点回滚、路径穿越、DSL 语法错误行号、
未知 opcode（4002）/未声明扩展（4003）/@pos 非法（4005）。

## 工作区布局

```text
<workspace>/
├── project.json            # {schema_version, name, extensions[]}
├── assets/                 # 内容寻址资源 <md5>.<ext>（本轮仅占位目录）
├── sprites/<Name>/
│   ├── sprite.json
│   └── code.scratchdsl
└── .oneblock/checkpoints/  # cp_0001/ 快照目录 + cp_0001.json 元数据
```

## 已实现

- 传输：`POST /oneblock/v1/<action>`、请求/响应信封、echo 类型保真、
  action 不一致 1003、非法 JSON 1001、信封非法 1002、超限 1005（16 MiB）、
  Origin 白名单 2006（默认空名单，带 Origin 一律拒绝）、OPTIONS 预检。
- 鉴权：Bearer token（恒定时间比较摘要）、5 个正交 scope，
  `checkpoint.rollback` 需 write+diff；无/错 token 2001、scope 不足 2003。
- 幂等：5 分钟缓存，键 (token, idempotency_key)，同键同参重放、
  同键异参 1007。
- 动作（10/24）：`get_status`、`get_version`、`project.get_meta`、
  `script.get_ir`、`script.validate_ir`、`script.apply_ir`（乐观锁 5002、
  原子写入、默认建检查点）、`diff.preview`（行级 diff）、
  `checkpoint.create`、`checkpoint.list`、`checkpoint.rollback`。
- DSL：真实递归下降解析（声明、@pos/@note、hat、@custom.define、C 块嵌套、
  reporter、`~`/`#KIND:"name"`/`$var`/`@list`/`%param`、`@raw` JSON 透传校验），
  核心 opcode 白名单，未知 opcode 4002、未声明扩展 4003、@pos 非法 4005，
  错误带行列号。
- 安全：sprite 名/checkpoint_id 白名单校验 + realpath 包含校验，穿越返回 2005。
- capabilities 如实声明：`project.git_layout`、`script.scratch_ir`、
  `checkpoint.rollback`。

## 未实现（明确返回错误，不假装）

- WebSocket 通道与全部事件（meta.connected、project.changed、diff.ready 等）；
  `event.subscribe` 返回未实现错误。
- VM 相关：`vm.start/stop/broadcast/get_variables/get_state`。
- `completion.suggest_ghost`（故不声明 `completion.ghost_blocks`）。
- `project.open`、`project.export_sb3`、`project.get_tree`、
  `sprite.list/create/delete`、`asset.list`、assets 上传/下载端点。
- 人工审批流（approval.*）、token 过期（2002，无过期机制）、限流（1006）。
- diff 是行级 unified diff，不是积木级 DiffResult（故不声明
  `diff.visual_blocks`）；`added/deleted` 为行条目，`modified` 恒为空，
  另附 `unified_diff` 全文。
- 未实现动作返回 retcode 3001 并在 data 中标注 `implemented: false`
  （规范未定义专用 NOT_IMPLEMENTED 码，此为本实现的约定）。

## 与规范的已知偏差

1. 未实现动作的错误码用 3001（规范无专用码）。
2. `diff.preview` 返回行级 diff 而非积木级 DiffResult 结构。
3. `get_status` 额外返回 `capabilities`/`implementation`/
   `implemented_actions`（规范示例未含，属增补字段）。
4. 检查点快照为整目录复制（sprites+assets+project.json），
   非增量存储；`tree_sha256` 为清单哈希。
5. DSL opcode 白名单为核心分类常用集，非 TurboWarp 全量枚举；
   白名单外积木需走 `@raw`。
6. `blocks_count` 计数口径：hat + 语句 + C 块 + @raw + reporter 调用。
