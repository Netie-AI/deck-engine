"""The Media guide: one document, Chinese on the top half of every page and English on the bottom half, made by the engine.
    python docs/guide/media_shots.py        first, when the page has changed (annotated pictures of the real page)
    python docs/guide/media_guide.py        -> Media-Guide.docx here, and media_engine/static/guide.pdf, which the "How to use" button opens
Every name on the posters is invented. The picture models in the pictures are a stand-in."""
import argparse
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent.parent))

TITLE = "海报和视频使用指南 / Media guide"
BR = {"type": "pagebreak"}
H = lambda t, n=1: {"type": "heading", "level": n, "text": t}                   # noqa: E731
P = lambda t: {"type": "paragraph", "text": t}                                  # noqa: E731
L = lambda t: {"type": "bullets", "items": [x.strip() for x in t.strip().splitlines()]}   # noqa: E731


def pic(name: str, tall: float, cap: str) -> dict:
    from PIL import Image
    f = HERE / "pics" / "media" / f"{name}.jpg"
    w, h = Image.open(f).size
    return {"type": "image", "src": str(f), "licence": "own", "caption": cap, "ratio": h / w, "width": round(min(1, tall * w / h), 3)}


def table(cap, cols, rows, widths):
    ks = "abcd"
    return {"type": "table", "caption": cap, "columns": [{"key": ks[i], "label": c, "width": widths[i]} for i, c in enumerate(cols)], "rows": [dict(zip(ks, r)) for r in rows]}


# number: (Chinese title, English title, Chinese steps, English steps). The first digit of a step is the mark in the picture.
PAGES = [
    ("00", "最快的办法：在首页说一句", "The quick way: say it on the home page", """
==1== 在首页写「做一张海报」，下面一行一件事，按发送，再点「开始做」
==2== 十几秒后下载图片、PDF 或 PowerPoint。没有 key 也能做
==4== 接着说「换成蓝色」「标题改成……」就会出新版本。==3== 要换图、做视频，点「细调」""", """
==1== On the home page write "Make a poster", then one thing per line. Send, then press Make it
==2== Seconds later, download the picture, PDF or PowerPoint. No key needed
==4== Say "make it blue" or "title: ..." for a new version. ==3== For another picture or a video, press Fine-tune"""),
    ("01", "先认路", "Find your way", """
==1== 左边点「海报和视频」。==2== 上面选海报、图片、视频、短片、配音或素材库
==3== 写你要的字，==4== 右边马上看到海报，不花钱
==5== 满意了点「生成海报」。==6== 左下角「⋯」里切换中英文""", """
==1== Click Posters and video on the left. ==2== Choose Poster, Picture, Clip, Film, Voice or Library
==3== Type your words. ==4== The poster shows at once, at no cost
==5== Happy? Press Make the poster. ==6== The ... button bottom left switches the language"""),
    ("02", "写字：一行一件事", "Your words: one thing per line", """
==1== 没头绪就点一个样例，再改成自己的
==2== 时间、地点、主讲各写一行；写了链接会自动变成二维码
==3== 系统分好格，直接改；==4== 点海报上的字也会跳到那一格""", """
==1== Stuck? Click a starter and change it
==2== Give time, place and speaker a line each. A link becomes a QR code
==3== Edit any field. ==4== Clicking a word on the poster jumps to its field"""),
    ("03", "换样子，或照着一张海报做", "Change the look, or copy one", """
==1== 选尺寸：A4 贴墙，手机长图发群。==2== 版式点一下就换，字不会丢
==3== 换颜色，或自定颜色。==5==「帮我写」会把画面写完整
==4== 有喜欢的海报就点「照着一张海报」，只取尺寸、版式和颜色，它的字和图不会带过来""", """
==1== Pick a size: A4 for the wall, phone for chat. ==2== Change layout in one click, no word is lost
==3== Pick colours, or your own. ==5== Write it for me completes the scene
==4== Like this poster copies size, layout and colours. Its words and picture stay behind"""),
    ("04", "画面和花费", "The picture and the cost", """
==1==「免费优先」最省事：先用免费 key，再找免费照片，最后用自带图形
==2== 分数到 80 再生成；==3== 黄色的几项补上，图会更像真的
==4== 不勾选就绝不会用付费 key。==5== 按之前看这里，会写明要不要花钱""", """
==1== Free first is the easy choice: free key, then free photos, then the engine's own art
==2== Get the scene to 80 first. ==3== Add what is amber and the picture looks more real
==4== Unticked, a paid key is never used. ==5== Read this line before you press: it says what it costs"""),
    ("05", "成品：核对、下载、再改", "The finished poster", """
==1== 看「成品」。==5== 每个字都从成品里读回来核对过，红色的先改
==2== 下载 PNG、PDF，或能改字的 PowerPoint。==6== 改完出新版本，旧版本都在
==3==「做成视频」免费，约半分钟。==4== 说一句话就能改，例如「换成蓝色」""", """
==1== Look at Finished file. ==5== Every word was read back from it. Fix red lines first
==2== Download PNG, PDF or an editable PowerPoint. ==6== Make a new version, the old ones stay
==3== Make it move is free, about half a minute. ==4== Or say it: "make it blue\""""),
    ("06", "只要图片", "Pictures only", """
==1== 写谁、在哪、什么光、多近。不要写字，字放到海报里才不会错
==2== 选风格，==3== 选几张
==4== 每张自动打分，红框是最好的；==5== 保存，或拿它做视频的开头""", """
==1== Say who, where, what light, how close. No words: they belong on a poster
==2== Pick a style and ==3== how many
==4== Each one is scored, the outlined one is best. ==5== Save it, or start a clip from it"""),
    ("07", "做视频", "Make a clip", """
==1== 先短后长，5 秒最稳。==2== 每 3 到 4 秒只写一个动作
==3== 镜头只选一种。==4== 字幕一行一条，用真字，不会写错
==5== 先看免费预演，字幕太快会提醒。==6== 视频按秒收费，按之前看价格""", """
==1== Start short, 5 seconds is safest. ==2== One action per 3 to 4 seconds
==3== One camera move only. ==4== Captions, one per line, set as real type
==5== Watch the free rehearsal, it warns when captions run too fast. ==6== Clips are billed per second: read the price first"""),
    ("10", "用自己的话做短片，免费", "A short film from your own lines, free", """
==1== 上面点「短片」。==2== 一行一个镜头，第一行是标题。竖线 | 后面写要念的话
==3== 右边马上列出镜头，先看顺序。==4== 选配音和音乐，不配音就只有字幕
==5== 点「生成短片」，约 2 分钟。要出 MP4，这台电脑得先装 ffmpeg，页面会提示""", """
==1== Click Film at the top. ==2== One line is one shot, the first is the title. After a bar | write what is read out
==3== The shots are listed at once. ==4== Pick voice and music; without a voice there are captions only
==5== Press Make the film, about 2 minutes. An MP4 needs ffmpeg on this computer, the page tells you"""),
    ("08", "配音", "Voice", """
==1== 一行一段音频，写口语短句。==2== 选声音和快慢
==3== 点「开始朗读」。==4== 试听，不顺就改字再读
==5== 下载音频和字幕文件，可以直接放进剪辑软件""", """
==1== One line makes one file. Write short spoken sentences. ==2== Pick a voice and a speed
==3== Press Read it. ==4== Listen, change the words and read again
==5== Download the sound and the subtitle file for your video editor"""),
    ("09", "素材库", "Library", """
==1== 做过的都在这里，只存在这台电脑上。==2== 按类型找
==3== 点开继续改。==4== 收藏或删除，删错了可以撤销
==5== 最近做的在左边""", """
==1== Everything you made is here, on this computer only. ==2== Filter by kind
==3== Open one to go on. ==4== Star it, or delete it. Undo is there
==5== The latest ones are on the left"""),
]

SCENE_ZH = [["谁在做什么", "工程师在核对机柜指示灯"], ["在哪里", "机房的冷通道里"], ["什么光", "左侧冷光"], ["多近", "35mm 中景，平视"], ["一种材质", "金属机柜的细节"]]
SCENE_EN = [["Who does what", "An engineer checks the lights on a rack"], ["Where", "in the cold aisle of a server room"], ["What light", "cool light from the left"], ["How close", "35 mm medium shot, eye level"], ["One material", "brushed metal"]]
HELP_ZH = [["没有 key", "海报照样能做，用免费照片和自带图形。要生成图片和视频，到首页「连接」里填平台 key"], ["连不上平台", "先连 VPN 或公司网络，再点一次"], ["需要你同意", "只有付费 key 时才会出现：勾选「可以用付费 key」，填上限"],
           ["平台没有确认收单", "先到平台任务列表看一眼，程序不会自动重发，免得扣两次钱"], ["字太多放不下", "改短，或换更大的尺寸"], ["未检查", "这台电脑少一个工具，请自己看一眼再发"]]
HELP_EN = [["No key", "Posters still work, with free photos and own art. For pictures and clips, add a plaza key on the home page, under Connections"], ["Cannot reach the plaza", "Connect the VPN or office network and press again"], ["Needs your OK", "Only paid keys are set: tick the paid key box and set a limit"],
           ["The plaza did not confirm", "Look at its task list first. The program never sends an order twice, so you are not charged twice"], ["The words do not fit", "Shorten them, or pick a larger size"], ["Not checked", "This computer lacks a tool. Look at it yourself before you send it"]]


def body() -> list:
    out = []
    for i, (n, zt, et, zs, es) in enumerate(PAGES, 1):
        out += [BR] if out else []
        t = .43 if i == 1 else .5                    # the first page also holds the title
        out += [H(f"{zt} / {et}"), pic(f"{n}-zh", t, "中文界面"), L(zs), pic(f"{n}-en", t, "The page in English"), L(es)]
    out += [BR, H("画面怎么写 / How to write a scene"),
            P("一句话写齐五样，图就像真的。不要写「高级、震撼、8K」，这些词对画面没有作用。人脸、手和招牌上的字最容易出错，尽量用中景、远景。"), table("五样东西", ["写什么", "例子"], SCENE_ZH, [1, 2.4]),
            P("Put five things in one sentence and the picture looks real. Leave out words like stunning, premium or 8K: they change nothing. Faces, hands and signs go wrong most often, so prefer medium and wide shots."), table("The five things", ["Say", "Example"], SCENE_EN, [1, 2.4]),
            BR, H("遇到问题 / When something stops"), table("看到这句话怎么办", ["看到", "怎么办"], HELP_ZH, [1, 3]), table("What each message means", ["You see", "Do this"], HELP_EN, [1, 3]),
            P("公司内容只用内网平台的 key。发出去之前，请自己看一遍日期、人名和链接。"), P("Use only the intranet plaza key for company content. Before you send anything, check the dates, names and links yourself.")]
    return out


def spec() -> dict:
    return {"kind": "doc", "meta": {"lang": "zh", "title": TITLE, "short_title": TITLE, "subtitle": "海报、图片、视频、配音 / Posters, pictures, clips, voice", "org": "Deck Studio", "date": "2026-12",
                                    "source": "图中内容为虚构示例 / Invented examples"}, "style": {"pack": "memo"}, "body": body()}


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--out", default=str(HERE))
    o = Path(a.parse_args().out)
    o.mkdir(parents=True, exist_ok=True)
    from deck_engine import engine
    r = engine.render(spec(), formats=("pdf", "docx"))
    for k, v in r["files"].items():
        if k.endswith((".pdf", ".docx")):
            (o / f"Media-Guide{Path(k).suffix}").write_bytes(v)
    if r["report"]["fails"]:
        raise SystemExit([i for i in r["report"]["issues"] if i["severity"] == "fail"])
    if r["report"].get("pages") != len(PAGES) + 2:
        raise SystemExit(f"{r['report'].get('pages')} pages, expected {len(PAGES) + 2}: a topic runs over its page, shorten its steps")
    if o == HERE:                           # one copy in the repo: the one the button opens
        shutil.move(o / "Media-Guide.pdf", HERE.parent.parent / "media_engine" / "static" / "guide.pdf")
    print({k: len(v) for k, v in r["files"].items()}, r["report"].get("pages"))
    for f in r["report"].get("issues") or r["report"].get("findings") or []:
        print(f.get("level") or f.get("severity"), f.get("rule"), str(f.get("msg") or f)[:160])
