"""Check the native Android 17 host ABI. Fragments are informational only."""
import sys,re
from pathlib import Path
w=Path(__file__).resolve().parent
k=w.parent/'linux-perpetua/arch/arm64/configs'
inputs=[Path(p) for p in sys.argv[1:]] or [k/x for x in ['defconfig','mobile.config','qcom.config']]
builtin='NAMESPACES USER_NS PID_NS IPC_NS UTS_NS NET_NS CGROUPS MEMCG CGROUP_PIDS SECCOMP SECCOMP_FILTER PROC_FS SYSFS TMPFS'.split()
modules='ANDROID_BINDER_IPC ANDROID_BINDERFS VETH NF_TABLES DRM_MSM DMA_SHARED_BUFFER SYNC_FILE'.split()
extra='DMABUF_HEAPS DMABUF_HEAPS_SYSTEM BLK_DEV_LOOP OVERLAY_FS SQUASHFS EXT4_FS EROFS_FS IKCONFIG_PROC'.split()
cfg={}
for file in inputs:
 for line in file.read_text().splitlines():
  m=re.fullmatch(r'CONFIG_(\w+)=(y|m|n)',line)
  if m:cfg[m[1]]=m[2]
  off=re.fullmatch(r'# CONFIG_(\w+) is not set',line)
  if off:cfg[off[1]]='n'
final=len(inputs)==1 and len(sys.argv)==2
bad=[]
print('Final config' if final else 'Fragment audit only; defaults and dependencies unresolved')
for group,keys,allowed in [('required',builtin,'y'),('driver',modules,'ym'),('review',extra,'ym')]:
 for key in keys:
  value=cfg.get(key,'?')
  print(group,key,value)
  if group!='review' and value not in allowed:bad.append(key)
print('Missing or unresolved:',', '.join(bad) or 'none')
if final and bad:sys.exit(1)
if final:print('Still verify installed modules, cgroup v2 memory+pids, binderfs, veth/nftables, DRM render node and native sync under Droidloom.')
