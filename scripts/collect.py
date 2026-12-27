#!/usr/bin/env python3
"""Optional read-only X API import. Never used to open a provided ZIP."""
import argparse, datetime as dt, json, os, re, sys, zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from zoneinfo import ZoneInfo

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*a,**kw):
        return None

def api(path, **params):
    tok=os.environ.get('X_BEARER_TOKEN')
    if not tok: raise ValueError("没有可用的 X_BEARER_TOKEN。可改用已有机器人的当日 ZIP。")
    url='https://api.x.com/2/users/'+path+'?'+urlencode(params)
    req=Request(url,headers={'Authorization':'Bearer '+tok})
    with build_opener(NoRedirect).open(req,timeout=35) as resp:
        result=json.load(resp)
    if 'data' not in result and result.get('errors'):
        raise ValueError("X 未返回可用数据，请检查授权、账号和日期")
    return result

def window(date,zone):
    tz=ZoneInfo(zone)
    day=(dt.datetime.now(tz).date()-dt.timedelta(days=1) if date=='yesterday' else dt.date.fromisoformat(date))
    def utc(d):
        return dt.datetime.combine(d,dt.time(),tz).astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    return day.isoformat(),utc(day),utc(day+dt.timedelta(days=1))

def pages(owner,start,end,kind):
    params=dict(max_results=100,start_time=start,end_time=end,expansions='author_id,entities.mentions.username,in_reply_to_user_id')
    params.update({'tweet.fields':'author_id,created_at,entities,in_reply_to_user_id,referenced_tweets','user.fields':'id,name,username,profile_image_url'})
    used=set()
    while True:
        reply=api(owner+'/'+kind,**params)
        yield reply
        token=reply.get('meta',{}).get('next_token')
        if not token:break
        if token in used or len(used)>=99:raise ValueError("X 分页异常，无法确认完整性")
        params['pagination_token']=token
        used.add(token)

def aggregate(owner,streams):
    profiles={};lookup={};events=set();issues=Counter();counts={}
    for kind,stream in streams:
        for batch in stream:
            issues['api_errors']+=len(batch.get('errors') or [])
            for u in batch.get('includes',{}).get('users',[]):
                if not re.fullmatch('[a-zA-Z0-9_]{1,32}',u.get('username','')):continue
                uid=str(u['id'])
                profiles[uid]=u
                lookup[u['username'].lower()]=uid
            for t in batch.get('data',[]):
                if any(r.get('type')=='retweeted' for r in t.get('referenced_tweets',[])):continue
                author=str(t.get('author_id',''))
                if not author:
                    issues['unresolved']+=1;continue
                if kind=='mentions':
                    targets={author}
                    field='inbound_count'
                else:
                    if author!=owner:continue
                    field='outbound_count'
                    targets=set()
                    if t.get('in_reply_to_user_id'):targets.add(str(t['in_reply_to_user_id']))
                    for m in t.get('entities',{}).get('mentions',[]):
                        uid=lookup.get(m.get('username','').lower()) or m.get('id')
                        if uid:targets.add(str(uid))
                        else:issues['unresolved']+=1
                for uid in targets-{owner}:
                    key=(str(t['id']),uid,field)
                    if key in events:continue
                    events.add(key)
                    counts.setdefault(uid,Counter())[field]+=1
    rows=[]
    for uid,c in counts.items():
        if uid not in profiles:
            issues['unresolved']+=1;continue
        u=profiles[uid];name=u['username']
        rows.append(dict(user_id=uid,username=name,name=u.get('name') or name,avatar_url=u.get('profile_image_url') or '',
                         filename=name+'.jpg',inbound_count=c['inbound_count'],outbound_count=c['outbound_count']))
    return sorted(rows,key=lambda r:r['username'].lower()),+issues

def picture(row):
    url=row['avatar_url']
    if urlsplit(url).scheme!='https' or urlsplit(url).netloc!='pbs.twimg.com':return None
    for link in dict.fromkeys([url.replace('_normal.', '_400x400.'),url]):
        try:
            with build_opener(NoRedirect).open(link,timeout=12) as r:
                data=r.read((4<<20)+1)
                if len(data)<=4<<20 and data.startswith((b'\xff\xd8',b'\x89PNG',b'GIF8',b'RIFF')):return data
        except (OSError,ValueError):pass
    return None

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--user',required=True,help='Your X handle')
    p.add_argument('--date',default='yesterday',help='YYYY-MM-DD or yesterday')
    p.add_argument('--tz',required=True,help='IANA time zone')
    p.add_argument('--out-dir',required=True,type=Path)
    a=p.parse_args()
    user=a.user.lstrip('@')
    if not re.fullmatch('[a-zA-Z0-9_]{1,32}',user):p.error('用户名格式无效')
    day,start,end=window(a.date,a.tz)
    out=a.out_dir/(day+'-'+user+'-interaction-avatars.zip')
    if out.exists():p.error('该日文件已存在，请使用另一个目录')
    owner=str(api('by/username/'+user)['data']['id'])
    if not owner.isdecimal():raise ValueError('无效的用户编号')
    rows,issues=aggregate(owner,[(k,pages(owner,start,end,k)) for k in ('mentions','tweets')])
    if not rows:raise ValueError('指定日期无可用记录。请检查账号、时区、可访问时段和 X 权限。')
    if len(rows)>2500:raise ValueError('账号超过 2500 个，请分批处理')
    a.out_dir.mkdir(exist_ok=True,parents=True)
    import tempfile
    with tempfile.TemporaryDirectory(dir=a.out_dir) as tmp:
        target=Path(tmp)/out.name
        with zipfile.ZipFile(target,'w') as z,ThreadPoolExecutor(5) as pool:
            for row,data in zip(rows,pool.map(picture,rows)):
                if data:z.writestr(row['filename'],data)
                else:issues['missing_photos']+=1
            z.writestr('manifest.json',json.dumps(rows,ensure_ascii=False))
        target.rename(out)
    print(json.dumps(dict(input=str(out),day=day,timezone=a.tz,accounts=len(rows),warnings=issues,scope='可访问的 X 提及与本人发帖时间线，可能受可见性和历史上限影响'),ensure_ascii=False))
if __name__=='__main__':
    try:main()
    except HTTPError as e:sys.exit('X HTTP '+str(e.code)+'。请检查权限、余额或限流，未生成报告。')
    except (URLError,OSError,ValueError,KeyError) as e:sys.exit('采集失败 '+str(e))
