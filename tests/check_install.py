"""Exercise the real Skills CLI without touching the user's project or skill directories."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
AGENTS = ("codex", "gemini-cli", "antigravity", "claude-code")


def files(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts}


def check(cli, source, tmp, agent, global_install):
    home, project = tmp / "home", tmp / "empty project"
    home.mkdir()
    project.mkdir()
    env = dict(os.environ, HOME=str(home), CODEX_HOME=str(home / ".codex"),
               CLAUDE_CONFIG_DIR=str(home / ".claude"), XDG_CONFIG_HOME=str(home / ".config"),
               DISABLE_TELEMETRY="1", DO_NOT_TRACK="1", GIT_TERMINAL_PROMPT="0")
    subprocess.run(["git", "init", "-q"], cwd=project, env=env, check=True)
    scope = ["-g"] if global_install else ["-p", "--copy"]
    result = subprocess.run([cli, "add", source, "--skill", "figma-desktop", "-a", agent, "-y", *scope],
                            cwd=project, env=env, capture_output=True, timeout=120)
    if result.returncode:
        raise RuntimeError(f"Install failed for {agent}: {result.stdout[-600:]!r} {result.stderr[-300:]!r}")
    folder = ".claude" if agent == "claude-code" else ".agents"
    if global_install and agent == "antigravity":
        folder = ".gemini/config"
    skill = (home if global_install else project) / folder / "skills/figma-desktop"
    if files(skill) != files(ROOT / "skills/figma-desktop"):
        raise RuntimeError(f"Incomplete installation for {agent}")
    fixture = tmp / "sample.json"
    fixture.write_text(json.dumps(dict(fileKey="Example", nodeId="1:2", get_metadata=[
        dict(type="text", text='<frame id="1:2" name="示例"><text id="1:3" name="Label"/></frame>')
    ])), encoding="utf-8")
    output = subprocess.check_output([
        sys.executable, "-B", skill / "scripts/figma.py",
        "https://www.figma.com/design/Example/App?node-id=1-2", "--source", "remote", "--input", fixture
    ], cwd=project, env=env, timeout=15)
    tree = json.loads(output)
    if tree["root"]["name"] != "示例" or tree["results"][0]["id"] != "1:3":
        raise RuntimeError("Installed reader failed the fixture")
    if global_install and any(p.name != ".git" for p in project.iterdir()):
        raise RuntimeError("Global installation wrote to the project")
    print(agent, scope[0], "OK")


if __name__ == "__main__":
    executable = Path(sys.argv[1]).resolve()
    for name in AGENTS:
        for mode in [False, True]:
            with TemporaryDirectory() as directory:
                check(executable, str(ROOT), Path(directory), name, mode)
