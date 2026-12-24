"""Trace the owner's four Genie reference sheets into genie-forms.json.
python trace-genie-forms.py <emotions.jpg> <idles.jpg> <gods.jpg> <bodies.jpg>
Each 2x5 panel becomes one density frame; its white ASCII face is stored as text with its measured box."""
import json,sys
from pathlib import Path
import numpy as np
from PIL import Image
from scipy import ndimage as nd
INK=' .:-=+*#%@';COLS,ROWS=72,40
F=lambda *r:list(r)
SHEETS=[
 [('joy',F('^ ^','* *','D')),('anger',F('\\ /','[0][0]')),('sadness',F('/ \\','(.)(.)')),('fear',F('/ \\','0 0','o')),('love',F('~ ~','(^)(^)')),
  ('confusion',F('~ ^','[.][o]')),('excitement',F('^ ^','* *','D')),('calm',F('- -','(~)(~)')),('shyness',F('/ \\','[.][.]')),('pride',F('^ ~','(o)(o)','='))],
 [('yawn',F('~ ~','> <','O')),('tapping',F('/ \\','[.][.]')),('juggling',F('^ ^','* *','U')),('yo-yo',F('~ ~','[o][o]')),('whistle',F('~ ~','(.)(.)','3')),
  ('bubblegum',F('^ ^','0 0','>')),('headstand',F('^','[.][.]','v v')),('snooze',F('~ ~','(v)(v)')),('wiping',F('^ ^','(o)(o)')),('chasing',F('/ \\','(.)(.)','o'))],
 [('as-zeus',F('^ ^','[o][o]')),('as-poseidon',F('~ ~','(.)(.)')),('as-thor',F('\\ /','* *','o')),('as-anubis',F('~ ~','0 0')),('as-hermes',F('^ ^','[.][.]','v')),
  ('as-athena',F('^ ^','[o][o]')),('as-hades',F('\\ /','(/)(/)')),('as-ra',F('~ ~','[.][.]')),('as-ganesha',F('^ ^','(o)(o)')),('as-apollo',F('^ ^','* *','_'))],
 [('classic',F('^ ^','[o][o]')),('wispy',F('~ ~','[.][.]')),('lanky',F('^ ^','0 0','o')),('chibi',F('^ ^','* *')),('segmented',F('/ \\','[o][o]','D')),
  ('teardrop',F('~ ~','(.)(.)')),('puffy',F('^ ^','* *','=')),('hourglass',F('/ \\','[.][.]')),('broad',F('~ ~','(o)(o)')),('ribbon',F('^ ^','0 0','o'))]]
# Where each face sits on its sheet: centre x, top y, bottom y at 2000x1125. The ink inside is then measured.
SEEDS=[
 [(222,262,330),(611,310,362),(993,297,350),(1405,312,378),(1776,262,305),(222,800,846),(611,765,833),(1000,813,853),(1388,800,852),(1777,758,824)],
 [(230,256,332),(616,262,302),(1002,296,362),(1368,268,308),(1778,268,326),(214,756,822),(616,974,1036),(928,852,894),(1382,744,788),(1778,740,824)],
 [(222,264,304),(610,268,298),(998,298,346),(1382,266,312),(1820,288,352),(222,774,824),(610,764,812),(996,776,836),(1382,764,812),(1772,764,826)],
 [(222,250,300),(610,250,300),(996,234,294),(1382,312,370),(1770,242,312),(222,746,798),(608,758,824),(996,732,776),(1382,734,774),(1770,732,800)]]
out=[]
for sheet,(path,names) in enumerate(zip(sys.argv[1:5],SHEETS)):
  im=np.asarray(Image.open(path).convert('RGB').resize((2000,1125),Image.LANCZOS)).astype(float)
  for k,(name,face) in enumerate(names):
    x0=36+int(k%5*388.4);y0=(182,674)[k//5]
    a=im[y0:y0+412,x0:x0+376]
    # The face is the only near-white ink; yellowish or neutral, never violet.
    white=(a.min(2)>185)&(a[...,2]-a[...,1]<22)
    cx,top,bottom=SEEDS[sheet][k];near=np.zeros(white.shape,bool)
    near[max(0,top-y0-12):bottom-y0+12,max(0,cx-x0-46):cx-x0+46]=True
    lab,_=nd.label(nd.binary_dilation(white&near,iterations=1));size=np.bincount(lab.ravel());size[0]=0
    ink=white&near&(size[lab]>28)
    ys,xs=np.nonzero(ink)
    box=[int(v) for v in (xs.min(),ys.min(),xs.max()+1,ys.max()+1)]
    if name=='yawn':box[3]=155 # its open mouth is violet on the sheet
    lum=a.max(2);keep=nd.binary_dilation(ink,iterations=3);lum=np.where(keep,0,lum)
    full=np.zeros((412,412));full[:,18:394]=np.maximum(lum-38,0)
    soft=nd.gaussian_filter(full,(4.6,2.4))
    small=np.asarray(Image.fromarray(soft.astype('float32')).resize((COLS,ROWS),Image.BOX))
    q=np.clip(small/np.percentile(small[small>6],93),0,1);q[small<9]=0
    rows=[''.join(INK[0 if v==0 else max(2,round(v**.85*9))] for v in r).rstrip() for r in q]
    u=lambda v,off=0:round(float((v+off)/206-1),3)
    out.append(dict(id='genie-'+name,on=name,family='express',source='frames',ramp='letters',motion='normal',material='inherit',hold='until-next',fps=1,
      frames=[rows],face=dict(rows=face,box=[u(box[0],18),u(box[1]),u(box[2],18),u(box[3])])))
    rows[0]=rows[0].ljust(COLS) # the longest row sets the frame width
    print(name,box,box[2]-box[0],box[3]-box[1])
Path(__file__).with_name('genie-forms.json').write_text('[\n'+',\n'.join(json.dumps(o) for o in out)+'\n]\n')
