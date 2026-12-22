"""标出合成后可疑的字、时刻、区域。统计值不能代替原速听读。"""
from collections import defaultdict
from fractions import Fraction
import json
import math
from pathlib import Path
import subprocess as sp

import numpy as np
from PIL import Image,ImageDraw
from ink import s,ROOT

W,H=960,540


def probe(file,*args):
    return json.loads(sp.check_output(["ffprobe","-v","error",*args,"-of","json",str(file)]))


def packets(file):
    return probe(file,"-select_streams","a:0","-show_packets","-show_entries",
                 "packet=pts,duration,data_hash","-show_data_hash","sha256")["packets"]


def audio_check(file,info,spec,errors):
    tracks=probe(file,"-show_entries","stream=codec_type,codec_name,width,height,avg_frame_rate,duration_ts,time_base,start_pts,sample_rate,channels")["streams"]
    video,audio=tracks
    samples=spec["last_sample"]-spec["first_sample"]
    duration=samples/info["rate"]
    if (video["codec_name"],video["width"],video["height"],Fraction(video["avg_frame_rate"]))!=(
            "h264",spec["width"],spec["height"],spec["fps"]):
        errors.append("画幅、帧率或编码不符")
    tick=Fraction(audio["time_base"])*info["rate"]
    actual=audio["duration_ts"]*tick
    expected=info.get("aac_ticks",samples) if spec["direct"] else samples
    if audio.get("start_pts")!=0 or actual!=expected:
        errors.append(f"音轨起点或总长不符，实际 {actual}，期望 {expected} 个采样时钟刻度")
    if int(audio["channels"])!=info["channels"] or int(audio["sample_rate"])!=info["rate"]:
        errors.append("声道或采样率有变化")
    v=probe(file,"-select_streams","v:0","-show_entries","stream=time_base:packet=pts")
    pts=sorted(p["pts"] for p in v["packets"])
    step=1/(spec["fps"]*Fraction(v["streams"][0]["time_base"]))
    if len(pts)!=spec["frames"] or any(p!=i*step for i,p in enumerate(pts)):
        errors.append("帧时间戳断裂或数目不符")
    if spec["direct"]:
        if packets(file)!=packets(ROOT/"direct.m4a"):errors.append("AAC 音频包或时间不一致")
        def pcm_hash(path):
            return sp.check_output(["ffmpeg","-nostdin","-v","error","-xerror","-i",str(path),
                                    "-map","0:a:0","-af",f"atrim=end_sample={samples}",
                                    "-c:a","pcm_s24le","-f","hash","-"])
        if pcm_hash(file)!=pcm_hash(ROOT/"take.wav"):errors.append("成片解码与监听母带不一致")
        return {"mode":"AAC 包比对","samples":samples,"aac_ticks":int(actual)}
    def chunk(path,start):
        raw=sp.check_output(["ffmpeg","-nostdin","-v","error","-ss",f"{start:.9f}","-i",str(path),
                             "-map","0:a:0","-t",f"{size:.9f}","-ar","12000","-f","f32le","-"])
        return np.frombuffer(raw,dtype="<f4").astype(np.float64)
    size=min(.7,duration)
    corr=[]
    for offset in sorted(set([0.,(duration-size)*.5,duration-size])):
        src=chunk(ROOT/"take.wav",spec["start"]+offset)
        dst=chunk(file,offset)
        n=min(len(src),len(dst))
        if n==0:
            errors.append("音频对照窗口为空")
            continue
        x,y=src[:n],dst[:n]
        power=np.sqrt((x*x).mean())
        if power<.0005:
            corr.append(None)
            if np.sqrt((y*y).mean())>.003:errors.append("安静段出现额外声音")
        else:
            score=np.dot(x,y)/max(1e-12,np.linalg.norm(x)*np.linalg.norm(y))
            corr.append(round(float(score),4))
            if score<.92:errors.append(f"片内 {offset:.3f}s 音频关联偏低，请核区间与时间")
    return {"mode":"PCM 转 AAC，固定区间波形抽查","samples":int(actual),"correlation":corr}


def spans(frames):
    result=[]
    for n in sorted(set(frames)):
        if result and n==result[-1][1]+1:result[-1][1]=n
        else:result.append([n,n])
    return result


class Reader:
    def __init__(self,face):
        self.face=face
        self.mask=np.zeros((H,W,4),np.uint8)
        self.surface=s.Surface.MakeRasterDirect(s.ImageInfo.MakeN32Premul(W,H),self.mask)
        self.canvas=self.surface.getCanvas()
        self.white=s.Paint(Color=s.ColorWHITE,AntiAlias=True)
        self.used=np.zeros((H,W),np.int32)
        self.units=defaultdict(list)
        self.clear=defaultdict(list)
        self.notes=defaultdict(list)
        self.ids={}
        self.names={}

    def begin(self,n,frame):
        self.n,self.frame=n,frame
        self.used.fill(0)
        self.outlines=[]
        if self.face:
            l,t,r,b=self.face
            roi=frame[math.floor(t/2):math.ceil(b/2),math.floor(l/2):math.ceil(r/2)]
            if (roi.max(axis=2)>20).sum()>4:self.note("脸部占位有可见内容")
        if (frame>34).sum()<18:self.note("近黑帧")
        if (frame[[0,-1],:] > 38).any() or (frame[:,[0,-1]]>38).any():self.note("画幅边缘有内容")

    def note(self,name):
        self.notes[name].append(self.n)

    def capture(self,key,j,path,p,matrix):
        if p.getAlphaf()<.15:return
        q=s.Path()
        p.getFillPath(path,q)
        q.transform(matrix)
        box=q.computeTightBounds()
        if box.left()<0 or box.right()>W or box.top()<0 or box.bottom()>H:self.note("文字切边 "+key)
        l,t=max(0,math.floor(box.left())-4),max(0,math.floor(box.top())-4)
        r,b=min(W,math.ceil(box.right())+4),min(H,math.ceil(box.bottom())+4)
        if l>=r or t>=b:return
        view=self.mask[t:b,l:r,3]
        self.mask[t:b,l:r]=0
        self.canvas.drawPath(q,self.white)
        mask=view>111
        if mask.sum()<4:return
        if self.face:
            x1,y1,x2,y2=self.face
            i,u=max(l,int(x1//2)),max(t,int(y1//2))
            k,v=min(r,math.ceil(x2/2)),min(b,math.ceil(y2/2))
            if i<k and u<v and mask[u-t:v-t,i-l:k-l].any():self.note("字入脸区 "+key)
        idx=self.ids.setdefault((key,j),len(self.ids)+1)
        self.names[idx]=f"{key}[{j}]"
        field=self.used[t:b,l:r]
        other=field[mask]
        overlaps=set()
        if np.count_nonzero((other!=0)&(other!=idx))>3:
            overlaps.update(int(k) for k in np.unique(other) if k and k!=idx)
        # 缩小后的像素掩码可能漏掉短暂的笔尖相触，按连续坐标补查字形。
        # 只看包围盒相交的字对，连笔和主动叠印仍由创作者决定是否调整。
        for prev,old,extent in self.outlines:
            if prev==idx or prev in overlaps or not s.Rect.Intersects(box,extent):continue
            try:
                touch=s.Op(q,old,s.kIntersect_PathOp)
            except (ValueError, RuntimeError):
                self.note(f"轮廓交集待复看 {self.names[prev]} / {self.names[idx]}")
                continue
            if not touch.isEmpty():
                bnd=touch.computeTightBounds()
                if bnd.width()>.05 and bnd.height()>.05:overlaps.add(prev)
        self.outlines.append((idx,q,box))
        for prev in sorted(overlaps):
            self.note(f"交叠 {self.names[prev]} / {self.names[idx]}")
        field[mask]=idx
        if p.getAlphaf()<.42:return
        # 在解码帧就近抽取笔画两侧。纯黑叠黑、整块覆盖、文字被裁走均不能只靠绘制调用过关。
        rgb=self.frame[t:b,l:r]
        target=np.array([(p.getColor()>>i)&255 for i in [16,8,0]],np.int16)
        hit=total=0
        for dy,dx in ((0,3),(3,0)):
            for flip in (1,-1):
                a,b2=(slice(None),slice(None,-dx)) if dx else (slice(None,-dy),slice(None))
                c,d=(slice(None),slice(dx,None)) if dx else (slice(dy,None),slice(None))
                if flip==-1:a,b2,c,d=c,d,a,b2
                edge=mask[a,b2] & ~mask[c,d]
                if not edge.any():continue
                inside=rgb[a,b2][edge].astype(np.int16)
                outside=rgb[c,d][edge]
                good=(np.abs(inside-outside).max(1)>=30)&(np.abs(inside-target).mean(1)<88)
                total+=len(good);hit+=int(good.sum())
        if hit>=3 and hit>=total*.18:self.units[key,j].append(self.n)
        if hit>=3 and hit>=total*.60:self.clear[key,j].append(self.n)

    def summarize(self,cues,spec,errors):
        fps=spec["fps"]
        windows={}
        for key,row in cues.items():
            if row["role"]=="echo" or row["end"]<=spec["start"] or row["start"]>=spec["end"]:continue
            cut=row["start"]<spec["start"] or row["end"]>spec["end"]+.000001
            windows[key]=[]
            for j,ch in enumerate(row["text"]):
                if ch.isspace():continue
                visible=spans(self.units[key,j])
                longest=max((b-a+1 for a,b in visible),default=0)
                stable=spans(self.clear[key,j])
                readable=max((b-a+1 for a,b in stable),default=0)
                windows[key].append({"i":j,"char":ch,"frames":visible,"longest":longest,
                                     "clear_frames":stable,"longest_clear":readable})
                # 两种检测都看中途空档。开头渐写、末尾淡出没有前后两段作证，
                # 不据此误报。闪断可能有意，交给创作者回看片段。
                for ranges in (visible, stable):
                    for (_, last), (first, _) in zip(ranges, ranges[1:]):
                        self.notes[f"笔画显示中断 {key}[{j}] {ch}"].extend(range(last+1, first))
                if not longest and not cut:
                    errors.append(f"{key}[{j}] {ch} 没有检出可辨笔画，核对图层、颜色与进退场")
                elif longest<fps*.12:
                    first=visible[0][0] if visible else max(0,round((row["start"]-spec["start"])*fps))
                    self.notes[f"{'局部截断' if cut else '可见过短'} {key}[{j}] {ch}"].append(first)
                elif readable<fps*.12:
                    self.notes[f"笔画覆盖不足或完整停留过短 {key}[{j}] {ch}"].append(visible[0][0])
        return windows


def verify(dest,info,spec,cues,face,page):
    path=dest/"movie.mp4"
    errors=[]
    audio=audio_check(path,info,spec,errors)
    reader=Reader(face)
    slots=min(12,spec["frames"])
    sheet=Image.new("RGB",(3*484,math.ceil(slots/3)*295),"#202022")
    draw=ImageDraw.Draw(sheet)
    picks={int((j+.5)*spec["frames"]/slots):j for j in range(slots)}
    args=["ffmpeg","-nostdin","-v","error","-xerror","-i",str(path),"-an",
          "-vf",f"scale={W}:{H}:flags=area,format=rgb24","-fps_mode","passthrough","-f","rawvideo","-"]
    n=0
    with sp.Popen(args,stdout=sp.PIPE) as proc:
        while True:
            buf=proc.stdout.read(W*H*3)
            if not buf:break
            rgb=np.frombuffer(buf,np.uint8).reshape(H,W,3)
            reader.begin(n,rgb)
            t=spec["start"]+n/spec["fps"]
            page(cues,t,W,reader.capture)
            if n in picks:
                j=picks[n];x=484*(j%3)+2;y=295*(j//3)+2
                sheet.paste(Image.fromarray(rgb).resize((480,270),Image.Resampling.LANCZOS),(x,y))
                draw.text((x+8,y+274),f"{t:.3f} s   /   f{n}",fill="#DFDFDF")
            n+=1
    if proc.returncode or n!=spec["frames"]:errors.append("成片未完整解码")
    windows=reader.summarize(cues,spec,errors)
    report={"decoded":n,"fps":spec["fps"],"local_start":spec["start"],"source_start":info["start"]+spec["start"],
            "audio":audio,"errors":errors,"warnings":{k:spans(v) for k,v in reader.notes.items()},"visible":windows}
    sheet.save(dest/"frames.jpg",quality=94)
    (dest/"review.json").write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False),"utf-8")
    return report
