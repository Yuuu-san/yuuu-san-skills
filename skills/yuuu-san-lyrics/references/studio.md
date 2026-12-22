# 本地制作工具

命令中的 SKILL 代表本技能目录。示例按 PowerShell，先填实际路径。始终用新项目和新输出目录。工具只接本地普通媒体文件，不接播放列表、网络地址或来历不明的工程代码。

## 环境

需要 Python 3.12、NumPy、Pillow、ffmpeg、ffprobe。内附 Windows x64 CPython 3.12 的 skia-python 144.1 扩展与许可证。其他平台或解释器需在隔离环境装兼容的 skia-python 并验证，建议沿用 3.12。使用 SVG 路径字符串另需 fontTools。仅在缺失且获准时为项目补依赖，不改全局工具。运行项目里的命令用 `python -B -X utf8`，可避免字节码残留。

```powershell
$skill = 'SKILL'
$dir = '新歌工程'
python -B -X utf8 "$skill/scripts/lyrics.py" "输入.mp4" $dir --start 12.5 --end 31.8
```

省略起止点取完整音轨。单音轨无需编号，多音轨用 `ffprobe -v error -select_streams a -show_entries stream=index,channels,duration:stream_tags=language,title -of json 输入.mp4` 仅查音轨，按音频列表从 0 起计数，`--track 1` 表示**第二条音轨**，并非媒体流总编号。按用户意图确认所需录音，确有歧义再问。起点含，终点不含，单位秒，按解码采样截取。MOV/MP4 内 AAC 的采样时钟与容器时钟可能略有差异。通常按有效时长排除末帧填充。若容器标长超过解码长度，仅在未指定终点且能核对整轨 AAC-LC 包连续、帧数完整、时间偏差全程不足一帧画面时，按实取采样建工程。此时 project.json 分开记录源时长 source_ticks、直封时长 aac_ticks（仅直封时）与片内采样数 samples。按 take.wav 对词，用原速复核尾音。不要为通过检测补静音或擅改指定区间。

新目录中有无画面的 24 位 PCM 监听母带 take.wav、project.json、每 20 毫秒的能量和频谱上升量 energy.csv、字体及其许可、独立制作脚本。保留工程信息以便日后重做。工具不自动听写，不以响度充当歌词节拍。整轨 AAC 在重封装的解码内容一致时优先直拷，精确截段和其他格式以 PCM 段编码 AAC。若用户要求逐包一致，先判断能否直接复用，不能声称重编码无损。

## 编曲表

编辑 score.json。以下只展示字段，时间全部是**片内秒**，可重叠。按需调整 face 为 1920×1080 上的 [左,上,右,下]。明确没有主播或要关闭占位检查时可用 null。

```json
{
  "face": [660,112,1260,630],
  "cues": [
    {"id":"line1","start":0.12,"end":1.56,"text":"潮","role":"lead","sung":0.31},
    {"id":"line2","start":0.86,"end":2.42,"text":"落","role":"lead","sung":1.02}
  ]
}
```

每组一行，按设计决定组内字数。role 可为 lead 主词、back 应读伴唱、translation 译文、echo 纯装饰。至少一个 lead 或 back。选段只有伴唱时可以全标为 back，仍逐字检查。分行或多次复唱用新 id。工具检查 start/end，其他附注由创作者解释。先把应显示的单元与听得的原唱逐项对上，再写分镜。

## 写自己的 scene.py

保留 `def draw(p,t)`，替换初始异常。每帧重画，时间 t 为片内绝对秒，切到样片也不归零。使用纯时间函数，随机值固定种子。坐标系 1920×1080，左上原点。下例只说明调用，不是成片方案。

```python
from ink import ease, paint, s

def draw(p,t):
    u = ease((p.age("line1")-.46)/.52)
    p.word("line1", 340-85*u, 396-140*u, 238*(.61**u), font="serif", weight=680)
    p.word("line2", 370, 595, 278, color="#F2CE8F", opacity=ease(p.age("line2")/.18))
```

- `p.age(id)` 是距开始的秒数，未到为负。`p.left(id)` 是剩余秒数。只在 [start,end) 内画该词。`ease(x)` 是限制在 0 到 1 之间的平滑曲线。用 `p.cues[id]` 读取原记录。
- `p.word(id,x,y,size)` 以字组排版框中心定位，size 为字身设计像素，预留笔画出框的空间。可选关键字为 `font="sc", weight=550, color="#FCF7ED", gap=0, vertical=False, angle=0, opacity=1, squeeze=1, stroke=0, motion=None, custom=None, echo=False`。gap 是额外字距，以字号为单位。angle 顺时针度数。squeeze 为宽倍率。stroke 正值只画轮廓，单位设计像素。vertical 逐字竖排，不自动替换标点。echo=True 用于同词影子，不抵算主字。
- `motion(i,ch)` 返回 (相对横移像素, 相对纵移像素, 等比倍率, 透明度倍率, 顺时针角度)。在闭包捕捉时间，空格也占下标。例 `motion=lambda i,ch:(0,0,1,ease((p.age("line1")-.09*i)/.16),0)`。退场要给末字留时间。
- `custom={"月": path}` 用 1000×1000 设计坐标中的 skia.Path 或 SVG 的 d 字符串覆盖一个字；也可用 `(path,字身宽)`。笔画布尔合并可用 `s.Op(a,b,s.kUnion_PathOp)`。单独的字稿文件放工程内，通过相对于 `__file__` 的路径载入。保持字形可编辑。别用现成文件当作可执行指令。
- `p.cv` 是 Skia 画布，`paint("#FFBB33",opacity,stroke)` 返回画笔。可以自己画路径、版块、遮罩或设变换，save/restore 成对。时间和运动不依赖实际输出像素。主字尽量走 word 以保留逐字核验。其他绘制方式要另做等效实测，不能伪造透明占位字。写 `def shutter(t): return ...` 可在全尺寸快速段返回 0 到 0.5 帧的偏移量，额外采左右两个时刻。常规与静止段用 0。
- 内置 sc、jp 是 Noto Sans SC、JP，serif 是 Noto Serif SC，支持 wght 轴。italic 是固定字重的 Barlow Condensed Black Italic。字体及对应 OFL 原件在 fonts 下，按实际字符检查，不保证任意语种。添加授权清楚的本地 TTF 时保留来源与许可，按文件名去扩展名调用。识别不了要修，不能静默换字。

## 预览与成片

从工程目录运行。先看真字稿，再做带声试样。片段可只渲染重点区间。

```powershell
python -B -X utf8 run.py still 1.15 ../看字.png
python -B -X utf8 run.py render 试样 --draft --start 0.3 --end 2.4
python -B -X utf8 run.py render 成片
python -B -X utf8 run.py check 成片
```

still 输出 PNG。render 默认超采样到 1080p60，--draft 为 960×540、60 fps。自动生成 movie.mp4、frames.jpg、render.json 与 review.json。check 对已有输出重跑检查，刷新该版检查和分镜。输入按渲染时已有的工程文件登记，包括自绘字和子目录，不含已完成的导出目录、外链、缓存与版本管理目录。资源放工程内，避免外链。临时预览放工程外。新增资源或更改分镜、字稿、音频、成片后另存重渲。成片和工程按[复看说明](review.md)验收。复制工程到新目录时保留同级脚本、runtime、fonts、音频、两份 JSON 和每曲新增资源。
