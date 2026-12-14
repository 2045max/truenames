# 参与贡献

欢迎提 PR。这个项目只放数据和有来源的事件，不放观点。

## 我们接受的 PR

1. **观察名单**：在 `config/watchlist.toml` 里加一个 `[[model]]`，写 Hugging Face 仓库 id 和 `origin`（发布机构所在国家的两位 ISO 代码，比如 CN、US、FR、KR）。新加的基座第一次快照只建立基线，不记录“新增”。
2. **事件**：在 `config/events.toml` 里加一个 `[[event]]`，写 `date`、`title`、`summary`、`status`、`sources`。
   - `status` 只能是 `confirmed`（事实）、`reported`（报道）、`rumor`（传言）。
   - 每条至少一个来源链接。`confirmed` 至少两个独立来源。
   - 摘要只写来源里说了什么，不加评价。
   - 可选 `title_en`、`summary_en`：英文页 /en/ 用它们，没有就显示中文。
3. **代码和页面**：只用 Python 3.12 标准库，不加依赖。改了行为请加测试。
4. **“名字与背景”页**：正文在 `content/about.html`（英文版在 `content/about.en.html`，没有这个文件时 /en/about.html 显示占位说明），直接改 HTML 片段即可，不用碰 Python。每个事实附一个能打开的来源链接，外链只用 `https://`。

提交前运行：

```sh
python -m unittest
python watch.py check
python watch.py build   # 生成 site/，打开 site/index.html 看看
```

## `data/` 只由机器人写

`data/` 下的文件由定时任务每 8 小时生成并提交。PR 里改了 `data/` 会被检查拦下。

## AI agent 写的 PR

欢迎。请在 PR 描述里写明是 agent 写的、用了什么工具。所有 PR 都由人审查后合并。

---

## Contributing (English)

PRs welcome. We accept:

- **Watchlist entries** in `config/watchlist.toml`: a Hugging Face repo `id` plus `origin` (2-letter ISO country code).
- **Events** in `config/events.toml`: `status` is `confirmed`, `reported` or `rumor`; every event needs at least one source URL, and `confirmed` needs at least two independent sources. Summaries state what the sources say, nothing more. Optional `title_en` / `summary_en` feed the English page at /en/, which falls back to the Chinese text.
- **Code / UI**: Python 3.12 stdlib only; add tests for behaviour changes.
- **About page** prose lives in `content/about.html` (English: `content/about.en.html`; until it exists /en/about.html shows a placeholder), a plain HTML fragment. Every fact needs a source link that loads; external links use `https://`.

Run `python -m unittest`, `python watch.py check` and `python watch.py build` before pushing.

`data/` is written only by the scheduled bot; PRs touching it fail CI.

Agent-authored PRs are welcome. Say so in the PR description. A human reviews and merges every PR.
