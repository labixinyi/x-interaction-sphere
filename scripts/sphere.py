#!/usr/bin/env python3
"""Build a self-contained interaction globe. No external assets or network on import."""
import argparse, base64, csv, datetime, io, json, math, os, re, shutil, subprocess, sys, tempfile, zipfile
from pathlib import Path, PurePosixPath
from PIL import Image, ImageDraw, ImageOps

HERE = Path(__file__).resolve().parents[1]
MAX = 2500
def checked(path):
    p = PurePosixPath(str(path).replace("\\", "/"))
    if p.is_absolute() or ".." in p.parts or not p.parts or ":" in p.parts[0]:
        raise ValueError("不安全的文件名 " + str(path)[:80])
    return p

def read_source(path):
    # Never extract an input ZIP. Read only the manifest and the listed pictures.
    z = None
    try:
        if path.is_file() and zipfile.is_zipfile(path):
            z = zipfile.ZipFile(path)
            names={}
            if len(z.infolist()) > 12000: raise ValueError("ZIP 内文件过多")
            for entry in z.infolist():
                if entry.is_dir(): continue
                p = checked(entry.filename)
                if '__MACOSX' in p.parts or p.name.startswith('._'): continue
                if p in names: raise ValueError("ZIP 中存在重名文件 " + str(p))
                names[p] = entry
            def read(rel,cap):
                entry=names.get(rel)
                if entry is None: raise FileNotFoundError(str(rel))
                if entry.file_size>cap: raise ValueError("文件过大 " + str(rel))
                return z.read(entry)
        else:
            root = (path if path.is_dir() else path.parent).resolve()
            if path.is_dir():
                names = [PurePosixPath(f.name) for f in path.iterdir() if f.is_file()]
            elif path.suffix.lower() in ('.json','.csv'):
                names = [PurePosixPath(path.name)]
            else: raise ValueError("请输入头像 ZIP、包含清单的目录、JSON 或 CSV")
            def read(rel,cap):
                f = (root / rel).resolve()
                if root not in f.parents: raise ValueError("图片路径越界")
                if f.stat().st_size > cap: raise ValueError("文件过大 " + str(rel))
                return f.read_bytes()
        choices=[f for f in names if f.name.lower() in ('manifest.json','manifest.csv')]
        if not choices: choices=[f for f in names if f.suffix.lower() in ('.json','.csv')]
        if not choices: raise ValueError("缺少 manifest.json 或 manifest.csv")
        if len(set(f.with_suffix('') for f in choices))>1: raise ValueError("检测到多份清单，请分别导入")
        src=sorted(choices,key=lambda f:f.suffix.lower()!='.json')[0]
        txt=read(src,8<<20).decode('utf-8-sig')
        data=json.loads(txt) if src.suffix.lower()=='.json' else list(csv.DictReader(io.StringIO(txt)))
        if isinstance(data,dict): data=data.get('users')
        if not isinstance(data,list) or not data or len(data)>MAX:
            raise ValueError(f"清单必须包含 1 至 {MAX} 个账号")
        rows=[]; ids=set(); handles=set(); used=0
        for i,e in enumerate(data,1):
            if not isinstance(e,dict): raise ValueError(f"第 {i} 条记录格式有误")
            handle=str(e.get('username') or '').strip().lstrip('@')
            if not re.fullmatch('[a-zA-Z0-9_]{1,32}',handle): raise ValueError(f"第 {i} 条 username 无效")
            uid=e.get('user_id')
            if isinstance(uid, float): raise ValueError("请将长 ID 保存为字符串或整数")
            key=str(uid or handle.lower())
            if key in ids or handle.lower() in handles: raise ValueError("清单含重复账号 @"+handle)
            ids.add(key); handles.add(handle.lower())
            def count(field):
                v=str(e.get(field,'')).strip()
                if not re.fullmatch(r'[0-9]{1,9}',v): raise ValueError(f"@{handle} 的 {field} 需要非负整数")
                return int(v)
            a,b=count('inbound_count'),count('outbound_count')
            if a+b == 0: raise ValueError(f"@{handle} 的互动次数为零，请核对清单")
            fn=checked(e.get('filename') or handle+'.jpg')
            asset=src.parent/fn
            if z and asset not in names and fn in names: asset=fn
            name=str(e.get('name') or handle).strip()[:120]
            thumb=None
            try:
                raw=read(asset,16<<20)
                used+=len(raw)
                if used>500<<20: raise ValueError("头像文件总大小超过 500 MiB")
                with Image.open(io.BytesIO(raw),formats=['JPEG','PNG','WEBP','GIF']) as im:
                    if im.width * im.height > 24000000: raise ValueError("头像像素过多 "+str(fn))
                    im.draft('RGB',(320,320))
                    im=ImageOps.fit(ImageOps.exif_transpose(im).convert('RGBA'),(160,160),Image.Resampling.LANCZOS)
                    thumb=Image.new('RGB',im.size,'#22283d'); thumb.paste(im,mask=im.getchannel('A'))
            except (FileNotFoundError, OSError, SyntaxError):
                pass
            rows.append(dict(u=handle,n=name,a=a,b=b,im=thumb))
        return rows
    finally:
        if z: z.close()

def make_atlases(rows):
    # 12 by 12 tiles. No profile URLs, original IDs or EXIF in HTML.
    Image.init()
    result=[]
    for i in range(0,len(rows),144):
        batch=rows[i:i+144]
        sheet=Image.new('RGB',(min(len(batch),12)*160,math.ceil(len(batch)/12)*160),'#252842')
        for j,row in enumerate(batch):
            im=row.pop('im')
            if im is None:
                im=Image.new('RGB',(160,160),'#373553')
                d=ImageDraw.Draw(im)
                d.text((80,80),row['u'][0].upper(),anchor='mm',fill='#ddd7ff',font_size=84)
            sheet.paste(im,(j%12*160,j//12*160))
        buf=io.BytesIO()
        if "WEBP" in Image.SAVE:
            sheet.save(buf,'WEBP',quality=86,method=3); mime='webp'
        else:
            sheet.save(buf,'JPEG',quality=91); mime='jpeg'
        result.append('data:image/'+mime+';base64,'+base64.b64encode(buf.getvalue()).decode())
    return result

def js(value):
    return json.dumps(value,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c').replace('>',r'\u003e').replace('&',r'\u0026')

def export(html,png,mp4,args):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        config={'headless':True}
        if os.getenv('SPHERE_CHROME'): config['executable_path']=os.environ['SPHERE_CHROME']
        elif not Path(pw.chromium.executable_path).exists():
            for candidate in ('chromium','chromium-browser','google-chrome','/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'):
                if shutil.which(candidate): config['executable_path']=shutil.which(candidate); break
        br=pw.chromium.launch(**config)
        try:
            page=br.new_page(viewport={'width':1080,'height':1080},offline=True)
            page.goto(html.resolve().as_uri()+'#render')
            page.locator("#load").wait_for(state="hidden",timeout=20000)
            def frame(t,typ):
                s=page.evaluate('([t,k])=>window.renderSquare(t,k)',[t,typ])
                return base64.b64decode(s.split(',')[1])
            if png:
                png.write_bytes(frame(0,'png'))
            if not mp4: return
            ff=shutil.which('ffmpeg')
            if not ff:
                import imageio_ffmpeg
                ff=imageio_ffmpeg.get_ffmpeg_exe()
            frames=args.seconds*30
            with tempfile.TemporaryDirectory(dir=mp4.parent) as temp:
                tmp=Path(temp)/'video.mp4'
                command=[ff,'-hide_banner','-loglevel','error','-f','image2pipe','-framerate','30','-vcodec','mjpeg','-i','pipe:0','-an','-vcodec','libx264','-threads','4','-pix_fmt','yuv420p','-preset','fast','-crf','16','-movflags','+faststart',str(tmp)]
                with subprocess.Popen(command,stdin=subprocess.PIPE) as proc:
                    for i in range(frames):
                        proc.stdin.write(frame(i/frames,'jpeg'))
                    proc.stdin.close()
                    if proc.wait()!=0: raise RuntimeError("FFmpeg 编码失败")
                subprocess.run([ff,'-loglevel','error','-xerror','-i',str(tmp),'-f','null','-'],check=True)
                tmp.replace(mp4)
        finally: br.close()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('input',type=Path)
    p.add_argument('-o','--output',required=True,type=Path,help='Output HTML path')
    p.add_argument('--date',help='YYYY-MM-DD, otherwise read input filename')
    p.add_argument('--only',choices=['all','mutual','in','out'],default='all',help='Subset included in delivered files')
    p.add_argument('--top',type=int,help='Keep N most interactions after direction filtering')
    p.add_argument('--mode',choices=['classic','heat','direction'],default='classic')
    p.add_argument('--gold-over',type=int,help='Gold ring above this number of interactions')
    p.add_argument('--video',action='store_true',help='Also render square MP4')
    p.add_argument('--png',action='store_true',help='Also render a 2160x2160 PNG')
    p.add_argument('--seconds',type=int,default=16)
    p.add_argument('--force',action='store_true',help='Replace specified outputs')
    args=p.parse_args()
    html=args.output
    if html.suffix.lower()!='.html': p.error('输出文件须为 .html')
    if not (1<=args.seconds<=120): p.error('--seconds 取值 1 至 120')
    if args.top is not None and args.top<1: p.error('--top 必须大于 0')
    if args.gold_over is not None and args.gold_over<0: p.error('--gold-over 必须非负')
    mp4=html.with_suffix('.mp4') if args.video else None
    png=html.with_suffix('.png') if args.png else None
    for f in (html,mp4,png):
        if f and f.exists() and not args.force: p.error('文件已存在，请换名或指定 --force '+str(f))
    match=re.search(r'\d{4}-\d\d-\d\d',args.input.name)
    date=args.date or (match.group() if match else '')
    if date: date=datetime.date.fromisoformat(date).isoformat()
    rows=read_source(args.input)
    def group(r): return 'mutual' if r['a'] and r['b'] else 'in' if r['a'] else 'out'
    if args.only!='all': rows=[r for r in rows if group(r)==args.only]
    if args.top: rows=sorted(rows,key=lambda r:-(r['a']+r['b']))[:args.top]
    if not rows: p.error('筛选后没有符合条件的账号')
    missing=[r['u'] for r in rows if r['im'] is None]
    summary=dict(date=date,accounts=len(rows),inbound=sum(r['a'] for r in rows),outbound=sum(r['b'] for r in rows),
                 directions={g:sum(group(r)==g for r in rows) for g in ('mutual','in','out')},placeholders=len(missing))
    if missing: print('头像缺失或损坏，使用首字母占位 '+str(len(missing))+' 个，例如 '+', '.join(missing[:5]),file=sys.stderr)
    atlases=make_atlases(rows)
    cfg=dict(date=date,mode=args.mode,gold=args.gold_over,only=args.only,top=args.top,rows=rows,atlases=atlases)
    template=(HERE/'assets'/'globe.html').read_text('utf-8')
    if template.count('/*SPHERE_DATA*/')!=1: raise ValueError('HTML 模板缺少数据插槽')
    html.parent.mkdir(parents=True,exist_ok=True)
    html.write_text(template.replace('/*SPHERE_DATA*/',js(cfg)),encoding='utf-8')
    print(json.dumps({**summary,'html':str(html)},ensure_ascii=False),flush=True)
    if png or mp4:
        export(html,png,mp4,args)
        print(json.dumps({'files':[str(f) for f in [png,mp4] if f]},ensure_ascii=False))
if __name__=='__main__':
    try: main()
    except (ValueError,OSError,RuntimeError,zipfile.BadZipFile,ImportError) as error:
        sys.exit(str(error))
