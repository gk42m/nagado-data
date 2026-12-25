#!/bin/sh
# 자료가 낡으면 대신 깨운다 — GitHub 예약(cron)이 늦거나 빠지거나, 돌았는데 아무것도 못 받은 때까지.
# 맥 launchd(com.gk42m.nagado-data.kick)가 매시 26 · 56분에 부른다. 특보를 받은 시각이 25분 안이면(30분마다 부르니 35분이면 한 번씩 건너뛴다) 아무 일도 하지 않는다.
export PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin
R=gk42m/nagado-data
# 스스로 잇는 사슬(tick.yml)이 끊겼으면 다시 잇는다.
[ -z "$(gh run list -R $R -w tick -L5 --json status -q '.[] | select(.status != "completed") | .status')" ] &&
  gh workflow run tick -R $R >/dev/null && echo "$(date '+%F %T') tick 다시 이음"
[ -n "$(gh run list -R $R -w publish -L3 --json status -q '.[] | select(.status != "completed") | .status')" ] && exit 0
age=$(curl -sfL -m 20 "https://gk42m.github.io/nagado-data/index.json?$(date +%s)" | python3 -c '
import json,sys,datetime as d
g=json.load(sys.stdin)["got"]["warn"]; now=d.datetime.now(d.timezone(d.timedelta(hours=9))).replace(tzinfo=None)
print(int((now-d.datetime.fromisoformat(g)).total_seconds()//60))') || age=999
[ "$age" -ge 25 ] && gh workflow run publish -R $R >/dev/null && echo "$(date '+%F %T') kick (자료 ${age}분 전)"
exit 0
