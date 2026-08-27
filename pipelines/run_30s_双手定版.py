#!/usr/bin/env python3
"""30秒数字人对口型出片(通用版 · 已脱敏)

给一张你的人物参考图 + 一段口播音频 → 提交 ComfyUI LongCat 工作流 → 输出 30 秒数字人视频。

配置方式(改下面常量,或用环境变量覆盖):
  COMFY_API       ComfyUI 地址,默认 http://127.0.0.1:6006
  COMFY_OUTPUT    ComfyUI 输出目录,默认 /root/ComfyUI/output(按你环境改)
  AVATAR_IMG      你的人像参考图文件名(放在 ComfyUI input/ 里) —— 必须是你自己的形象
  TTS_AUDIO       口播音频文件名(放在 ComfyUI input/ 里) —— 用你自己的配音
  工作流默认读仓库 workflows/longcat_30s.json

⚠️ 合规: 图(形象)和声(配音)都用你自己的。别人的脸和声音,不拿来用。
"""
import json, time, os, shutil, glob, sys
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(HERE)

API = os.environ.get("COMFY_API", "http://127.0.0.1:6006")
WF = os.path.join(REPO_ROOT, "workflows", "longcat_30s.json")
DEST = os.environ.get("OUT_DIR", os.path.join(REPO_ROOT, "output"))
COMFY_OUT = os.environ.get("COMFY_OUTPUT", "/root/ComfyUI/output")
IMG = os.environ.get("AVATAR_IMG", "your_avatar.png")   # 改成你自己的图
AUDIO = os.environ.get("TTS_AUDIO", "your_tts.wav")     # 改成你自己的配音
PREFIX = "digital_human"
W, H = 480, 832

os.makedirs(DEST, exist_ok=True)
if not os.path.exists(WF):
    sys.exit(f"找不到工作流: {WF}")
with open(WF) as f:
    wf = json.load(f)
if "_api_config" in wf:
    del wf["_api_config"]

wf["5"]["inputs"]["value"] = W
wf["6"]["inputs"]["value"] = H
wf["11"]["inputs"]["image"] = IMG
wf["19"]["inputs"]["audio"] = AUDIO
wf["22"]["inputs"]["value"] = 30.0
# 用定版工作流内置的双手框架提示词(节点27),不覆盖
# 嘴型收小定版值(防嘴张太大)
wf["17"]["inputs"]["audio_scale"] = 0.6
seed = int(time.time() * 1000) % 2**31
wf["34"]["inputs"]["seed"] = seed
wf["55"]["inputs"]["seed"] = seed
for nid in ["37", "66", "71", "72", "73"]:
    if nid in wf:
        wf[nid]["inputs"]["filename_prefix"] = PREFIX

print(f"[{time.strftime('%H:%M:%S')}] 提交数字人出片 seed={seed} ...", flush=True)
r = requests.post(f"{API}/prompt", json={"prompt": wf}, timeout=30)
print("提交:", r.status_code, r.text[:300], flush=True)
if r.status_code != 200:
    sys.exit(1)

pid = r.json()["prompt_id"]
print("prompt_id:", pid, flush=True)
t0 = time.time()
while True:
    time.sleep(30)
    try:
        h = requests.get(f"{API}/history/{pid}", timeout=15).json()
    except Exception:
        continue
    if pid in h:
        st = h[pid]["status"]
        if st.get("completed") or st.get("status_str") == "success":
            el = (time.time() - t0) / 60
            print(f"[{time.strftime('%H:%M:%S')}] 完成, 总耗时 {el:.1f} 分钟", flush=True)
            cands = sorted(glob.glob(os.path.join(COMFY_OUT, f"{PREFIX}*-audio.mp4")))
            if cands:
                final = os.path.join(DEST, f"{PREFIX}_out.mp4")
                shutil.copy(cands[-1], final)
                print("成品:", final, flush=True)
            break
        if st.get("status_str") == "error":
            print("失败:", st.get("messages", []), flush=True)
            break
