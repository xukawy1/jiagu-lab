# JiaguLab v1.0.0 · Windows 可执行程序

甲骨字形分析台的首个 Windows 发布版。无需安装 Python，解压后双击即可运行。

## 下载与运行

1. 下载下方附件 `JiaguLab.exe`。
2. 从仓库下载 `data/` 与 `web/` 两个目录，与 exe 放在同一层，保持结构：

   ```
   JiaguLab.exe
   data/
     corpus.json  semantic.json  fragments.json  bronze/index.json
   web/
     index.html  app.js  style.css  favicon.png
   ```

3. 双击 exe。程序自动挑空闲端口（默认 8771）并打开浏览器，控制台打印实际地址。关掉控制台窗口即退出。

也可以用 `git clone https://github.com/xukawy1/jiagu-lab.git` 拿到完整目录，再把本 Release 的 exe 放进 `dist/`，运行 `dist\JiaguLab.exe`。

## 这个版本包含

- 五层证据互证：字形、辞例、金文、文献、先验；事类标签与同形套语作为独立证据。
- 辞例填空与字形检索两种推演入口，逐步展示推演过程、候选排序与反证。
- 全幅甲骨拓片与摹本对照，逐字坐标框选、局部放大、整片释文。
- 27 家主流大模型的统一接口（OpenAI 兼容 / Anthropic / Gemini / Azure / Cohere），界面化配置、连通性自检、key 不回传前端。
- 本地确定性评审兜底，未配置模型接口也能离线运行。

## 边界

本程序输出的是**证据支持度排序，不是释读结论**，置信度上限固定 0.78。真正的释读需要字形、卜辞辞例、金文、文献四重互证并经同行复核。

## 已知限制

- `data/raw`（约 1.9 GB 的原始拓片、摹本与单字图）不在仓库也不在 Release 里。缺了它推演与文字检索照常工作，只是骨片原图面板会空。获取方式见 README 的「数据来源」与「从源码运行」章节。
- 金文层覆盖 676 字，约占语料 1,723 字头的 39%。
- 没有跨片缀合数据，单片残缺只能在片内推断。
- 模型接口只在本机做过四种协议的端到端验证（模拟服务），没有真实 key 对各家提示词服从度做横向比较。

## 校验

- SHA-256 见 Release 页面自动生成的 `.sha256` 校验文件（如提供）。
- MD5：`feaa898cfedca0272278024474487410`

---

完整文档与构建说明见 [README](https://github.com/xukawy1/jiagu-lab#readme)。
