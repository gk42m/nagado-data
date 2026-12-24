#!/bin/sh
# 사용자가 한 번 돌린다 — 이 맥의 공공데이터 키를 GitHub 비밀값으로 넣는다(값은 화면에 나오지 않는다).
python3 -c "import json,os,sys;sys.stdout.write(json.load(open(os.path.expanduser('~/.seorap/agent.json')))['deploy_defines']['nagado']['DATA_GO_KR_KEY'])" | gh secret set DATA_GO_KR_KEY -R gk42m/nagado-data
