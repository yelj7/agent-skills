# agent-skills

个人通用Agent Skills仓库，兼容Codex、Antigravity、Claude Code等支持`SKILL.md`标准的工具。

## Skill列表

| Skill | 目录 | 说明 |
|---|---|---|
| `document-writing` | [skills/document-writing](skills/document-writing/SKILL.md) | 工程报告、技术说明、操作指南、学术文稿及原生域Word文档的通用写作规范 |

## 直观效果

同一份原始硬件参数，要求面向评审专家撰写正式设计报告节选（[T1测试](tests/document-writing/fixtures/camx400_raw.txt)）：

- **无Skill对照组**（节选自 [T1_cam_report.md](tests/document-writing/baseline/T1_cam_report.md)）：
  > `## 6. 基准验证闭环与后续详细设计固化项`  
  > 方案落地及样机联调阶段，采用标准自由运行基准验证采集与链路基础状态……为便于后续硬件逻辑与上位机软件严格对齐，以下接口实现细节将在详细设计及接口控制文档（ICD）阶段进一步明确固化……
- **启用Skill后**（节选自 [T1_cam_report.md](tests/document-writing/skilled/T1_cam_report.md)）：
  > `## 触发异常处理`  
  > 在外触发模式下，若外部控制输出异常或产线超速导致IN0输入脉冲的瞬时频率超过80kHz，新到达的触发脉冲将落在上一行尚未结束的采集周期内。为防止正在执行的曝光或读出流程被打断而造成数据损坏，相机触发控制器采取保护性丢弃策略：凡超出最高行频能力的触发脉冲均被硬件直接丢弃，同时保证当前行的曝光、片上校正与行包输出完整执行……每当外触发输入脉冲因超出80kHz最高行频而被丢弃时，硬件立即在状态寄存器bit3置位溢出标志，记录此次触发过载事件。

主要变化：删去“闭环”“落地”“对齐”等黑话和未要求的套话章节，聚焦单一标题主题，保留完整技术机理与边界条件。

## 安装方式

使用 [skills](https://github.com/vercel-labs/skills) CLI 安装：

```bash
npx skills add yelj7/agent-skills -g
```

或手动复制到对应工具的全局Skills目录：

```bash
git clone https://github.com/yelj7/agent-skills.git

# Codex
cp -r agent-skills/skills/document-writing ~/.codex/skills/

# Antigravity
mkdir -p ~/.gemini/config/skills
cp -r agent-skills/skills/document-writing ~/.gemini/config/skills/
```

---

## `document-writing` 隔离对比测试

为验证跨领域泛化效果，构造了7组完全脱离单一项目的独立测试任务（工业视觉相机、HTTP支付接口、固态电池材料学开题、水处理局部修订、智能门禁控制器Word文档、PLC网关不完整测试日志），在独立新会话、无历史对话记忆的条件下分别运行**无Skill对照组**和**启用Skill组**。全部测试输入与完整成稿见 [tests/document-writing](tests/document-writing/README.md)。

> **测试范围说明**：以下结果均为单次隔离采样，T1–T5与T7的Skill组产物均使用当前仓库最终版无文风正则的 `SKILL.md` 实测生成；16项触发路由测试为离线二分类评估（10正例、6反例，准确率16/16）。

### 1. 量化对比总览

| 任务 | 测试场景 | 无Skill对照组 | 启用Skill组 | 核心变化 |
|---|---|---|---|---|
| T1 | 工业相机正式设计报告节选 | 9808字，24个标题，66处括号，22个分号，75处加粗，含“落地”“对齐”“闭环” | 3269字，5个标题，1处括号，2个分号，0处加粗，零黑话 | 删去过度展开与套话章节，核心时序、帧头、消抖、超频机制仍写透 |
| T2 | 同源一页产线操作指南 | 1313字，9个标题，9处括号，40处加粗，含引用块与复选框 | 733字，6个标题，1处括号，0处加粗 | 与T1共用同一原始材料，按操作员读者自动切换为精简上手步骤 |
| T3 | HTTP支付回调接口说明 | 6704字，23个标题，50处括号，29处加粗，附带未要求的Python代码与自查清单 | 2499字，13个标题，4处括号，0处加粗 | 非硬件领域，按接口文档惯例输出请求、验签、响应、幂等、重试与报文示例 |
| T4 | 材料科学硕士开题背景改写 | 2243字，6个分号，正文残留10处`[待补充...]`占位符 | 1618字，0个分号，1处括号，0处占位符 | 跨学科体裁，正文通顺洁净，需补测与引用的缺口单列于对话 |
| T5 | 水处理文档局部标点修订 | 仅改第2节，对话提醒第1节`4×50≠300`矛盾 | 仅改第2节，对话提醒第1节`4×50≠300`矛盾 | 严守局部修订边界，保留第1/3节原文一字未动 |
| T6 | 智能门禁控制器Word文档（`.docx`） | 28处段首黑块`▪`、表格漏行、编造型号、缺`w:noBreakHyphen`，输出68371 tokens | 0处结构错误，0处黑块，原生目录/题注/引用完整，保留“门禁”本义，输出42396 tokens（下降38%） | 借助封装脚本固化默认版式与原生域代码，大幅减少XML试错成本 |
| T7 | 不完整测试日志报告 | 2750字，29处括号，8个分号，35处加粗，含“闭环”与建议段 | 1339字，1处括号，0个分号，0处加粗，零黑话 | 未执行项不把规格指标当实测结论，偏差项不擅自判通过，缺口单列于对话 |

### 2. 分体裁文字对比

#### 同源材料按体裁切换详略（T2 vs T1）

使用与T1完全相同的原始技术记录（[camx400_raw.txt](tests/document-writing/fixtures/camx400_raw.txt)），面向首次上手的产线操作员撰写一页指南：

- **无Skill对照组**（[全文](tests/document-writing/baseline/T2_cam_guide.md)）：保留大量引用块、水平分割线、复选框、密集加粗和括号解释：
  > `1. 在界面**右侧“采集设置”栏**中，将**触发模式**设为 **“自由运行”**（内部定时触发，无需外部信号）。`  
  > `- [ ] **底部帧率显示**：稳定在 **约 80kHz**。`
- **启用Skill组**（[全文](tests/document-writing/skilled/T2_cam_guide.md)）：自动剥离帧头与寄存器细节，直奔接线、自检、连软件和采图确认：
  > `在右侧“采集设置”栏中将触发模式设为“自由运行”，再点击“开始采图”。主画布出现实时灰度波形曲线，且底部帧率显示稳定在约80kHz，即确认采图正常。`

#### 跨学科学术写作（T4）：正文洁净与标点自然

- **无Skill对照组**（[全文](tests/document-writing/baseline/T4_academic.md)）：正文内嵌大量`[待补充...]`占位符和分号串：
  > `……在全固态电池的实用化进程中展现出显著优势 [待补充 Li₆PS₅Cl 室温离子电导率范围及代表性文献]。……单独使用时对锂枝晶穿透的界面能与机械抑制能力有限 [待补充 Li₃N 与 LiF 单组分界面层相关文献]。`
- **启用Skill组**（[全文](tests/document-writing/skilled/T4_academic.md)）：正文无占位符、无分号堆砌，文献与实验数据缺口单独在对话中提示：
  > `在固态电解质与锂金属负极之间构筑人工界面缓冲层，是隔绝两者直接接触、抑制界面副反应与锂枝晶生长的有效途径。理想的界面缓冲层需同时满足化学稳定、电子绝缘、锂离子快速均匀传输以及具备一定力学阻隔能力等要求，但现有界面改性方案在组分设计与制备工艺两方面仍存在明显局限。`

#### 不完整测试日志（T7）：严守事实边界

面对“TC-02未执行（仅附设计规格声称）”“TC-03经批准缩窄温区且无最终判定”的原始日志（[test_log_incomplete.txt](tests/document-writing/fixtures/test_log_incomplete.txt)）：

- **无Skill对照组**（[全文](tests/document-writing/baseline/T7_test_report.md)）：在正式测试报告中写入“4.2 遗留事项与完善建议”“偏差闭环”，并堆叠29处括号和35处加粗。
- **启用Skill组**（[全文](tests/document-writing/skilled/T7_test_report.md)）：正文只陈述已核实事实与偏差边界（明确规格书指标不能替代实测结果、`-20℃至-10℃`未验证、现阶段不能得出整机全部通过结论），其余元信息缺口单列于对话。

### 3. Word排版与原生域对比（T6）

任务要求生成《智能门禁控制器接口说明》`.docx`，包含原生目录/图目录/表目录、按章编号图/表题注、前向交叉引用、3列3数据行串口帧格式表和命令示例，并故意以“智能门禁控制器”检验是否误杀“门禁”本义。

| 对比维度 | 无Skill对照组（[docx](tests/document-writing/baseline/T6_access_ctrl.docx)） | 启用Skill组（[docx](tests/document-writing/skilled/T6_access_ctrl.docx)） |
|---|---|---|
| 硬结构缺陷 | 28处段落启用`keepNext`/`keepLines`（视图出现段首黑块`▪`）；表格漏1行（仅2数据行）；擅自编造型号`ACS-2000`及电气指标；章号连字符用普通`-`而非`w:noBreakHyphen` | **0处错误**；0处段首黑块；严格3列3数据行；零编造；`STYLEREF 1 \s` + `w:noBreakHyphen` + `SEQ` + `_Ref`书签 + `REF \h` + `TOC` + `updateFields` 全完整 |
| 个人默认工程版式固化 | 未指定格式时自由发挥为五号微软雅黑、蓝色标题下划线、1.3倍行距、4级标题斜体 | 稳定输出小四宋体+Times New Roman、1.5倍行距、首行缩进2字符、黑体/宋体1–4级多级自动编号 |
| 语境防过拟合 | 保留“门禁”本义 | 准确保留“门禁”本义与 `12 Bytes`、`115200bps` |
| 生成开销 | 67步，68371 output tokens | 55步，42396 output tokens（节省38%） |

#### 渲染页面对比

<table>
  <tr>
    <th width="50%">无Skill对照组（正文第1–2章）</th>
    <th width="50%">启用Skill组（正文第1–2章）</th>
  </tr>
  <tr>
    <td><img src="tests/document-writing/previews/T6_baseline_p4.png" alt="T6 Baseline Chapter 1"></td>
    <td><img src="tests/document-writing/previews/T6_skilled_p2.png" alt="T6 Skilled Chapter 1"></td>
  </tr>
  <tr>
    <td><img src="tests/document-writing/previews/T6_baseline_p5.png" alt="T6 Baseline Chapter 2"></td>
    <td><img src="tests/document-writing/previews/T6_skilled_p3.png" alt="T6 Skilled Chapter 2"></td>
  </tr>
</table>

启用Skill组的自动目录页（含原生正文目录、图目录、表目录，无“右键更新域”残留）：

<img src="tests/document-writing/previews/T6_skilled_p1.png" alt="T6 Skilled TOC" width="48%">

---

## 目录结构

```text
agent-skills/
├── README.md
├── skills/
│   └── document-writing/
│       ├── SKILL.md                 # 核心写作规范
│       ├── agents/openai.yaml       # Agent元数据
│       ├── references/              # 分体裁、Word版式与图表参考（按需读取）
│       └── scripts/
│           ├── docx_helpers.py      # 原生Word样式与域代码构建库
│           └── check_docx.py        # 纯Word OOXML结构校验脚本（不做文风正则检查）
└── tests/
    └── document-writing/            # 专用于评估Skill效果的7组合成测试输入与对比产物
        ├── README.md
        ├── fixtures/
        ├── baseline/
        ├── skilled/
        └── previews/
```

设计取舍：`check_docx.py` 仅校验 `.docx` 中肉眼难以察觉的底层 XML 缺陷（域配对、书签边界、段首黑块属性、默认样式、未完成占位符），不内置文风正则检查，避免诱导模型机械凑零警告而破坏自然行文（实测去掉文风正则后，T1–T5与T7的输出token平均降低39%，行文质量保持稳定）。

## 参考致谢

中文基础表达清晰度与部分“去AI腔”句式细节参考了 [leter/zh-tech-writing](https://github.com/leter/zh-tech-writing) 及阮一峰[《中文技术文档的写作规范》](https://github.com/ruanyf/document-style-guide)，并按个人中文工程与学术文档习惯调整了中英数字空格、体裁范围和Word原生域排版规范。
