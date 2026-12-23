"""Only fictional transactions. Run with python3 -m unittest discover -s tests."""
import sys
import unittest
import tempfile
import subprocess
import sqlite3
import json
from pathlib import Path

SKILL=Path(__file__).resolve().parents[1]/'skills/clear-ledger'
sys.path.insert(0,str(SKILL/'scripts'))
import ledger


class Study(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.db=self.root/'test.sqlite3'
        self.demo=SKILL/'examples/demo.csv'

    def command(self,*args,success=True):
        p=subprocess.run([sys.executable,str(SKILL/'scripts/ledger.py'),'--db',str(self.db),*map(str,args)],
                         capture_output=True,text=True)
        self.assertEqual(p.returncode==0,success,p.stderr)
        return json.loads(p.stdout) if success else None

    def snapshot(self):
        with sqlite3.connect(self.db) as con:
            return ledger.aggregate(ledger.current(con))

    def test_preview_and_receipts(self):
        self.assertEqual(self.command('import',self.demo)['added'],13)
        self.assertFalse(self.db.exists())
        self.command('import',self.demo,'--apply')
        self.assertEqual(self.command('import',self.demo,'--apply')['duplicate'],13)
        before=self.snapshot()
        self.assertEqual([(m['net'],m['cost']) for m in before['months']],[(53080,16280),(23600,59000)])
        self.command('decide','demo10','aa','--original','demo01')
        self.assertEqual(before,self.snapshot())
        self.command('decide','demo10','aa','--original','demo01','--apply')
        self.assertEqual(self.snapshot()['months'][0]['cost'],12680)
        self.command('decide','demo10','reset','--apply')
        self.assertEqual(before,self.snapshot())
        self.command('decide','demo10','aa','--original','demo02','--apply',success=False)
        self.assertEqual(before,self.snapshot())

    def test_atomic(self):
        self.command('import',self.demo,'--apply')
        before=self.snapshot()
        addition=self.root/'more.csv'
        addition.write_text(','.join(ledger.COLUMNS)+'\nextra,2025-02-01,expense,30,日用,\ndemo01,2025-02-12,expense,22,不同金额,\n',encoding='utf8')
        self.command('import',addition,'--apply',success=False)
        self.assertEqual(before,self.snapshot())
        self.command('report','--out',self.root/'report.html')
        self.command('report','--out',self.root/'report.html',success=False)
        self.assertNotIn('</script><script>bad',ledger.render({'key':'</script><script>bad'}))

    def test_status(self):
        a=['2025-04-10 00:00:00','餐饮美食','','','','支出','20.01','','交易关闭','120000000011']
        self.assertIsNone(ledger.convert(a,'ali'))
        a[8]='交易成功'
        self.assertEqual(ledger.convert(a,'ali')[2:4],('expense',2001))
        a[1]='退款'
        a[8]='退款成功'
        with self.assertRaises(ValueError):
            ledger.convert(a,'ali')
        a[5]='不计收支'
        a[8]='退款处理中'
        with self.assertRaises(ValueError):
            ledger.convert(a,'ali')
        w=['2025-02-10 00:00:00','商户消费','','','支出','¥30.11','','支付成功','110']
        self.assertEqual(ledger.convert(w,'wx')[2:4],('expense',3011))
        w[1]='退款'
        with self.assertRaises(ValueError):
            ledger.convert(w,'wx')
        self.assertRaises(ValueError,ledger.money,'1.001')

    def test_alipay_return(self):
        f=self.root/'ali.csv'
        f.write_text('交易时间,交易分类,交易对方,对方账号,商品说明,收/支,金额,收/付款方式,交易状态,交易订单号\n'
          '2025-02-01 10:00:00,餐饮美食,,,,支出,12.36,,交易关闭,123400001234\n'
          '2025-03-01 10:00:00,退款,,,,不计收支,12.36,,退款成功,123400001234_1\n',encoding='gb18030')
        self.command('import',f,'--apply')
        months=self.snapshot()['months']
        self.assertEqual([(m['net'],m['cost']) for m in months],[(1236,0),(-1236,0)])


if __name__=='__main__':
    unittest.main()
