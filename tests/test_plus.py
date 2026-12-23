"""End-to-end checks use only the public, synthetic fixtures."""
import csv
import json
import sqlite3
import unittest
from importlib.util import find_spec
from pathlib import Path
from contextlib import closing
import test_ledger as base
from test_ledger import SKILL,ledger

class Plus(unittest.TestCase):
    setUp=base.Study.setUp
    command=base.Study.command
    snapshot=base.Study.snapshot

    def example(self,bank=False):
        files=[SKILL/'examples/activity.csv']
        if bank:files.append(SKILL/'examples/bank.csv')
        return self.command('import',*files,'--period','2025-01-01','2025-03-31','--apply')

    def test_alerts_and_corrections(self):
        self.assertEqual(self.example(True)['added'],117)
        self.assertEqual(self.example(True)['duplicate'],117)
        audit=self.command('audit')
        self.assertEqual(list(audit['mirrors'].values()),['p3_coffee'])
        self.assertEqual(audit['checks'][0]['hits'][0][0],'p3_tea')
        self.assertEqual(audit['pending'][0]['links'][0]['id'],'p3_dinner')
        self.assertTrue({'短期重复扣款','近似每月同额','同商户同日同额','高于近 90 天同类中位数'}<={x['kind'] for x in audit['alerts']})
        self.assertEqual(len(audit['checks']),1)
        def month():
            return self.command('review','--month','2025-03')['month']
        m=month()
        self.assertTrue(m['comparable'])
        self.assertEqual((m['cost'],m['net'],m['previousCost']),(224880,194880,135510))
        self.command('decide','p3_friend','aa','--original','p3_dinner','--apply')
        self.command('decide',audit['checks'][0]['id'],'ignore','--apply')
        m=month()
        self.assertEqual((m['cost'],m['net'],m['checkCount']),(209480,193080,0))
        # An explicit choice can override and then restore a strong match.
        matched=next(iter(audit['mirrors']))
        self.command('decide',matched,'expense','--apply')
        self.assertEqual(month()['cost'],213470)
        self.command('decide',matched,'reset','--apply')
        self.assertEqual(month()['cost'],209480)

    def test_labels_preview_forget_and_scope(self):
        self.example()
        def read():
            return {r[0]:r[4] for r in self.command('list','--month','2025-03')}
        self.command('label','p3_b1','杂货','--scope','merchant')
        self.assertEqual(read()['p3_b2'],'日用百货')
        self.command('label','p3_b3','手选','--apply')
        self.command('label','p3_b1','杂货','--scope','merchant','--apply')
        self.assertEqual(read()['p3_b3'],'手选')
        self.assertEqual(read()['p3_b2'],'杂货')
        f=self.root/'another.csv'
        f.write_text('id,date,kind,amount,category,original,merchant,description,method,reference\nmore,2025-03-30,expense,5,默认,,白云超市,,,\n',encoding='utf8')
        self.command('import',f,'--apply')
        self.assertEqual(read()['more'],'杂货')
        self.command('label','p3_b1','--scope','forget','--apply')
        self.assertEqual(read()['more'],'默认')
        self.assertEqual(read()['p3_b1'],'杂货')
        self.command('label','p3_b1','--scope','reset','--apply')
        self.assertEqual(read()['p3_b1'],'日用百货')

    def test_missing_coverage(self):
        self.example()
        self.command('import',SKILL/'examples/bank.csv','--apply')
        m=self.command('review','--month','2025-03')['month']
        self.assertFalse(m['full'])
        self.assertFalse(m['comparable'])
        self.assertEqual(m['changes'],[])
        self.command('import',self.demo,'--period','2025-03-01','2025-03-31','--apply',success=False)
        self.assertEqual(self.example(True)['duplicate'],117)

    def test_subscription_false_positives(self):
        row=('abc','2025-01-01','expense',2000,'文化休闲','')
        for merchant,desc in [('音乐会员购','礼品盒'),('书店','VIP限定实物'),('影音会员商城','手办')]:
            self.assertNotEqual(ledger.ai.facts(row,'支付宝',merchant,desc)[6],'订阅服务')
        self.assertEqual(ledger.ai.facts(row,'支付宝','影音会员','自动续费')[6],'订阅服务')

    def test_wx_refund_unique_only(self):
        f=self.root/'wx.csv'
        header='交易时间,交易类型,交易对方,商品,收/支,金额(元),支付方式,当前状态,交易单号\n'
        a='2025-03-31 23:00:00,商户消费,虚拟甲方,图书,支出,135,零钱,已全额退款,xyz123456789\n'
        b='2025-04-01 01:00:00,消费-退款,虚拟乙方,/,收入,135,零钱,已全额退款,abc123456789\n'
        f.write_text(header+a.replace('已全额退款','支付成功'),encoding='utf8')
        self.command('import',f,'--apply')
        f.write_text(header+a+b,encoding='utf8')
        self.command('import',f,'--apply')
        m=self.command('review','--month','2025-03')['month']
        self.assertEqual((m['cost'],m['net']),(0,13500))
        f.write_text(header+a.replace('xyz','qwe'),encoding='utf8')
        self.command('import',f,'--apply')
        self.assertEqual(len(self.command('audit')['pending']),1)
        self.assertEqual(self.command('review','--month','2025-03')['month']['cost'],27000)
        raw=self.db.read_bytes()
        for token in ['虚拟甲方','虚拟乙方','abc123456789']:
            self.assertNotIn(token.encode(),raw)

    def test_matched_refund_cross_file(self):
        path=self.root/'ali.csv'
        header='交易时间,交易分类,交易对方,对方账号,商品说明,收/支,金额,收/付款方式,交易状态,交易订单号\n'
        a='2025-02-01 10:00:00,其他,虚构店,,地铁,支出,12.36,,交易成功,123400001234\n'
        b='2025-03-01 10:00:00,退款,,,,不计收支,12.36,,退款成功,123400001234_1\n'
        for batch in (b,a,a+b):
            path.write_text(header+batch,encoding='utf8')
            self.command('import',path,'--apply')
        self.assertEqual(self.command('list','--month','2025-02')[0][4],'交通出行')
        self.assertEqual(self.command('review','--month','2025-02')['month']['cost'],0)

    def test_header_totals_before_mutation(self):
        self.example()
        f=self.root/'bad.csv'
        f.write_text('共1笔\\n支出：1笔 28.00元\\n交易时间,交易类型,交易对方,商品,收/支,金额(元),支付方式,当前状态,交易单号\\n2025-02-01 00:00:00,商户消费,店铺,/,支出,30.00,零钱,支付成功,ABC12345678\\n',encoding='utf8')
        before=self.snapshot()
        self.command('import',f,'--apply',success=False)
        self.assertEqual(before,self.snapshot())

    def test_notes_and_export(self):
        self.example()
        comment=self.root/'comment.json'
        comment.write_text(json.dumps({'2025-03':'</script><script>bad'}),encoding='utf8')
        dest=self.root/'x.html'
        self.command('report','--comment',comment,'--out',dest)
        raw=dest.read_text(encoding='utf8')
        self.assertNotIn('</script><script>bad',raw)
        self.assertNotIn('白云超市',raw)
        self.assertNotIn('示例储蓄卡',raw)
        self.assertNotIn('channel_demo01',raw)
        self.assertIn('第 2 行',raw)

    @unittest.skipUnless(find_spec('cryptography') and hasattr(sqlite3.Connection,'serialize'),'optional vault')
    def test_backup(self):
        self.example()
        self.command('label','p3_b3','专用类别','--apply')
        folder=self.root/'sync'
        with closing(sqlite3.connect(self.db)) as c:
            first=ledger.vault.push(c,folder,'fiction')
            other=ledger.vault.push(c,folder,'fiction')
            s=ledger.render(ledger.analyze(c)[1],'fiction')
            self.assertNotIn('专用类别',s)
        self.assertNotEqual(first['snapshot'],other['snapshot'])
        src=folder/first['snapshot']
        target=self.root/'new.db'
        self.assertRaises(ValueError,ledger.vault.pull,src,target,'wrong')
        self.assertFalse(target.exists())
        self.assertEqual(ledger.vault.pull(src,target,'fiction')['rows'],115)
        self.assertRaises(ValueError,ledger.vault.pull,src,target,'fiction')
        self.assertEqual(target.read_bytes(),self.db.read_bytes())
        src.write_text('A'+src.read_text()[3:])
        self.assertRaises(ValueError,ledger.vault.pull,src,self.root/'damaged.db','fiction')

    @unittest.skipUnless(find_spec('openpyxl'),'optional spreadsheets')
    def test_bank_sheet(self):
        import openpyxl
        x=openpyxl.Workbook()
        with open(SKILL/'examples/bank.csv',encoding='utf8') as f:
            for r in csv.reader(f):x.active.append(r)
        x.save(self.root/'br.xlsx')
        self.example()
        stats=self.command('import',self.root/'br.xlsx')
        self.assertEqual((stats['mirrors'],stats['possibleDuplicates']),(1,1))
