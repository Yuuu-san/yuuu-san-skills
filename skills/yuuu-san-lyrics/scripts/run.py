"""从可编辑工程生成静帧、带声样片与成片。所有时间使用片内秒。"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import subprocess as sp
import sys

sys.dont_write_bytecode = True
import numpy as np
from PIL import Image
from ink import ROOT, Page
import scene
import review


def read(path):
    return json.loads(path.read_text("utf-8-sig"))


def sha(path):
    with path.open("rb") as fh:
        return hashlib.file_digest(fh,"sha256").hexdigest()


def load():
    info, score = read(ROOT/"project.json"), read(ROOT/"score.json")
    for k,v in (("take.wav","wav_sha256"),(info["master"],"master_sha256")):
        if k not in ("take.wav","direct.m4a") or sha(ROOT/k)!=info[v]:
            raise ValueError("工程音轨已变，请用正确音源创建新工程")
    face = score["face"]
    if face is not None:
        l,t,r,b = face
        if not (0<=l<r<=1920 and 0<=t<b<=1080):
            raise ValueError("face 请用 [左,上,右,下] 或 null")
    cues = {}
    for row in score["cues"]:
        key, a, b, txt = (row[k] for k in ["id","start","end","text"])
        if not isinstance(key,str) or not key.strip() or key in cues:
            raise ValueError(f"空或重复的演唱编号 {key!r}")
        if not (0<=a<b<=info["duration"]+.000001) or not txt.strip() or "\n" in txt:
            raise ValueError(f"{key} 时间或文字错误，每组一行，时间应在片内")
        if row["role"] not in ("lead","back","translation","echo"):
            raise ValueError(f"{key} 的 role 无效")
        cues[key]=row
    if not any(r["role"] in ("lead", "back") for r in cues.values()):
        raise ValueError("score.json 至少需要一个主词组 lead 或应读伴唱组 back")
    return info, cues, face


def page(cues,t,width,capture=None):
    p = Page(cues,t,width,capture)
    scene.draw(p,t)
    if p.cv.getSaveCount()!=1:
        raise ValueError(f"{t:.4f}s 图层 save/restore 未配对")
    return p


def frame(cues,t,width,fps,final,limit):
    pixels = page(cues,t,width).pixels
    if final and hasattr(scene,"shutter"):
        shift = float(scene.shutter(t))
        if not 0<=shift<=.5:
            raise ValueError("shutter(t) 范围为 0 到 0.5 帧")
        if shift and shift/fps<t<limit-shift/fps:
            acc = pixels.astype(np.uint16)*2
            for sign in (-1,1):
                acc += page(cues,t+shift*sign/fps,width).pixels
            pixels=((acc+2)//4).astype(np.uint8)
    return pixels


def render(directory,info,cues,start,end,draft):
    rate = info["rate"]
    if end is None: end=info["duration"]
    if not 0<=start<end<=info["duration"]+.000001:
        raise ValueError("渲染范围超出片段")
    a,b=round(start*rate),round(end*rate)
    if b<=a: raise ValueError("渲染时长不足一采样")
    start,end=a/rate,b/rate
    fps=60
    count=math.ceil((b-a)*fps/rate)
    width,out = (960,960) if draft else (2400,1920)
    direct = a==0 and b==info["samples"] and info["master"]=="direct.m4a"
    track = info["master"] if direct else "take.wav"
    audio = ["-c:a","copy"] if direct else [
        "-af",f"atrim=start_sample={a}:end_sample={b},asettb=1/sr,asetpts=N","-c:a","aac","-b:a","256k"]
    spec=dict(start=start,end=end,first_sample=a,last_sample=b,frames=count,fps=fps,
              width=out,height=out*9//16,audio=track,direct=direct)
    spec["inputs"]=inputs()
    directory.mkdir(parents=True,exist_ok=False)
    dest=directory/"movie.mp4"
    cmd=["ffmpeg","-nostdin","-v","error","-n","-f","rawvideo","-pix_fmt","bgra",
         "-s",f"{width}x{width*9//16}","-r",str(fps),"-i","pipe:0","-i",str(ROOT/track),
         "-map","0:v:0","-map","1:a:0","-map_metadata","-1","-filter_threads","2",
         "-vf",f"scale={out}:-2:flags=lanczos:in_range=pc:out_range=tv:out_color_matrix=bt709,format=yuv420p",
         "-c:v","libx264","-crf","16" if draft else "13","-preset","veryfast","-threads","6",
         "-colorspace","bt709","-color_trc","bt709","-color_primaries","bt709",
         "-video_track_timescale","60000","-movie_timescale",str(math.lcm(rate,fps)),*audio,"-movflags","+faststart",str(dest)]
    with sp.Popen(cmd,stdin=sp.PIPE) as proc:
        for n in range(count):
            proc.stdin.write(memoryview(frame(cues,start+n/fps,width,fps,not draft,info["duration"])))
    if proc.returncode: raise RuntimeError("编码失败，请看 FFmpeg 错误")
    spec["movie_sha256"]=sha(dest)
    if not matches(spec):
        raise RuntimeError("渲染过程中工程有变，请另存重渲")
    (directory/"render.json").write_text(json.dumps(spec,ensure_ascii=False,indent=2),"utf-8")
    return spec


def inputs():
    # 输入包含自绘资产与子目录代码。已产出的视频目录以及缓存不计入。
    result={}
    def visit(folder):
        for p in sorted(folder.iterdir()):
            if p.name in ("__pycache__", ".git") or p.is_symlink() or p.is_junction():
                continue
            if p.is_dir():
                if (p/"movie.mp4").is_file() and (p/"render.json").is_file():continue
                visit(p)
            elif p.is_file() and p.suffix!=".pyc":
                result[p.relative_to(ROOT).as_posix()]=sha(p)
    visit(ROOT)
    return result


def matches(spec):
    # 外加分镜图、日志不改变旧稿。所有已使用的文件都必须原样存在。
    for name,digest in spec["inputs"].items():
        path=(ROOT/name).resolve()
        if not path.is_relative_to(ROOT) or not path.is_file() or sha(path)!=digest:return False
    return True


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    sub=ap.add_subparsers(required=True,dest="op")
    still=sub.add_parser("still")
    still.add_argument("time",type=float)
    still.add_argument("output",type=Path)
    video=sub.add_parser("render")
    video.add_argument("output",type=Path)
    video.add_argument("--start",type=float,default=0.)
    video.add_argument("--end",type=float)
    video.add_argument("--draft",action="store_true")
    sub.add_parser("check").add_argument("output",type=Path)
    args=ap.parse_args()
    info,cues,face=load()
    dest=args.output.resolve()
    if args.op=="still":
        if not 0<=args.time<info["duration"]:raise ValueError("静帧时间越界")
        img=Image.fromarray(page(cues,args.time,2400).pixels[:,:,2::-1]).resize((1920,1080),Image.Resampling.LANCZOS)
        with dest.open("xb") as f:img.save(f,format="PNG")
        return
    if args.op=="render":
        spec=render(dest,info,cues,args.start,args.end,args.draft)
    else:
        spec=read(dest/"render.json")
        if spec["movie_sha256"]!=sha(dest/"movie.mp4") or not matches(spec):
            raise ValueError("成片或工程与渲染记录不符，请保留旧版并重新渲染")
    report=review.verify(dest,info,spec,cues,face,page)
    print(dest)
    print(f"核验 {report['decoded']} 帧，{len(report['errors'])} 项错误，{len(report['warnings'])} 类提示。请复看分镜与原速成片。")
    if report["errors"]:
        print(*report["errors"][:12],sep="\n")
        sys.exit(2)


if __name__=="__main__":
    main()
