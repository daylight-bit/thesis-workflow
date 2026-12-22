import subprocess,sys,os
sys.stdout.reconfigure(encoding="utf-8")
cp=os.path.join(os.path.expanduser("~"),"AppData","Local","fnm_multishells","16776_1772113312656","claude.cmd")
p="Search CNKI for real Chinese academic papers about: (1) BeibuGulf economic zone smart logistics (2) New Land-Sea Trade Corridor logistics information system (3) smart logistics evaluation (4) logistics intelligent scheduling. Return 13 real references in GBT7714 format."
args=[cp,"-p","--allowedTools","WebSearch,WebFetch"]
r=subprocess.run(args,input=p,capture_output=True,text=True,timeout=300,encoding="utf-8",shell=True)
print(r.stdout or "empty")
if r.stderr:print("ERR:",r.stderr[:2000])
