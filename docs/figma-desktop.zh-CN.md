# Figma Desktop 与远程 MCP

[返回技能目录](../README.zh-CN.md) · [English guide](../skills/figma-desktop/workflow.md)

给助手粘贴 Figma 选区链接，即可查图层、定位实例、检查切片和整理验收依据。默认优先使用本机 Desktop。要用远程，在对话中说「用远程」即可。项目与 Figma 公司无隶属关系。

## 选用通道

| 方式 | 首次准备 | 实际读取方式 |
| --- | --- | --- |
| 本地（默认） | 本机 Python 3.9+，允许执行命令和访问本机端口。打开目标设计，Shift+D 启用 Desktop MCP。需要本地素材时将 Image settings 设为 Local server。[设置指南](https://developers.figma.com/docs/figma-mcp-server/local-server-installation/) | 脚本只访问 `127.0.0.1:3845`，由 Figma Desktop 提供服务，按当前文件中的节点 ID 查询 |
| 远程（明确指定） | 在助手客户端连接[官方远程 MCP](https://developers.figma.com/docs/figma-mcp-server/remote-server-installation/) 并登录，需相应权限 | 助手通过 `https://mcp.figma.com/mcp` 使用文件或分支 key 和节点 ID。纯远程读取无需 Desktop 或 Python。脚本可离线处理返回值 |

同一链接可走任一通道。断连时助手在对话中给出恢复方式，等待「重试」或切换指令。两种方式都需要账号有权访问设计。技能不持有登录凭证，不改客户端设置，也不会在本地失败后自动切换远程。

## 项目级安装

如果希望团队共享安装，在目标项目根目录执行下面的命令，按需保留客户端。

```bash
npx skills@1.12.2 add kernelflux/skills --skill figma-desktop -p --copy -a codex gemini-cli antigravity claude-code
```

也可手动将整个 `skills/figma-desktop/` 复制到项目的 `.agents/skills/`（Codex、Gemini CLI、Antigravity）或 `.claude/skills/`（Claude Code）。安装后请新开会话。

## 直接调用

以下命令在本仓库根目录执行。URL 使用虚构示例，替换为实际选区链接。不要将私有链接或采集物提交到公开仓库。

```bash
reader=skills/figma-desktop/scripts/figma.py
url='https://www.figma.com/design/Example/App?node-id=1-2'
python3 "$reader" doctor
python3 "$reader" tree "$url"
python3 "$reader" tree "$url" --match slice
python3 "$reader" tree "$url" --all
```

- `doctor` 检查本机服务列出的只读工具，不读取文件内容。客户端可能要求逐次允许本机网络请求。
- `tree` 默认列直接子层，`--match` 按类型、名称片段或完整 ID 搜索，最多显示 60 个结果。`--all` 输出 MCP 本次返回的全部层级。用新的子节点链接单独查询实例，只有展开后才能确认内部图层。
- `box` 按 x、y、宽、高保留 MCP 原值。坐标与父层相关，需另核对变换和裁剪。`hidden` 包含继承隐藏。不要把设计单位直接套用为 dp 或 pt。
- 本机桌面接口用节点 ID 查询当前文件。`fileVerified: false` 表示脚本无法独立验证文件和版本。核对文件或分支、页面、版本、父链及名称。`--expect` 可拦截名称不符，无法证明同名文件相同。

确认具体可见组件后，使用一个尚不存在的输出目录。

```bash
mkdir -p captures
python3 "$reader" collect "$url" --expect 'Example card' --out captures/example-card
```

`manifest.json` 包含图层索引、设计参考、预览和素材清单。对照相同文件名定位候选素材在设计参考中的位置，按 SHA-256 核验字节。多个图层共用一个文件时仍要分别核对。预览图只用于目视核对。脚本忽略说明文字里的示例地址，仅获取设计引用中的本机资源，禁止 HTTP 跳转。每次最多 20 个候选，单文件 16 MiB，总图片 48 MiB。输出失败时丢弃本次未完成的临时目录。出现稀疏上下文、超时或超限时请缩小选区。

**切片不能保证内容纯净。** `collect` 拒绝直接把 Slice 当作导出成品。先核对父图层和相邻内容。必要时通过获授权的正式渠道按节点导出，再检查蒙版、透明边界和倍率。[Figma 工具说明](https://developers.figma.com/docs/figma-mcp-server/tools-and-prompts/) 将专用的 `download_assets` 列为远程能力。远程由客户端调用，详见[远程协议和导入示例](../skills/figma-desktop/remote.md)。对设计参考、SVG 和文本均按未受信任的输入处理。

## 持续开发和验收

以下命令按需选用，快照和报告使用新文件名。将素材、截图和逻辑宽度换成实际值。

```bash
python3 "$reader" tree "$url" --match slice --save captures/v1.json
python3 "$reader" tree "$url" --since captures/v1.json --save captures/v2.json
python3 "$reader" diff captures/v1.json captures/v2.json
python3 "$reader" asset captures/icon.svg
python3 "$reader" alpha captures/icon.png
python3 "$reader" handoff captures/example-card/manifest.json --platform android --width 120
python3 "$reader" compare captures/design.png captures/actual.png --out captures/review.html
```

- 切片检查列出同尺寸候选和跨父级相交图层。透明边界检查保留原始像素。蒙版、旋转和实际导出仍需确认。
- `collect` 记录可用的设计变量、字体、十六进制颜色与渐变线索。设计上下文超时时尝试在同一通道取预览，成功则保留部分结果并提示缺口。
- `--since` 给出需要重新采集的节点 ID。仅比较图层树会漏掉纯样式变化，关键状态另用两份采集清单比较。禁止跨通道比较快照。交付前始终核对版本。
- `handoff` 根据选区的目标逻辑宽度换算 Android dp、iOS pt 或 Web CSS px，支持 `android`、`ios`、`web`。字号、布局约束与安全区按目标工程处理。
- `compare` 生成离线 HTML 叠图、差异区域与统计。要求同来源的设计基准、同倍率和同尺寸的实现截图。可用 `--tolerance` 设置 0 到 255 的通道容差。PNG 分析限单图 16 MiB、500 万像素以内的非交错 8 位 RGB、RGBA 或灰度图，不支持调色板、动画和 tRNS。报告含截图，需妥善保管。
- [完整验收流程](../skills/figma-desktop/workflow.md) 包含产品交互状态、开发验证和设计核对。脚本没有自动批准验收的权限。

退出码 0 表示命令完成，1 表示失败，2 表示需要助手接手远程调用或命令参数错误，3 表示仅保留部分采集结果。单独运行 `--source remote` 只解析请求，不会建立远程连接。原生远程结果可通过 `--source remote --input response.json` 导入分析。
