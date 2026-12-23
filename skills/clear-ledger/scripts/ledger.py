"""Personal ledger • local Python 3.10+, integer cents, SQLite and a portable report."""
import argparse
import csv
import hashlib
import io
import json
import os
import re
import sqlite3
import sys
import tempfile
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COLUMNS = ['id','date','kind','amount','category','original']
KINDS = {'expense','refund','aa','reimburse','in','out','income','ignore'}
CREDITS = {'refund','aa','reimburse'}
DB_SCHEMA = """CREATE TABLE IF NOT EXISTS items (
  id TEXT PRIMARY KEY, day TEXT NOT NULL, kind TEXT NOT NULL, cents INTEGER NOT NULL,
  category TEXT NOT NULL, original TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS decisions (
  n INTEGER PRIMARY KEY, id TEXT NOT NULL REFERENCES items(id),
  kind TEXT NOT NULL, original TEXT NOT NULL, recorded TEXT DEFAULT CURRENT_TIMESTAMP);"""


def require(ok, message):
    if not ok:
        raise ValueError(message)


def money(v):
    s = str(v).strip().replace('￥','').replace('¥','')
    require(re.fullmatch(r'(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:[.][0-9]{1,2})?', s), '金额须为正数，最多两位小数')
    amount = int(Decimal(s.replace(',',''))*100)
    require(0 < amount <= 10**12, '金额超出范围')
    return amount


def normalized(row):
    ref, day, kind, value, category, orig = [str(x or '').strip() for x in row]
    require(re.fullmatch(r'[A-Za-z0-9_.:-]{1,100}', ref), '需要全局唯一的稳定编号')
    require(kind in KINDS and len(category)<=64, '类型或分类无效')
    require(not orig or kind in CREDITS, '仅退款、AA 或报销可以关联原单')
    require(date.fromisoformat(day).isoformat()==day, '日期须为 YYYY-MM-DD')
    return ref,day,kind,money(value),category or '未分类',orig


def native_id(source, serial):
    return source+'-'+hashlib.sha256(serial.encode()).hexdigest()[:20]


def convert(raw, source, payments=None, refunded=None):
    raw = [str(x).strip() if x is not None else '' for x in raw]
    if source=='standard':
        require(len(raw)==6, '列数应为六列')
        return normalized(raw)
    if source=='wx':
        require(len(raw)>=9, '微信字段不完整')
        day, group, _, _, side, amount, _, status, serial = raw[:9]
    else:
        require(len(raw)>=10, '支付宝字段不完整')
        day, group, _, _, _, side, amount, _, status, serial = raw[:10]
    if not any(raw):
        return
    require(serial and not re.fullmatch(r'[0-9.]+[eE][+-]?[0-9]+',serial), '没有可靠的交易编号，请转换成标准表')
    kind, original = '', ''
    payments, refunded = payments or set(), refunded or set()
    if re.search('失败|取消|已撤销|已关闭|退款关闭',status):
        return
    if status=='交易关闭' and not (side=='支出' and serial in refunded):
        return
    require(status in {'已全额退款','对方已退还','已到账','已存入零钱','已收钱','已转账','支付成功','已支付',
            '对方已收钱','交易成功','退款成功','还款成功','等待确认收货','交易关闭','已退款','已收款','已完成',
            '已部分退款','已存入零钱通','已退还'}, '未知或尚未完成的交易状态')
    if '退款' in group or '退回' in group:
        require(side in ('收入','不计收支','不计入收支','/'), '退款方向异常')
        kind = 'refund'
        base = serial.split('_',1)[0]
        if source=='ali' and base in payments and serial!=base and base.isdigit() and len(base)>=12:
            original=native_id(source,base)
    elif (source=='ali' and group in ('投资理财','账户存取','信用借还')) or status=='还款成功':
        kind = 'ignore'
    elif side=='收入':
        kind='in'
    elif side=='支出':
        kind='out' if re.search('红包|转账|群收款',group) else 'expense'
    elif side in ('/','不计收支','不计入收支'):
        kind='ignore'
    require(kind, '无法识别收付方向，需核对后转标准表')
    if re.fullmatch(r'[￥¥]?0(?:[.]00?)?',amount):
        return
    # No party, account, payment instrument or unredacted order number in the database.
    key=native_id(source,serial)
    return normalized([key, day[:10], kind, amount, group, original])


def parse(path):
    source='standard'
    if path.suffix.lower()=='.xlsx':
        try:
            from openpyxl import load_workbook
        except ImportError:
            raise ValueError('微信 XLSX 需要 openpyxl，也可以另存为 CSV')
        book=load_workbook(path,read_only=True,data_only=True)
        try:
            raw=list(book.active.values)
        finally:
            book.close()
    else:
        buf=path.read_bytes()
        try:
            text=buf.decode('utf-8-sig')
        except UnicodeDecodeError:
            text=buf.decode('gb18030')
        raw=list(csv.reader(io.StringIO(text)))
    for start,line in enumerate(raw):
        header=[str(v).strip() for v in line]
        if header==COLUMNS:
            break
        if header[:9]==['交易时间','交易类型','交易对方','商品','收/支','金额(元)','支付方式','当前状态','交易单号']:
            source='wx'
            break
        if header[:10]==['交易时间','交易分类','交易对方','对方账号','商品说明','收/支','金额','收/付款方式','交易状态','交易订单号']:
            source='ali'
            break
    else:
        raise ValueError('不支持的表头，请先转换为标准 CSV')
    payments, refunded = set(),set()
    if source=='ali':
        for r in raw[start+1:]:
            if len(r)<10:
                continue
            ref=str(r[9]).strip()
            if str(r[5]).strip()=='支出':
                payments.add(ref)
            if str(r[1]).strip()=='退款' and str(r[8]).strip()=='退款成功' and '_' in ref:
                refunded.add(ref.split('_',1)[0])
    result=[]
    for n,row in enumerate(raw[start+1:],start+2):
        if not any(str(v or '').strip() for v in row):
            continue
        try:
            item=convert(row,source,payments,refunded)
        except (ValueError,ArithmeticError) as err:
            raise ValueError(f'第 {n} 行未通过校验，核对日期、状态、金额、方向和稳定编号') from err
        if item:
            result.append(item)
    require(result,'没有可导入的记录')
    return result


def aggregate(items):
    months=defaultdict(Counter)
    groups=defaultdict(Counter)
    costs={ref:value for ref,day,k,value,c,orig in items if k=='expense'}
    index={r[0]:r for r in items}
    require(len(index)==len(items),'重复交易编号')
    pending=[]
    for ref,day,k,value,c,orig in items:
        if k in ('ignore','income'):
            continue
        m=months[day[:7]]
        m['paid' if k in ('out','expense') else 'received']+=value
        if k in CREDITS and orig:
            require(orig in costs,'原单不存在或不属于支出')
            require(index[orig][1]<=day,'回款早于原单，需另行核实')
            require(costs[orig]>=value,'累计抵扣超出原单金额')
            costs[orig]-=value
            months[index[orig][1][:7]]['discount']+=value
        elif k!='expense':
            m['pending']+=1
            pending.append(dict(id=ref,date=day,kind=k,cents=value))
    for ref,value in costs.items():
        _,day,_,gross,c,_=index[ref]
        months[day[:7]]['gross']+=gross
        months[day[:7]]['cost']+=value
        groups[day[:7]][c]+=value
    out=[]
    for month,v in sorted(months.items()):
        require(v['cost']==v['gross']-v['discount']==sum(groups[month].values()),'分类核算不平')
        out.append(dict(month=month,net=v['paid']-v['received'],paid=v['paid'],received=v['received'],
                        cost=v['cost'],gross=v['gross'],discount=v['discount'],pending=v['pending'],
                        groups=groups[month].most_common()))
    return dict(months=out,pending=sorted(pending,key=lambda a:-a['cents']),
                dates=[min((a[1] for a in items),default=''),max((a[1] for a in items),default='')])


def current(con):
    return list(con.execute("""SELECT i.id,day,coalesce(d.kind,i.kind),cents,category,
        coalesce(d.original,i.original) FROM items i LEFT JOIN decisions d
        ON d.n=(SELECT max(n) FROM decisions WHERE id=i.id) ORDER BY day,i.id"""))


def ingest(con, entries):
    added=duplicate=0
    for row in entries:
        exists=con.execute('SELECT * FROM items WHERE id=?',(row[0],)).fetchone()
        if exists:
            require(exists==row,'同编号内容冲突，整批取消，请核对导出版本')
            duplicate+=1
        else:
            con.execute('INSERT INTO items VALUES (?,?,?,?,?,?)',row)
            added+=1
    return dict(added=added,duplicate=duplicate)


def decide(con, ref, kind, original):
    row=con.execute('SELECT * FROM items WHERE id=?',(ref,)).fetchone()
    require(row is not None,'待核记录不存在')
    if kind=='reset':
        require(not original,'恢复原值时请勿指定原单')
        kind,original=row[2],row[5]
    else:
        allowed={'expense','out','ignore'} if row[2] in ('expense','out') else CREDITS|{'income','ignore','in'}
        require(row[2] not in ('ignore','income') and kind in allowed,'不能改变原始收付方向')
        require(bool(original)==(kind in CREDITS),'退款、AA、报销均需指定原单')
    con.execute('INSERT INTO decisions(id,kind,original) VALUES(?,?,?)',(ref,kind,original))


def render(summary):
    payload=json.dumps(summary,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
    return (ROOT/'assets/report.html').read_text(encoding='utf-8').replace('REPORT_JSON',payload)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db',type=Path,required=True)
    cmd=parser.add_subparsers(dest='action',required=True)
    imp=cmd.add_parser('import')
    imp.add_argument('files',nargs='+',type=Path)
    fix=cmd.add_parser('decide')
    fix.add_argument('id')
    fix.add_argument('kind',choices=sorted(KINDS|{'reset'}))
    fix.add_argument('--original',default='')
    for p in (imp,fix):
        p.add_argument('--apply',action='store_true')
    report=cmd.add_parser('report')
    report.add_argument('--out',type=Path,required=True)
    report.add_argument('--replace',action='store_true')
    cmd.add_parser('list').add_argument('--month',required=True)
    args=parser.parse_args()
    os.umask(0o077)
    db=args.db.resolve()
    require(db.suffix in ('.sqlite3','.sqlite','.db'),'数据库文件使用 .sqlite3、.sqlite 或 .db')
    mutate=args.action in ('import','decide')
    commit=mutate and args.apply
    require(db.exists() or args.action=='import','账本不存在')
    if commit:
        db.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(str(db) if commit else ':memory:')) as con:
        if not commit and db.exists():
            with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as source:
                source.backup(con)
        if db.exists() and con.execute("select count(*) from sqlite_master where type='table'").fetchone()[0]:
            require(con.execute("PRAGMA application_id").fetchone()[0]==0x434C4447,'拒绝写入其他类型数据库')
        con.execute('PRAGMA foreign_keys=ON')
        con.executescript('PRAGMA application_id=0x434C4447;'+DB_SCHEMA)
        with con:
            con.execute('BEGIN IMMEDIATE')
            stats={}
            if args.action=='import':
                stats=ingest(con,(row for path in args.files for row in parse(path)))
            elif args.action=='decide':
                decide(con,args.id,args.kind,args.original)
            rows=current(con)
            summary=aggregate(rows)
            if args.action=='list':
                print(json.dumps([r for r in rows if r[1][:7]==args.month],ensure_ascii=False))
                return
            if args.action=='report':
                dest=args.out.resolve()
                require(dest.suffix.lower()=='.html','报告须使用 .html 文件名')
                require(args.replace or not dest.exists(),'报告已存在，请改名或显式指定 --replace')
                dest.parent.mkdir(parents=True,exist_ok=True)
                with tempfile.NamedTemporaryFile('w',encoding='utf-8',dir=dest.parent,delete=False) as f:
                    f.write(render(summary))
                os.replace(f.name,dest)
            print(json.dumps(dict(mode=('written' if commit else 'preview') if mutate else 'report',
                                  rows=len(rows),pending=len(summary['pending']),**stats),ensure_ascii=False))


if __name__=='__main__':
    try:
        main()
    except (ValueError, OSError, sqlite3.Error, ArithmeticError) as err:
        sys.exit(str(err))
