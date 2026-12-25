#!/usr/bin/env python3
"""The single report template used by both production and verification."""


def fmt(value):
    if value is None:
        return "NA"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (float, int)):
        return f"{value:.8g}"
    return str(value).replace("|", "\\|").replace("\n", " ")


def cell(value):
    return fmt(value)


def render_report(statistics):
    """Render only values present in statistics.json; no external result state."""
    s = statistics
    lines = [
        "# 统计证据报告",
        "",
        "> 本报告由 `evidence_report.render_report` 从 `statistics.json` 自动渲染。",
        "> 统计关联与组间差异不构成因果证据。NA 表示未估计，须结合对应 reason 解读。",
        "",
        "## 分析契约与来源",
        "",
        f"- 状态：`{s.get('status')}`；模式：`{s.get('mode')}`。",
        f"- 数据：`{s.get('source', {}).get('path')}`；表：`{s.get('source', {}).get('table') or 'NA'}`。",
        f"- 源文件 SHA256：`{s.get('source', {}).get('sha256')}`。",
        f"- 随机种子：`{s.get('seed')}`（仅用于散点横向抖动）。",
        "",
        "## 清洗台账",
        "",
    ]
    cleaning = s.get("cleaning", {})
    lines.extend([
        f"- 输入行数：**{fmt(cleaning.get('rows_in'))}**；输出行数：**{fmt(cleaning.get('rows_out'))}**。",
        f"- 缺失策略：`{cleaning.get('missing_policy')}`；IQR 策略：只标记，不因 IQR 删除。",
        f"- 完全重复行保留首次出现；分析列为 `{', '.join(cleaning.get('analysis_columns', []))}`。",
        "",
        "| 步骤 | rows_in | rows_out | affected_rows | 规则 |",
        "|---|---:|---:|---:|---|",
    ])
    for step in cleaning.get("steps", []):
        lines.append(
            f"| {cell(step.get('step'))} | {cell(step.get('rows_in'))} | {cell(step.get('rows_out'))} | "
            f"{cell(step.get('affected_rows'))} | {cell(step.get('rule'))} |"
        )
    imputations = cleaning.get("imputations", [])
    if imputations:
        lines.extend(["", "| 填补列 | 中位数 | 填补行数 | indicator |", "|---|---:|---:|---|"])
        for item in imputations:
            lines.append(
                f"| {cell(item.get('column'))} | {cell(item.get('median'))} | "
                f"{cell(item.get('affected_rows'))} | {cell(item.get('indicator'))} |"
            )
    lines.extend(["", "## 字段画像", "", "| 字段 | 类型 | 非缺失 | 缺失 | 唯一值 |", "|---|---|---:|---:|---:|"])
    for profile in s.get("field_profile", []):
        lines.append(
            f"| {cell(profile.get('column'))} | {cell(profile.get('dtype'))} | {cell(profile.get('non_missing'))} | "
            f"{cell(profile.get('missing'))} | {cell(profile.get('unique'))} |"
        )

    if s.get("mode") == "grouped":
        lines.extend(["", f"## 分组比较：{cell(s.get('group'))}", ""])
        lines.append("每个 feature 的 omnibus p 在 feature 家族内做 Holm 校正；两两 p 在该 feature 的全部组对内做 Holm 校正。")
        lines.extend(["", "### 区分度排序", "", "按各 feature 的 omnibus 描述效应量降序排列；不同路由的效应量定义随行列出，不把 p 值当作效应量。", "", "| rank | feature | method | effect | value | Holm p |", "|---:|---|---|---|---:|---:|"])
        for item in s.get("effect_size_ranking", []):
            lines.append(f"| {cell(item.get('rank'))} | {cell(item.get('feature'))} | {cell(item.get('method'))} | {cell(item.get('effect_name'))} | {cell(item.get('effect_value'))} | {cell(item.get('p_adjusted_holm'))} |")
        for result in s.get("grouped_results", []):
            lines.extend(["", f"### {cell(result.get('feature'))}", "", "#### 描述统计与前提", "", "| 组 | n | mean | sd | median | Shapiro W | Shapiro p | 正态性可用/通过 |", "|---|---:|---:|---:|---:|---:|---:|---|"])
            for group in result.get("groups", []):
                shapiro = group.get("shapiro", {})
                lines.append(
                    f"| {cell(group.get('label'))} | {cell(group.get('n'))} | {cell(group.get('mean'))} | "
                    f"{cell(group.get('sd'))} | {cell(group.get('median'))} | {cell(shapiro.get('statistic'))} | "
                    f"{cell(shapiro.get('p_value'))} | {cell(shapiro.get('normal'))} |"
                )
                if shapiro.get("reason"):
                    lines.append(f"\n组 `{cell(group.get('label'))}` 的 Shapiro 限制：{cell(shapiro.get('reason'))}。\n")
            levene = result.get("assumptions", {}).get("levene", {})
            lines.extend(["", f"Levene（center=median）：statistic={fmt(levene.get('statistic'))}，p={fmt(levene.get('p_value'))}，equal_variance={fmt(levene.get('equal_variance'))}，reason={cell(levene.get('reason'))}。", "", "#### Omnibus", ""])
            omni = result.get("omnibus", {})
            effect = omni.get("effect_size", {})
            lines.extend([
                f"- 方法：**{cell(omni.get('method'))}**。",
                f"- 路由理由：{cell(omni.get('reason'))}。",
                f"- statistic={fmt(omni.get('statistic'))}；p={fmt(omni.get('p_value'))}；Holm p={fmt(omni.get('p_adjusted_holm'))}。",
                f"- 效应量：{cell(effect.get('name'))}={fmt(effect.get('value'))}；{cell(effect.get('definition'))}。",
            ])
            if omni.get("reason_null"):
                lines.append(f"- 未估计原因：{cell(omni.get('reason_null'))}。")
            lines.extend(["", "#### 两两比较", "", "| 组 1 | 组 2 | 方法 | n1/n2 | statistic | p | Holm p | 效应量 | 数值 | 限制 |", "|---|---|---|---|---:|---:|---:|---|---:|---|"])
            for test in result.get("pairwise_tests", []):
                peffect = test.get("effect_size", {})
                lines.append(
                    f"| {cell(test.get('group1'))} | {cell(test.get('group2'))} | {cell(test.get('method'))} | "
                    f"{cell(test.get('n1'))}/{cell(test.get('n2'))} | {cell(test.get('statistic'))} | "
                    f"{cell(test.get('p_value'))} | {cell(test.get('p_adjusted_holm'))} | {cell(peffect.get('name'))} | "
                    f"{cell(peffect.get('value'))} | {cell(test.get('reason_null'))} |"
                )
            family = result.get("pairwise_family", {})
            lines.extend(["", f"两两校正族：`{cell(family.get('name'))}`；有效 p 数={fmt(family.get('m'))}。"])

    if s.get("mode") == "continuous":
        continuous = s.get("continuous_results", {})
        lines.extend(["", f"## 连续关联：目标 {cell(s.get('target'))}", "", "### 逐特征 Spearman", "", "| feature | n | rho | p | Holm p | 限制 |", "|---|---:|---:|---:|---:|---|"])
        for result in continuous.get("features", []):
            spear = result.get("spearman", {})
            lines.append(
                f"| {cell(result.get('feature'))} | {cell(spear.get('n'))} | {cell(spear.get('rho'))} | "
                f"{cell(spear.get('p_value'))} | {cell(spear.get('p_adjusted_holm'))} | {cell(spear.get('reason_null'))} |"
            )
        lines.extend(["", "Spearman p 的 Holm 校正族为本次全部分析 feature。", "", "### 标准化多元 OLS", ""])
        ols = continuous.get("ols", {})
        lines.extend([
            f"- 状态：`{cell(ols.get('status'))}`；限制：{cell(ols.get('reason_null'))}。",
            f"- n={fmt(ols.get('n'))}；参数数={fmt(ols.get('parameter_count'))}；df_resid={fmt(ols.get('df_resid'))}。",
            f"- R²={fmt(ols.get('r2'))}；adjusted R²={fmt(ols.get('adjusted_r2'))}。",
            "- 连续变量以样本标准差（ddof=1）标准化；beta 是标准化关联，不表示因果效应。",
            "",
            "| 项 | beta | se | t | p | CI low | CI high | VIF | VIF 限制 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---|",
        ])
        for coef in ols.get("coefficients", []):
            ci = coef.get("ci95", [None, None])
            lines.append(
                f"| {cell(coef.get('term'))} | {cell(coef.get('beta'))} | {cell(coef.get('se'))} | "
                f"{cell(coef.get('t'))} | {cell(coef.get('p_value'))} | {cell(ci[0] if len(ci) > 0 else None)} | "
                f"{cell(ci[1] if len(ci) > 1 else None)} | {cell(coef.get('vif'))} | {cell(coef.get('vif_reason'))} |"
            )
        residual = continuous.get("residual_diagnostics", {})
        shapiro = residual.get("shapiro", {})
        cook = residual.get("cook_distance", {})
        lines.extend([
            "",
            "### 残差与影响点",
            "",
            f"- 残差 Shapiro：W={fmt(shapiro.get('statistic'))}；p={fmt(shapiro.get('p_value'))}；reason={cell(shapiro.get('reason'))}。",
            f"- Cook distance：n={fmt(cook.get('n'))}；max={fmt(cook.get('max'))}；mean={fmt(cook.get('mean'))}；median={fmt(cook.get('median'))}；p95={fmt(cook.get('p95'))}。",
            f"- Cook distance > 4/n 的数量={fmt(cook.get('count_gt_4_over_n'))}；该阈值只作诊断提示，不自动删除。",
        ])

    lines.extend(["", "## 图形索引", "", "| 文件 | 类型 | feature | n | 聚合 | x 轴 | y 轴 |", "|---|---|---|---:|---|---|---|"])
    for figure in s.get("figures", []):
        lines.append(
            f"| {cell(figure.get('path'))} | {cell(figure.get('kind'))} | {cell(figure.get('feature'))} | "
            f"{cell(figure.get('n'))} | {cell(figure.get('aggregation'))} | {cell(figure.get('x_axis'))} | {cell(figure.get('y_axis'))} |"
        )
    lines.extend(["", "## 不确定性与边界", ""])
    uncertainty = s.get("uncertainty", [])
    if uncertainty:
        lines.extend(f"- {item}" for item in uncertainty)
    else:
        lines.append("- 未记录额外限制；仍不得将观察性关联解释为因果。")
    lines.extend([
        "",
        "## 复核入口",
        "",
        "`cleaning_log.json` 保存逐步行数，`outlier_flags.csv` 保存 IQR 标记，`figure_data/*.csv` 保存绘图数据，`figures_manifest.json` 保存哈希与轴/聚合元数据。使用 `scripts/verify_evidence.py` 重算并逐字节复核本报告。",
        "",
    ])
    return "\n".join(lines)
