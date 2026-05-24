# Temu Shop Automation — 标准可配置版

Temu女鞋25家店铺自动化运营工具集 — **标准可配置版**

> **商业授权软件** — 仅限授权用户使用，未经授权禁止商业分发
>
> 作者：thanks113  |  GitHub: https://github.com/thanks113

---

## ✨ 特性

- ✅ **全配置文件驱动** — 所有路径、账号、Webhook、店铺名映射集中在 `config.yaml`
- ✅ **支持双系统路径** — Windows路径 (`E:\temu店铺数据`) 和 WSL路径 (`/mnt/e/temu店铺数据`)
- ✅ **命令行覆盖** — 每条脚本支持 argparse，可临时覆盖配置
- ✅ **自动安装依赖** — 使用 `uv run` 自动创建虚拟环境并安装依赖
- ✅ **飞书通知** — 每日JIT漏单自动推送到飞书群
- ✅ **中文界面** — 所有输出、报告均为中文

---

## 📋 工具清单

### 📊 每日JIT漏单分析 `scripts/daily-report/`

| 脚本 | 功能 |
|------|------|
| `daily-report.py` | **每日JIT漏单分析**，扫描剩单Excel，识别颜色标记（黄色=没拿到货，其他颜色=质量换货），发送飞书通知 |

### 📈 数据分析 `scripts/analysis/`

| 脚本 | 功能 |
|------|------|
| `safety-stock.py` | **安全库存计算**，基于近30天销售数据计算3天备货量 |
| `store-aggregator.py` | **JIT数据聚合**，按店铺/组别/款号汇总JIT销售数据 |
| `store-analyzer.py` | **多店分析**，分析所有店铺销售数据，按组别排名 |

### 🔍 数据提取 `scripts/extract/`

| 脚本 | 功能 |
|------|------|
| `extract_jit.py` | JIT数据提取 |
| `extract_store.py` | 单店铺数据提取 |
| `batch_extract.py` | 批量多店铺数据提取 |

### 🛠️ 工具 `scripts/utils/`

| 脚本 | 功能 |
|------|------|
| `config_loader.py` | YAML配置文件加载模块（纯Python实现，无需外部依赖） |
| `generate_feishu_v4.py` | 飞书自动报告生成 |
| `capture-headless.js` | Playwright无头浏览器Temu API抓取脚本 |

---

## 🚀 快速开始

### 环境要求

- Python 3.11+
- [uv](https://docs.astral.sh/uv/) （推荐，自动管理依赖）
- openpyxl, pandas (自动安装)

### 安装

```bash
# 1. 克隆仓库
git clone https://github.com/thanks113/temu-shop-automation.git
cd temu-shop-automation

# 2. 复制并修改配置文件
cp config.example.yaml config.yaml
# 编辑 config.yaml，修改路径、Webhook等

# 3. 确认 uv 可用
/home/hermes/.local/bin/uv --version
```

### 配置文件说明

编辑 `config.yaml`，修改以下关键项：

```yaml
data:
  base_dir: "E:\\temu店铺数据"              # 数据根目录
  jit_shengdan_dir: "/mnt/e/temu店铺数据/02_JIT数据/每日JIT剩单"  # WSL路径

feishu:
  webhook: "https://open.feishu.cn/open-apis/bot/v2/hook/你的Webhook"  # 飞书机器人地址
```

> 💡 完整注释版参考 `config.example.yaml`

### 使用示例

**每日JIT漏单分析（并发送飞书）：**
```bash
/home/hermes/.local/bin/uv run scripts/daily-report/daily-report.py
```

**只生成报告，不发送飞书：**
```bash
/home/hermes/.local/bin/uv run scripts/daily-report/daily-report.py --no-send
```

**指定配置文件：**
```bash
/home/hermes/.local/bin/uv run scripts/daily-report/daily-report.py --config /path/to/config.yaml
```

**安全库存计算：**
```bash
/home/hermes/.local/bin/uv run scripts/analysis/safety-stock.py --date 2026-05-10
```

**多店销售分析：**
```bash
/home/hermes/.local/bin/uv run scripts/analysis/store-analyzer.py --date 2026-05-16
```

**JIT数据聚合：**
```bash
/home/hermes/.local/bin/uv run scripts/analysis/store-aggregator.py
```

---

## ⚙️ 命令行参数

每条脚本均支持以下参数：

| 参数 | 说明 |
|------|------|
| `--config / -c` | 配置文件路径（默认自动查找config.yaml） |
| `--help / -h` | 查看完整参数列表 |

各脚本特有参数见 `--help`。

---

## 📁 数据目录结构参考

```
E:\temu店铺数据\                  ← config.yaml 中的 base_dir
├── 01_店铺数据\                   ← 25家店每日数据
├── 02_JIT数据\                   ← JIT销售数据 + 剩单
│   ├── 每日JIT销售数据\           ← config.yaml 中的 jit_sales_dir
│   └── 每日JIT剩单\              ← config.yaml 中的 jit_shengdan_dir
├── 03_报表分析\                   ← 飞书报告
├── 04_排查清单\                   ← 品质排查
├── 05_工具脚本\                   ← 提取脚本
└── 06_历史归档\                   ← 旧版文件
```

---

## 🔒 授权说明

**本软件为商业授权软件。**

- ✅ **个人使用授权**: 购买者可在其个人或所在团队范围内自由使用
- ❌ **禁止商业分发**: 未经授权禁止转售、出租或作为订阅服务提供
- ❌ **禁止二次销售**: 禁止向第三方收费转让
- ✅ **可修改**: 购买者可以基于自身需求修改源代码

> 完整授权条款见 [LICENSE](./LICENSE) 文件。
>
> 如需商业授权/批量采购，请联系 GitHub: https://github.com/thanks113

---

## ⏰ 定时任务（Crontab）

自动执行每日JIT报告（每天早上8点）：

```bash
# 编辑 crontab
crontab -e

# 添加以下行
0 8 * * * cd /path/to/temu-shop-automation && /home/hermes/.local/bin/uv run scripts/daily-report/daily-report.py >> daily-reports/cron.log 2>&1
```

---

## 🔧 常见问题

**Q: 提示配置文件未找到？**
A: 确保当前目录或脚本所在目录的父目录下有 `config.yaml`。可复制 `config.example.yaml` 重命名。

**Q: 飞书发送失败？**
A: 检查 `config.yaml` 中的 webhook 地址是否正确，以及网络是否能访问飞书API。

**Q: Windows路径和WSL路径怎么选？**
A: 在Windows cmd/PowerShell中用 `E:\` 格式，在WSL中用 `/mnt/e/` 格式。

**Q: 依赖自动安装失败？**
A: 确保已安装 uv（`curl -LsSf https://astral.sh/uv/install.sh | sh`），脚本会自动创建虚拟环境并安装依赖。

---

## 💰 授权与价格

本软件为**商业授权软件**，采用三档定价模式，满足不同规模的Temu卖家需求。

| 版本 | 参考价格 | 包含内容 | 适合谁 |
|:----:|:--------:|---------|:------:|
| 🥉 **基础版** | **¥199** | daily-report.py（漏单报告）+ 配置模板 + 1个月邮件支持 | 1-5家店的小卖家 |
| 🥈 **专业版** | **¥499** | 全部脚本 + 配置模板 + 6个月微信支持 + 免费升级 | 5-20家店的中型卖家 |
| 🥇 **企业版** | **¥999** | 全部脚本 + 定制配置 + 1年微信支持 + 免费升级 + 远程协助部署 | 20+店的大卖家 |

> 📌 **以上为参考价格，具体价格请咨询确认。**

### 如何购买

```
① 联系作者 → ② 确认版本 → ③ 付款 → ④ 成为 Collaborator → ⑤ 开始使用
```

**联系方式：**
- GitHub: [https://github.com/thanks113](https://github.com/thanks113)
- 详细定价方案见 [PRICING.md](./PRICING.md)
- 购买流程见 [CONTACT.md](./CONTACT.md)

### 授权说明

- ✅ 购买后您被添加为仓库 Collaborator，获得访问权限
- ✅ 可在授权范围内自由使用脚本
- ✅ 可按需修改源代码（内部使用）
- ❌ 禁止转售、公开分发或二次销售
- ❌ 未经授权不得使用本仓库中的脚本

> 完整授权条款见 [LICENSE](./LICENSE) | 定价方案见 [PRICING.md](./PRICING.md) | 联系方式见 [CONTACT.md](./CONTACT.md)
