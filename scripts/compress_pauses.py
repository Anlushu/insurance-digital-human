#!/usr/bin/env python3
"""压缩TTS停顿: 只压缩>=MIN_MS的停顿到KEEP秒, 采样率跟随原音频(防concat时长错乱)
用法: python3 compress_pauses.py <in.wav> <out.wav> [min_ms] [keep_s]
默认: min_ms=120(只处理>=120ms的停顿, 50-70ms是语音内部正常间隙别动), keep_s=0.08(保留气口)
坑: 静音片段采样率必须匹配原音频(ffprobe读取), 否则concat后时长砍半
"""
import subprocess, sys, tempfile, shutil

IN = sys.argv[1]
OUT = sys.argv[2]
MIN_MS = float(sys.argv[3]) if len(sys.argv) > 3 else 120
KEEP = float(sys.argv[4]) if len(sys.argv) > 4 else 0.08

# 原音频格式(静音片段必须同采样率,否则concat时长错乱)
info = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=sample_rate,channels",
                       "-of", "csv=p=0", IN], capture_output=True, text=True).stdout.strip()
sr, ch = info.split(",")
print(f"原音频: {sr}Hz {ch}ch")

# 检测停顿(灵敏)
r = subprocess.run(["ffmpeg", "-i", IN, "-af", "silencedetect=noise=-30dB:d=0.05", "-f", "null", "-"],
                   capture_output=True, text=True)
lines = r.stderr.split("\n")
silences = []
cur = None
for ln in lines:
    if "silence_start" in ln:
        cur = float(ln.split("silence_start: ")[1].split()[0])
    elif "silence_end" in ln and cur is not None:
        end = float(ln.split("silence_end: ")[1].split()[0])
        silences.append((cur, end))
        cur = None

# 只保留>=MIN_MS的; 合并相邻(<0.05s间隔)
big = []
for s, e in silences:
    if (e - s) * 1000 >= MIN_MS:
        if big and s - big[-1][1] < 0.05:
            big[-1] = (big[-1][0], e)
        else:
            big.append((s, e))

print(f"总停顿{len(silences)}处, >= {MIN_MS:.0f}ms的 {len(big)} 处:")
for s, e in big:
    print(f"  {s:.1f}s-{e:.1f}s ({(e-s)*1000:.0f}ms)")

if not big:
    print("无大停顿,直接复制")
    subprocess.run(["cp", IN, OUT])
    sys.exit(0)

total = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                              "-of", "csv=p=0", IN], capture_output=True, text=True).stdout.strip())

# 构建片段: 非静音段原样 + 静音段替换为KEEP秒
segs = []
pos = 0.0
for s, e in big:
    if s > pos + 0.01:
        segs.append((pos, s, False))
    segs.append((s, e, True))
    pos = e
if pos < total - 0.01:
    segs.append((pos, total, False))

tmpdir = tempfile.mkdtemp(prefix="pause2_")
parts = []
for i, (s, e, is_sil) in enumerate(segs):
    p = f"{tmpdir}/p{i}.wav"
    if is_sil:
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                        "-i", f"anullsrc=r={sr}:cl=mono", "-t", f"{KEEP:.3f}",
                        "-c:a", "pcm_s16le", p], check=True)
    else:
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{s:.3f}", "-to", f"{e:.3f}",
                        "-i", IN, "-c:a", "pcm_s16le", p], check=True)
    parts.append(p)

listf = f"{tmpdir}/list.txt"
with open(listf, "w") as f:
    for p in parts:
        f.write(f"file '{p}'\n")
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
                "-i", listf, "-c:a", "pcm_s16le", OUT], check=True)
shutil.rmtree(tmpdir, ignore_errors=True)

d2 = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                           "-of", "csv=p=0", OUT], capture_output=True, text=True).stdout.strip())
n = subprocess.run(["ffmpeg", "-i", OUT, "-af", "silencedetect=noise=-30dB:d=0.1", "-f", "null", "-"],
                   capture_output=True, text=True).stderr.count("silence_start")
print(f"✅ {total:.1f}s → {d2:.1f}s (压缩{total-d2:.1f}s), 剩余≥0.1s停顿 {n} 处")
