# 发布到 GitHub

本地桌面版使用 `v0.1.x`，联网版计划使用 `v0.2.0`。每次发布都按下面的清单验收。

## 一、许可证：PolyForm Noncommercial 1.0.0

已定。全文在根目录 [LICENSE.md](../LICENSE.md)，取自 [polyformproject/polyform-licenses](https://github.com/polyformproject/polyform-licenses) 原文，未改动。

| | 允许吗 |
|---|---|
| 个人学习、研究、实验、业余项目 | ✓ |
| 学校、公共研究机构、慈善组织、政府机构使用（不论经费来源） | ✓ |
| 修改、二次分发（必须带上许可证和 `Required Notice`） | ✓，但同样只能用于非商业目的 |
| 公司内部用于业务、拿来做收费服务、卖、嵌进商业产品 | ✗ |
| 版权人（项目负责人）自己商用，包括自己的网站 | ✓ 许可证约束的是别人，不约束版权人 |

要知道的几点：

- **它不是 OSI 认可的「开源」许可证**，严格说是「源码公开」（source-available）。README 里不要写「开源」，写「源码公开，仅限非商业用途」。
  GitHub 可能识别不出它的名字，显示为 "Other"，这是正常的。
- 不要用 CC BY-NC：知识共享组织自己不建议把 CC 许可证用于软件。
- 第三方依赖：引擎只用标准库。服务端和网页引入的依赖必须是 MIT、BSD、Apache-2.0 这类宽松许可证；
  **不要引入 GPL / AGPL 依赖**，它们和「非商业」限制冲突。magpie 是 MIT，而且我们只通过 HTTP 调用它，不分发它的代码。
- 许可证能约束守规矩的人，挡不住有心违规的人；发现违规时能主张权利。具体维权、或者以后自己要商用并接受外部贡献，建议咨询律师。

### 版权声明（已加）

许可证要求随软件附带以 `Required Notice:` 开头的版权行。已写在根目录 `NOTICE` 和 README 末尾：

```
Required Notice: Copyright 2026 stitchkx (176741703+stitchkx@users.noreply.github.com)
```

二次分发的人必须原样保留这一行。

### 接受外部贡献（Pull Request）

负责人自己的网站会使用这套代码。如果别人贡献的代码也只按「非商业」许可给到项目，负责人在自己网站上使用这些代码就可能受限。
所以 `CONTRIBUTING.md` 里要写明：提交贡献即表示贡献者同意把该贡献以本许可证授权给所有人，**同时授权项目负责人以任何方式（包括商业用途）使用、再授权**。
这是最简单的贡献者授权条款（CLA）。具体措辞建议请律师过目；在此之前，可以先不接受外部 PR。

## 二、什么公开、什么不公开

| 内容 | 公开 | 说明 |
|---|:---:|---|
| `agent_roundtable/`、`server/`、`bridge/`、`web/`、`tests/`、`examples/` | ✓ | |
| `deploy/` 通用示例 | ✓ | 用 `example.com`，不出现任何真实域名、IP、账号 |
| `docs/` | ✓ | 设计、协议、导出格式、竞品分析、本文件 |
| `internal/` | ✗ | 交接文档、维护者网站的部署方案、私有名字清单。已在 `.gitignore` 里排除 |
| `LICENSE.md` | ✓ | |

`tests/` 里有一项检查（`test_no_private_names_in_public_files`）：读 `internal/private-names.txt` 里的名字，
扫描所有公开文件，出现任何一个就失败。公开仓库里没有这个名单，这项检查会自动跳过。

## 三、发布前检查

- [ ] `python -m unittest discover -s tests -v` 全部通过，且上面那项名字检查**没有被跳过**（在维护者的工作目录里跑）
- [x] `Required Notice` 版权声明已加（`NOTICE`、README）
- [ ] `git status` 和 `git ls-files` 里没有 `internal/` 下的任何文件
- [ ] 扫描密钥，**包括全部 git 历史**（例如 gitleaks）：没有任何真实的 key、token、`.env`
- [ ] README：
  - 一句话说明 + 截图或动图
  - 许可证说明：「源码公开，仅限非商业用途（PolyForm Noncommercial 1.0.0）」
  - 安装与五分钟上手（先装 magpie）
  - **风险提示**：经第三方网关使用订阅可能违反服务条款，已有用户被封号的报告（magpie#5478），由使用者自行判断
  - 路线图：本地版 → 联网版 → 以后
  - 英文版 `README.en.md`
- [ ] `CONTRIBUTING.md`（含贡献授权条款）
- [ ] CI：每次提交在 Windows、macOS、Linux 上跑测试（GitHub Actions）
- [ ] 打 tag、写 Release Notes

## 四、和外部工具对接

织雀只导出通用 JSON（[EXPORT.md](EXPORT.md)），不包含任何特定下游工具的代码。
维护者自己的研究工具如何读取这份 JSON，放在那个工具自己的（私有）仓库里。
