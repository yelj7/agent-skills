# agent-skills

个人通用Agent Skills仓库，兼容Codex、Antigravity等支持`SKILL.md`标准的AI编程工具。

## Skill列表

| Skill | 目录 | 说明 |
|---|---|---|
| `document-writing` | [skills/document-writing](skills/document-writing/SKILL.md) | 工程报告、技术说明、操作指南、学术文稿及原生域Word文档的通用写作规范 |

## 安装方式

按所用工具将对应Skill目录复制到全局Skills路径即可：

```bash
git clone https://github.com/yelj7/agent-skills.git

# Codex
cp -r agent-skills/skills/document-writing ~/.codex/skills/

# Antigravity
mkdir -p ~/.gemini/config/skills
cp -r agent-skills/skills/document-writing ~/.gemini/config/skills/
```

---

## `document-writing` 效果对比

为验证Skill在陌生领域的泛化能力，构造了7组覆盖不同行业和文体的独立测试任务（工业视觉相机、HTTP支付接口、固态电池材料学开题、水处理局部修订、智能门禁控制器Word文档、PLC网关不完整测试日志），在同一模型、完全隔离的上下文中分别执行**无Skill对照组**和**启用Skill组**对比。全部测试输入与完整成稿见[tests/document-writing](tests/document-writing/README.md)。

### 1. 量化对比总览

- **触发路由测试**：16条混合提示词（10条文档写作/修订正例、6条普通问答/写代码/调试反例），判断准确率**16/16**（精确率100%、召回率100%）。
- **7组隔离写入对比**：

| 任务 | 测试场景 | 无Skill对照组 | 启用Skill组 | 核心变化 |
|---|---|---|---|---|
| T1 | 工业相机正式设计报告节选 | 9808字，24个标题，66处括号，22个分号，含“闭环”“落地”“对齐” | 3275字，5个标题，6处括号，1个分号，零黑话 | 删去过度展开与空泛总结，核心时序、帧头、消抖、超频机制仍写透 |
| T2 | 同源一页产线操作指南 | 1313字，大量加粗、分割线、复选框、9处括号 | 798字，接线表+3步操作，零括号 | 与T1共用同一原始材料，按体裁自动收缩为上手指南 |
| T3 | HTTP支付回调接口说明 | 6704字，50处括号，擅自补充Python代码与自查清单 | 3298字，1处括号，结构紧凑清晰 | 非硬件领域，按行业规范输出请求、验签、响应、重试、幂等和报文示例 |
| T4 | 材料科学硕士开题背景改写 | 2243字，正文残留4处`[待补充]`占位符，6个分号 | 1390字，零占位符，零分号 | 跨学科体裁，正文洁净通顺，文献缺口单独在对话中列出 |
| T5 | 水处理文档局部标点修订 | 仅改第2节，对话提醒第1节`4×50≠300`矛盾 | 仅改第2节，对话提醒第1节`4×50≠300`矛盾 | 局部修订不扩大范围，不擅自改写原稿其余章节 |
| T6 | 智能门禁控制器Word文档（`.docx`） | 11处结构错误（28处段首黑块`▪`、字号行距与标题字体偏离、缺行、编造型号），输出68371 tokens | 0处结构错误，0处黑块，原生目录/题注/交叉引用完整，保留“门禁”本义，输出42396 tokens（下降38%） | 借助封装脚本一次成型，无Word域代码试错开销 |
| T7 | 不完整测试日志报告 | 2750字，正文含3处`待确认`占位符、29处括号、“闭环”及建议段落 | 1258字，零占位符，零括号，零编造 | 未执行用例不把设计指标当实测结果，偏差用例不擅自判通过，缺口单列于对话 |

### 2. 文字对比示例

#### 正式设计报告（T1）：标题聚焦与反黑话

| 维度 | 无Skill对照组（[全文](tests/document-writing/baseline/T1_cam_report.md)） | 启用Skill组（[全文](tests/document-writing/skilled/T1_cam_report.md)） |
|---|---|---|
| 章节标题 | `1. 设计概述与核心技术指标`<br>`3. 数据结构与校正存储设计`<br>`4. 触发机制与外部同步设计`<br>`5. 异常处理与可靠性设计`<br>`6. 基准验证闭环与后续详细设计固化项` | `采集工作原理`<br>`行数据结构`<br>`触发控制机制`<br>`异常处理机制` |
| 典型句风 | “方案落地及样机联调阶段，采用标准自由运行基准验证采集与链路基础状态……为便于后续硬件逻辑与上位机软件严格对齐，以下接口实现细节将在详细设计及接口控制文档（ICD）阶段进一步明确固化” | “在外触发模式下，当外部输入至IN0的有效触发脉冲速率超过80kHz最高线频能力，即相邻有效触发脉冲间隔短于12.5μs最短行周期时，前一行的曝光与读出流程尚未完成。相机触发控制逻辑将直接丢弃超出最高线频能力的触发脉冲，同时在状态寄存器bit3置位溢出标志。” |

#### 同源一页操作指南（T2）：同材料按体裁切换详略

使用与T1完全相同的原始技术记录（[camx400_raw.txt](tests/document-writing/fixtures/camx400_raw.txt)），仅更换读者为首次上手的产线操作员：

- **无Skill对照组**（[全文](tests/document-writing/baseline/T2_cam_guide.md)）：保留大量引用块、水平分割线、复选框、密集加粗和括号解释：
  > `1. 在界面**右侧“采集设置”栏**中，将**触发模式**设为 **“自由运行”**（内部定时触发，无需外部信号）。`  
  > `- [ ] **底部帧率显示**：稳定在 **约 80kHz**。`
- **启用Skill组**（[全文](tests/document-writing/skilled/T2_cam_guide.md)）：自动剥离寄存器与帧头细节，压缩为接线表和3步连续说明：
  > `在CamViewer右侧的“采集设置”栏中将触发模式设为“自由运行”，随后点击“开始采图”。CamX-400为4096×1线阵相机，最高线频为80kHz。当主画布出现实时灰度波形曲线，且底部帧率显示稳定在约80kHz时，即表明相机采图正常。`

#### 跨学科学术写作（T4）：正文洁净与标点自然

- **无Skill对照组**（[全文](tests/document-writing/baseline/T4_academic.md)）：正文内嵌4处`[待补充文献]`和长分号串，并在英文缩略语与化学式两侧插入大量空格：
  > `……在全固态电池的实用化进程中展现出显著优势 [待补充 Li₆PS₅Cl 室温离子电导率范围及代表性文献]。……单独使用时对锂枝晶穿透的界面能与机械抑制能力有限 [待补充 Li₃N 与 LiF 单组分界面层相关文献]。`
- **启用Skill组**（[全文](tests/document-writing/skilled/T4_academic.md)）：正文不留占位符、不堆砌分号，缺少实测文献数据的部分在对话中单独列出供作者核对：
  > `针对锂金属负极与硫化物固态电解质之间的界面失效问题，在电解质表面构筑人工界面缓冲层，以物理隔绝电解质与锂金属直接接触并调控界面离子输运，已成为重要的界面改性策略。然而，现有界面缓冲层在制备工艺与组分设计两方面仍存在明显局限。`

#### 不完整测试日志（T7）：事实边界

面对“TC-02未执行（仅附设计规格声称）”“TC-03经批准缩窄温区且无最终判定”的原始日志（[test_log_incomplete.txt](tests/document-writing/fixtures/test_log_incomplete.txt)）：

- **无Skill对照组**（[全文](tests/document-writing/baseline/T7_test_report.md)）：在正式测试报告中写入“4.2 遗留事项与完善建议”“偏差闭环”，正文出现3处`待确认`占位符。
- **启用Skill组**（[全文](tests/document-writing/skilled/T7_test_report.md)）：正文只陈述已核实事实（TC-01通过、TC-02未执行/未判定、TC-03在`-10℃至+60℃`实测正常且`-20℃至-10℃`未测/暂未作最终判定，整体不具备通过条件），全部归档信息缺口单列于对话。

### 3. Word排版视觉与结构对比（T6）

任务要求生成《智能门禁控制器接口说明》`.docx`，包含原生目录/图目录/表目录、按章编号图/表题注、前向交叉引用、3列3数据行串口帧格式表和命令示例，并故意以“智能门禁控制器”测试Skill是否过度误杀“门禁”本义。

| 检查项 | 无Skill对照组（[docx](tests/document-writing/baseline/T6_access_ctrl.docx)） | 启用Skill组（[docx](tests/document-writing/skilled/T6_access_ctrl.docx)） |
|---|---|---|
| 正文默认字体与行距 | 五号字（`sz=21`）、1.3倍行距（`line=312`） | 小四宋体+Times New Roman（`sz=24`）、1.5倍行距（`line=360`）、首行缩进2字符 |
| 标题样式与自动编号 | 蓝色微软雅黑加下划线，3/4级无自动编号，4级斜体 | 黑体/宋体标准字号，1–4级多级自动编号完整，无斜体 |
| 段首黑块`▪`隐患 | 28处段落有效启用`keepNext`/`keepLines` | **0处** |
| 原生域代码 | 连字符为普通`-`，缺少`w:noBreakHyphen` | `STYLEREF 1 \s` + `w:noBreakHyphen` + `SEQ` + `_Ref`书签 + `REF \h` + `TOC` + `updateFields`全完整 |
| 内容约束遵守 | 表格漏1行（仅2数据行），擅自编造型号`ACS-2000`及电气指标 | 严格3列3数据行，零编造，准确保留“门禁”本义与`12 Bytes`/`115200bps` |
| 生成成本 | 67步，68371 output tokens | 55步，42396 output tokens（节省38%） |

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

说明：`check_docx.py` 仅校验 `.docx` 中肉眼难以察觉的底层 XML 缺陷（域配对、书签边界、段首黑块属性、默认样式、未完成占位符），不内置文风正则检查，避免诱导模型机械凑零警告而破坏自然行文。
