# 明白账 · Clear Ledger

一份可离线使用的个人账单整理技能。按自然月回答两个不同的问题。

| 想知道什么 | 怎么计算 |
| --- | --- |
| 这个月钱进出后净付多少 | 按实际发生月，付款和转出减去退款及其他收回款项 |
| 哪些订单最终由我承担 | 按支付月，消费减去已关联的退款、AA 和报销 |

举个虚构例子。2 月聚餐付 360 元，3 月两位朋友各转回 120 元。2 月现金净付仍是 360 元，聚餐自付更新为 120 元。3 月收到的钱不会再扣一次自付。报告可以切换月份查看分类和待核笔数。没有完整导出的月份只表示已导入部分。

## 先试一份虚构账单

需要 Python 3.10 或更高版本。下载仓库并在仓库根目录打开终端。以下示例适用于 macOS 和 Linux，Windows 可用 `py -3` 代替 `python3`，用工作目录下的独立数据路径代替环境变量。

```sh
S=skills/clear-ledger
DB="$HOME/clear-ledger-demo/demo.sqlite3"
OUT="$HOME/clear-ledger-demo/report.html"
python3 "$S/scripts/ledger.py" --db "$DB" import "$S/examples/demo.csv"
python3 "$S/scripts/ledger.py" --db "$DB" import "$S/examples/demo.csv" --apply
python3 "$S/scripts/ledger.py" --db "$DB" report --out "$OUT"
```

打开生成的 report.html。2 月应显示净支出 530.80 元、自付 162.80 元，3 月净支出 236 元、自付 590 元、待核 2 笔。示例已包含退款、AA、报销和银行镜像。重复导入会跳过相同记录。

## 使用自己的账单

1. 为真实账单另建目录和数据库，保留只读原件。微信 XLSX 需另装 openpyxl。支付宝 CSV、匹配列序的微信 CSV 和标准 CSV 仅依赖标准库。银行 PDF 等需先人工校对并转标准表。见 [字段和核对方法](skills/clear-ledger/references/format.md)。
2. 检查导出起止日、交易金额、数据来源和重复的银行卡扣款。先预览，再加 `--apply` 写入。程序只按稳定编号去重，不能识别所有跨平台镜像或判断朋友转账的真实用途。
3. 用 `list --month 2025-03` 核实完整编号。例如在虚构账本中确认 demo10 是聚餐回款，可运行以下命令。

```sh
python3 "$S/scripts/ledger.py" --db "$DB" list --month 2025-03
python3 "$S/scripts/ledger.py" --db "$DB" decide demo10 aa --original demo01
python3 "$S/scripts/ledger.py" --db "$DB" decide demo10 aa --original demo01 --apply
python3 "$S/scripts/ledger.py" --db "$DB" report --out "$OUT" --replace
```

4. 重开报告，2 月自付变为 126.80 元。要恢复首次导入值，用 `decide demo10 reset --apply` 并重新生成。每笔收款只关联一笔原单。多笔可抵同一原单，不可超额。报告是只读快照，更新后需重新生成。

## 用作 Skill

将 [skills/clear-ledger](skills/clear-ledger) 整个目录放入支持 SKILL.md 的技能目录。也可以直接提供 [SKILL.md](skills/clear-ledger/SKILL.md) 路径，请助手用明白账处理授权的文件。示例请求为「用 $clear-ledger 整理这个目录下的两份个人账单，先核对重复项，生成离线月报并列出不能确定的收款」。

## 隐私与验证

脚本不联网。SQLite 与 HTML 是明文，含日期、金额、分类和编号。请把个人文件保存在仓库外的受保护目录。分享到手机时也要保管好文件。仓库默认只跟踪固定源码和虚构样例。修改或发布前检查暂存区，不要将真实账单、生成的个人报告、令牌或备份一并发布。

```sh
python3 -m unittest discover -s tests
```
