"""歌词绘制工具，创作逻辑在各曲的 scene.py。"""
from functools import lru_cache
from pathlib import Path
import math
import re
import sys
import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT/"runtime"))
try:
    import skia as s
except ImportError as e:
    raise RuntimeError("本机附带 Windows x64 / CPython 3.12 的 Skia。其他环境请在独立环境安装 skia-python。") from e


def ease(x):
    x = min(1., max(0., x))
    return x*x*x*(10+x*(-15+6*x))


def paint(color, opacity=1., stroke=0.):
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise ValueError(f"颜色请用 #RRGGBB，收到 {color!r}")
    p = s.Paint(Color=0xff000000 | int(color[1:],16), AntiAlias=True)
    p.setAlphaf(min(1., max(0., opacity)))
    if stroke:
        p.setStyle(s.Paint.kStroke_Style)
        p.setStrokeWidth(stroke)
        p.setStrokeJoin(s.Paint.kRound_Join)
    return p


@lru_cache(None)
def typeface(font, weight):
    path = ROOT/"fonts"/(font+".ttf")
    if not path.is_file() or not path.resolve().is_relative_to((ROOT/"fonts").resolve()):
        raise ValueError(f"未找到本工程字体 {font}")
    face = s.Typeface.MakeFromFile(str(path))
    if not face:
        raise ValueError(f"无法加载 {font}")
    axes = face.getVariationDesignParameters() or []
    if any(axis.tag == 0x77676874 for axis in axes):
        V = s.FontArguments.VariationPosition
        coords = V.Coordinates([V.Coordinate(0x77676874, float(weight))])
        face = face.makeClone(s.FontArguments().setVariationDesignPosition(V(coords)))
    ft = s.Font(face, 1000)
    ft.setSubpixel(True)
    return ft


@lru_cache(8192)
def glyph(font, weight, ch):
    ft = typeface(font, weight)
    ids = ft.textToGlyphs(ch)
    if len(ids)!=1 or not ids[0]:
        raise ValueError(f"字体 {font} 缺字 {ch!r} U+{ord(ch):04X}，请指定有字形的字体或自绘轮廓")
    w = ft.getWidths(ids)[0]
    if ch.isspace():
        return None, w
    path = ft.getPath(ids[0])
    if path is None or path.isEmpty():
        raise ValueError(f"字符 {ch!r} 无有效轮廓")
    # 保留同一字体的自然基线和小假名大小，严禁逐字强行撑满方框。
    path.offset(-w/2, 380)
    return path, w


@lru_cache(512)
def svg(data):
    """单条 SVG 路径数据，允许多个闭合子路径；仅在用此功能时需要 fontTools。"""
    from fontTools.svgLib.path import parse_path
    class Pen:
        def __init__(self): self.path = s.Path()
        def moveTo(self,p): self.path.moveTo(*p)
        def lineTo(self,p): self.path.lineTo(*p)
        def curveTo(self,p,q,r): self.path.cubicTo(*p,*q,*r)
        def qCurveTo(self,p,q): self.path.quadTo(*p,*q)
        def closePath(self): self.path.close()
        def endPath(self): pass
    pen = Pen()
    parse_path(data, pen)
    return pen.path


def art(value):
    path, width = value if isinstance(value, tuple) else (value, 1000)
    path = s.Path(svg(path) if isinstance(path, str) else path)
    if path.isEmpty() or not path.isFinite() or width <= 0:
        raise ValueError("自绘字路径为空或非法")
    path.offset(-width/2, -500)
    return path, width


class Page:
    def __init__(self, cues, t, width, capture=None):
        self.t, self.cues, self.capture = t, cues, capture
        self.scale = width/1920
        self.pixels = np.zeros((width*9//16,width,4), dtype=np.uint8)
        info = s.ImageInfo.MakeN32Premul(width, width*9//16)
        self.surface = s.Surface.MakeRasterDirect(info, self.pixels)
        self.cv = self.surface.getCanvas()
        self.cv.clear(s.ColorBLACK)
        self.cv.scale(self.scale, self.scale)

    def age(self, key):
        return self.t-self.cues[key]["start"]

    def left(self, key):
        return self.cues[key]["end"]-self.t

    def word(self, key, x, y, size, *, color="#FCF7ED", font="sc", weight=550, gap=0.,
             vertical=False, angle=0., opacity=1., squeeze=1., stroke=0., motion=None,
             custom=None, echo=False):
        """按时间表画一组词。motion(i,ch) 返回 dx,dy,倍率,透明度,角度，单位为设计像素和度。"""
        cue = self.cues[key]
        if not (cue["start"] <= self.t < cue["end"]):
            return
        if not all(map(math.isfinite, (x,y,size,angle,opacity,gap,stroke,squeeze))) or min(size,squeeze)<=0 or stroke<0:
            raise ValueError(f"{key} 几何参数非法")
        items = []
        for ch in cue["text"]:
            path, w = art(custom[ch]) if custom and ch in custom else glyph(font,weight,ch)
            advance = (1000 if vertical else w)*size/1000
            items.append((ch,path,advance))
        cursor = -.5*(sum(obj[2] for obj in items)+gap*size*(len(items)-1))
        c = self.cv
        c.save()
        c.translate(x,y)
        c.rotate(angle)
        c.scale(squeeze,1.)
        for j,(ch,path,adv) in enumerate(items):
            pos = cursor+adv*.5
            cursor += adv+gap*size
            if path is None: continue
            dx,dy,k,a,rot = motion(j,ch) if motion else (0,0,1,1,0)
            if not all(map(math.isfinite, (dx,dy,k,a,rot))):
                raise ValueError(f"{key} 单字动画参数非法")
            if a*opacity<=0 or k<=0: continue
            c.save()
            c.translate(dx+(0 if vertical else pos),dy+(pos if vertical else 0))
            c.rotate(rot)
            zoom = k*size/1000
            c.scale(zoom,zoom)
            p = paint(color,a*opacity,stroke/zoom)
            c.drawPath(path,p)
            if self.capture and not echo:
                self.capture(key, j, path, p, c.getTotalMatrix())
            c.restore()
        c.restore()
