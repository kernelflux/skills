# Contributing

## Add a skill

1. Open an issue or pull request describing a repeatable task, its inputs and the expected result. Include one example that should trigger the skill and one that should not.
2. Copy [the starter file](templates/skill/SKILL.md.example) to `skills/<name>/SKILL.md`. Match the folder name and the frontmatter name. Use the [Agent Skills format](https://agentskills.io/specification).
3. Put supporting scripts and references inside that skill. Installers may copy just one folder. Document dependencies, network access, output paths, failure recovery and any actions that need authorization.
4. Add a row to both [English](README.md) and [Chinese](README.zh-CN.md) catalogs. Document optional setup separately. Keep the quick start short.
5. Add offline tests under `tests/` using synthetic data. Include at least one failure case. State which clients you actually ran and distinguish installation checks from live agent tests.

## Verify locally

Run from the repository root with Python 3.9+.

```bash
python3 -B -m unittest discover -s tests -v
```

To test discovery and installation on macOS or Linux, install the pinned CLI outside the checkout and pass its executable to the smoke test.

```bash
tools_dir=$(mktemp -d)
npm install --ignore-scripts --no-audit --no-fund --prefix "$tools_dir" skills@1.12.2
python3 -B tests/check_install.py "$tools_dir/node_modules/.bin/skills"
```

The smoke test installs into temporary homes and projects. It uses the local checkout and synthetic inputs. It does not launch an AI client, connect to Figma or need an API key.

## Keep reviews safe

Use examples you can share under the [MIT license](LICENSE). Exclude client files, private URLs, design captures, credentials, machine paths and generated reports. For a bug report, include the OS, CLI version, interpreter version, a minimal synthetic input and the observed behavior. Avoid pasting raw logs.
