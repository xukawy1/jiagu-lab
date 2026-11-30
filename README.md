# 甲骨字形分析台 · Jiagu Lab

一个**本地可运行**的甲骨文分析程序：加载真实公开数据集，按字形构造、辞例搭配、金文构意、文献用字四层证据做检索与互证，为**未释读**甲骨文字生成候选排序与证据链。

**直接运行**：从 [Releases](https://github.com/xukawy1/jiagu-lab/releases) 下载 `JiaguLab.exe`（无需安装 Python），解压后双击即可。仓库里只含源码与约 22 MB 结构化数据；1.9 GB 的原始拓片图不进版本库，获取方式见[数据来源](#二数据来源)。

> 重要边界：本程序输出的是**证据支持度排序**，不是释读结论，置信度上限固定 0.78。真正的释读需要字形、卜辞辞例、金文、文献四重互证并经同行复核。程序的作用是把人工比对的范围从上千字压到几十字，并列出每个候选的反证。
>
> 方法论文档：[`docs/释读方法.md`](docs/释读方法.md)（含实测的层间区分力与反直觉结论，建议先读）。

---

## 一、GitHub 相关项目调研（2026-11-29 经 GitHub 官方 API 核实）

| 仓库 | 方向 | Stars | 链接 |
|---|---|---:|---|
| `guanhaisu/OBSD` | 扩散模型破译甲骨文，ACL 2024 最佳论文 | 232 | https://github.com/guanhaisu/OBSD |
| `Yuliang-Liu/Open-Oracle` | 甲骨文 AI 资源/论文/数据集总索引 | 117 | https://github.com/Yuliang-Liu/Open-Oracle |
| `Pengjie-W/HUST-OBC` | 含**已释读 + 未释读**两类的大规模字图数据集 | 100 | https://github.com/Pengjie-W/HUST-OBC |
| `Chinese-Traditional-Culture/JiaGuWen` | 甲骨文汉字对照库，JSON / SQLite | 68 | https://github.com/Chinese-Traditional-Culture/JiaGuWen |
| `RomanticGodVAN/character-Evolution-Dataset` | EVOBC 跨朝代字形演变数据 | 39 | https://github.com/RomanticGodVAN/character-Evolution-Dataset |
| `Yuliang-Liu/AlphaOracle` | 人类工作流启发的释读框架（The Innovation 2026） | 39 | https://github.com/Yuliang-Liu/AlphaOracle |
| `cuicaihao/Deep-Learning-for-Oracle-Bone-Script-Recognition` | PyTorch + Qt 识别 | 36 | https://github.com/cuicaihao/Deep-Learning-for-Oracle-Bone-Script-Recognition |
| `hutt94/Component-Level-OBI-Retrieval` | 部件级检索，ICMR'24 | 26 | https://github.com/hutt94/Component-Level-OBI-Retrieval |
| `zijianchen98/OBI-Bench` | 多模态大模型甲骨文任务评测，ICLR'25 | 24 | https://github.com/zijianchen98/OBI-Bench |
| `hutt94/Component-Level-OBI-Segmentation` | 部件级切分，AAAI'25 | 21 | https://github.com/hutt94/Component-Level-OBI-Segmentation |
| `OBI-Future/OBI-Survey` | 甲骨文信息处理综述 | 22 | https://github.com/OBI-Future/OBI-Survey |
| `OBI-Future/Oracle-P15K` | 长尾识别基准，ACM MM'25 | 11 | https://github.com/OBI-Future/Oracle-P15K |
| `lcs0215/OracleFusion` | 结构约束字形生成辅助破译，ICCV'25 | 9 | https://github.com/lcs0215/OracleFusion |
| `aylqs2025/oracle-bone-jgw-1203` | **1203 个参数化矢量字形**，含来源说明 | 2 | https://github.com/aylqs2025/oracle-bone-jgw-1203 |

结论：现有项目主要集中在**图像识别、检索、字形生成、评测集**；真正把「字形结构 + 历时演变 + 未释读样本 + 文献入口」串成一套可查询工作台的少。`AlphaOracle` 的思路（部件形态分析 → 语境检索 → 文献验证）最贴近需求，但依赖 API 与论文配套资源。本程序用可离线运行的本地数据实现了前半段。

## 二、已加载的真实数据

| 数据 | 规模 | 说明 | 许可 |
|---|---:|---|---|
| 参数化矢量字形 | 1,203 字形（已识别 1,201，未识别 2） | DDLJC 折线坐标、现代字、拼音、逐字来源与组合备注 | CC-BY 4.0（数据）/ MIT（代码） |
| HUST-OBC 未释读图像 | 本地抽取 1,237 张样本；原集 62,989 张 | 原始目录 `undeciphered`，来源标记 L / X / Y+H | 见原仓库 |
| HUST-OBC 已释读类别映射 | 1,781 个编号→现代字 | `ID_to_chinese.json` | 见原仓库 |
| EVOBC 跨朝代索引 | 13,714 字头，其中 13,712 个含字形期别统计 | OBC 甲骨文 / BI 金文 / SS 篆文 / SAC 春秋 / WSC 战国 / CS 隶书 | CC BY-NC-SA 4.0 |
| 甲骨文字图索引 | 1,602 条 | 汉字→图片文件名（图片本体未下载） | MIT |
| **OBIMD 释文与辞例** | 10,077 片甲骨 / **20,920 个有效句组 / 91,392 字例 / 1,723 个字头** | 逐字阅读顺序、位置框、主字映射；`SeatFont=1` 的残泐占位已跳过 | CC-BY 4.0 |
| **OBIMD 单字裁图** | 10,364 张 PNG（250×250 灰度） | 每个字例一张原形图，直接用于字形层比对 | CC-BY 4.0 |
| **JieZi 构意元数据** | **1,324 字**（甲骨 993 / 金文 930） | 结构、部件、造字本义、历时演变、义项 | CC BY-NC-ND 4.0 |
| **OBIMD 拓片原图** | **10,077 张全幅拓片**（约 560 MB） | 按 `RubbingName` 与释文对应；界面显示骨片全貌并框出待推演字位 | CC-BY 4.0 |
| **骨片层（本程序聚合）** | **2,950 片 / 3,797 句 / 37,966 字 / 4,504 个未识字位** | 整片释文、逐字坐标、事类标签，用于「先把整版读通」 | 由 OBIMD 派生 |
| **EVOBC 金文字形库** | **676 字 / 1,888 个金文字形** | 从 4.9 GB 原始包中按字节范围抽取的 BI（金文）单字图，归一化为 40×40 位图 | CC BY-NC-SA 4.0 |
| **传世文献** | 5,640 字 / 276,366 字 | 尚書、左傳、詩經、爾雅；用于用字搭配与训诂线索 | 公共领域文本 |
| 网站入口 | 殷契文渊、小学堂、国学大师、缀玉联珠、上海博物馆等 | 取自 Open-Oracle 索引 | — |

关于未释读规模：AlphaOracle 论文说明约 **4,500 个甲骨文字中约 3,000 个尚未释读**；HUST-OBC 的未释读图像目录实际含 62,989 张图（约 9,411 个类别）。本程序只抽取其中一小部分样本用于演示检索流程，完整数据需按原仓库说明自行下载。

> 注意区分：OBIMD 的「未识字」是数据集里**没有被映射到现代汉字编码**的字头（用私用区码位占位），不等于「学术界公认尚未释读」。两者高度相关但不是同一个集合。程序界面用 `□` 显示这类字位。

## 三、运行

### 方式一：Windows 可执行程序（无需安装 Python）

从 [Releases](https://github.com/xukawy1/jiagu-lab/releases) 下载 exe，与仓库中的 `data/`、`web/` 放到同一目录，保持下面这个结构后双击 `JiaguLab.exe`。程序自动挑一个空闲端口（默认 8771）并打开浏览器，控制台打印实际地址；关掉控制台窗口即退出。

```bat
dist\JiaguLab.exe                 :: 正常启动
dist\JiaguLab.exe --port 8790     :: 指定端口
dist\JiaguLab.exe --no-browser    :: 只启动服务，不自动打开浏览器
```

目录必须保持这个结构：

```
dist/
  JiaguLab.exe
  data/
    corpus.json  semantic.json  fragments.json  bronze/index.json
    raw/          拓片、摹本、单字图（约 1.9 GB）
  web/            index.html  app.js  style.css  favicon.png
```

1.9 GB 的 `data/raw` 不可能塞进 exe。构建脚本在本机用目录链接把它接到源码目录；拷到别的机器时要把 `data/raw` 一起复制过去。缺了它推演和文字检索照常工作，只是骨片原图面板会空。整个 `dist` 目录要放在**可写**位置（如 D 盘或用户目录），因为模型接口的 key 会写进 `data/llm_config.json`；放进 `C:\Program Files` 会导致保存失败。

重新构建（需要先装 PyInstaller）：

```bash
python tools/make_icon.py   # 重画图标，可选
python tools/build_exe.py   # 产出 dist/JiaguLab.exe
```

图标源文件是 `assets/jiagu-icon.svg`，ICO 含 16 / 24 / 32 / 48 / 64 / 128 / 256 七档；16／24／32 是单独绘制的粗笔画版本，不是大图缩小。

### 方式二：从源码运行

需要 Python 3.10+，仅用标准库（重建图标/打包时才需要 Pillow 与 PyInstaller）。

```bash
git clone https://github.com/xukawy1/jiagu-lab.git
cd jiagu-lab
python src/server.py                # 直接运行；默认 http://127.0.0.1:8771
```

仓库已带 `data/corpus.json`、`semantic.json`、`fragments.json`、`bronze/index.json`（约 22 MB），**开箱即可检索、推演与查看证据链**。骨片原图面板需要 `data/raw`（约 1.9 GB），不在版本库里，按来源分别获取：

```bash
python src/fetch_bronze.py --per-char 3            # EVOBC 金文单字图，按字节范围抽取（约 1,900 张）
python src/fetch_semantic_data.py --only jiezi     # JieZi 构意元数据（需联网）
python src/fetch_semantic_data.py --only classics  # 传世文献（尚书/左传/诗经/尔雅）
python src/fetch_hust_obc.py extract --samples-per-source 40   # HUST-OBC 未释读单字图（可选）
```

OBIMD 的释文、拓片与单字裁图来自 [OBIMD 数据集](https://github.com/obimd/obimd)，按其许可与说明自行下载后放入 `data/raw/obimd/`。拿到原始数据后重建索引：

```bash
python src/build_corpus.py          # 从 data/raw 重建 data/corpus.json
python src/build_semantic.py        # 重建辞例/骨片/事类/构意/文献层
python src/build_bronze.py          # 重建金文字形索引 data/bronze/index.json
```

浏览器打开 `http://127.0.0.1:8771`。服务只监听本机。

功能：
1. **字库检索**：按现代字、拼音、编号、来源备注搜索；按状态、封闭笔画数、独立部件数、对称度过滤。
2. **结构分析**：笔画密度、连通部件、左右/上下对称、封闭笔画、方向熵、曲率；给出六书启发式提示并明确标注不可作为释读依据。
3. **以形求字**：上传字形图片或选择未释读样本，二值化归一化为 40×40 位图，按轮廓 IoU + 结构特征距离在已释读字库中排序候选。
4. **释读推演**（核心）：两种入口，先给**推演过程**，再给候选排序与小幅证据曲线。
   - **未释读图像**：按字形点选 HUST-OBC 未识字图（网格直接画字形，不再只列文件名）+ 手工填左右邻字。
   - **辞例填空**：选 OBIMD 句组，程序自动取该字位的**真实裁图**作为字形层，并检索结构最相近的 40 条卜辞。
   - 结果区依次是：推演过程（锁定字位 → 看形 → 对辞例 → 同形套语 → 核对 → 对事类 → 加权 → 金文对照 → 排除 → 结论）、骨片原图（全幅拓片 + 字位框选 + 局部放大 + 整片释文）、推演结果（紧凑曲线 + 候选表，每个候选都写出**填入本句**后的整句）。
   - **候选由字形把关**：有真实裁图时，候选池只收形状匹配的字，或能逐字复现同形套语的字；辞例与事类只负责排序，不再往池子里塞与所选字形无关的高频字。字形分低于 0.42 又只有弱套语支撑的候选，总分打折。
   - **冲突不藏**：若榜首字形明显不合却靠 4 字以上套语上位，推演过程与结果区都会标出「辞例与字形冲突，必须核对原图」，不把这种情形伪装成正常结论。
5. **跨朝代字形**：EVOBC 索引显示该字头在甲骨文/金文/篆文/春秋/战国/隶书中的收录情况。
6. **数据来源**：列出全部真实来源、链接、许可和边界说明。

### 释读推演的算法规格

五个维度，权重按**实测区分力**分配（详见 [`docs/释读方法.md`](docs/释读方法.md)）：

| 维度 | 权重 | 实现 |
|---|---:|---|
| 辞例 | 0.38 | 三个尺度混成：左右邻/三元组共现的对数似然比（含支持度收缩）、同模板卜辞的槽位分布、同**事类**用字分布 |
| 字形 | 0.24 | 对 1,168 个矢量字形做对称 Chamfer 距离，池内相对归一 × 绝对质量门 |
| 金文 | 0.16 | **真实金文字形**（EVOBC BI）与目标位图的对称 Chamfer 相似度占 0.45，JieZi 结构/部件一致性与历时写法链占 0.55 |
| 文献 | 0.10 | 传世文献同邻字搭配的对数似然比（字频仅占 0.20，不主导） |
| 先验 | 0.12 | 卜辞语料频率，零出现单独惩罚 |

**事类层**（`src/scenario.py`）把每片甲骨归入祭祀 / 征伐 / 田猎 / 农业 / 天象 / 疾病生育 / 旬夕 / 往来 / 贡纳之一，权重按 IDF 折算——燎、祼、卯这类只在该场合出现的字，比王、卜这类到处都有的字更能说明问题。

**同形套语层**（`decipher.py` 内的跨槽位 n-gram 索引）是最强的一条证据，因为它**确定性**而非概率：把候选填进空位，再去 20,920 句里查跨过空位的 3/4/5 字组合是否逐字同形，命中即按长度给辞例层托底（3 字 0.70 / 4 字 0.80 / 5 字 0.90 / 整句 0.92）。若某个非首位的候选能复现 ≥4 字套语而榜首不能，程序不替人裁决——置信度封顶 0.60，并单列一步「冲突：分数与套语指向不同答案」。`H44:1` 就是这样从「朿」翻出「令」这条反证的。

输出**不是**释读结论，置信度上限固定 0.78，并标注哪几层真正起了排除作用。
实测：12 例抽样支持度中位数 0.52、最高 0.78、平均领先 3.1 分，只有 3 例进入「中等」——绝大多数空缺本来就判不了。

### 报告与自测

```bash
# 单案例可复现报告（Markdown + 曲线 SVG）
python src/report.py --sentence H39:0
python src/report.py --key U0007 --left 王 --right 方
# 批量抽样，看证据分布是否健康
python src/report.py --batch 12
# 字形层自测：已知字裁图检索命中率
python src/shapematch.py --benchmark 80
```

当前实测字形检索命中率：top-1 13.8%、top-5 21.2%、top-20 31.2%、top-50 43.8%，中位名次 89/1168。
结果写入 `data/shape_benchmark.json`，界面会显示该数字——字形层只能缩小范围，不能定字。

### 可选：接入大模型做反方评审

评审不是必需的。未配置时走本地确定性评审，不联网；评审提示词要求模型**专门找反证**、禁止编造、禁止宣称破译成功。

**在界面里配**（推荐）：释读推演 → 跑一次 → 大模型评审 → 模型接口设置。选服务商、填 key、点「测试连接」即可，不必手写 JSON。

**支持的厂商**（`src/providers.py`）。市场上的接口其实只有四种协议形态，其余都是换域名换模型名，所以这里是数据驱动的：加一家厂商加一条 dict，不动调用逻辑。

| 协议 | 覆盖 |
|---|---|
| OpenAI 兼容（23 家） | DeepSeek、阿里百炼·通义、Kimi、智谱 GLM、火山方舟·豆包、百度千帆·文心、腾讯混元、讯飞星火、MiniMax、阶跃星辰、商汤日日新、百川、零一万物、硅基流动、OpenAI、xAI Grok、Mistral、Groq、OpenRouter、Together、Ollama、LM Studio、vLLM/内网网关 |
| Anthropic Messages（1） | Claude（system 为顶层字段、max_tokens 必填，已单独适配） |
| Google Gemini（1） | Gemini（key 走查询参数、JSON 用 responseMimeType，已单独适配） |
| Azure OpenAI（1） | 部署名寻址、`api-key` 头 |
| Cohere v2（1） | 返回体结构不同，已单独适配 |

**也支持手写配置** `data/llm_config.json`（已加入 `.gitignore`）：

```json
{"provider": "deepseek", "model": "deepseek-chat",
 "api_key": "sk-...", "temperature": 0.2}
```

`provider` 可省略，程序从 `base_url` 反推；`base_url` 可省略，取该厂商默认地址。**key 也可以完全不入盘**——设好 `DEEPSEEK_API_KEY` / `OPENAI_API_KEY` 等厂商环境变量，或统一用 `JIAGU_LLM_API_KEY`，配置文件里留空即可。

几个实现上的取舍：

- **换厂商自动重置地址**。只改 provider 不改 base_url，就会拿上一家的域名发新家的模型名，报一个完全看不懂的 404。程序检测到换厂商且未同时给地址时，直接切到新厂商默认值。
- **按厂商分别记住 key 与模型**。配过三家之后切回来不用重填。
- **错误原文透传**。`HTTP 401` 这种提示没用，所以把厂商返回的 message 剥出来显示（`_extract_error` 吃 OpenAI / Anthropic / Gemini / Cohere 四种错误体）。
- **`response_format` 自动降级**。推理模型（deepseek-reasoner、o1/o3）拒收这个字段，400 时自动去掉重试一次；o 系列还会省略 `temperature`。
- **429/5xx 退避重试**，401/400 不重试（重试也没用）。
- **服务只绑 `127.0.0.1`**，写 key 的接口不会暴露到局域网。
- **走系统代理**。用的是标准库 `urllib`，因此自动读 `HTTPS_PROXY` / `HTTP_PROXY`，国内直连不通的厂商不用改代码。

## 四、目录

```
jiagu-lab/
├── src/
│   ├── glyph.py              字形解析、特征、栅格化、SVG
│   ├── charimg.py            极简 PNG 解码 + 裁图归一化为 40×40 位图（纯标准库）
│   ├── shapematch.py         对称 Chamfer 字形检索 + 已知字命中率自测
│   ├── corpus.py             检索与候选比对 API
│   ├── decipher.py           五维证据融合、推演过程与候选排序（核心）
│   ├── scenario.py           事类（生活情景）词表与分类
│   ├── llm.py                可选大模型反方评审 + 本地确定性兜底 + 配置读写
│   ├── providers.py          27 家厂商登记表 + 四种协议适配（OpenAI/Anthropic/Gemini/Azure）
│   ├── report.py             可复现案例报告生成（Markdown + 曲线 SVG）
│   ├── build_corpus.py       原始数据 → 统一语料
│   ├── build_semantic.py     OBIMD + JieZi + 文献 → 语义层 + 骨片层 + 事类
│   ├── build_bronze.py       EVOBC 金文 PNG → 40×40 位图索引
│   ├── fetch_semantic_data.py 抓取 JieZi 构意与传世文献（断点续传）
│   ├── fetch_bronze.py       用 HTTP Range 从 4.9GB 压缩包精确抽取金文图
│   ├── fetch_hust_obc.py     用 HTTP Range 从 608MB 压缩包精确抽取所需文件
│   └── server.py             本地 HTTP 服务（纯标准库）
├── web/                      前端（原生 HTML/CSS/JS）
├── docs/
│   ├── 释读方法.md            方法论与实测结论（建议先读）
│   ├── case-*.md             可复现案例报告（脚本生成）
│   └── survey.md             批量抽样概览
├── data/raw/                 已下载的原始公开数据
│   ├── obimd/                释文与位置框 data.json
│   ├── obimd/rubbing/        10,077 张全幅拓片
│   ├── obimd_chars/          单字裁图 img/*.png + index.json
│   ├── evo_bronze/           金文单字图（从 EVOBC 4.9GB 包中按需抽取）
│   ├── jiezi/                甲骨/金文构意 JSON
│   └── classics/             尚書 左傳 詩經 爾雅 纯文本
├── data/corpus.json          统一字形语料（程序生成）
├── data/semantic.json        语义证据层（程序生成）
├── data/fragments.json       骨片层：整片释文 + 字位坐标 + 事类（程序生成）
├── data/bronze/index.json    金文字形位图索引（程序生成）
└── data/llm_config.json      可选大模型配置（需自行创建）
```

## 五、可以继续做的

- **扩大金文覆盖**：目前 676 字（1,723 字头的 39%），加大 `--per-char` 或补抓 `EVOBC-list.json` 之外的写法，是提升金文层区分力最直接的办法
- **跨片缀合**：现在一片的残缺只能在片内推理，没有「这块和那块能拼起来」的数据，补上后残辞可以接成完辞
- 用 OBIMD 的 `Position` 框回原拓做人工核对，把自动切分的噪声裁图剔除
- 引入部件级切分（参考 `Component-Level-OBI-Segmentation`）后做偏旁级比对
- 把「结构最相近卜辞」的检索从词袋升级为句法模板（干支卜／貞人貞／…），辞例层还有空间
- 接入殷契文渊 / 小学堂的在线字形接口，补全未识字摹本
- **用真实 key 跑一轮评审**：协议层已用模拟端点逐条验证过（四种协议、JSON 解析、错误透传），但各家模型对这套提示词的实际服从度还没比过——尤其看哪家会老老实实说「证据不足」而不是硬给答案
