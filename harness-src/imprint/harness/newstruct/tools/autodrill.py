#!/usr/bin/env python3
"""Opt-in model-free service command. Input is a workspace JSON request file."""
import argparse
import json
from pathlib import Path
from rm import call

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--request',type=Path,required=True)
    ap.add_argument('--out',type=Path);a=ap.parse_args()
    req=json.loads(a.request.read_text());req['cmd']='autodrill'
    result=call(req)
    text=json.dumps(result,indent=2)
    if a.out:a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(text+'\n')
    print(text)
    return int('error' in result)
if __name__=='__main__':raise SystemExit(main())
