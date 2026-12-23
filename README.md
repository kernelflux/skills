# Skills

[简体中文](README.zh-CN.md)

Reusable skills for AI assistants. Install one, then describe what you want in chat.

## How it works

Each skill is a folder with a [SKILL.md](skills/figma-desktop/SKILL.md) file that tells your assistant when to use it and which tools to run.

The first skill, **figma-desktop**, reads a Figma selection link. It uses the node ID to inspect layers, check which elements overlap a slice, and find available assets.

- **Desktop (default)** reads the open file through Figma’s local MCP server. The assistant runs a Python script on your computer.
- **Remote** uses your assistant’s [signed-in Figma connection](https://developers.figma.com/docs/figma-mcp-server/remote-server-installation/). Say “use remote” to select it. If Desktop is unavailable, the assistant asks before switching.

## How to use it

1. With Node.js and npm installed, run this once. Select your assistant when prompted (Codex, Gemini CLI, Claude Code or Antigravity).

   ```bash
   npx skills@1.12.2 add kernelflux/skills --skill figma-desktop -g
   ```

2. For Desktop, make sure Python 3.9+ is available. Open the target file in Figma Desktop, press **Shift+D** and [enable the Desktop MCP server](https://developers.figma.com/docs/figma-mcp-server/local-server-installation/).
3. Select a frame, copy its selection link and paste it into a new assistant session with this request.

   > List the layers in this frame. Which slices overlap text, and which icons can I export separately?

[More examples and screenshot comparison](skills/figma-desktop/workflow.md) · [Browse all skills](skills/)
