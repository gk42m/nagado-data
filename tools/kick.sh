#!/bin/sh
# GitHub 예약(cron)이 늦거나 빠질 때 대신 깨운다 — 마지막 실행이 25분 넘었고 도는 것이 없으면 publish 를 한 번 돌린다.
# 맥 launchd(com.gk42m.nagado-data.kick)가 매시 26 · 56분에 부른다. 예약이 제대로 돌면 아무 일도 하지 않는다.
export PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin
R=gk42m/nagado-data
last=$(gh run list -R $R -w publish -L1 --json createdAt,status -q '.[0] | "\(.status) \(.createdAt | fromdateiso8601)"') || exit 0
st=${last%% *}; at=${last##* }
[ "$st" = completed ] || exit 0
[ $(( $(date +%s) - at )) -ge 1500 ] && gh workflow run publish -R $R >/dev/null && date "+%F %T kick"
exit 0
