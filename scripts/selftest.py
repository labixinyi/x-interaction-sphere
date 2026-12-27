#!/usr/bin/env python3
"""Exercise import, filters, synthetic X pagination and optional video using fictitious records."""
import argparse, csv, io, json, subprocess, sys, tempfile, zipfile
from pathlib import Path
from PIL import Image, ImageDraw
import collect, sphere

def test_import():
    assert collect.window('2026-03-08','America/New_York')[1:]==('2026-03-08T05:00:00Z','2026-03-09T04:00:00Z')
    people=[dict(id=str(i),username='test_'+str(i)) for i in range(1,5)]
    inbound=[dict(author_id='2',id='20'),dict(id='30',author_id='3'),dict(id='40',author_id='1'),
             dict(author_id='4',id='50',referenced_tweets=[dict(type='retweeted')])]
    outbound=[dict(id='90',author_id='1',in_reply_to_user_id='2',entities=dict(mentions=[dict(username='test_2'),dict(username='test_4')]))]
    def batch(data):return dict(includes=dict(users=people),data=data)
    result,warnings=collect.aggregate('1',[('mentions',[batch(inbound),batch(inbound[:1])]),('tweets',[batch(outbound)])])
    assert not warnings
    assert [(x['inbound_count'],x['outbound_count']) for x in result]==[(1,1),(1,0),(0,1)]
    old=collect.api
    def mock(route,**kwargs):
        assert route=='1/tweets'
        if 'pagination_token' in kwargs:
            assert kwargs['pagination_token']=='second'
            return {'data':[]}
        return {'meta':{'next_token':'second'}}
    collect.api=mock
    try:assert len(list(collect.pages('1','start','end','tweets')))==2
    finally:collect.api=old

def demo(path):
    rows=[]
    with zipfile.ZipFile(path,'w') as z:
        for i in range(48):
            name=f'example_{i:02d}'
            img=Image.new('RGB',(160,160),f'hsl({i*137%360}, 52%, 39%)')
            ImageDraw.Draw(img).text((80,80),str(i+1),anchor='mm',font_size=66,fill='white')
            b=io.BytesIO();img.save(b,'PNG')
            z.writestr('sample/'+name+'.png',b.getvalue())
            rows.append(dict(username=name,name=f'示例 {i+1}',user_id=str(1800000000000000000+i),
                             filename=name+'.png',inbound_count=0 if i%3==1 else 1+i%6,outbound_count=0 if i%3==2 else 1+i%4))
        rows[0]['name']='示例 </script><i> & "test"'
        csvfile=io.StringIO()
        w=csv.DictWriter(csvfile,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
        z.writestr('sample/manifest.csv',csvfile.getvalue().encode('utf-8-sig'))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--media',action='store_true',help='Render a one-second video and PNG too')
    args=p.parse_args()
    test_import()
    with tempfile.TemporaryDirectory() as d:
        d=Path(d);source=d/'2026-01-02-demo.zip'
        demo(source)
        docs=sphere.read_source(source)
        assert len(docs)==48 and all(r['im'] is not None for r in docs)
        out=d/'smoke.html'
        cmd=[sys.executable,str(Path(__file__).with_name('sphere.py')),str(source),'-o',str(out),'--only','mutual','--mode','direction','--gold-over','5']
        if args.media:cmd+=['--video','--seconds','1','--png']
        pr=subprocess.run(cmd,capture_output=True,text=True)
        if pr.returncode:sys.exit(pr.stderr)
        result=json.loads(pr.stdout.splitlines()[0])
        assert result['accounts']==16 and result['directions']['mutual']==16 and not result['placeholders']
        assert result['date']=='2026-01-02'
        text=out.read_text('utf-8')
        assert 'example_00' in text and 'example_01' not in text and '</script><i>' not in text
        if args.media:
            assert out.with_suffix('.mp4').stat().st_size>1000
            with Image.open(out.with_suffix('.png')) as im:assert im.size==(2160,2160)
        print('OK · 48 synthetic accounts → 16 mutual · X aggregation simulated · '+('HTML / PNG / MP4' if args.media else 'HTML'))
if __name__=='__main__':main()
