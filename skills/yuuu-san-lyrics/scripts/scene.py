"""为本曲编写分镜。时间 t 为片内秒，中心 (960,540)，坐标系 1920×1080。"""
from ink import ease, paint, s


def draw(p, t):
    # 用 p.word 引用 score.json 里的当次演唱 ID。可直接用 p.cv 画原创路径。
    raise NotImplementedError("请先按本曲安排 scene.py 的 draw(p,t)，并填写 score.json")
