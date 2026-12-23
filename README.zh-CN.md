# Skills

[English](README.md)

一组可以单独安装的 AI 助手技能。装好后，在对话里直接说你想做什么。

## 工作原理

每个技能都有一个独立目录。助手通过其中的 [SKILL.md](skills/figma-desktop/SKILL.md) 了解什么时候使用这个技能、该调用哪些工具。

第一个技能 **figma-desktop** 会从 Figma 选区链接里提取节点 ID，用它查图层、检查切片是否混入其他元素，并找出可用素材。

- **本地模式（默认）** 由助手在你的电脑上运行 Python 脚本，通过 Figma Desktop 自带的 MCP 服务读取当前打开的文件。
- **远程模式** 使用助手中[已登录的 Figma 连接](https://developers.figma.com/docs/figma-mcp-server/remote-server-installation/)。说「用远程」即可切换。本地连不上时，助手会先提示你，等你选择。

## 怎么用

1. 安装好 Node.js 和 npm 后，运行一次下面的命令，按提示选择 Codex、Gemini CLI、Claude Code 或 Antigravity。

   ```bash
   npx skills@1.12.2 add kernelflux/skills --skill figma-desktop -g
   ```

2. 本地模式需要 Python 3.9 或更高版本。在 Figma Desktop 打开目标文件，按 **Shift+D** 进入开发模式，[启用桌面 MCP 服务](https://developers.figma.com/docs/figma-mcp-server/local-server-installation/)。
3. 选中一个画板，复制选区链接。新开助手会话，把链接和下面这句话一起发给它。

   > 列出这个画板的图层，看看哪些切片会混入文字，哪些图标可以单独导出。

[更多示例与截图对比](docs/figma-desktop.zh-CN.md) · [查看全部技能](skills/)
