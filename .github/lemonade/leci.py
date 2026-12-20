"""LE2110 build selection and checked leaf module reuse (runs only in Actions)."""
import hashlib,json,os,re,shutil,subprocess as sp,sys,tarfile,time
from pathlib import Path as P
SRC=P.cwd()
EV=P('evidence')
OUT=P(os.environ.get('OUT','out')).resolve()
TEMP=P(os.environ.get('RUNNER_TEMP','tmp')).resolve()
REQ=json.loads(P(__file__).with_name('request.json').read_text())
BASE=REQ['base']
TOPIC=REQ['source']
DT='arch/arm64/boot/dts/qcom/sm8350-oneplus-lemonade.dts'
UP='538e1ecdccb1afa4b509abc2713bc640c7d0242c'
def need(ok,why):
    if not ok: raise ValueError(why)
def sha(p):
    with open(p,'rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def output(*a):
    return sp.check_output(a,text=True).strip()
def run(*a,**kw):
    sp.run(a,check=True,**kw)
def env(k,v):
    with open(os.environ['GITHUB_ENV'],'a') as f:print(k+'='+str(v),file=f)
def config():
    return dict(x.split('=',1) for x in (OUT/'.config').read_text().splitlines() if x.startswith('CONFIG_'))
def leaf(path,cfg):
    p=P(path)
    if not re.fullmatch(r'drivers/(?:[\w-]+/)+[\w-]+\.c',path) or not p.is_file():return False
    mf=p.parent/'Makefile'
    if not mf.is_file() or (p.parent/'Kbuild').exists():return False
    text=mf.read_text()
    keys=re.findall(r'^obj-\$\((CONFIG_\w+)\)\s*\+=\s*'+re.escape(p.stem)+r'\.o\s*$',text,re.M)
    return len(keys)==1 and cfg.get(keys[0])=='m' and not re.search(r'(?i)flags|^include\s',text,re.M)
def choose(mode,paths,targets,cfg):
    need(mode in ('auto','verify','full','module','dtb','incremental'),'mode')
    if mode in ('verify','full','incremental'):return mode,[]
    if mode=='auto' and paths and all(p.startswith(('Documentation/','userspace/')) or p.endswith('.md') for p in paths):
        return 'verify',[]
    if mode in ('auto','dtb') and (paths=={DT} or (mode=='dtb' and not paths)):
        return 'dtb',[]
    chosen=set(targets or paths)
    if mode in ('auto','module') and chosen and paths<=chosen and all(leaf(p,cfg) for p in chosen):
        return 'module',sorted(chosen)
    return 'incremental',[]
def plan():
    need(output('git','rev-parse','HEAD')==TOPIC==os.environ['TOPIC'],'source')
    run('git','merge-base','--is-ancestor',UP,TOPIC)
    run('git','merge-base','--is-ancestor',BASE,TOPIC)
    paths=set(output('git','diff','--name-only',BASE,TOPIC).splitlines())
    cfg=config()
    mode,targets=choose(REQ['mode'],paths,REQ['targets'],cfg)
    if mode=='module' and any(cfg.get(k)=='y' for k in ('CONFIG_MODULE_SIG','CONFIG_MODVERSIONS','CONFIG_DEBUG_INFO_BTF_MODULES','CONFIG_TRIM_UNUSED_KSYMS')):
        mode='incremental';targets=[]
    if mode=='module' and (not REQ.get('baseline') or sha(OUT/'.config')!=REQ['baseline']['config']):
        mode='incremental';targets=[]
    # Keep the release only when neither the ABI nor the toolchain can drift.
    same = (sha(OUT/'.config')==REQ['baseline']['config'] and
            os.environ['SCOPE']==REQ['baseline']['scope'])
    if not same or (paths and mode not in ('module','dtb','verify')):
        env('LINE',os.environ['GITHUB_RUN_NUMBER'])
        env('LOCALVERSION','-devices'+os.environ['GITHUB_RUN_NUMBER']+'-lemonade')
        if mode=='module':mode='incremental';targets=[]
    data=dict(request=REQ,paths=sorted(paths),selected=mode,targets=targets)
    (EV/'plan.json').write_text(json.dumps(data,indent=2))
    print(json.dumps(data))
    env('MODE',mode)
    env('CACHE_MODE',mode)
    if mode=='verify':
        (EV/'provenance.txt').write_text(''.join(f'{k}={v}\n' for k,v in dict(id=os.environ['GITHUB_RUN_ID'],ci=os.environ['GITHUB_SHA'],source=TOPIC,number=os.environ['GITHUB_RUN_NUMBER'],mode=mode).items()))
def test():
    m='drivers/media/i2c/imx789.c';l='drivers/media/i2c/lc898229.c'
    cfg={'CONFIG_VIDEO_IMX789':'m','CONFIG_VIDEO_LC898229':'m'}
    for paths,expected in [({m},'module'),({m,l},'module'),({DT},'dtb'),({DT,m},'incremental'),({'include/linux/kernel.h'},'incremental'),({'devices/lemonade/kernel.config'},'incremental'),({'userspace/launcher.sh'},'verify'),({'drivers/x/Makefile'},'incremental')]:
        need(choose('auto',paths,[],cfg)[0]==expected,str(paths))
    for flag in ('y','n'):
        need(choose('module',{m},[m],{'CONFIG_VIDEO_IMX789':flag})[0]=='incremental','builtin')
    need(choose('module',{l},[m],cfg)[0]=='incremental','subset')
    print('11 routing checks passed')
def module():
    import urllib.request as u,urllib.error as ue,zipfile
    b=REQ['baseline']
    home=TEMP/'reference'
    home.mkdir()
    url='https://api.github.com/repos/lyteenb/linux-perpetua'
    def request(path):return u.Request(url+path,headers={'Authorization':'Bearer '+os.environ['GH_TOKEN']})
    runid=str(b['run'])
    job=json.load(u.urlopen(request('/actions/runs/'+runid),timeout=20))
    need(job['head_sha']==b['ci'] and job['conclusion']=='success' and job['head_branch']=='ci/lemonade','untrusted CI revision')
    arts=json.load(u.urlopen(request('/actions/runs/'+runid+'/artifacts'),timeout=20))
    art,=[a for a in arts['artifacts'] if a['name']=='le2110-checks-'+runid]
    need(not art['expired'] and art['digest']=='sha256:'+b['archive'],'expired or replaced baseline')
    class Stop(u.HTTPRedirectHandler):
        def redirect_request(self,*args):return None
    try:u.build_opener(Stop()).open(request('/actions/artifacts/%d/zip'%art['id']),timeout=30)
    except ue.HTTPError as err:
        need(err.code==302,'redirect')
        link=err.headers['Location']
    need(link.startswith('https://'),'https')
    os.environ.pop('GH_TOKEN',None)
    start=time.monotonic()
    arc=TEMP/'reference.zip'
    with u.urlopen(link,timeout=75) as f,arc.open('wb') as g:shutil.copyfileobj(f,g)
    need(sha(arc)==b['archive'],'archive mismatch')
    print('Reference transfer',arc.stat().st_size,round(time.monotonic()-start,2))
    with zipfile.ZipFile(arc) as z:
        for n in z.namelist():
            need(re.fullmatch(r'[\w.-]+',n) and n not in ('.','..'),'artifact path')
        z.extractall(home)
    for row in (home/'SHA256SUMS').read_text().splitlines():
        h,f=row.split()
        need(sha(home/f)==h,f)
    prov=dict(x.split('=',1) for x in (home/'provenance.txt').read_text().splitlines())
    need(prov['source']==BASE and prov['ci']==b['ci'] and prov['scope']==os.environ['SCOPE'],'toolchain or source')
    for f in ('kernel.config','tools.txt','sm8350-oneplus-lemonade.dtb'):
        need(sha(home/f)==sha(EV/f),f)
    rel=(home/'release.txt').read_text().strip()
    need(output('make','-s','O='+str(OUT),'kernelrelease')==rel,'release')
    need((home/'check.exit').read_text().strip()=='0','devices/check')
    need(sha(home/'Module.symvers')==b['symbols'],'symvers')
    need(sha(home/'Image')==b['image'],'Image')
    run('tar','--zstd','-xf',home/'sdk.tar.zst','-C',home,'include/generated/utsrelease.h','include/generated/autoconf.h')
    for h in ('utsrelease.h','autoconf.h'):
        f='include/generated/'+h
        need(sha(home/f)==sha(OUT/f),'generated '+f)
    shutil.copyfile(home/'Module.symvers',OUT/'Module.symvers')
    symbols={l.split()[1] for l in (home/'Module.symvers').read_text().splitlines()}
    installed=TEMP/'leaf-installed'
    installed.mkdir()
    run('tar','-xzf',home/'modules.tar.gz','-C',installed)
    targets=json.loads((EV/'plan.json').read_text())['targets']
    def info(ko,key):return output('modinfo','-F',key,ko)
    def imports(ko):return {line.split()[-1] for line in output('llvm-nm','-u',ko).splitlines() if line}
    for i,t in enumerate(targets):
        path=P(t)
        mod=path.stem
        stage=TEMP/('leaf-%d'%i)
        stage.mkdir()
        shutil.copy(path,stage/path.name)
        (stage/'Makefile').write_text('obj-m := '+mod+'.o\nccflags-y += -I'+str(path.parent.resolve())+'\n')
        run('make','-j2','O='+str(OUT),'M='+str(stage),'modules')
        need(not (stage/'Module.symvers').read_text().strip(),'module exports')
        new=stage/(mod+'.ko')
        dest=installed/'lib/modules'/rel/'kernel'/path.with_suffix('.ko.zst')
        before=stage/'before.ko'
        run('zstd','-dq',dest,'-o',before)
        need(not info(before,'signer') and not info(new,'signer'),'signed module')
        for k in ('vermagic','depends','alias','license','firmware','name','parm','import_ns'):
            need(info(before,k)==info(new,k),k)
        need(info(new,'vermagic').split()[0]==rel,'release')
        need(imports(new)==imports(before) and imports(new)<=symbols,'imports changed')
        need('AArch64' in output('llvm-readelf','-h',new),'arch')
        run('llvm-strip','-g',new)
        run('zstd','-qf',new,'-o',dest)
        print('Verified',t,sha(dest),info(new,'vermagic'))
    r=sp.run(['depmod','-ae','-F',str(home/'System.map'),'-b',str(installed),rel],capture_output=True,text=True,check=True)
    need(not r.stderr.strip(),'depmod diagnostics: '+r.stderr[:160])
    run('tar','-C',installed,'-czf',EV/'modules.tar.gz','lib/modules')
    shutil.copyfile(home/'Image',OUT/'arch/arm64/boot/Image')
    shutil.copyfile(home/'System.map',OUT/'System.map')
    (EV/'module-ok').write_text(runid+'\n')
if __name__=='__main__':
    if sys.argv[1]=='plan':test();plan()
    elif sys.argv[1]=='module':
        try:module()
        except Exception as exc:
            print('Safe fallback:',type(exc).__name__,str(exc).split('https://')[0][:180])
            env('MODE','incremental')
            (EV/'fallback.txt').write_text(type(exc).__name__+'\n')
    else:raise SystemExit(2)
