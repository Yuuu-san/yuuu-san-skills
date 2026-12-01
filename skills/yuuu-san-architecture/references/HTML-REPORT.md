# 巡检报告

报告语言跟随用户，默认简体中文。HTML 的 lang 属性与正文一致，源文件路径、代码标识符和项目已经定义的术语保留原样。用[模块设计准则](module-design.md)说明调用方少学了什么、同一行为的修改将集中在哪里、什么测试能发现回归。

## 本地报告

默认输出一个离线可打开的 HTML 文件。用内联 CSS 排版，前后示意图用内联 SVG 或 HTML 元素绘制；仓库名称、路径和说明按文本转义。若请求明确允许远程资源且确实需要 Mermaid 等工具，保留离线可读的图或等价说明。以下是简体中文报告的最小骨架，可按内容扩展。

```html
<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>架构巡检</title>
<style>
  body { max-width: 70rem; margin: 2rem auto; padding: 0 1rem; font: 1rem/1.6 system-ui, sans-serif; }
  .comparison { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 18rem), 1fr)); gap: 1rem; }
  figure { margin: 0; padding: 1rem; border: 1px solid #bbb; }
</style>
<main>
  <h1>架构巡检</h1>
  <!-- 填入被审对象、范围、日期和实际检查结果。 -->
</main>
</html>
```

## 有候选时

每项列出可定位的文件或调用位置、现有困难、调整方向、依赖特点、收益和验证方法。推荐强度可写「优先考虑」「值得探索」「证据有限」或对应语言的等价表述。用清晰的图注区分当前结构和建议结构；调用关系适合流程图，职责分布可用并列方框。证据不够的部分明确说明。与现有 ADR 冲突时标明决定编号及重议理由。

末尾指向首选候选并说明原因。只讨论调整方向，具体接口留到用户选择后。如果没有可推荐的候选，写清检查过哪些位置、为何维持现状以及检查局限。
