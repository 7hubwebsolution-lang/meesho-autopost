"""Adds the KD Trendy Basket text, price, #ad and music.
python3 studio/finish.py video.mp4 "Short Title" 363 out.mp4 [switch_sec price_sec]
The result is under 3.7 MB so it can be uploaded to the queue in one go."""
import sys,subprocess,tempfile
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
H=Path(__file__).resolve().parent;T=tempfile.mkdtemp()
v,title,price,out=sys.argv[1:5];s=float(sys.argv[5]) if len(sys.argv)>5 else 4;p=float(sys.argv[6]) if len(sys.argv)>6 else 6.7
F=lambda z:ImageFont.truetype(str(H.parent/'assets/hands/Poppins-Bold.ttf'),z)
def new():
    i=Image.new('RGBA',(1080,1920));return i,ImageDraw.Draw(i)
def line(d,t,y,z,c):
    while F(z).getlength(t)>960:z-=2
    d.text((540,y),t,font=F(z),fill=c,anchor='mm',stroke_width=7,stroke_fill=(45,25,20,255))
def pill(d,t,cx,cy,z,bg,fg):
    w=F(z).getlength(t)/2+34;h=z*.86
    d.rounded_rectangle((cx-w,cy-h,cx+w,cy+h),h,fill=bg);d.text((cx,cy),t,font=F(z),fill=fg,anchor='mm')
i,d=new();line(d,'Available on Meesho',190,86,'white');line(d,title,300,66,(255,214,120));i.save(f'{T}/o1.png')
i,d=new();pill(d,'Available on Meesho',540,118,44,(107,20,99,255),'white');i.save(f'{T}/o2.png')
i,d=new();a,b=f'Only ₹{price}','Comment "LINK"'
wa=F(44).getlength(a)+68;wb=F(44).getlength(b)+68;x=540-(wa+wb+16)/2
pill(d,a,x+wa/2,212,44,(255,214,51,255),(40,20,20));pill(d,b,x+wa+16+wb/2,212,44,(255,250,240,255),(40,20,20));i.save(f'{T}/o3.png')
i,d=new();d.text((1030,75),'#ad',font=F(36),fill='white',anchor='rm',stroke_width=3,stroke_fill=(45,25,20,255));i.save(f'{T}/o4.png')
L=float(subprocess.check_output(['ffprobe','-v','error','-select_streams','v','-show_entries','stream=duration','-of','csv=p=0',v]))
fc=(f"[0:v]scale=1080:1920:flags=lanczos,unsharp=5:5:0.6:5:5:0,setsar=1,fps=24[v];"
f"[1]format=rgba,fade=in:st=0.15:d=0.25:alpha=1,fade=out:st={s-.25}:d=0.25:alpha=1[a];[2]format=rgba,fade=in:st={s+.05}:d=0.25:alpha=1[b];"
f"[3]format=rgba,fade=in:st={p}:d=0.3:alpha=1[c];[4]format=rgba,fade=out:st=5:d=0.3:alpha=1[e];"
f"[v][a]overlay=shortest=1[x];[x][b]overlay=shortest=1[y];[y][c]overlay=shortest=1[z];[z][e]overlay=shortest=1,format=yuv420p[o];[5]atrim=0:{L},afade=out:st={L-1.2}:d=1.2[m]")
cmd=['ffmpeg','-y','-v','error','-i',v]
for k in range(1,5):cmd+=['-loop','1','-framerate','24','-i',f'{T}/o{k}.png']
cmd+=['-i',str(H/'music.m4a'),'-filter_complex',fc,'-map','[o]','-map','[m]','-t',str(L),'-c:v','libx264','-crf','12','-preset','veryfast','-c:a','aac','-b:a','128k',T+'/a.mp4']
subprocess.run(cmd,check=True)
kb=int(3.45e6*8/1000/L-128)
for n in (1,2):
    subprocess.run(['ffmpeg','-y','-v','error','-i',T+'/a.mp4','-c:v','libx264','-b:v',f'{kb}k','-preset','slow','-pix_fmt','yuv420p','-pass',str(n),'-passlogfile',T+'/p']+(['-an','-f','null','-'] if n==1 else ['-c:a','copy','-movflags','+faststart',out]),check=True)
