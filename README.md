# 明白账 · Clear Ledger

一个支持中文账单的个人记账 Skill。把微信和支付宝导出的文件交给助手，在电脑上核对退款、AA 和重复扣款，生成一份手机也能查看的月报。无需注册账号。也可以直接运行 Python 脚本。

![虚构数据生成的月报，展示自付趋势、分类和消费日历](preview.png)

## 先试一句话

将 [skills/clear-ledger](skills/clear-ledger) 整个目录放入支持 SKILL.md 的助手技能目录。也可以直接指定 [SKILL.md](skills/clear-ledger/SKILL.md) 的路径。

> 用 $clear-ledger 整理这个目录里的微信和支付宝导出表。先预览，不改原件。看看哪些付款后来退了，哪些收款可能是 AA，有没有重复扣款。按自然月做一份带点评的网页。

助手使用本地计算结果撰写点评。单独运行脚本也能生成基础观察，不需要模型密钥。脚本和网页没有网络请求。若使用联网助手，交给助手的内容受该助手的数据处理方式影响。

## 两个数字看懂一笔钱

2 月聚餐付了 360 元，3 月两位朋友各转回 120 元。确认这两笔回款对应聚餐后，2 月净支出仍计 360 元，自付只剩 120 元。3 月到账的 240 元只改变当月净支出。工资等明确收入另计。普通转账有待核清单。

- 点月份、分类或日历查看流水。已关联的回款可以跳转到原单。日期只覆盖一部分时不做整月环比。
- 同渠道交易号等证据充分时自动排除重复的银行扣款。相同金额、分摊比例或扣款周期只提供查证线索。
- 可确认单笔分类或让同商户历史及未来消费沿用指定分类。保留原始记录，支持解除规则和恢复。
- 订阅关键词、同服务重复购买、同商户同日同额、周期付款和异常大额都可回到明细查看。需要自行核实服务和续费状态。

## 三分钟体验

Python 3.10 以上可运行基本功能。可选依赖为 openpyxl 和 cryptography，分别用于 Excel 和加密。加密数据库快照还需要支持 SQLite serialize 的 Python 3.11 以上环境。以下示例在仓库根目录运行，适用于 macOS 和 Linux。Windows 可用 py -3 和对应的本地路径。

```sh
S=skills/clear-ledger
DIR="$HOME/clear-ledger-demo"
DB="$DIR/demo.sqlite3"
python3 "$S/scripts/ledger.py" --db "$DB" import "$S/examples/activity.csv" "$S/examples/bank.csv" --period 2025-01-01 2025-03-31
python3 "$S/scripts/ledger.py" --db "$DB" import "$S/examples/activity.csv" "$S/examples/bank.csv" --period 2025-01-01 2025-03-31 --apply
python3 "$S/scripts/ledger.py" --db "$DB" audit
python3 "$S/scripts/ledger.py" --db "$DB" review --month 2025-03
python3 "$S/scripts/ledger.py" --db "$DB" report --out "$DIR/report.html"
```

用浏览器打开 report.html。两份虚构样表共 117 笔。3 月应显示净支出 1,948.80 元、自付 2,248.80 元。39.90 元的银行扣款已去重，另有一笔 18 元茶饮待核，当前仍计入。3 月 23 日收回的 136 元可能对应 22 日 408 元的聚餐。

以虚构数据为例，假设已确认这笔收款是聚餐分摊，运行以下命令。修改后 3 月自付应为 2,112.80 元，净支出保持不变。

```sh
python3 "$S/scripts/ledger.py" --db "$DB" decide p3_friend aa --original p3_dinner
python3 "$S/scripts/ledger.py" --db "$DB" decide p3_friend aa --original p3_dinner --apply
python3 "$S/scripts/ledger.py" --db "$DB" report --out "$DIR/report.html" --replace
```

## 开始自己的账本

1. 另建私人数据目录。微信优先导出 Excel 或 CSV，支付宝导出 CSV。银行推荐直接导出 Excel 或 CSV，按[银行样表](skills/clear-ledger/examples/bank.csv) 对齐列名，不解析 PDF。手工补记用[标准样表](skills/clear-ledger/examples/demo.csv)。只导入同一人的账单。
2. 按[格式与核对说明](skills/clear-ledger/references/format.md) 对照日期、笔数和金额，核实覆盖范围。只有文件确实覆盖指定日期时才使用 --period。账期不同应分别导入。默认预览，确认后再加 --apply。
3. 下个月继续用同一 DB，按稳定编号去重。重导同一份文件应新增 0 条。出现冲突先核对原件。更新后需重新生成 HTML。
4. 数据库、普通 HTML 和点评文件均为明文。跨设备可选[加密报告与网盘目录同步](skills/clear-ledger/references/sync.md)，不需要配置网站。网盘负责传输，加密快照不会自动合并多设备修改。不要公开自己的文件、备份、口令或账号。

## 维护

| 文件 | 用途 |
| --- | --- |
| [SKILL.md](skills/clear-ledger/SKILL.md) 和 [助手配置](skills/clear-ledger/agents/openai.yaml) | 引导助手导入、复核、写入和撰写月报 |
| [ledger.py](skills/clear-ledger/scripts/ledger.py) | 账单读取、金额核算、SQLite 写入、命令入口 |
| [insights.py](skills/clear-ledger/scripts/insights.py) | 分类、商户规则、原单关联和异常提示 |
| [vault.py](skills/clear-ledger/scripts/vault.py) | 加密快照和恢复 |
| [report.html](skills/clear-ledger/assets/report.html) | 内嵌交互式报表模板 |
| [基础测试](tests/test_ledger.py) 和 [扩展测试](tests/test_plus.py) | 覆盖冲突回滚、核算、恢复和虚构数据案例 |

运行 `python3 -m unittest discover -s tests`。仓库用白名单限制可跟踪的文件，发版前仍应逐项检查。预览图仅使用虚构数据。
