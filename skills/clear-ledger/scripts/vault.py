"""Explicit, immutable encrypted snapshots for a user-selected sync folder."""
import os, base64, getpass, hashlib, json, sqlite3, sys, tempfile
from pathlib import Path
from contextlib import closing
from datetime import datetime,timezone
from secrets import token_hex

AAD=b'clear-ledger-v1'
ITER=600000

def password(confirm=False):
    if not sys.stdin.isatty():
        raise ValueError('请在自己的交互终端输入口令，勿发送至对话')
    key=getpass.getpass('本地加密口令（不会保存） ')
    if not key or (confirm and key!=getpass.getpass('再输入一次 ')):
        raise ValueError('口令为空或两次输入不一致')
    return key

def key_for(pwd,salt):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    return AESGCM(hashlib.pbkdf2_hmac('sha256',pwd.encode(),salt,ITER,32))

def seal(buf,pwd):
    salt,nonce=os.urandom(16),os.urandom(12)
    encrypted=key_for(pwd,salt).encrypt(nonce,buf,AAD)
    return base64.b64encode(salt+nonce+encrypted).decode()

def unseal(text,pwd):
    try:
        from cryptography.exceptions import InvalidTag
        b=base64.b64decode(text,validate=True)
        return key_for(pwd,b[:16]).decrypt(b[16:28],b[28:],AAD)
    except (ValueError,InvalidTag) as e:
        raise ValueError('口令不符或密文已损坏') from e

def check(con):
    if con.execute('pragma application_id').fetchone()[0]!=0x434C4447 or con.execute('pragma integrity_check').fetchall()!=[('ok',)]:
        raise ValueError('账本副本无效')
    return con.execute('select count(*) from items').fetchone()[0]

def publish(path,buf):
    path.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
        tmp.write(buf)
        tmp.flush()
        os.fsync(tmp.fileno())
    try:
        os.link(tmp.name,path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)

def push(con,folder,pwd):
    if not hasattr(con,'serialize'):raise ValueError('加密快照需要支持 serialize 的 Python 3.11+')
    count=check(con)
    raw=con.serialize()
    text=seal(raw,pwd)
    if unseal(text,pwd)!=raw: raise ValueError('写入前校验失败')
    name='ledger-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+token_hex(5)+'.clbak'
    publish(folder/name,text.encode())
    return {'snapshot':name,'rows':count,'cloud':'已写入本地目录，云端完成状态以同步客户端为准'}

def pull(src,dest,pwd):
    if src.suffix!='.clbak' or dest.exists():raise ValueError('选择 .clbak 文件，恢复到全新数据库')
    raw=unseal(src.read_text(encoding='ascii'),pwd)
    with closing(sqlite3.connect(':memory:')) as temp:
        if not hasattr(temp,'deserialize'):raise ValueError('恢复需要支持 deserialize 的 Python 3.11+')
        temp.deserialize(raw)
        count=check(temp)
    publish(dest,raw)
    return {'restored':True,'rows':count}
