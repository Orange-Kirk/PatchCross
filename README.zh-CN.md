# PatchCross · 修好没？

一个补丁既改代码又改测试时，怎样知道它真的修到了问题？PatchCross 把两版代码和两套测试交叉运行，按测试用例列出证据。

[下载离线示例](https://github.com/Orange-Kirk/PatchCross/releases/download/v0.1.0/patchcross-demo.html) · [下载源码](https://github.com/Orange-Kirk/PatchCross/archive/refs/tags/v0.1.0.zip) · [English](README.md)

打开下载的 HTML 文件，点右上角的「中文」即可查看。无需账号或联网。

## 先看一个故意写坏的补丁

商店规定满 50 元免运费。有人修好了空购物车收费，同时把免运费条件从大于等于 50 改成大于 50。测试金额也从 50 改成了 51。新测试三项全过，但正好买 50 元的顾客会多付运费。

要亲自重现实验，解压源码后在项目根目录用 Python 3.11 或更高版本和 Git 运行。建议使用独立虚拟环境。

```sh
python -m pip install .
python examples/checkout_demo.py
```

打开 `.patchcross/demo/report.html`，右上角可切换中文。先看矩阵左下角的“新代码 × 旧测试”，再展开测试改动。

## 验收自己的修复

先在同一个 Python 环境里装好待测项目的测试依赖。只在可信代码上运行。提交补丁后，在待测仓库的补丁分支执行

```sh
python -m pip install https://github.com/Orange-Kirk/PatchCross/releases/download/v0.1.0/patchcross-0.1.0-py3-none-any.whl
patchcross verify --base main --repeat 2
```

默认比较分支共同祖先和当前 HEAD，读取已提交的文件。每次都会使用全新的临时副本。未提交的修改不会纳入验收。默认交换整个 `tests/` 目录，包含测试数据及新增、删除的文件。用 `--tests backend/tests` 可指定别的目录。用 `--select tests/test_cart.py` 可缩小运行范围。

结果在当前目录下的 `.patchcross/`。HTML 可以离线搜索、筛选、查看失败位置。Markdown 适合人工复核后粘贴到 PR。JSON 适合接入其他工具。可选的 `--keep-logs` 和 `--include-test-diff` 会保留原始日志或嵌入测试补丁，分享前请检查隐私信息。

| 退出码 | 怎么看 |
| --- | --- |
| 0 | 新测试至少有一项在旧代码上触发测试断言，在新代码上通过。旧测试保持通过。 |
| 1 | 未复现，或出现旧测试失效、用例移除、原有失败等需要人工判断的情况。 |
| 2 | 证据不足或输入错误。缺少依赖、跳过、超时和多次结果不一致都会阻止通过。 |

程序使用同一套 Python 依赖，无法代替安全沙箱。默认阻止常见 Python 外部网络请求，子进程和原生库仍可能联网。请勿在保存账号、密钥和私有数据的环境中运行陌生补丁。

详见[命令说明](README.md)、[真实案例和同类项目](docs/field-notes.md)及[手动触发的 GitHub Actions 样例](examples/review.yml)。
