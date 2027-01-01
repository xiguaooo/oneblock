# OneBlock v1.0.0 开工审计（实现前）

基线：仅阅读 ../oneblock-docs/docs/{guide,spec,interop,dev} 全 21 篇及 ../oneblock 的说明、示例和源文件；不更改参考仓。表中状态均指旧仓，不是交付声明。验收证据另见 REPORT.md。

|规范要求|基线状态|缺口|实施与核验计划|
|---|---|---|---|
|transport：回环、点号 POST、UTF-8、16MiB、1001–1007、echo|基本 HTTP|限流、其他通道|统一信封路由；C02/04–07/13、大小测试|
|authentication：Bearer、独立五域、过期、Origin、OPTIONS、路径|摘要比较、白名单、部分路径|过期与新增路径|统一授权、规范化及符号链接拒绝；逐域负例|
|正向 WS 双工、4001–3|无|全缺|标准库帧、掩码、Ping/Close、握手与真实 socket 测试|
|反向 WS 双头及重连|无|可配置外连|独立可选连接器，默认不外连；仅用环回校验|
|meta.connected/heartbeat/disconnected|无|首帧、seq、30s|每连接有序队列、C01、真实心跳|
|get_status / get_version|有|运行态固定|接入实际工程、锁和调度器|
|event.subscribe|无|过滤和变量白名单|按连接或 HTTP 主体更新；C12|
|project.get_meta|部分|缺规范角色索引|从工程和文件摘要构建|
|project.open|无|受限根内切换|验证新工程后再切换，发 opened|
|project.export_sb3|无|写权限/原子打包|重建 targets 和素材，发 saved|
|project.get_tree|内部清单|未暴露|排序、逐文件 SHA/大小|
|sprite.list|无|舞台标志|从元数据枚举|
|sprite.create / sprite.delete|无|素材引用、保护舞台|事务式增删、更新索引、changed|
|asset.list / 上传 / 下载|仅目录|MD5、白名单、双上传模式|内容寻址、MIME、二进制一致性测试|
|script.get_ir|有|安全路径与 LF|磁盘字节哈希|
|script.validate_ir|部分语法|未严格按 EBNF、缺参数签名|统一语法树与 opcode 注册表、4001–5、C08/09|
|script.apply_ir|锁、版本、快照|无 VM 热重载|fsync/replace + VM 交换与回退，C10/11、diff.applied|
|diff.preview|行级|非块级|比较嵌套节点、输入与位置，diff.ready/rejected|
|checkpoint.create/list/rollback|目录复制|缺双状态回滚|完整快照、摘要、恢复保护态；write+diff|
|并发 5001/5002、幂等 300s|部分|并发副作用|非阻塞写锁，主体+键预留和参数摘要重放|
|审批 async + approval.requested/resolved|无|审批终态|本机裁决、超时、原 echo 关联|
|completion.suggest_ghost|无|独立可取消通道|专池、上下文推导、校验、持锁测试|
|vm.start/stop/broadcast|无|调度、广播|复用 Python 运行时，C14 与真实事件|
|vm.get_variables/get_state|无|快照和变化|监测变量和线程，started/stopped/variable_changed/error|
|data-types：@pos、帽子、定义、引用、嵌套、@raw|仅校验|无稳定生成器|双向 AST、格式化幂等、未知保留|
|sb3：树、4–13、ID、mutation、坐标、资产、扩展|无|全缺|保留源节点身份与阴影，三份合成工程全 JSON 比较、编辑回写|
|interop：9 类核心含列表、过程|部分名称表|无执行|按参考表建立参数、形状、槽位映射，分派与行为测试|
|Python pygame / C++17 Raylib + OBValue|无|双后端|生成独立工程、双端无窗固定预期和真 g++ 编译|
|五项跨语言语义、广播、克隆、监视、问答、碰撞|无|运行时|编译为帧状态机，检查 warp、取模、弱类型、索引、事件顺序|
|pen/music、其他软件/硬件/第三方|无|实现及边界|笔迹、音频合成；其他显式降级或授权桥接|
|boundaries：四级、4101–8|无|报告与阻断|逐块诊断，BLOCK 只写报告且失败退出|
|dev：一致性与示例|自有单测|无完整矩阵|本机服务执行 C01–14；统一测试入口、实录和限制清单|
