"""Lay out the claw/ folder of NetieClawPack.zip. Standard library only, so the NAS deploy can run it
without the engine's dependencies:

    python deck_engine/studio/gdeclaw_plugin/export.py --out DIR [--skills DIR]

DIR/plugin/deck-studio/   the Deck Studio plugin for GDE Claw; its plugin.json lists every skill below
DIR/skills/<name>/        deck-studio plus each SKILL.md folder from --skills (Netie-KB generated/claw-skills)
DIR/styles/               the deck and doc packs (JSON, no company marks, law 2), house.json, exemplars.json
DIR/install-claw.cmd      Windows, no Python needed: copies the plugin and skills, links Huawei-KB
DIR/README-zh.md          how to install, in Chinese
The KB hub zips this folder with the masked library into NetieClawPack.zip.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parents[1]                      # deck_engine/
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
PLUGIN_FILES = ("plugin.py", "inject.js", "__init__.py")

INSTALL_CMD = r"""@echo off
rem Netie Claw Pack: Deck Studio plugin, team skills and styles for GDE Claw. No Python needed.
setlocal
set "PACK=%~dp0"
set "DEST=%USERPROFILE%\.gdeclaw\plugins\deck-studio"
echo Installing to %DEST%
if exist "%DEST%" rmdir /s /q "%DEST%"
xcopy /e /i /q /y "%PACK%plugin\deck-studio" "%DEST%" >nul || goto fail
echo.
set "EXE=%USERPROFILE%\Downloads\DeckStudio.exe"
if not exist "%EXE%" set "EXE=%USERPROFILE%\Downloads\NetieDeck.exe"
if not exist "%EXE%" set /p "EXE=Full path of DeckStudio.exe (download it from kb.netie.ai first): "
if not exist "%EXE%" echo DeckStudio.exe not found. Install it, then run this again. & goto fail
> "%DEST%\engine.json" echo {"exe": "%EXE:\=\\%"}
echo.
set /p "KEY=Upload key from kb.netie.ai account page (kbk_..., Enter to skip): "
if "%KEY%"=="" goto done
if not exist "%USERPROFILE%\.deck-studio" mkdir "%USERPROFILE%\.deck-studio"
set "ENVF=%USERPROFILE%\.deck-studio\.env"
if exist "%ENVF%" (findstr /v /b /c:"DECK_STUDIO_KB_URL=" /c:"DECK_STUDIO_KB_TOKEN=" "%ENVF%" > "%ENVF%.tmp" & move /y "%ENVF%.tmp" "%ENVF%" >nul)
>> "%ENVF%" echo DECK_STUDIO_KB_URL=https://kb.netie.ai
>> "%ENVF%" echo DECK_STUDIO_KB_TOKEN=%KEY%
echo Huawei-KB linked.
:done
echo.
echo Done. Restart GDE Claw, then press Deck in its window.
pause
exit /b 0
:fail
echo Install failed.
pause
exit /b 1
"""

README_ZH = """# Netie Claw Pack 安装说明

包里有: Deck Studio 插件 (在 GDE Claw 窗口里做 PPT、Word 和小应用), 团队技能 (SKILL.md), 风格包,
以及团队资料库的脱敏文本 (kb/ 文件夹)。不含任何原文件。

## 一键安装 (推荐, 约 3 分钟)
1. 先在 kb.netie.ai 的 下载工具 页下载 DeckStudio.exe, 放在 下载 文件夹。
2. 在 kb.netie.ai 登录, 账户 页点 生成新钥匙, 复制 kbk_ 开头的钥匙。
3. 解压本包, 双击 claw 文件夹里的 install-claw.cmd, 按提示粘贴钥匙。
4. 重启 GDE Claw, 点窗口里的 Deck。

## 只要技能
GDE Claw: 技能 > 通过 ZIP 上传, 选 skills-zip 文件夹里的 ZIP, 一个一个传。

## 注意
- 技能里的 {{name}}、{{staff_id}} 等占位符, 第一次用时让 Claw 换成你自己的信息。
- 公司内容只发给昇腾模型广场 (Deck Studio 设置里的 ascend), 不要发给外部模型。
- kb/ 里的文本已脱敏, 但没有标签的中文人名可能没遮住, 转发前请先检查。
"""


def export(out: Path, skills: Path | None = None) -> dict:
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    plug = out / "plugin" / "deck-studio"
    (plug / ".gdeclaw-plugin").mkdir(parents=True)
    for f in PLUGIN_FILES:
        shutil.copy2(HERE / f, plug / f)
    names = []
    for src in [HERE / "skills" / n / "SKILL.md" for n in ("deck-studio", "media-studio")] + (sorted(Path(skills).glob("*/SKILL.md")) if skills else []):
        name = src.parent.name
        if not NAME.match(name) or name in names:
            continue
        for dest in (plug / "skills" / name, out / "skills" / name):
            shutil.copytree(src.parent, dest)
        names.append(name)
    manifest = json.loads((HERE / ".gdeclaw-plugin" / "plugin.json").read_text(encoding="utf-8"))
    manifest.setdefault("meta", {})["skills"] = names
    (plug / ".gdeclaw-plugin" / "plugin.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "styles").mkdir()
    packs = sorted((ENGINE / "packs").glob("*.json"))
    for f in packs + [ENGINE / "house.json", ENGINE / "exemplars.json"]:
        if f.is_file():
            shutil.copy2(f, out / "styles" / f.name)
    (out / "install-claw.cmd").write_text(INSTALL_CMD.replace("\n", "\r\n"), encoding="ascii")
    (out / "README-zh.md").write_text(README_ZH, encoding="utf-8")
    return {"skills": names, "styles": len(list((out / "styles").glob("*.json")))}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--skills", help="folder of <name>/SKILL.md, e.g. Netie-KB generated/claw-skills")
    a = ap.parse_args(argv)
    rep = export(Path(a.out), Path(a.skills) if a.skills else None)
    print(f"claw folder: {a.out}  skills: {', '.join(rep['skills'])}  styles: {rep['styles']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
