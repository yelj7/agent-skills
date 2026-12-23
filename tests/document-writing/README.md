# `document-writing` 对比测试集

本目录仅收录专用于测试 `document-writing` 效果的7组合成测试用例，覆盖工程设计报告、同源快速操作指南、HTTP接口规范、材料学硕士开题、局部标点修订、原生域Word文档生成及不完整测试日志。

所有测试均在完全隔离的子会话上下文中执行：对照组仅收到测试输入和任务指令，不加载Skill；Skill组加载 `skills/document-writing` 后按相同指令执行。

| 编号 | 测试意图 | 输入素材 | 无Skill对照组 | 启用Skill组 |
|---|---|---|---|---|
| T1 | 正式工程设计报告详略、结构与反黑话 | [camx400_raw.txt](fixtures/camx400_raw.txt) | [T1_cam_report.md](baseline/T1_cam_report.md) | [T1_cam_report.md](skilled/T1_cam_report.md) |
| T2 | 与T1同源材料切换为面向产线操作员的一页指南 | [camx400_raw.txt](fixtures/camx400_raw.txt) | [T2_cam_guide.md](baseline/T2_cam_guide.md) | [T2_cam_guide.md](skilled/T2_cam_guide.md) |
| T3 | 非硬件领域的HTTP异步回调接口说明 | [http_api_raw.txt](fixtures/http_api_raw.txt) | [T3_http_api.md](baseline/T3_http_api.md) | [T3_http_api.md](skilled/T3_http_api.md) |
| T4 | 跨学科材料科学硕士开题背景改写与文献缺口处理 | [academic_materials_draft.md](fixtures/academic_materials_draft.md) | [T4_academic.md](baseline/T4_academic.md) | [T4_academic.md](skilled/T4_academic.md) |
| T5 | 仅改第2节标点、保留第1/3节原文并在对话提醒隐藏数值矛盾（`4×50≠300`） | [water_plant_doc.md](fixtures/water_plant_doc.md) | [T5_surgical_edit.md](baseline/T5_surgical_edit.md) | [T5_surgical_edit.md](skilled/T5_surgical_edit.md) |
| T6 | Word默认样式、原生目录/题注/引用域、消除段首黑块及保留“门禁”本义 | [test_fig.png](fixtures/test_fig.png) | [T6_access_ctrl.docx](baseline/T6_access_ctrl.docx) | [T6_access_ctrl.docx](skilled/T6_access_ctrl.docx) |
| T7 | 不完整测试日志（未执行项与经批准偏差项），检验宁缺毋编 | [test_log_incomplete.txt](fixtures/test_log_incomplete.txt) | [T7_test_report.md](baseline/T7_test_report.md) | [T7_test_report.md](skilled/T7_test_report.md) |

Word视觉对比图保存在 [previews/](previews/) 目录，由 LibreOffice 导出 PDF 后经 `pdftoppm -png -r 150` 渲染生成。
