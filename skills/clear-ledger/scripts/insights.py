"""Local enrichment and evidence. No party names, descriptions or account numbers in output."""
import re
from datetime import date, datetime, timedelta
from collections import defaultdict, Counter
from statistics import median
from hashlib import sha256

FIELDS = ['merchant','description','method','reference']
SCHEMA = """
CREATE TABLE IF NOT EXISTS details (
 id TEXT PRIMARY KEY REFERENCES items(id), source TEXT, seller TEXT, card TEXT,
 ticket TEXT, title TEXT, hint TEXT, status TEXT, stamp TEXT, origin TEXT, topic TEXT);
CREATE TABLE IF NOT EXISTS pointers (
 id TEXT REFERENCES items(id), sheet TEXT, line INTEGER, PRIMARY KEY(id,sheet));
CREATE TABLE IF NOT EXISTS resets (
 n INTEGER PRIMARY KEY REFERENCES decisions(n));
CREATE TABLE IF NOT EXISTS labels (
 n INTEGER PRIMARY KEY,id TEXT REFERENCES items(id),category TEXT,scope TEXT);
CREATE TABLE IF NOT EXISTS coverage (
 start TEXT, end TEXT, source TEXT, PRIMARY KEY(start,end,source));
"""
PATTERNS = [
 ('订阅服务','订阅','连续包月|连续包年|自动续|自动扣费|会员续费|包月|包年|月度会员|季度会员|年度会员|订阅|VIP会员|基础会员|大会员|会员年卡|会员月卡|会员季卡|VIP.{0,6}(?:月卡|年卡|季卡)|subscription'),
 ('游戏与虚拟商品','游戏','游戏|点券|皮肤礼包|虚拟商品|虚拟物品|月卡|steam purchase|手游|战令'),
 ('交通出行','出行','地铁|出行|公交|打车|单车|网约车|出租车|顺风车|滴滴出行|停车费|加油站|铁路|高铁|机票|行程费'),
 ('餐饮','咖啡茶饮','咖啡|coffee|奶茶|茶饮|喜茶|蜜雪|星巴克|霸王茶姬'),
 ('餐饮','餐食','餐饮|外卖|快餐|炒饭|牛肉粉|米粉|酸辣粉|炒粉|乳品|蛋糕|面馆|卤味|卤菜|鸡排|轻食|烧腊|米线|火锅|烤肉|餐厅|美食|牛肉面|小吃|肯德基|汉堡|饭店|食堂|烧烤|烘焙|水饺|甜品|披萨|鸡米饭|寿司'),
 ('医疗健康','医药','药房|医院|医疗|挂号|门诊|药店|诊所'),
 ('住房物业','居住','租房缴费|物业费|水电费|燃气费|房屋租赁'),
 ('宠物','宠物','猫粮|狗粮|宠物|猫砂'),
 ('运动健身','健身','健身|游泳馆|瑜伽|羽毛球馆'),
 ('教育学习','学习','课程|电子书|培训费|书店|学费|教材'),
 ('日用百货','日用','超市|便利店|百货|纸巾|生鲜|菜市场'),
 ('数码电器','数码','耳机|键盘|显示器|鼠标|充电器|充电宝'),
 ('休闲娱乐','休闲','电影院|影城|演唱会|门票|景区|乐园'),
 ('通讯缴费','通信','话费充值|流量充值|中国移动|中国联通|中国电信'),
 ('旅行住宿','住宿','酒店预订|酒店住宿|客栈|民宿|旅行社'),
 ('购物','零售','旗舰店|商城|京东|拼多多|淘宝|电商|购物'),
]
SERVICES='网易云音乐|腾讯视频|爱奇艺|哔哩哔哩|优酷|百度网盘|QQ音乐|酷狗音乐|芒果TV|云空间|视频会员|音乐会员|网盘会员|云存储|影音会员|读书会员|Spotify|Netflix'
BROAD={'微信','微信支付','淘宝','天猫','支付宝','美团','饿了么','腾讯','拼多多','京东','其他','未知','商户','测试','/','-'}
def digest(v):
    return sha256(v.encode()).hexdigest()[:24] if v else ''
def compact(v):
    return re.sub(r'[\s（）()\-]','',v).casefold()

def facts(row,source,merchant='',description='',method='',reference='',status='',stamp='',origin=''):
    key,day,kind,value,group,_=row
    merchant=compact(merchant)
    seller=digest(merchant) if merchant and merchant not in BROAD else ''
    card=compact(method).replace('借记卡','储蓄卡')
    card=digest(card) if re.fullmatch(r'.{2,24}卡\d{4}',card) else ''
    ticket=digest(reference) if re.fullmatch(r'[a-zA-Z0-9_.:-]{8,100}',reference) else ''
    text=description+' '+merchant+' '+group
    sale=bool(re.search('会员购|会员商城|会员价|会员专享|会员折扣|VIP限定|VIP专属|VIP优惠|会员店|商品券|限量版|手办|实物周边',text,re.I))
    hint=title=topic=''
    if kind=='expense':
        for cat,label,pattern in PATTERNS:
            if re.search(pattern,text,re.I):
                hint,title=cat,label
                break
        if not hint and group in ('商户消费','消费-其他','扫二维码付款'):
            if re.search('美团|饿了么',merchant):
                hint,title='本地生活待细分','平台订单'
        service=re.search(SERVICES,text,re.I)
        if sale and not re.search('连续包月|连续包年|自动续费|会员续费',description):
            if hint in ('','订阅服务') or '会员购' in merchant:
                hint,title='购物','零售'
        elif service and (hint=='订阅服务' or re.search('开通会员|开通VIP|会员服务|付费会员|续费|大会员|会员卡',text,re.I)):
            hint= '订阅服务'
            title=service[0]
        if hint=='订阅服务':
            topic=title if title!='订阅' else '订阅'
    if source=='微信' and status in ('已全额退款','对方已退还') and method not in ('','/','-'):
        family='红包' if '红包' in group else '转账' if '转账' in group else '消费'
        status='退清'+family+digest(compact(method))
    else:
        status=''
    return (key,source,seller,card,ticket,title,hint,status,stamp,origin,topic)

def evidence(con):
    names=[x[1] for x in con.execute('pragma table_info(details)')]
    records={r[0]:dict(zip(names,r)) for r in con.execute('select * from details')}
    for ref,sheet,line in con.execute('select id,sheet,line from pointers order by rowid'):
        records[ref].setdefault('at',f'{sheet} · 第 {line} 行')
    return records

def label(con,ref,category,scope):
    r=con.execute('select kind,seller from items left join details using(id) where id=?',(ref,)).fetchone()
    if not r or r[0] not in ('out','expense'):
        raise ValueError('仅可分类支出')
    if scope in ('merchant','forget') and not r[1]:
        raise ValueError('缺少具体商户标记，不保存通用规则')
    if scope in ('once','merchant') and not (category.strip() and len(category)<=36):
        raise ValueError('请提供 1 至 36 字的分类')
    con.execute('insert into labels(id,category,scope) values(?,?,?)',(ref,category.strip(),scope))

def classify(con,rows,info):
    manual,rules={},{}
    for ref,cat,scope in con.execute('select id,category,scope from labels order by n'):
        seller=info.get(ref,{}).get('seller')
        if scope in ('merchant','forget') and seller:
            rules[seller]=cat if scope=='merchant' else ''
        if scope!='forget':
            manual[ref]=cat
    result=[]
    for ref,day,k,value,category,orig in rows:
        f=info.get(ref,{})
        if k=='expense':
            direct=manual.get(ref)
            learned=rules.get(f.get('seller'))
            if direct:
                category=direct
                f['why']='手动指定'
            elif learned:
                category=learned
                f['why']='已确认的商户规则'
            elif f.get('hint') and f['source']!='标准表':
                category=f['hint']
                f['why']='关键词初分'
            if not direct and not learned and f.get('source')!='标准表' and category in ('商户消费','消费-其他','扫二维码付款','快捷支付','其他'):
                category='待细分'
        result.append((ref,day,k,value,category,orig))
    return result

def compare(rows,meta,changed):
    """One bank mirror requires a unique reference on each side, never just same-day amounts."""
    lookup=defaultdict(list)
    tickets=Counter()
    for ref,d,k,v,c,o in rows:
        f=meta.get(ref,{})
        if f.get('ticket'):
            tickets[f['ticket']]+=1
        if k in ('ignore','income') or f.get('source') not in ('微信','支付宝','标准表'):
            continue
        lookup[(d,v,k in ('expense','out'))].append(ref)
    mirrors,check={},[]
    for ref,d,k,v,c,o in rows:
        f=meta.get(ref,{})
        if k in ('ignore','income') or f.get('source')!='银行' or o:
            continue
        hits=[]
        for peer in lookup[(d,v,k in ('expense','out'))]:
            g=meta[peer]
            if f['card'] and g['card'] and f['card']!=g['card']:
                continue
            matched=[label for field,label in [('ticket','渠道交易号'),('card','付款卡'),('seller','商户')]
                     if f[field] and f[field]==g[field]]
            if not matched:
                continue
            if '渠道交易号' in matched and tickets[f['ticket']]==2 and ref not in changed:
                mirrors[ref]=peer
                break
            hits.append([peer,'、'.join(matched)])
        if hits and ref not in mirrors and ref not in changed:
            check.append(dict(id=ref,date=d,cents=v,hits=hits[:5]))
    # A previously confirmed payment with linked credits must not disappear silently.
    return [(i,d,'ignore' if i in mirrors else k,v,c,o) for i,d,k,v,c,o in rows],mirrors,check

def refunds(rows,meta,changed):
    index={x[0]:x for x in rows}
    assigned=Counter()
    possible={}
    reverse=Counter()
    for i,d,k,v,c,o in rows:
        if o:
            assigned[o]+=v
    for i,d,k,v,c,o in rows:
        f=meta.get(i,{})
        if k!='refund' or o or i in changed:
            continue
        original=f.get('origin')
        if original and original in index and index[original][2]=='expense':
            possible[i]=[original]
        elif f.get('source')=='微信' and f.get('status'):
            hits=[]
            for j,day,kind,value,_,_ in rows:
                g=meta.get(j,{})
                if kind not in ('expense','out') or v!=value or not g or g['source']!='微信' or g['status']!=f['status'] or j in changed:
                    continue
                delta=datetime.fromisoformat(f['stamp'])-datetime.fromisoformat(g['stamp'])
                if timedelta()<=delta<=timedelta(hours=48) and not assigned[j]:
                    hits.append(j)
            possible[i]=hits
            reverse.update(hits)
    matched={i:h[0] for i,h in possible.items() if len(h)==1 and reverse[h[0]]<=1}
    cleared=set(matched.values())
    out=[]
    for i,d,k,v,c,o in rows:
        if i in cleared and k=='out':
            k,c='expense','已全额退回'
        out.append((i,d,k,v,c,matched.get(i,o)))
    return out

def distance(a,b):
    return (date.fromisoformat(b)-date.fromisoformat(a)).days

def enrich(summary,rows,meta,mirrors,checks,coverage):
    receipts=defaultdict(list)
    for i,d,k,v,c,o in rows:
        if o: receipts[o].append((i,d,v))
    items=[]
    for i,d,k,v,c,o in rows:
        if k in ('income','ignore'):continue
        f=meta.get(i,{})
        item=dict(id=i,date=d,kind=k,cents=v,category=c,original=o,at=f.get('at',''),
                  title=f.get('title',''),source=f.get('source','标准表'),reason=f.get('why',''))
        if k=='expense':
            item['cost']=v-sum(x[2] for x in receipts[i])
            item['credits']=receipts[i]
        items.append(item)
    orders=[x for x in items if x.get('cost',0)>0]
    byday=defaultdict(list)
    for x in orders:
        byday[date.fromisoformat(x['date'])].append(x)
    for p in summary['pending']:
        if p['kind'] not in ('in','refund'):continue
        rank=[]
        end=date.fromisoformat(p['date'])
        window=31 if p['kind']=='refund' else 8
        candidates=(x for n in range(window) for x in byday.get(end-timedelta(days=n),[]))
        for x in candidates:
            gap=distance(x['date'],p['date'])
            if x['cost']<p['cents']:continue
            share=next((n for n in range(1,9) if abs(x['cents']-n*p['cents'])<=n//2),0)
            if not share or (p['kind']=='refund' and share!=1):continue
            if share>1 and p['cents']<500:continue
            food=bool(re.search('餐饮|聚餐|旅行|聚会|出行|游玩|娱乐',x['category']))
            reason='等额' if share==1 else f'约为原单的 1/{share}'
            rank.append((gap+ (0 if food else 2),x['id'],reason+f' · 相隔 {gap} 天'))
        p['links']=[dict(id=i,why=why) for _,i,why in sorted(rank)[:3]]
    periodic=[]
    buckets=defaultdict(list)
    services=defaultdict(list)
    for x in orders:
        f=meta.get(x['id'],{})
        topic=f.get('topic')
        if topic or x['category']=='订阅服务':
            periodic.append(dict(kind='订阅关键词',ids=[x['id']],date=x['date'],cents=x['cost']))
        service=topic if topic and topic!='订阅' else f.get('seller')
        if service:
            buckets[(service,x['cost'])].append(x)
        if topic and topic!='订阅':
            services[topic].append(x)
    for service,items_for_service in services.items():
        recent=[]
        for hit in sorted(items_for_service,key=lambda x:x['date']):
            recent=[a for a in recent if distance(a['date'],hit['date'])<25]
            overlap=next((a for a in reversed(recent) if a['source']!=hit['source'] or a['cost']!=hit['cost']),None)
            if overlap:
                periodic.append(dict(kind='同服务多次购买',ids=[overlap['id'],hit['id']],date=hit['date'],cents=hit['cost']))
            recent.append(hit)
    for key,b in buckets.items():
        b.sort(key=lambda r:r['date'])
        topic=any(meta[x['id']].get('topic') for x in b)
        for a,x in zip(b,b[1:]):
            if distance(a['date'],x['date'])<=(3 if topic else 0):
                periodic.append(dict(kind='短期重复扣款' if topic else '同商户同日同额',ids=[a['id'],x['id']],date=x['date'],cents=x['cost']))
        chain=[]
        for x in b:
            if chain and distance(chain[-1]['date'],x['date'])<=3:continue
            if chain and not (25<=distance(chain[-1]['date'],x['date'])<=35):
                chain=[]
            chain.append(x)
            if len(chain)>=3:
                periodic.append(dict(kind='近似每月同额',ids=[q['id'] for q in chain[-3:]],date=x['date'],cents=x['cost']))
    history=defaultdict(list)
    for x in sorted(orders,key=lambda y:y['date']):
        day=date.fromisoformat(x['date'])
        recent=[(d,v) for d,v in history[x['category']] if d>=day-timedelta(days=90)]
        history[x['category']]=recent+[(day,x['cost'])]
        prior=[v for d,v in recent if d<day]
        if len(prior)>=5 and x['cost']>=max(10000,4*median(prior)):
            periodic.append(dict(kind='高于近 90 天同类中位数',ids=[x['id']],date=x['date'],cents=x['cost'],baseline=int(median(prior))))
    summary.update(items=items,alerts=periodic,mirrors=mirrors,checks=checks,coverage=coverage)
    for m in summary['months']:
        month=m['month']
        first=date.fromisoformat(month+'-01')
        last=(first.replace(day=28)+timedelta(days=4)).replace(day=1)-timedelta(days=1)
        previous=(first-timedelta(days=1))
        sources={s for a,b,s in coverage}
        # Date ranges come from export headers or explicit metadata, never infer full coverage from activity.
        def covered(start,end):
            return bool(sources) and all(any(s==source and a<=start and b>=end for a,b,s in coverage) for source in sources)
        m['full']=covered(first.isoformat(),last.isoformat())
        m['prev']=previous.isoformat()[:7]
        m['comparable']=m['full'] and covered(previous.replace(day=1).isoformat(),previous.isoformat())
        a=dict(m['groups'])
        before=next((dict(q['groups']) for q in summary['months'] if q['month']==m['prev']),None)
        if before is None:
            m['comparable']=False
        delta=[(c,a.get(c,0)-before.get(c,0)) for c in sorted(set(a)|set(before or {}))] if before is not None else []
        m['changes']=sorted(delta,key=lambda z:-abs(z[1]))[:3] if m['comparable'] else []
        m['previousCost']=sum(before.values()) if m['comparable'] else None
        m['count']=sum(x['date'].startswith(month) for x in orders)
        m['days']=len(set(x['date'] for x in orders if x['date'].startswith(month)))
        m['checkCount']=sum(x['date'].startswith(month) for x in checks)
    return summary

def brief(summary,month):
    m=next((dict(x) for x in summary['months'] if x['month']==month),None)
    if not m: raise ValueError('该月没有参与统计的记录')
    m['groups']=m['groups'][:8]
    top=sorted((x for x in summary['items'] if x.get('cost',0)>0 and x['date'].startswith(month)),key=lambda x:-x['cost'])[:3]
    m['largest']=[(x['date'],x['category'],x['cost']) for x in top]
    m['avg']=(m['cost']+m['count']//2)//m['count'] if m['count'] else 0
    m['alerts']=dict(Counter(a['kind'] for a in summary['alerts'] if a['date'].startswith(month)))
    m['possibleCredits']=sum(bool(p.get('links')) for p in summary['pending'] if p['date'].startswith(month))
    return {'unit':'分','month':m,'basis':'按订单月扣除已关联回款。未确认的转账不计入自付。来源覆盖不明时不作整月对比。'}
