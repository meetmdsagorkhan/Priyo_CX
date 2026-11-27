#!/usr/bin/env python3
"""Inspect/remove an exact disposable native-test project after an interruption.

Dry-run by default. Never reads production credentials or matches by name prefix.
Only resources with the exact disposable Compose project label are eligible.
"""
import argparse
import json
import re
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project',required=True)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    if not re.fullmatch(r'priyo-native-test-[0-9a-f]{10}',args.project):
        parser.error('Only an exact priyo-native-test-<10 hex> project is allowed.')
    filter_value='label=com.docker.compose.project='+args.project
    containers=subprocess.check_output(['docker','ps','-aq','--filter',filter_value],text=True).split()
    if containers:
        for item in json.loads(subprocess.check_output(['docker','inspect',*containers])):
            assert item['Config']['Labels']['com.docker.compose.project']==args.project
    resources={kind:subprocess.check_output(['docker',kind,'ls','-q','--filter',filter_value],text=True).split() for kind in ('volume','network')}
    print(json.dumps({'project':args.project,'containers':containers,**resources,'apply':args.apply},indent=2))
    if not args.apply:return
    if containers:subprocess.run(['docker','rm','--force','--volumes',*containers],check=True,stdout=subprocess.DEVNULL)
    for kind,items in resources.items():
        if items:subprocess.run(['docker',kind,'rm',*items],check=True,stdout=subprocess.DEVNULL)
    print('Removed only resources labelled for '+args.project+'.')


if __name__=='__main__':main()
