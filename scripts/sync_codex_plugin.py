"""현재 저장소 계약을 기존 개인 Codex 플러그인 원본에 동기화한다."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--plugin-path", type=Path, required=True)
    parser.add_argument("--mcp-executable", type=Path, required=True)
    args = parser.parse_args()

    repository = Path(__file__).resolve().parents[1]
    claude_plugin = repository / "integrations" / "claude" / "plugin"
    plugin = args.plugin_path.resolve()
    executable = args.mcp_executable.resolve()
    manifest_path = plugin / ".codex-plugin" / "plugin.json"
    skill_path = plugin / "skills" / "mvpmcp" / "SKILL.md"
    mcp_path = plugin / ".mcp.json"

    if plugin.name != "mvpmcp" or not manifest_path.is_file():
        raise SystemExit(f"검증된 mvpmcp 플러그인 원본이 아닙니다: {plugin}")
    if not executable.is_file():
        raise SystemExit(f"MCP 실행 파일을 찾을 수 없습니다: {executable}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("name") != "mvpmcp":
        raise SystemExit("plugin.json name이 mvpmcp가 아닙니다.")
    shared_manifest = json.loads(
        (claude_plugin / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8")
    )
    manifest["version"] = shared_manifest["version"]
    manifest["description"] = "Generate validated Human-AI repository documentation packages."
    interface = manifest.setdefault("interface", {})
    interface["shortDescription"] = "Generate a validated .mvpmcp documentation package."
    interface["longDescription"] = (
        "Runs a two-stage adaptive native-question Wizard, "
        "validates a run-scoped candidate package, and safely previews "
        "or applies a Human-AI .mvpmcp/<spec_id> documentation package "
        "without implementing product code."
    )

    # 문서·시제품 스킬 모두 Claude Code 플러그인의 겸용 원본 한 벌을 공유한다.
    claude_skills = claude_plugin / "skills"
    skill_path.parent.mkdir(parents=True, exist_ok=True)
    skill_path.write_text(
        (claude_skills / "mvpmcp" / "SKILL.md").read_text(encoding="utf-8"),
        encoding="utf-8",
        newline="\n",
    )
    prototype_source = claude_skills / "mvpmcpprototype" / "SKILL.md"
    prototype_path = plugin / "skills" / "mvpmcpprototype" / "SKILL.md"
    prototype_path.parent.mkdir(parents=True, exist_ok=True)
    prototype_path.write_text(
        prototype_source.read_text(encoding="utf-8"), encoding="utf-8", newline="\n"
    )
    mcp_path.write_text(
        json.dumps(
            {"mcpServers": {"mvp-mcp": {"command": executable.as_posix(), "args": []}}},
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


if __name__ == "__main__":
    main()
