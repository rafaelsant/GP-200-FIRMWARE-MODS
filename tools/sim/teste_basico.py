import sys,time
sys.path.insert(0, __import__('os').path.dirname(__file__))
import numpy as np, valeton_sim as vs
cat=vs.Catalogo(open(sys.argv[1],'rb').read())
# Karplus-Strong: acorde de mi (E2 A2 E3), 1.5 s
sr=48000; n=int(1.5*sr); x=np.zeros(n)
rng=np.random.default_rng(0)
for f,t0 in ((82.41,0),(110,0.02),(164.8,0.04)):
  L=int(sr/f); buf=rng.uniform(-1,1,L)*0.3; s=int(t0*sr)
  for i in range(s,n):
    j=(i-s)%L; out=buf[j]; buf[j]=0.996*0.5*(buf[j]+buf[(j+1)%L]); x[i]+=out
st=np.repeat(x.astype(np.float32),2)
vs.grava_wav('di.wav',st)
def rms(a): return float(np.sqrt(np.mean(a**2)))
for spec in (['0:0'],['0:10:Gain=80'],['2:5:Gain=70'],['3:0'],['0:20:Low Oct=80,High Oct=0,Dry=50']):
  t=time.time()
  try:
    efs=vs.cadeia(cat,spec); y=vs.processa(efs,st)
    print(spec,[e.mod.nome for e in efs],'rms in %.3f out %.3f'%(rms(st),rms(y)),'diff %.3f'%rms(y-st),'L/R corr %.3f'%np.corrcoef(y[0::2],y[1::2])[0,1],'%.1fs'%(time.time()-t))
    vs.grava_wav('saida_'+spec[0].replace(':','_')+'.wav',y)
  except Exception as e: print(spec,'ERRO',e)
