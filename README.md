# Biomedical-Literature-PPT

把“论文提图 → 精读 → 证据索引 → 原序结果链 → 文献汇报PPT → 学术与视觉QA”做成可复用的DeepSeek Harness技能。适用于任意生物医学论文；本仓库不包含论文PDF、图片或原始数据。

## 名称与适用范围

- 显示名称：**Biomedical-Literature-PPT**。
- 调用ID：`biomedical-literature-ppt`（DSH技能ID要求小写连字符，显示名称保留用户指定拼写）。
- npm插件包名：`dsh-biomedical-literature-ppt`。
- 适用：生物医学论文组会、Journal Club、文献阅读PPT；也支持服务于汇报的提图、报告、逐panel读图、实验protocol和既有幻灯片修改。
- 默认：中文自然表达、白底16:9、≤50页、结果为多数，逐页大/小结果双标题，1–6张匹配小图，逐图解释发现及关键技术。新用户约束可覆盖默认，不覆盖学术/保真底线。
- 不强迫每次从零：只有提图就做提图，只有改标题就修页；已核对的材料在内容不变时复用。

## 插件开关

安装后在DeepSeek Harness的“设置 → 插件”里搜索 **Biomedical-Literature-PPT**（也可搜包名或小写ID），使用该插件的启用开关。

这是宿主的真实插件开关：启用时注册全局skill provider，关闭时由Cordis生命周期卸载provider；不是一份只有提示效果的JSON开关。无需改DSH源程序、无自建服务、无额外前端。

“全局”指**当前DSH配置档/profile**下、具有skill工具的所有工作区和对话；不会只在这篇论文的工作区生效。其他profile需分别安装/启用。关闭不删除已做文档，也无法抹掉旧对话已经载入的文字；需要干净验证时新开对话。技能发现/触发仍由宿主和模型执行，不承诺覆盖禁用skill工具的特殊预设。

安装为独立tarball副本，不依赖此源码工作区持续存在。不要另复制一份到默认skills目录，否则关闭插件后仍可能发现同名副本，造成“假关闭”。

## 使用示例

直接说：

> 用Biomedical-Literature-PPT帮我把这篇论文做成组会PPT，白底，45页内。

或明确调用：

> 请先加载skill `biomedical-literature-ppt`，复用已有裁切图和报告继续做PPT；每张图讲清楚结果。

只修改局部：

> 按这套技能检查现有文献PPT：标题不要压竖条，读图要点逐图对应，保留原始数据。

启用时技能的短描述供模型识别任务，正文与细则按需加载；并不把整个流程全量注入每个无关对话。

## 什么被保留，什么被优化

**不能省**：原文依据、全部主图/ED完整提取、裁切四边和标注、原文顺序、每个小结果/小图可追溯、样本/P值核查、阴性和冲突、关键protocol及缺口、实际PPTX逐页视觉检查。

**节省冗余**：分阶段引用、一次转录/提取、一份权威证据表、内容哈希断点、局部修页、短工具摘要、少量互不重复的委派、先测量后排版。约30%是大概目标，**没有未经对照实测就宣称节省了30%**；也不为达标削弱质量。

正文重点是“图X比较了什么、实际看到什么、支持到哪一步”，而非仅列“流式/热图/qPCR”。人/鼠、RNA/蛋白、供者/孔、关联/因果、预测/实验分开。没有补充材料写“本次未取得”，不冒充作者没提供。原文异常剂量不得凭经验改成可执行SOP。

## 文件导航（无需全读）

- [技能入口](<skills/biomedical-literature-ppt/SKILL.md>)：短触发和共用硬规则。
- [提图细则](<skills/biomedical-literature-ppt/references/extract.md>)。
- [学术证据与protocol](<skills/biomedical-literature-ppt/references/evidence.md>)。
- [PPT设计与验收](<skills/biomedical-literature-ppt/references/slides.md>)。
- [数据契约和命令](<skills/biomedical-literature-ppt/references/contract.md>)。
- [token优化](<skills/biomedical-literature-ppt/references/economy.md>)。
- [状态与校验CLI](<skills/biomedical-literature-ppt/scripts/ledger.py>)、[合成数据自测](<skills/biomedical-literature-ppt/scripts/selftest.py>)。
- [人工QA空模板](<skills/biomedical-literature-ppt/templates/qa.json>)：默认未通过，实际检查后填写。

## 安装/迁移

本包针对已核查的DSH **0.2.2-rc.1 / Node≥24**；DSH内置的`@deepseek-ai/dsh-skill-filesystem`是运行时peer。没有npm安装/构建脚本，不复制ppt-master，也不替它解除确认门。

在目标DSH对话中：先让代理列出已装插件，再请求用`plugin_manager`的`install_bundle`安装此包的**绝对路径tarball**。批准宿主安装请求即可；若返回未应用/版本不支持，照nextStep处理，不忽略兼容性限制、不擅自豁免版本。不直接编辑profile配置或数据库。

源目录可用 `npm pack` 打成npm兼容tgz（顶层为package/，包含发布文件）；部署应安装tgz而不是link到源码目录。插件移除也用宿主插件管理器。

可选搭配当前安装的ppt-master或Office技能，加载时跟随它们自己的路由。读取论文不主动探查Zotero；只有用户明确要求才用Zotero连接。

## 工具与测试

Python3.10+标准库即可；没有网络请求、没有自动上传论文、没有执行任意外部命令。哈希用于内容完整性/失效判断，不用于任何密码分析。

展开技能目录后运行：

```text
python -B "<SKILL_DIR>/scripts/selftest.py" --workdir "."
python -B "<SKILL_DIR>/scripts/ledger.py" init "biomed-ppt/new-paper"
python -B "<SKILL_DIR>/scripts/ledger.py" check "biomed-ppt/new-paper" --stage plan
```

自测使用临时合成fixture，不代表已审查真实论文；未填写的空项目不应通过验收。Windows长路径下测试工作目录优先用短路径/工作区根，不用深层scripts目录。CLI各子命令见`--help`和数据契约。

最终检查需要实际PPTX、完整计划和人工qa记录；自动检查只核结构/文件/映射，不会证明结论正确、图清晰、或实验可复现。

## 环境要求

- DeepSeek Harness **0.2.2-rc.1**（`engines.dsh` 精确匹配；新版本需复核兼容性后更新）。
- Node.js ≥ 24；宿主提供 `@deepseek-ai/dsh-skill-filesystem`（声明为可选 peerDependency，本仓库不打包该依赖）。
- 运行账本校验脚本仅需 Python ≥ 3.10 标准库。
- 这是 DeepSeek Harness 的插件 bundle，不是独立 npm CLI；安装走 DSH 插件管理器。

## 从 GitHub 安装

```bash
git clone <你的仓库地址>
cd Biomedical-Literature-PPT
npm pack          # 生成 dsh-biomedical-literature-ppt-1.0.0.tgz
```

随后在 DeepSeek Harness 对话中让代理用 `plugin_manager` 的 `install_bundle` 安装该 tgz 的绝对路径；安装后在“设置 → 插件”中确认 **Biomedical-Literature-PPT** 已启用。也可以先下载 Releases 中打包好的 tgz。

## 许可证

本项目采用 [MIT License](LICENSE)。
