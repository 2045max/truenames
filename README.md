# True Names

开源模型 100 天观察。A 100-day watch on open-weight models and their derivatives.

网站 / Site: https://2045max.github.io/truenames/

从 2026-12-14 到 2027-03-24，每 8 小时记录一次 Hugging Face 上一组开源权重基座模型，以及它们的直接衍生仓库（微调 finetune、适配器 adapter、量化 quantized、合并 merge）：有多少、是增是减、下载量多少。只放数据和有来源的事件。

## 怎么用

```sh
python watch.py snapshot   # 抓取 Hugging Face，更新 data/（设置 HF_TOKEN 可提高限额）
python watch.py build      # 由 config/ 和 data/ 生成 site/，不联网
python watch.py check      # 校验 config/
python watch.py suggest    # 按机构列出 30 天下载最多的模型，用来补充观察名单
python -m unittest
```

只用 Python 3.12 标准库。

## 观察名单

`config/watchlist.toml` 的初始名单由 `python watch.py suggest` 生成：每个机构取 30 天下载量最多的 2 个 text-generation 或 image-text-to-text 模型，跳过标成量化或适配器副本的仓库。欢迎通过 PR 增改，见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 数据

`data/` 由定时任务生成并提交。网站上的数据文件（`bases.json`、`history.csv`、`run.json`）格式见网站上的 `llms.txt`。`data/` 里另有只在仓库中的 `derivatives/<org>__<name>.tsv`（每个基座的直接衍生：repo_id, relation, gated, created_at）和 `changes.ndjson`（每行 `{ts, base, repo, kind}`），用来比对变化。
形似访问令牌（如 `hf_`、`ghp_`、`sk-` 开头）的衍生仓库 id 不会写入 `data/`，改存为 `redacted:<原 id 的 sha256 前 16 位>`，照常计数和比对，消失时直接记为 `deleted`。

- 只统计直接衍生（元数据里 base_model 指向该基座的仓库）。
- 下载数是 Hugging Face 的估计值，`downloads` 为最近 30 天。
- 页面、订阅和网站上的数据文件只有基座和数字，不出现任何衍生仓库名或账号。仓库里的 `data/` 保存 Hugging Face 公开的衍生仓库 id，只用来比对变化。

## 许可

代码 MIT（见 [LICENSE](LICENSE)）。数据（`data/` 和网站上的数据文件）以 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 发布。
