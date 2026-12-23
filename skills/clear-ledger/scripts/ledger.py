"""Personal ledger • local Python 3.10+, integer cents, SQLite and a portable report."""
import argparse
import insights as ai
import vault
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
    require(date.fromisoformat(day).isoformat()==day and 1900<=int(day[:4])<9999, '日期须为 YYYY-MM-DD')
    return ref,day,kind,money(value),category or '未分类',orig


def native_id(source, serial):
    return source+'-'+hashlib.sha256(serial.encode()).hexdigest()[:20]


def convert(raw, source, payments=None, refunded=None):
    raw = [str(x).strip() if x is not None else '' for x in raw]
    if source in ('standard','rich','bank'):
        require(len(raw)==(6 if source=='standard' else 10),'请检查扩展列')
        raw=raw[:6]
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
    if source=='wx' and kind=='refund':
        group='红包退回' if '红包' in group else '转账退回' if '转账' in group else '消费退款'
    if source=='wx' and side=='支出' and ('红包' in group or '群收款' in group):
        kind='expense'
    if re.fullmatch(r'[￥¥]?0(?:[.]00?)?',amount):
        return
    # No party, account, payment instrument or unredacted order number in the database.
    key=native_id(source,serial)
    return normalized([key, day[:10], kind, amount, group, original])


def check_totals(raw,source,preamble):
    # Only verify recognized exporter summaries. Variations require manual reconciliation.
    cleaned=[[str(v).strip() if v is not None else '' for v in r] for r in raw if any(str(x or '').strip() for x in r)]
    count=re.search(r'共\s*(\d+)\s*笔',preamble)
    if count:
        require(int(count[1])==len(cleaned),'表头笔数与明细不一致')
    def amount(v):
        return 0 if re.fullmatch(r'[￥¥]?0(?:[.]00?)?',v) else money(v)
    ali=source=='ali'
    for side in ['支出','收入','不计收支' if ali else '/']:
        total=re.search(re.escape(side)+r'[：:]\s*(\d+)笔\s*([.\d,]+)元',preamble)
        if not total:continue
        group=[r for r in cleaned if r[4+ali]==side]
        value=sum(amount(r[5+ali]) for r in group)
        if ali and side=='支出':
            value-=sum(amount(x[6]) for x in cleaned if x[1]=='退款' and x[8]=='退款成功')
        if ali and side=='收入':
            value-=sum(amount(x[6]) for x in group if x[8]=='交易关闭')
        require((len(group),value)==(int(total[1]),amount(total[2])),'导出文件的笔数或金额汇总不符，请检查退款与导出范围')

def parse(path,info=None,ranges=None,pointers=None,counters=None):
    if path.suffix.lower() not in ('.csv','.xlsx'):
        raise ValueError('请直接导出 CSV 或 Excel (.xlsx)，银行流水按模板整理')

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
    sheet=hashlib.sha256(path.read_bytes()).hexdigest()[:8] if pointers is not None else ''
    for start,line in enumerate(raw):
        header=[str(v).strip() for v in line]
        if header==COLUMNS+ai.FIELDS:
            source='rich'
            break
        if header==['流水号','日期','类型','金额','分类','原单','商户','商品说明','支付方式','渠道交易号']:
            source='bank'
            break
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
    name={'wx':'微信','ali':'支付宝','bank':'银行','rich':'标准表','standard':'标准表'}[source]
    preamble=' '.join(''.join(str(v or '') for v in r) for r in raw[:start])
    if ranges is not None and source in ('wx','ali'):
        times=re.findall(r'(\d{4}-\d\d-\d\d)[ T](\d\d:\d\d:\d\d)',preamble)
        if len(times)>=2 and times[0]<times[1]:
            from datetime import timedelta
            a,b=times[:2]
            begin=date.fromisoformat(a[0])+timedelta(days=int(a[1]!='00:00:00'))
            end=date.fromisoformat(b[0])-timedelta(days=int(b[1]!='23:59:59'))
            if begin<=end:ranges.append((begin.isoformat(),end.isoformat(),name))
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
            values=[str(x).strip() if x is not None else '' for x in row]
            if source in ('rich','bank'):
                values[1]=values[1].removesuffix(' 00:00:00')
                if source=='bank':
                    values[2]={'支出':'expense','收入':'income','转入':'in','转出':'out','退款':'refund','排除':'ignore'}.get(values[2],values[2])
                    if values[0]:values[0]=native_id('bank',values[0])
                    if values[5]:values[5]=native_id('bank',values[5])
            if source in ('wx','ali','bank'):
                serial_pos={'wx':8,'ali':9,'bank':0}[source]
                require(len(row)>serial_pos and not isinstance(row[serial_pos],float),'编号须为文本')
                if isinstance(row[serial_pos],int):
                    require(len(str(row[serial_pos]))<=15,'编号精度不可靠')
            item=convert(values,source,payments,refunded)
            if item and info is not None:
                if source in ('wx','ali'):
                    ali=source=='ali'
                    require(re.fullmatch(r'\d{4}-\d{2}-\d{2}(?:[ T]\d\d:\d\d:\d\d(?:\.\d+)?)?',values[0]),'交易日期格式有误')
                    status=values[7+ali]
                    serial=values[8+ali]
                    origin=native_id('ali',serial.split('_')[0]) if ali and item[2]=='refund' and re.fullmatch(r'\d{12,}_.+',serial) else ''
                    fact=ai.facts(item,name,values[2],values[3+ali],values[6+ali],serial,status,values[0],origin)
                else:
                    fact=ai.facts(item,name,*values[6:])
                require(item[0] not in info or info[item[0]]==fact,'同一编号的交易线索冲突')
                info[item[0]]=fact
                if pointers is not None:pointers.append((item[0],sheet,n))
        except (ValueError,ArithmeticError) as err:
            raise ValueError(f'第 {n} 行未通过校验，核对日期、状态、金额、方向和稳定编号') from err
        if item:
            result.append(item)
    if source in ('wx','ali'):
        check_totals(raw[start+1:],source,preamble)
    if counters is not None:
        n=sum(any(str(v or '').strip() for v in r) for r in raw[start+1:])
        counters['sourceRows']+=n
        counters['skipped']+=n-len(result)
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


def raw_current(con):
    return list(con.execute("""SELECT i.id,day,coalesce(d.kind,i.kind),cents,category,
        coalesce(d.original,i.original) FROM items i LEFT JOIN decisions d
        ON d.n=(SELECT max(n) FROM decisions WHERE id=i.id) ORDER BY day,i.id"""))


def resolved(con):
    meta=ai.evidence(con)
    changed={x[0] for x in con.execute('select id from decisions group by id having max(n) not in (select n from resets)')}
    rows=ai.classify(con,raw_current(con),meta)
    rows,mirrors,checks=ai.compare(rows,meta,changed)
    return ai.refunds(rows,meta,changed),meta,mirrors,checks

def current(con):
    return resolved(con)[0]

def analyze(con):
    rows,meta,mirrors,checks=resolved(con)
    coverage=con.execute('select * from coverage order by source,start').fetchall()
    return rows,ai.enrich(aggregate(rows),rows,meta,mirrors,checks,coverage)

def load_files(con,files,period=None):
    entries=[]
    info={}
    ranges=[]
    pointers=[]
    counts=Counter()
    for path in files:
        old=len(ranges)
        inputs=parse(path,info,ranges,pointers,counts)
        if period:
            a,b=period
            require(date.fromisoformat(a)<=date.fromisoformat(b) and all(a<=r[1]<=b for r in inputs),'账期未覆盖文件中的交易')
            ranges[old:]=[(a,b,info[inputs[0][0]][1])]
        elif len(ranges)==old:
            ranges.append(('','',info[inputs[0][0]][1]))
        entries.extend(inputs)
    stats=ingest(con,entries)
    stats.update(counts)
    for i,fact in info.items():
        old=con.execute('select * from details where id=?',(i,)).fetchone()
        # A later export can mark a previously paid order fully refunded.
        if old and old!=fact and old[1]=='微信' and old[:7]+old[8:]==fact[:7]+fact[8:] and (not old[7] or not fact[7]):
            if not old[7]:
                con.execute('update details set status=? where id=?',(fact[7],i))
            continue
        require(not old or old==fact,'同编号的来源或辅助信息发生变化，请核对原件')
        con.execute('insert or ignore into details values(?,?,?,?,?,?,?,?,?,?,?)',fact)
    con.executemany('insert or ignore into pointers values(?,?,?)',pointers)
    con.executemany('insert or ignore into coverage values(?,?,?)',ranges)
    return stats

def ingest(con, entries):
    added=duplicate=0
    for row in entries:
        exists=con.execute('SELECT * FROM items WHERE id=?',(row[0],)).fetchone()
        if exists:
            if row[0].startswith('ali-') and row[2]=='refund' and exists[:5]==row[:5] and not (row[5] and exists[5]):
                row=exists
            require(exists==row,'同编号内容冲突，整批取消，请核对导出版本')
            duplicate+=1
        else:
            con.execute('INSERT INTO items VALUES (?,?,?,?,?,?)',row)
            added+=1
    return dict(added=added,duplicate=duplicate)


def decide(con, ref, kind, original):
    row=con.execute('SELECT * FROM items WHERE id=?',(ref,)).fetchone()
    require(row is not None,'待核记录不存在')
    reset=kind=='reset'
    if reset:
        require(not original,'恢复原值时请勿指定原单')
        kind,original=row[2],row[5]
    else:
        allowed={'expense','out','ignore'} if row[2] in ('expense','out') else CREDITS|{'income','ignore','in'}
        require(row[2] not in ('ignore','income') and kind in allowed,'不能改变原始收付方向')
        require(bool(original)==(kind in CREDITS),'退款、AA、报销均需指定原单')
    cursor=con.execute('INSERT INTO decisions(id,kind,original) VALUES(?,?,?)',(ref,kind,original))
    if reset:
        con.execute('insert into resets values(?)',(cursor.lastrowid,))


def render(summary,pwd=None):
    payload=json.dumps(summary,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
    if pwd is not None:
        payload=json.dumps(vault.seal(payload.encode(),pwd))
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
    imp.add_argument('--period',nargs=2,metavar=('FROM','TO'))
    lab=cmd.add_parser('label')
    lab.add_argument('id')
    lab.add_argument('category',nargs='?',default='')
    lab.add_argument('--scope',choices=['once','merchant','forget','reset'],default='once')
    cmd.add_parser('review').add_argument('--month',required=True)
    cmd.add_parser('audit')
    cmd.add_parser('push').add_argument('--folder',required=True,type=Path)
    cmd.add_parser('pull').add_argument('--from-file',required=True,type=Path)
    for p in (imp,fix,lab):
        p.add_argument('--apply',action='store_true')
    report=cmd.add_parser('report')
    report.add_argument('--lock',action='store_true')
    report.add_argument('--comment',type=Path,help='JSON object of month to private review text')
    report.add_argument('--out',type=Path,required=True)
    report.add_argument('--replace',action='store_true')
    cmd.add_parser('list').add_argument('--month',required=True)
    args=parser.parse_args()
    os.umask(0o077)
    db=args.db.resolve()
    require(db.suffix in ('.sqlite3','.sqlite','.db'),'数据库文件使用 .sqlite3、.sqlite 或 .db')
    if args.action=='pull':
        print(json.dumps(vault.pull(args.from_file,db,vault.password()),ensure_ascii=False))
        return
    mutate=args.action in ('import','decide','label')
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
        con.executescript('PRAGMA application_id=0x434C4447;'+DB_SCHEMA+ai.SCHEMA)
        if args.action=='push':
            print(json.dumps(vault.push(con,args.folder,vault.password(True)),ensure_ascii=False))
            return
        with con:
            con.execute('BEGIN IMMEDIATE')
            stats={}
            if args.action=='import':
                stats=load_files(con,args.files,args.period)
            elif args.action=='label':
                ai.label(con,args.id,args.category,args.scope)
            elif args.action=='decide':
                decide(con,args.id,args.kind,args.original)
            rows,summary=analyze(con)
            if args.action=='review':
                print(json.dumps(ai.brief(summary,args.month),ensure_ascii=False))
                return
            if args.action=='audit':
                print(json.dumps({k:summary[k] for k in ('coverage','mirrors','checks','alerts','pending')},ensure_ascii=False))
                return
            stats.update(mirrors=len(summary['mirrors']),possibleDuplicates=len(summary['checks']))
            if args.action=='label':
                stats['scope']=args.scope
                stats['category']=next(r[4] for r in rows if r[0]==args.id)
                stats['sameSeller']=con.execute("select count(*) from details where seller!='' and seller=(select seller from details where id=?)",(args.id,)).fetchone()[0]

            if args.action=='list':
                print(json.dumps([r for r in rows if r[1][:7]==args.month],ensure_ascii=False))
                return
            if args.action=='report':
                if args.comment:
                    notes=json.loads(args.comment.read_text(encoding='utf8'))
                    require(isinstance(notes,dict) and all(k in {m['month'] for m in summary['months']} and isinstance(v,str) and len(v)<=1200 for k,v in notes.items()),'点评格式不符')
                    summary['notes']=notes
                require(summary['months'],'没有参与汇总的交易')
                content=render(summary,vault.password(True) if args.lock else None)
                dest=args.out.resolve()
                require(dest.suffix.lower()=='.html','报告须使用 .html 文件名')
                require(args.replace or not dest.exists(),'报告已存在，请改名或显式指定 --replace')
                dest.parent.mkdir(parents=True,exist_ok=True)
                with tempfile.NamedTemporaryFile('w',encoding='utf-8',dir=dest.parent,delete=False) as f:
                    f.write(content)
                try:
                    if args.replace:
                        os.replace(f.name,dest)
                    else:
                        os.link(f.name,dest)
                finally:
                    Path(f.name).unlink(missing_ok=True)
            print(json.dumps(dict(mode=('written' if commit else 'preview') if mutate else 'report',
                                  rows=len(rows),pending=len(summary['pending']),**stats),ensure_ascii=False))


if __name__=='__main__':
    try:
        main()
    except ImportError:
        sys.exit('加密需要安装 cryptography')
    except (ValueError, OSError, sqlite3.Error, ArithmeticError) as err:
        sys.exit(str(err))
