#!/usr/bin/env python3
"""30秒数字人对口型出片(通用版 · 已脱敏) —— 与 run_30s 等价,可按需二选一。

给一张人物参考图 + 一段口播音频 → 提交 ComfyUI LongCat 工作流 → 输出 30 秒数字人视频。
(说明: 本脚本与 run_30s_双手定版.py 是同一流程, 只是输出前缀不同。要跑通套流程用它或它均可。)

配置: 同 run_30s。AVATAR_IMG / TTS_AUDIO 用你自己的形象和配音; COMFY_API / COMFY_OUTPUT 按你环境改。
"""
import json, time, os, shutil, glob, sys
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(HERE)

API = os.environ.get("COMFY_API", "http://127.0.0.1:6006")
WF = os.path.join(REPO_ROOT, "workflows", "longcat_30s.json")
DEST = os.environ.get("OUT_DIR", os.path.join(REPO_ROOT, "output"))
COMFY_OUT = os.environ.get("COMFY_OUTPUT", "/root/ComfyUI/output")
IMG = os.environ.get("AVATAR_IMG", "your_avatar.png")
AUDIO = os.environ.get("TTS_AUDIO", "your_tts.wav")
PREFIX = "digital_human_v2"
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
