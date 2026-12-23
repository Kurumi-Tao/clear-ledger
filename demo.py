"""Build a new interactive HTML report from the two fictional fixtures."""
import argparse
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKILL = ROOT / 'skills' / 'clear-ledger'
sys.path.insert(0, str(SKILL / 'scripts'))
import ledger


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=ROOT / 'demo.html')
    dest = parser.parse_args().out.expanduser()
    if dest.suffix.lower() != '.html' or dest.exists():
        parser.error('请选择尚不存在的 HTML 文件，或直接打开上次生成的报告。')
    with closing(sqlite3.connect(':memory:')) as con:
        con.executescript(ledger.DB_SCHEMA + ledger.ai.SCHEMA)
        ledger.load_files(con, [SKILL / 'examples' / file for file in ('activity.csv', 'bank.csv')],
                          ('2025-01-01', '2025-03-31'))
        rows, report = ledger.analyze(con)
        march = ledger.ai.brief(report, '2025-03')['month']
        if (len(rows), march['net'], march['cost']) != (117, 194880, 224880):
            raise ValueError('样例核算不符，请核实两份虚构 CSV 是否与发行版本一致。')
        html = ledger.render(report)
    dest.parent.mkdir(exist_ok=True, parents=True)
    with dest.open('x', encoding='utf-8') as f:
        f.write(html)
    print('已生成虚构样例，请用浏览器打开', dest.resolve())


if __name__ == '__main__':
    main()
