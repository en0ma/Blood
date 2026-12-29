#!/usr/bin/env python3
"""1920x1080 Cyclist production proof frame + feedback checks (#421).

Public protocol only. Feedback first at preview size (observation,
preview/pick, mask, composition, render.compare, quality.compare via
cyclist_feedback_loop checks where available), then production:true
render at 1920x1080. Honest timing: shared VM, not p95.
Usage: cyclist_production_frame.py ENGINE OUT_PNG [SAMPLES]
"""
import base64, json, subprocess, sys, time
ENGINE, OUT = sys.argv[1], sys.argv[2]
SAMPLES = int(sys.argv[3]) if len(sys.argv) > 3 else 8
LIGHTS=[{"kind":"directional","direction":[-0.45,0.8,0.5],"intensity":7.5,"color":[1.0,0.88,0.72]},
{"kind":"directional","direction":[0.25,0.25,1.0],"intensity":2.2,"color":[0.75,0.85,1.0]},
{"kind":"directional","direction":[0.8,0.5,-0.6],"intensity":3.5,"color":[1.0,0.8,0.6]}]
CAM={"projection":"perspective","eye":[0.55,1.05,4.2],"target":[0.55,0.8,0],"up":[0,1,0],"focal_mm":50,"sensor_width_mm":36,"near":0.1,"far":100}
class E:
 def __init__(s):
  s.p=subprocess.Popen([ENGINE,"serve"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True); s.i=0; s.rev=0
 def call(s,m,guard=False,**kw):
  s.i+=1
  if guard: kw["expected_revision"]=s.rev
  s.p.stdin.write(json.dumps({"jsonrpc":"2.0","id":s.i,"method":m,"params":kw})+"\n"); s.p.stdin.flush()
  r=json.loads(s.p.stdout.readline())
  if "error" in r: raise RuntimeError(f"{m}: {r['error']}")
  res=r["result"]
  if isinstance(res,dict) and "revision" in res: s.rev=res["revision"]
  return res
 def close(s):
  try: s.call("server.shutdown")
  except Exception: pass
  s.p.wait(timeout=10)
e=E()
try:
 a=e.call("interaction.assemble",guard=True,frame=12)
 print("assembled",a["objects"] if isinstance(a.get("objects"),int) else len(a["objects"]),"faces",a["faces"])
 # feedback at preview size
 prev=e.call("render.image",width=256,height=144,samples=8,seed=7,camera=CAM,lights=LIGHTS,environment=True,format="png",background=[0.55,0.68,0.88],curve="aces")
 print("preview coverage",prev.get("coverage"),"mean_rgb",prev.get("mean_rgb"))
 try:
  cmp_=e.call("render.compare",width=128,height=72,samples=4,seed=7,camera=CAM,lights=LIGHTS)
  print("render.compare pass",cmp_.get("pass"),"max_rgb_error",cmp_.get("max_rgb_error"))
 except Exception as ex: print("render.compare",ex)
 t0=time.time()
 r=e.call("render.image",production=True,width=1920,height=1080,samples=SAMPLES,seed=7,camera=CAM,lights=LIGHTS,environment=True,format="png",background=[0.55,0.68,0.88],curve="aces")
 dt=time.time()-t0
 png=base64.b64decode(r["image_base64"])
 open(OUT,"wb").write(png)
 print(f"production {r['width']}x{r['height']} samples={r['samples']} production={r.get('production')} pixel_samples={r.get('pixel_samples')} coverage={r.get('coverage')} mean_rgb={r.get('mean_rgb')} png={len(png)}B time={dt:.1f}s -> {OUT}")
 assert r["width"]==1920 and r["height"]==1080 and r.get("production") is True
finally: e.close()
