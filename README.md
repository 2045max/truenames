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

`data/` 由定时任务生成并提交，格式见网站上的 `llms.txt`。

- 只统计直接衍生（元数据里 base_model 指向该基座的仓库）。
- 下载数是 Hugging Face 的估计值，`downloads` 为最近 30 天。
- 衍生上传者只给去重总数，不列出账号。

## 许可

代码 MIT（见 [LICENSE](LICENSE)）。数据（`data/` 和网站上的数据文件）以 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 发布。
