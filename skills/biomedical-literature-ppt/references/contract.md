# 数据契约与小工具（需要建账本或运行检查时才读）

技能目录以skill工具返回的绝对路径为准，命令中的 `<SKILL_DIR>` 必须展开，不能把安装目录当工作区。

## 工作区最小文件

项目目录推荐 `<workspace>/biomed-ppt/<paper-id>/`；不要跨论文混用。
- `project.json`：一份权威账本，结构见下。相对路径以此文件所在目录解析。
- `panel_evidence.csv`：一行一个**原始panel/无标签分区**，不是一个裁切操作一行。UTF-8，支持BOM。
- `report.md`：元信息、背景、框架、按原文顺序的大/小结果、逐图解释、方法protocol、讨论与缺口。按需交付Word；不为制作PPT强制重复生成大报告。
- `figures/whole/`、`figures/panels/`、`figures/raw_panels/`：源图、干净小图与未经磨白的裁切备份。
- `preview/`、`exports/`、`qa.json`：渲染、成品、验收记录。既有等价产物可映射，不强制搬家。

## project.json v1

```json
{
  "schema_version": 1,
  "paper": {"id": "paper-id", "title": "原文完整标题", "source": "paper.pdf"},
  "constraints": {"max_slides": 50, "result_fraction_min": 0.6},
  "figures": [
    {"id": "Fig1", "kind": "main", "page": 3,
     "whole_path": "figures/whole/Fig1.png", "panel_ids": ["Fig1a"]}
  ],
  "results": [
    {"id": "R1.1", "big_id": "R1", "big_title": "大结果的结论", "title": "小结果的结论",
     "source_ref": "PDF p3 Results第1节", "panel_ids": ["Fig1a"], "no_figure_reason": ""}
  ],
  "slides": [
    {"id": 1, "role": "cover", "title": "原文完整标题", "panel_ids": [], "takeaways": {}},
    {"id": 2, "role": "result", "title": "",
     "big_title": "大结果的结论", "small_title": "小结果的结论", "result_ids": ["R1.1"],
     "panel_ids": ["Fig1a"],
     "takeaways": {"Fig1a": "图a：比较健康与疾病……；测得……，支持……；边界是……"},
     "technique": "方法原理及本图如何得出结论", "source_ref": "Fig1a; PDF p3",
     "notes": "n、统计、讲述过渡及疑点，可放演讲备注"}
  ],
  "omitted_panels": {},
  "issues": []
}
```

角色只用 `cover/contents/background/framework/result/discussion/protocol/closing/reference`。所有result对象按原文顺序列出，不固定8个大结果或25个小结果。无图结果填空panel_ids并给no_figure_reason；不得编图。默认结果页应超过一半，推荐≥60%；有明确新要求时以constraints为准。

`omitted_panels` 是不放入**PPT**的panel及理由，如 `{"ED1B":"完整提取，作为备用证据，主讲已用Fig1b"}`；不是允许漏提取。全部figures和panels仍应完整建账。每个result都须由结果页覆盖。示意图的takeaway写“设计/流程/用途”，不硬说成验证结果。

## CSV必需字段

`panel_id,figure_id,label,source_page,caption_ref,image_path,result_ids,chart_type,axes_groups,n,statistics,finding,limitation,source_bbox,cleaning,qa_status`

- 多个result_ids用`;`分隔；空label仅用于无原始字母标签的分区，panel_id可用ED1_unit03，不能伪造原图A/B。
- source_page为PDF物理页（从1开始）；caption_ref可另指图注跨页。
- source_bbox用 `x0,y0,x1,y1`，相对source_page，单位写入cleaning或来源记录；不得使用屏幕缩放坐标而不换算。
- cleaning：none或清理区域、坐标、原因；记录原始裁切路径、DPI/源像素等。仅白底不代表没数据。
- n、statistics缺失时明确“当前已核查材料未说明”，不留空、不臆造。n须区分供者/动物/切片/视野/孔/独立实验。
- qa_status为 `pending/pass/needs_review`；pass只能在实际检查四边、标注、比例尺后填写。
- figure.kind 为main或extended；Supplementary若有单独授权可加supplementary。全部主图/ED大图与分区清单由人工对照原文先确认，程序不能推断未知遗漏。

## 运行（Python 3.10+，仅标准库）

```text
python "<SKILL_DIR>/scripts/ledger.py" init "<project-directory>"
python "<SKILL_DIR>/scripts/ledger.py" status "<project-directory>"
python "<SKILL_DIR>/scripts/ledger.py" check "<project-directory>" --stage plan
python "<SKILL_DIR>/scripts/ledger.py" check "<project-directory>" --stage final --pptx "<absolute-pptx>"
python "<SKILL_DIR>/scripts/ledger.py" seal "<project-directory>" --stage extract --inputs "paper.pdf" --artifacts "panel_evidence.csv" "figures"
python "<SKILL_DIR>/scripts/ledger.py" compare --baseline "baseline-usage.json" --current "current-usage.json"
```

seal相对路径以project目录为基准；同盘外部来源可用相对/绝对input，跨盘只读input在receipt保留绝对路径并标external_absolute:true。artifacts必须位于project内；receipt写project/.state。记录sha256和依赖receipt，仅实际完成验收后seal；seal不是学术/视觉自动认证。阶段DAG：extract和read独立；plan依赖两者，author依赖plan，qa依赖author。修改文件使本阶段或下游失效；未变化内容不重复读取。约束/指令/模型变化也要写入相应输入文件，不能只以PDF未变就复用旧计划。

compare的usage.json是 `{"input_tokens":123,"output_tokens":45,"cached_input_tokens":0}`，input_tokens包含缓存输入；缺少实测数不计算节省。比较同模型、同材料、同质量验收；不要把字符数、工具次数或缓存命中当真实token节省。目标约30%，不设强制阈值。

check只核对结构、文件、panel映射、页数和PPTX包/XML；无法判断生物学真伪或图片文字可读性，最终必须另有原文核对与渲染目检。init只创建不存在的文件，绝不覆盖已有工作。
