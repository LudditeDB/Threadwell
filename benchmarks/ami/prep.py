#!/usr/bin/env python3
"""Prepare AMI ES2004a references for benchmarking.

Run from this folder after ./fetch_ami.sh has downloaded the audio and annotations:
    python3 prep.py [--seconds 600]

Writes (all git-ignored, derived from the AMI corpus):
    ES2004a_first10min.wav  first N seconds of the mix-headset recording (default 600 s)
    ref.txt                 reference transcript (words only, no punctuation)
    ref_words.json          reference words as [start, speaker, word]
    ref.rttm                reference speaker segments in RTTM format

AMI Meeting Corpus, CC BY 4.0: https://groups.inf.ed.ac.uk/ami/corpus/
"""
import argparse
import json
import wave
import xml.etree.ElementTree as ET

p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
p.add_argument("--seconds", type=float, default=600.0, help="clip length in seconds (default 600)")
T = p.parse_args().seconds

with wave.open("ES2004a.Mix-Headset.wav") as w:
    sr = w.getframerate()
    data = w.readframes(int(T * sr))
    params = w.getparams()
with wave.open("ES2004a_first10min.wav", "wb") as o:
    o.setparams(params)
    o.writeframes(data)

words, rttm = [], []
for spk in "ABCD":
    for e in ET.parse(f"words/ES2004a.{spk}.words.xml").getroot():
        if e.tag != "w" or e.get("punc") == "true":
            continue
        s = float(e.get("starttime"))
        if s < T:
            words.append((s, spk, e.text))
    for e in ET.parse(f"segments/ES2004a.{spk}.segments.xml").getroot():
        s = float(e.get("transcriber_start"))
        en = float(e.get("transcriber_end"))
        if s < T:
            rttm.append(f"SPEAKER ES2004a 1 {s:.2f} {min(en, T) - s:.2f} <NA> <NA> {spk} <NA> <NA>")

words.sort()
with open("ref.txt", "w") as f:
    f.write(" ".join(x[2] for x in words) + "\n")
with open("ref_words.json", "w") as f:
    f.write(json.dumps(words))
with open("ref.rttm", "w") as f:
    f.write("\n".join(sorted(rttm, key=lambda l: float(l.split()[3]))) + "\n")
print(len(words), "ref words", len(rttm), "segs")
