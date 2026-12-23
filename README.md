<div align="center">

# 明白账 · Clear Ledger

**这个月，最后到底是我自己花了多少钱？**

微信 · 支付宝 · 银行导出表　｜　跨月退款 · AA 分摊 · 周期扣款

[下载 Skill](https://github.com/Kurumi-Tao/clear-ledger/releases/latest/download/clear-ledger-skill.zip)　·　[下载交互演示](https://github.com/Kurumi-Tao/clear-ledger/releases/latest/download/clear-ledger-demo.html)　·　[安装](#install)　·　[使用自己的账单](#use)　·　[隐私说明](#privacy)

</div>

把导出的账单交给支持 Skill 的助手，或者用 Python 在本机运行。明白账会把收付款和最终自付分开算，列出可能重复的扣款和待确认的转账，生成一份能在电脑、手机上查看的离线月报。

![明白账电脑端。三月自付 2248.80 元，净支出 1948.80 元，可点选分类和日历](preview.png)

> 截图和交互演示来自仓库里的 **117 条虚构记录**。下载 HTML 后用浏览器打开，不用注册或填写真实账单。点「待核」可以试试下方的聚餐例子。

## 从一笔聚餐开始

3 月 22 日你垫付了 **408 元**。随后朋友分两次各转回 136 元。一笔已关联，另一笔看起来像 AA。只凭金额，明白账会把第二笔留给你确认。

| 演示账本 · 3 月 | 刚导入 | 确认第二笔 AA 后 |
| --- | ---: | ---: |
| 这顿饭由你承担 | 272.00 元 | **136.00 元** |
| 当月已识别自付 | 2,248.80 元 | **2,112.80 元** |
| 当月净支出 | 1,948.80 元 | 1,948.80 元 |

净支出按到账日期计算，两笔收款都已计入。确认用途只改变原单的自付。跨月退款也采用这套算法，3 月收到的 2 月订单退款会更新 2 月自付，同时保留 3 月的收款记录。

| 看月度趋势 | 核对 AA 与重复付款 | 找出周期与订阅线索 |
| :---: | :---: | :---: |
| ![手机端月报与月度观察](docs/mobile.png) | ![18 元疑似重复付款与 136 元聚餐分摊候选](docs/match.png) | ![影音会员连续扣款与周期提醒](docs/alerts.png) |
| 点月份、分类或日期看流水 | 点候选跳到对应原单 | 点记录查看付款日期与来源 |

<a id="install"></a>
## 安装

### 方式一 · 在助手里使用

1. 下载 [Skill 安装包](https://github.com/Kurumi-Tao/clear-ledger/releases/latest/download/clear-ledger-skill.zip)，解压后保留整个 `clear-ledger` 文件夹，里面应直接看到 `SKILL.md`、`scripts` 和 `assets`。
2. 把这个文件夹放进助手的技能目录。例如在 Codex 项目中放到 `.agents/skills/clear-ledger/`，或直接让助手读取解压后的 [SKILL.md](skills/clear-ledger/SKILL.md)。运行脚本需要 Python 3.10 或以上版本。
3. 在项目里开启新会话，试着说下面这句话。

> 用 $clear-ledger 处理自带的 activity.csv 和 bank.csv，按 2025 年第一季度完整覆盖试算。在临时目录生成带点评的交互月报，告诉我 3 月哪些收款可能是 AA。

### 方式二 · 直接运行

基础 CSV 演示只用 Python 标准库。下载 [完整源码](https://github.com/Kurumi-Tao/clear-ledger/archive/refs/heads/main.zip) 后在解压目录运行 `python3 demo.py`，或者使用 Git。

```sh
git clone https://github.com/Kurumi-Tao/clear-ledger.git
cd clear-ledger
python3 demo.py
```

打开生成的 `demo.html`。Windows 可将 `python3` 换为 `py -3`。脚本只读取两份内置样表，不会覆盖已有报告。

<details>
<summary>可选依赖 · 读取 Excel 和加密备份</summary>

在运行 Skill 的同一个 Python 环境中按需安装。读取 XLSX 需要 openpyxl，加密 HTML 和数据库快照需要 cryptography。数据库快照还需支持 SQLite serialize 和 deserialize 的 Python 3.11 或更高版本。

```sh
python3 -m pip install openpyxl
python3 -m pip install cryptography
```

</details>

<a id="use"></a>
## 使用自己的账单

| 来源 | 推荐导出 | 导入前检查 |
| --- | --- | --- |
| 微信支付 | XLSX 或 CSV | 保留中文交易明细表头与文本格式的交易单号 |
| 支付宝 | CSV | 保留原始订单号、状态和退款行 |
| 银行 | CSV 或 XLSX | 将导出副本的列名和顺序对齐[银行样表](skills/clear-ledger/examples/bank.csv)，不解析 PDF |
| 手工补记 | [标准 CSV](skills/clear-ledger/examples/demo.csv) | 每笔使用唯一编号，补齐正式账单后核对重复项 |

**第一次整理**

> 用 $clear-ledger 预览我指定目录的微信和支付宝账单。先核对日期、笔数和金额。列出重复项、退款和待核转账，暂不写入。

**按月更新**

> 把这次确认的记录追加到我的账本，保留原来的分类。比较最近两个完整月份，找出变化最大的支出和可能的续费，生成带点评的报告。

助手根据本机计算结果写点评。单独运行脚本也能生成数值摘要。覆盖期不足时不做整月环比。订阅关键词和同额付款只能作为查证线索，程序不会替你退订或动用资金。

<details>
<summary>命令行示例 · 预览、导入、复核、生成报告</summary>

以下为 macOS 或 Linux 示例。在仓库根目录执行，路径换成自己的账单目录。不要混用演示库和个人数据库。

```sh
L=skills/clear-ledger/scripts/ledger.py
DIR="$HOME/my-ledger"
DB="$DIR/book.sqlite3"
python3 "$L" --db "$DB" import "$DIR/wechat.xlsx" "$DIR/alipay.csv"
```

核对预览结果，备份已有数据库，再保存并生成月报。

```sh
python3 "$L" --db "$DB" import "$DIR/wechat.xlsx" "$DIR/alipay.csv" --apply
python3 "$L" --db "$DB" audit
python3 "$L" --db "$DB" report --out "$DIR/report.html"
```

再次导入相同流水会跳过重复编号。同号金额冲突或超额抵扣会中止整批写入。确认顺序与费用归属后可以修正分类、设定商户规则和关联回款。HTML 是只读快照，修改后要重新生成。

</details>

<details>
<summary>亲手复现上面的 136 元分摊</summary>

只使用内置虚构数据。请先选择全新的演示目录。

```sh
S=skills/clear-ledger
DB="$HOME/clear-ledger-demo/fiction.sqlite3"
python3 "$S/scripts/ledger.py" --db "$DB" import "$S/examples/activity.csv" "$S/examples/bank.csv" --period 2025-01-01 2025-03-31 --apply
python3 "$S/scripts/ledger.py" --db "$DB" review --month 2025-03
python3 "$S/scripts/ledger.py" --db "$DB" decide p3_friend aa --original p3_dinner --apply
python3 "$S/scripts/ledger.py" --db "$DB" report --out "$HOME/clear-ledger-demo/after.html"
```

打开 after.html。3 月仍有一笔 18 元茶饮待核。另一笔 39.90 元的银行扣款已依据唯一渠道交易号匹配并去重。

</details>

<a id="privacy"></a>
## 隐私与备份

- 脚本和离线网页不主动联网。使用联网助手时，交给助手的内容会受该助手的数据处理方式影响。
- SQLite、普通 HTML、点评文件都是**明文**。请放在仓库外的私人目录，勿把账单、报告或真实截图发到公开 Issue。
- 跨设备可选[口令加密和快照恢复](skills/clear-ledger/references/sync.md)。由你选择网盘同步目录，云端传输由同步客户端负责，不自动合并多设备修改。
- 分类、分摊和重复扣款的判断依据见[核对规则与修订命令](skills/clear-ledger/references/format.md)。不确定的项目保留待核。

## 开发与验证

```sh
python3 -m unittest discover -s tests
```

[技能入口](skills/clear-ledger/SKILL.md) · [账单导入](skills/clear-ledger/scripts/ledger.py) · [核算与线索](skills/clear-ledger/scripts/insights.py) · [报表模板](skills/clear-ledger/assets/report.html) · [加密快照](skills/clear-ledger/scripts/vault.py) · [测试](tests)
