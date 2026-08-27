#!/usr/bin/env python3
"""分句情绪控制 TTS 脚本(通用版,已脱敏)

用法(注意:声音参考必须由你自己提供,本脚本不含任何真实录音):
  python3 build_emotion_tts.py "整段文案" --out output.wav \
      --voice-ref 你的声音参考.wav --emotion-ref 情绪参考.wav [--weights 0.6,0.9,1.2]
  python3 build_emotion_tts.py --segments seg1.txt seg2.txt seg3.txt --out output.wav \
      --voice-ref voice.wav --emotion-ref emotion.wav

自动: 按情绪曲线拆段 -> IndexTTS2 分段合成 -> ffmpeg 拼接(段间极短,靠句末自然停顿)
依赖: IndexTTS2 环境(自备,可用 --index-tts 指定), ffmpeg

合规: 声音参考请只用你自己的录音。别人的声音,不响、不拿来用。
"""
import argparse, json, os, subprocess, sys, tempfile

# 默认 IndexTTS2 安装根目录(使用者按自己环境改,或用 --index-tts 传)
INDEX_TTS = os.environ.get("INDEX_TTS", "/opt/index-tts")
DEFAULT_WEIGHTS = [0.6, 0.9, 1.2]
SILENCE = 0.05  # 段间停顿秒(极短,靠TTS句末自然停顿,避免纯静音拼接像卡顿)


def ensure_clean_reference(voice_ref):
    """先清洗参考再克隆,治'空旷房间回声'。手机录音带房间混响,不清洗会学进每句 TTS。

    清洗参数(实测): afftdn 降噪 + 高通 + 均衡 + loudnorm 归一 → 48000Hz 单声道。
    用户需自己提供干净参考;不想清洗可跳过此函数。
    """
    ref_neat = voice_ref + ".clean.wav"
    if os.path.exists(ref_neat) and os.path.getmtime(ref_neat) >= os.path.getmtime(voice_ref):
        return ref_neat
    subprocess.run([
        "ffmpeg", "-y", "-v", "error", "-i", voice_ref,
        "-af", "afftdn=nr=25:nf=-35,agate=threshold=0.044:attack=2:release=180,"
               "highpass=f=90,equalizer=f=300:t=q:w=1:g=-2,equalizer=f=4000:t=q:w=1.5:g=1,"
               "loudnorm=I=-16:LRA=11:TP=-1.5:linear=true,aresample=48000",
        "-ar", "48000", "-ac", "1", ref_neat], check=True)
    print(f"[prepare] 已清洗参考音频 -> {ref_neat}")
    return ref_neat


def run_batch(segments, weights, out_dir, voice_ref, emo_ref, py, index_tts):
    """分段合成,返回生成的wav列表(按顺序)"""
    batch = []
    for i, (seg, w) in enumerate(zip(segments, weights)):
        batch.append({
            "text": seg,
            "voice": voice_ref,
            "emotion_audio": emo_ref,
            "emotion_weight": str(w),
        })
    bf = os.path.join(out_dir, "seg.jsonl")
    with open(bf, "w", encoding="utf-8") as f:
        for t in batch:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")
    cmd = [py, "-m", "indextts.cli_v2", "batch",
           "--batch-file", bf, "--output-dir", out_dir, "--force"]
    r = subprocess.run(cmd, cwd=index_tts, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr[-2000:])
        sys.exit(1)
    return [os.path.join(out_dir, f"{i+1:04d}.wav") for i in range(len(segments))]


def trim_edges(wav, thr="-45dB"):
    """裁掉单段头尾纯静音(只裁真正的静音,保留句末气声;IndexTTS2 每段自带 padding)"""
    import tempfile as _tf
    fd, tmp = _tf.mkstemp(suffix=".wav")
    os.close(fd)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", wav,
                    "-af", f"silenceremove=start_periods=1:start_threshold={thr}:start_silence=0.03,"
                           f"areverse,silenceremove=start_periods=1:start_threshold={thr}:start_silence=0.03,"
                           f"areverse",
                    "-ac", "1", "-ar", "44100", tmp], check=True)
    return tmp


def concat(wavs, out, crossfade=0.18):
    """ffmpeg 链式 acrossfade 拼接:段间交叉淡化重叠过渡,无静音断裂,像真人说话"""
    if len(wavs) == 1:
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", wavs[0],
                        "-ac", "1", "-ar", "44100", out], check=True)
        return
    trims = [trim_edges(w) for w in wavs]
    inputs = []
    for w in trims:
        inputs += ["-i", w]
    fc, prev = [], "[0:a]"
    for i in range(1, len(trims)):
        label = f"[af{i}]"
        fc.append(f"{prev}[{i}:a]acrossfade=d={crossfade}{label}")
        prev = label
    cmd = ["ffmpeg", "-y", "-v", "error"] + inputs + \
          ["-filter_complex", ";".join(fc), "-map", prev,
           "-ac", "1", "-ar", "44100", out]
    subprocess.run(cmd, check=True)
    for t in trims:
        os.unlink(t)


def split_text(text, n):
    """按句号/问号/感叹号粗拆,尽量均分到n段(保持重点句在末段)"""
    import re
    parts = re.split(r"(?<=[。！？!?])", text)
    parts = [p for p in parts if p.strip()]
    if len(parts) <= n:
        return parts
    size = -(-len(parts) // n)
    segs = ["".join(parts[i:i + size]) for i in range(0, len(parts), size)]
    return segs[:n]


def main():
    ap = argparse.ArgumentParser(description="分句情绪 TTS(IndexTTS2)。声音参考请自定义。")
    ap.add_argument("text", nargs="?", help="整段文案(自动拆段)")
    ap.add_argument("--segments", nargs="+", help="手动分段(每段一个文件或直接文本)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--weights", default=",".join(map(str, DEFAULT_WEIGHTS)))
    ap.add_argument("--voice-ref", default=None, help="你自己的声音参考 wav(必填,可用 --voice-ref)")
    ap.add_argument("--emotion-ref", default=None, help="情绪参考 wav(可留空=用 voice-ref 当情绪)")
    ap.add_argument("--index-tts", default=INDEX_TTS, help="IndexTTS2 安装根目录")
    args = ap.parse_args()

    voice_ref = args.voice_ref
    if not voice_ref:
        ap.error("必须用 --voice-ref 提供你自己的声音参考(脚本不含任何真实录音)")
    if not os.path.isfile(voice_ref):
        ap.error(f"找不到声音参考: {voice_ref}")
    emo_ref = args.emotion_ref or voice_ref
    if not os.path.isfile(emo_ref):
        ap.error(f"找不到情绪参考: {emo_ref}")

    index_tts = args.index_tts
    py = os.path.join(index_tts, ".venv/bin/python")
    if not os.path.isfile(py):
        ap.error(f"IndexTTS2 环境不存在: {py}(用 --index-tts 指定你的安装目录)")

    weights = [float(x) for x in args.weights.split(",")]
    if args.segments:
        segs = []
        for s in args.segments:
            if os.path.isfile(s):
                segs.append(open(s, encoding="utf-8").read().strip())
            else:
                segs.append(s)
    elif args.text:
        segs = split_text(args.text, len(weights))
    else:
        ap.error("需要 text 或 --segments")
    if len(segs) != len(weights):
        print(f"段数({len(segs)}) 与权重数({len(weights)})不匹配,将自动对齐")
        weights = weights[:len(segs)] if len(segs) < len(weights) else weights + [1.0] * (len(segs) - len(weights))

    clean_ref = ensure_clean_reference(voice_ref)
    with tempfile.TemporaryDirectory() as td:
        wavs = run_batch(segs, weights, td, clean_ref, emo_ref, py, index_tts)
        concat(wavs, args.out)
    print(f"OK -> {args.out}")
    print("分段:", len(segs), "| 权重:", weights)


if __name__ == "__main__":
    main()
