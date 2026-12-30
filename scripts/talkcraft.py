# -*- coding: utf-8 -*-
"""
talkcraft.py —— 模式⑥：讲解型口播皮肤（全自动一句话出片）

一条有人像的口播视频 → 自动转写 → 自动分镜 → 按语义自动配卡 → 套讲解型皮肤 → 出片。
成片风格（参考"这条视频我一个字没说"那类）：
  奶油点阵底（恒定）+ 主讲人嵌会议窗口 + 左上编号章节胶囊 + 左侧语义信息卡 + 底部卡通描边字幕。
"不跳"的秘密：背景和人全程不动，只换左侧信息卡。

依赖：只用到 pillow + ffmpeg（技能包已自带/必装）+ 可选 faster-whisper（自动转写时）。
      ★ 不依赖 cv2 / numpy / 任何在线服务 / 任何 API。图标是 PIL 代码画的，零下载。
"""
import os, sys, io, re, math, argparse, subprocess, json, shutil
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # 技能根目录

# ---------- 字体（跨平台兜底）----------
def find_font(bold=False):
    cands = ([r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\simhei.ttf"] if bold else
             [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simsun.ttc"])
    cands += ["/System/Library/Fonts/PingFang.ttc", "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc"]
    for c in cands:
        if os.path.exists(c):
            return c
    return None

FB, FR = find_font(True), find_font(False)
def F(sz, bold=True):
    p = FB if bold else FR
    return ImageFont.truetype(p, sz) if p else ImageFont.load_default()

# ---------- 配色 ----------
CREAM=(253,246,230); DOT=(232,220,190); INK=(28,28,34)
YELLOW=(255,199,46); BLUE=(64,106,255); BLUE_D=(36,66,168)
PURPLE=(150,90,200); RED=(232,64,64); WHITE=(255,255,255); GREY=(110,110,120)

def tlen(d, text, fnt):
    b = d.textbbox((0,0), text, font=fnt); return b[2]-b[0], b[3]-b[1]
def rrect(d, box, r, fill, outline=None, width=0):
    d.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=width)
def ctext(d, cx, cy, text, fnt, fill, stroke=0, scolor=INK, anchor="mm"):
    d.text((cx,cy), text, font=fnt, fill=fill, anchor=anchor, stroke_width=stroke, stroke_fill=scolor)

def to_simp(text):
    try:
        import opencc
        return opencc.OpenCC('t2s').convert(text)
    except Exception:
        return text

# ═══════════════════════════════════════════════════════════
#  内联图标库 —— PIL 纯代码画，零文件、零下载、零依赖
# ═══════════════════════════════════════════════════════════
def icon_robot(d, cx, cy, s, col=BLUE):
    """机器人头：天线+圆角脸+双眼+嘴。"""
    w=int(s*0.9); h=int(s*0.7)
    x0,y0=cx-w//2,cy-h//2
    d.line((cx, y0-8, cx, y0+2), fill=col, width=max(2,s//14))
    d.ellipse((cx-4,y0-12,cx+4,y0-4), fill=col)
    rrect(d,(x0,y0,x0+w,y0+h),int(s*0.18),col)
    er=int(s*0.10); ey=y0+h//2-3
    d.ellipse((cx-w//4-er,ey-er,cx-w//4+er,ey+er), fill=WHITE)
    d.ellipse((cx+w//4-er,ey-er,cx+w//4+er,ey+er), fill=WHITE)
    d.line((cx-w//6,y0+h*3//4,cx+w//6,y0+h*3//4), fill=WHITE, width=max(2,s//18))

def icon_check(d, cx, cy, s, col=(90,190,120)):
    r=max(2,s//10)
    d.line((cx-s*0.35,cy, cx-s*0.08,cy+s*0.28, cx+s*0.38,cy-s*0.3),
           fill=col, width=r, joint="curve")

def icon_clock(d, cx, cy, s, col=BLUE):
    r=int(s*0.42); w=max(2,s//12)
    d.ellipse((cx-r,cy-r,cx+r,cy+r), outline=col, width=w)
    d.line((cx,cy,cx,cy-r*0.6), fill=col, width=w)
    d.line((cx,cy,cx+r*0.5,cy+r*0.25), fill=col, width=w)

def icon_rocket(d, cx, cy, s, col=PURPLE):
    d.polygon([(cx,cy-s*0.45),(cx+s*0.22,cy+s*0.15),(cx-s*0.22,cy+s*0.15)], fill=col)
    d.polygon([(cx-s*0.22,cy+s*0.12),(cx-s*0.34,cy+s*0.4),(cx-s*0.05,cy+s*0.22)], fill=RED)
    d.polygon([(cx+s*0.22,cy+s*0.12),(cx+s*0.34,cy+s*0.4),(cx+s*0.05,cy+s*0.22)], fill=RED)
    d.ellipse((cx-s*0.09,cy-s*0.12,cx+s*0.09,cy+s*0.06), fill=WHITE)

def icon_doc(d, cx, cy, s, col=BLUE_D):
    w=int(s*0.62); h=int(s*0.78); x0=cx-w//2; y0=cy-h//2
    rrect(d,(x0,y0,x0+w,y0+h),int(s*0.08),col)
    for i in range(3):
        yy=y0+h*(0.3+i*0.2)
        d.line((x0+w*0.18,yy,x0+w*0.82,yy), fill=WHITE, width=max(2,s//18))

def icon_star(d, cx, cy, s, col=YELLOW):
    pts=[]
    for i in range(10):
        ang=-math.pi/2+i*math.pi/5
        rr=s*(0.45 if i%2==0 else 0.2)
        pts.append((cx+rr*math.cos(ang), cy+rr*math.sin(ang)))
    d.polygon(pts, fill=col)

def icon_chart(d, cx, cy, s, col=BLUE):
    base=cy+s*0.4
    for i,(hh,c) in enumerate([(0.35,GREY),(0.6,col),(0.85,BLUE_D)]):
        x=cx-s*0.4+i*s*0.36
        rrect(d,(x,base-hh*s,x+s*0.24,base),int(s*0.05),c)
    d.line((cx-s*0.5,base,cx+s*0.6,base), fill=INK, width=max(2,s//16))

# ---------- 字幕解析 / 转写 ----------
def parse_srt(path):
    txt=open(path,encoding='utf-8-sig').read().replace('\r','')
    out=[]
    for b in re.split(r'\n\s*\n', txt.strip()):
        lines=b.split('\n')
        if len(lines)<3: continue
        m=re.match(r'(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)', lines[1])
        if not m: continue
        g=[int(x) for x in m.groups()]
        a=g[0]*3600+g[1]*60+g[2]+g[3]/1000
        e=g[4]*3600+g[5]*60+g[6]+g[7]/1000
        out.append((a,e,''.join(lines[2:]).strip()))
    return out

def transcribe(video):
    """用技能包自带 base 模型离线转写；返回 [(start,end,text)]。"""
    from faster_whisper import WhisperModel
    md=os.path.join(ROOT,'models','faster-whisper-base')
    kw=dict(device='cpu', compute_type='int8')
    if os.path.isdir(md):
        model=WhisperModel(md, local_files_only=True, **kw)
    else:
        model=WhisperModel('base', **kw)
    segs,_=model.transcribe(video, language='zh', vad_filter=True)
    return [(s.start,s.end,(s.text or '').strip()) for s in segs]

# ---------- 自动分镜 ----------
TRIGGERS=['以前','现在','所以我把','不是因为','恰恰相反','是因为','现在的工作',
          '整套流程','我全程','我不会写代码','也没学过','门槛低到','所以别再',
          '懒从来','工具已经','这一年','首先','其次','最后','接下来','说白了']
def auto_chapters(subs, gap=1.6):
    chaps=[]; cur=None
    for a,e,t in subs:
        t2=to_simp(t)
        new = cur is None
        if not new and (a-cur['start'])>3.5 and any(k in t2 for k in TRIGGERS):
            new=True
        if not new and (a-cur['end'])>gap:
            new=True
        if new:
            cur={'start':a,'end':e,'texts':[t]}; chaps.append(cur)
        else:
            cur['end']=e; cur['texts'].append(t)
    merged=[]
    for c in chaps:
        if merged and (c['end']-c['start'])<2.2:
            merged[-1]['end']=c['end']; merged[-1]['texts']+=c['texts']
        else:
            merged.append(c)
    return merged

def classify_card(text):
    if re.search(r'\d+\s*(小时|分钟|倍|%|块|元|万|年|个人)', text) or ('以前' in text and '现在' in text):
        return 'compare'
    if re.search(r'(三步|第一步|第二步|最后|几个|一：|二：|1\.|2\.|首先|其次)', text):
        return 'steps'
    if re.search(r'(清单|几个|都不|全部|一步|只干|这些|比如)', text):
        return 'list'
    if re.search(r'(\d{2,})', text):
        return 'number'
    return 'quote'

def clean_phrase(s, n=12):
    s=re.sub(r'^[，。！？、；：,.!?\s]+','',s)
    s=re.sub(r'[，。！？、；：,.!?]+$','',s)
    s=re.sub(r'\s+','',s)
    return s[:n]

def split_sentences(text):
    return [x for x in re.split(r'[，。！？、；：,.!?]', text) if len(x.strip())>1]

LABELS=[(['一个字没说','全是AI','配音字幕','一下没剪'],'开场'),
        (['以前','选题','八个小时','一整天','八个'],'用时对比'),
        (['现在','五十八分钟','快了一个人','分钟'],'效率'),
        (['账号','停了半年','翻了出来','勤快'],'重启账号'),
        (['工作流','三步','扒资讯','写文案','剪成片'],'三步工作流'),
        (['整套流程','不需要','守着','看一眼'],'自动运转'),
        (['写代码','学过剪辑','门槛','按下开始'],'门槛'),
        (['别再','断更','懒从来','工具','继续懒','到位'],'工具到位')]
def chapter_label(text):
    for keys,lab in LABELS:
        if any(k in text for k in keys): return lab
    return clean_phrase(text,8) or '要点'

def extract_card_data(card_kind, text, sentences):
    """从该章字幕自动提取卡片文案（全自动模式用；AI 可用 --storyboard 覆盖）。"""
    if card_kind=='compare':
        nums=re.findall(r'(\d+)\s*(小时|分钟|倍|%|万|年)', text)
        left=(nums[0][0]+' '+nums[0][1]) if len(nums)>=1 else '人工做'
        right=(nums[1][0]+' '+nums[1][1]) if len(nums)>=2 else 'AI 做'
        ld=sentences[0] if sentences else '耗时耗力'
        rd=sentences[1] if len(sentences)>1 else '一键完成'
        return dict(left=left,right=right,ld=clean_phrase(ld,12),rd=clean_phrase(rd,12))
    if card_kind in ('steps','list'):
        items=[clean_phrase(s,12) for s in sentences[:4]]
        while len(items)<3: items.append('AI 自动完成')
        return dict(items=items[:4])
    if card_kind=='number':
        m=re.search(r'(\d+)', text)
        return dict(value=(m.group(1) if m else '100'), unit='', label=clean_phrase(text,14))
    # 金句卡取该章最像"一句话观点"的单句：优先含观点标记，否则取最长的单句；
    # 绝不把多句拼接，否则会出现"一下没剪配音字幕动"这种粘连病句。
    cands=[clean_phrase(s,22) for s in sentences]
    cands=[c for c in cands if len(c)>=4]
    if not cands:
        return dict(quote=clean_phrase(text,22))
    marks=('懒','工具','问题','开始','AI','快','自己','不是','门槛','可以')
    scored=sorted(cands,key=lambda s:(sum(1 for m in marks if m in s),len(s)),reverse=True)
    return dict(quote=scored[0])

def build_storyboard(subs):
    chaps=auto_chapters(subs); sb=[]
    for i,c in enumerate(chaps):
        # 每条字幕本身是一句，用空格拼接保留边界，避免"句1句2"粘成病句；
        # clean_phrase 会去掉空白，split_sentences 仍可再按标点细分。
        full_s=to_simp(' '.join(c['texts']))
        sents=[x for x in re.split(r'[，。！？、；：,.!?\s]+', full_s) if len(x.strip())>1]
        kind=classify_card(full_s)
        sb.append(dict(num=i, start=round(c['start'],2), end=round(c['end'],2),
                       label=chapter_label(full_s), title=clean_phrase(full_s,24),
                       card=kind, text=full_s, data=extract_card_data(kind,full_s,sents)))
    return sb

# ═══════════════════════════════════════════════════════════
#  视觉皮肤
# ═══════════════════════════════════════════════════════════
def make_paper(W,H):
    im=Image.new('RGB',(W,H),CREAM); d=ImageDraw.Draw(im)
    for y in range(24,H,30):
        for x in range(20,W,30):
            d.ellipse((x,y,x+3,y+3),fill=DOT)
    return im.convert('RGBA')

def draw_chapter_pill(d, num, title, x=26, y=26):
    tf=F(20); tw=tlen(d,title,tf)[0]
    bw=46+tw+22
    rrect(d,(x,y,x+bw,y+46),23,INK)
    d.ellipse((x+8,y+9,x+40,y+41),fill=YELLOW)
    ctext(d,x+24,y+25,"%02d"%num,F(18),INK)
    d.text((x+50,y+25),title[:10],font=tf,fill=WHITE,anchor="lm")

def draw_signature(d,W,text="美瑶老师的工作室"):
    d.text((W-28,28),to_simp(text),font=F(18,bold=False),fill=GREY,anchor="ra")

def paste_window(base, face, box, signed="主讲", live="LIVE"):
    x0,y0,x1,y1=box
    win=Image.new('RGBA',(x1-x0,y1-y0),(0,0,0,0)); wd=ImageDraw.Draw(win)
    rrect(wd,(0,0,x1-x0,y1-y0),18,INK+(255,))
    rrect(wd,(4,4,x1-x0-4,50),14,YELLOW+(255,))
    for i,c in enumerate([(232,90,90),(232,190,70),(110,190,110)]):
        wd.ellipse((18+i*20,20,30+i*20,32),fill=c)
    wd.text((92,26),to_simp(signed),font=F(18),fill=INK,anchor="lm")
    wd.text((x1-x0-18,26),"● "+to_simp(live),font=F(16),fill=RED,anchor="rm")
    fw,fh=face.size; avail_w=x1-x0-8; avail_h=y1-y0-54
    tar=avail_w/avail_h; src=fw/fh
    if src>tar:
        cw=int(fh*tar); cx=(fw-cw)//2; face=face.crop((cx,0,cx+cw,fh))
    else:
        ch=int(fw/tar); cy=max(0,min(int(fh*0.22),fh-ch)); face=face.crop((0,cy,fw,cy+ch))
    face=face.resize((avail_w,avail_h),Image.LANCZOS)
    win.alpha_composite(face,((win.width-avail_w)//2,50))
    base.alpha_composite(win,(x0,y0))

def draw_card(base, card, appear=1.0):
    W,H=base.size; d=ImageDraw.Draw(base)
    x0,y0,x1,y1=140,150,780,560
    a=max(0.0,min(1.0,appear))
    def al(c): return tuple(int(v) for v in c)
    kind=card['card']; data=card.get('data',{})
    # 入场：轻微上移淡入
    dy=int((1-a)*18); y0+=dy; y1+=dy

    if kind=='compare':
        rrect(d,(x0,y0,x1,y1),24,(255,255,255))
        ctext(d,(x0+x1)//2,y0+52,"以前  →  现在",F(34),INK)
        icon_clock(d,x0+300,y0+50,34,GREY)
        icon_rocket(d,x1-300,y0+50,34,BLUE)
        lx,rx=x0+24,(x0+x1)//2+10
        lw,rh=(x1-x0)//2-34,y1-y0-110
        rrect(d,(x0+24,y0+90,x0+24+lw,y0+90+rh),18,(242,236,252))
        rrect(d,(rx,y0+90,rx+lw,y0+90+rh),18,(226,238,255))
        ctext(d,x0+24+lw//2,y0+90+rh//2,data.get('left','人工做'),F(40),PURPLE)
        ctext(d,rx+lw//2,y0+90+rh//2,data.get('right','AI 做'),F(40),BLUE_D)
        ctext(d,x0+24+lw//2,y0+90+rh-28,data.get('ld','耗时耗力'),F(18),GREY)
        ctext(d,rx+lw//2,y0+90+rh-28,data.get('rd','一键完成'),F(18),GREY)

    elif kind in ('steps','list'):
        rrect(d,(x0,y0,x1,y1),24,(28,30,42))
        title='就这三步' if kind=='steps' else (data.get('items',[''])[0] or '关键点')
        if kind=='list':
            icon_check(d,x1-42,y0+42,30,(90,190,120))
        ctext(d,x0+30,y0+52,to_simp(title) if kind=='steps' else '要点清单',F(34),WHITE,anchor="lm")
        items=data.get('items',[])[:4] or ['AI 自动完成']
        for i,s in enumerate(items):
            yy=y0+118+i*72
            rrect(d,(x0+30,yy-24,x0+76,yy+22),12,BLUE)
            ctext(d,x0+53,yy-1,str(i+1),F(26),WHITE)
            if kind=='list': icon_check(d,x0+104,yy-1,26,(90,190,120))
            tx=x0+(140 if kind=='list' else 100)
            ctext(d,tx,yy-1,to_simp(s),F(27),WHITE,anchor="lm")

    elif kind=='number':
        rrect(d,(x0,y0,x1,y1),24,(28,30,42))
        icon_chart(d,x1-70,y0+70,56,BLUE)
        val=to_simp(str(data.get('value','100')))
        ctext(d,(x0+x1)//2,y0+150,val,F(120),YELLOW)
        ctext(d,(x0+x1)//2,y0+245,to_simp(data.get('label','')[:18]),F(24),WHITE)

    else:  # quote
        rrect(d,(x0,y0,x1,y0+230),24,(28,30,42))
        icon_star(d,x1-60,y0+56,44,YELLOW)
        q=to_simp(data.get('quote','') or card.get('title','') or '画面跟着文字走')
        l1=q[:11]; l2=q[11:22] if len(q)>11 else '让 AI 自动配画面'
        ctext(d,(x0+x1)//2,y0+90,l1,F(38),WHITE)
        ctext(d,(x0+x1)//2,y0+160,l2,F(38),YELLOW)
        if card['num']==0:
            rrect(d,(x0+120,y0+270,x0+480,y0+340),22,YELLOW)
            ctext(d,(x0+300),y0+305,"交给 AI 自动做",F(32),INK)

def draw_subtitle(base,text,H):
    if not text: return
    d=ImageDraw.Draw(base); f=F(30); text=to_simp(text); maxw=900
    while tlen(d,text,f)[0]>maxw and len(text)>4: text=text[:-1]
    ctext(d,base.size[0]//2,H-68,text,f,WHITE,stroke=5,scolor=INK)

# ═══════════════════════════════════════════════════════════
#  渲染：ffmpeg 管道读帧（不依赖 cv2）+ 管道写帧 + 混原声
# ═══════════════════════════════════════════════════════════
def ffmpeg_bin():
    p=shutil.which('ffmpeg')
    if p: return p
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return 'ffmpeg'

def render(video, out, srt=None, voice=None, storyboard=None,
           fps=24, W=1280, H=720, dur=None, signature="美瑶老师的工作室"):
    # 1) 字幕 & 分镜
    if storyboard and os.path.exists(storyboard):
        sb=json.load(open(storyboard,encoding='utf-8')); subs=parse_srt(srt) if srt and os.path.exists(srt) else []
    else:
        if srt and os.path.exists(srt):
            subs=parse_srt(srt)
        else:
            print("[1/3] 自动转写（本地离线，首次约几十秒）…")
            subs=transcribe(video)
            if not subs:
                print("[X] 没转写出任何字幕。这条片子可能没有人声；配画面需要字幕或配音稿。")
                return False
        sb=build_storyboard(subs)
    print("[2/3] 自动分镜 %d 章："%len(sb))
    for c in sb:
        print("   %02d [%5.1f-%5.1f] %-8s %s"%(c['num'],c['start'],c['end'],c['card'],c['label']))
    sb_path=os.path.splitext(out)[0]+"_storyboard.json"
    open(sb_path,'w',encoding='utf-8').write(json.dumps(sb,ensure_ascii=False,indent=2))

    paper=make_paper(W,H); ff=ffmpeg_bin()
    # 2) ffmpeg 读视频帧（rgb24 rawvideo 管道）
    total=dur or 0
    if not total:
        try:
            import subprocess as sp
            pr=sp.run([ff,'-i',video],capture_output=True,text=True)
            m=re.search(r'Duration:\s*(\d+):(\d+):(\d+\.\d+)',pr.stderr)
            if m: total=int(m.group(1))*3600+int(m.group(2))*60+float(m.group(3))
        except Exception: pass
    total=total or 30
    n=int(total*fps)
    def make_reader(rev=False):
        # 关键：必须把任意分辨率的人像缩放裁剪到 W×H 再输出 rawvideo，
        # 否则按 W*H*3 读帧时尺寸不匹配 → 图像被错行解读成横向条纹花屏。
        vf=[]
        if rev: vf.append('reverse')
        vf.append('scale=%d:%d:force_original_aspect_ratio=increase'%(W,H))
        vf.append('crop=%d:%d'%(W,H))
        vf.append('fps=%d'%fps)
        cmd_r=[ff,'-v','error','-i',video,'-vf',','.join(vf),
               '-f','rawvideo','-pix_fmt','rgb24','-']
        return subprocess.Popen(cmd_r,stdout=subprocess.PIPE)
    reader=make_reader()
    reversing=False
    looped=0

    # 3) ffmpeg 写成片：画面走管道，音频取原视频（或外部配音）
    cmd=[ff,'-y','-v','error','-f','rawvideo','-vcodec','rawvideo','-s',f'{W}x{H}',
         '-pix_fmt','rgb24','-r',str(fps),'-i','-']
    if voice and os.path.exists(voice):
        cmd+=['-i',voice]
    else:
        cmd+=['-i',video]
    cmd+=['-map','0:v','-map','1:a','-c:v','libx264','-pix_fmt','yuv420p',
          '-profile:v','main','-preset','veryfast','-crf','20','-c:a','aac','-b:a','160k',
          '-shortest','-movflags','+faststart',out]
    writer=subprocess.Popen(cmd,stdin=subprocess.PIPE)

    def read_nbytes(f,n):
        buf=bytearray()
        while len(buf)<n:
            chunk=f.read(n-len(buf))
            if not chunk: return None
            buf+=chunk
        return bytes(buf)

    print("[3/3] 渲染中（%d 帧，约 1×实时）…"%n)
    for i in range(n):
        t=i/fps
        raw=read_nbytes(reader.stdout,W*H*3)
        if raw is None:
            # 素材比成片短：正放→倒放→正放来回调，避免硬跳回开头；画面全程不空窗
            try: reader.terminate()
            except Exception: pass
            reversing=not reversing; looped+=1
            reader=make_reader(reversing)
            raw=read_nbytes(reader.stdout,W*H*3)
            if raw is None:  # 极端情况：倒放也读不出，定格最后一帧
                raise RuntimeError("人像素材读帧失败，请确认视频可正常解码")
        face=Image.frombytes('RGB',(W,H),raw).convert('RGBA')
        base=paper.copy()
        paste_window(base,face,(770,90,1230,620))

        cur=None
        for c in sb:
            if c['start']<=t<c['end']: cur=c; break
        if cur is None and sb:
            cur=sb[0] if t<sb[0]['start'] else sb[-1]
        if cur:
            d=ImageDraw.Draw(base)
            draw_signature(d,W,signature)
            appear=min(1.0,max(0.0,(t-cur['start'])/0.5))
            draw_chapter_pill(d,cur['num']+1,cur.get('label','开场'))
            draw_card(base,cur,appear)
        sub_text=""
        for a,e,tx in subs:
            if a<=t<e: sub_text=tx; break
        draw_subtitle(base,sub_text,H)
        writer.stdin.write(base.convert('RGB').tobytes())
        if i%(fps*10)==0: print("   %3.0f%%  t=%.1fs"%(100*i/n,t))

    writer.stdin.close(); writer.wait()
    reader.terminate()
    print("[OK] 成片：",out)
    print("[OK] 自动分镜表：",sb_path)
    return True

def main():
    ap=argparse.ArgumentParser(description="讲解型口播皮肤：一句话自动配画面出片")
    ap.add_argument('video',help="有人像的口播视频")
    ap.add_argument('-o','--out',default=None,help="输出成片（默认 原名_讲解版.mp4）")
    ap.add_argument('--srt',default=None,help="字幕稿（给了就跳过转写，更快）")
    ap.add_argument('--voice',default=None,help="外部配音 wav（默认用原视频音轨）")
    ap.add_argument('--storyboard',default=None,help="AI 精修的分镜 json（覆盖自动分镜）")
    ap.add_argument('--signature',default="美瑶老师的工作室",help="右上角署名")
    ap.add_argument('--fps',type=int,default=24)
    ap.add_argument('--dur',type=float,default=None)
    a=ap.parse_args()
    out=a.out or (os.path.splitext(a.video)[0]+"_讲解版.mp4")
    render(a.video,out,srt=a.srt,voice=a.voice,storyboard=a.storyboard,
           fps=a.fps,dur=a.dur,signature=a.signature)

if __name__=='__main__':
    main()
