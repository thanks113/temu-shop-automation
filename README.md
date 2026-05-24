# Temu Shop Automation

Temu女鞋25家店铺自动化运营工具集

> 作者：thanks113  
> 如有需要请联系授权

---

## 📋 工具分类

### 📊 每日JIT漏单分析 `scripts/daily-report/`

| 脚本 | 功能 |
|------|------|
| `daily-jit-report.py` | **每天早上8点自动执行**，分析剩单，发送到飞书群 |
| `daily-jit-shengdan-report.py` | 旧版漏单报告（基础版） |

**特色：** 支持Excel颜色标记识别（黄色=没拿到货，其他颜色=质量换货）

### 🔍 数据提取 `scripts/extract/`

| 脚本 | 功能 |
|------|------|
| `extract_jit.py` | JIT数据提取 |
| `extract_store.py` | 单店铺数据提取 |
| `batch_extract.py` | 批量多店铺数据提取 |
| `extract_v2/v3/v4.py` | 不同版本的数据提取方案 |
| `extract_single_store_v2.py` | 增强版单店数据提取 |
| `extract_pages.py` | Temu后台多页面数据爬取 |

### 📈 数据分析 `scripts/analysis/`

| 脚本 | 功能 |
|------|------|
| `aggregate_jit_522.py` | JIT销售数据聚合分析 |
| `analyze_may16_all.py` | 25家店铺综合数据分析 |
| `generate_vmi_strategy.py` | VMI/安全库存策略建议 |
| `calculate_3day_restock.py` | 3天备货量计算 |

### 🛠️ 工具 `scripts/utils/`

| 脚本 | 功能 |
|------|------|
| `generate_feishu_v4.py` | 飞书自动报告生成（最新版） |
| `capture-headless.js` | Playwright无头浏览器Temu API抓取脚本 |

---

## 🚀 快速开始

### 环境要求
- Python 3.11+
- Node.js (Playwright脚本需要)
- openpyxl (读取Excel)

### 安装依赖
```bash
pip install openpyxl
```

### 使用示例

**每日漏单分析：**
```bash
python scripts/daily-report/daily-jit-report.py
```

---

## 🔒 授权说明

本仓库工具仅供授权用户使用。  
商业使用、二次分发需联系作者获取授权。

## 📁 数据目录结构参考

```
E:\temu店铺数据\
├── 01_店铺数据\      ← 25家店每日数据
├── 02_JIT数据\       ← JIT销售数据 + 剩单
├── 03_报表分析\      ← 飞书报告
├── 04_排查清单\      ← 品质排查
├── 05_工具脚本\      ← 提取脚本
└── 06_历史归档\      ← 旧版文件
```
