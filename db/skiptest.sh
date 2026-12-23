#!/bin/sh
# Proves FOR UPDATE SKIP LOCKED: two concurrent claimers never get the same rows.
psql -U islamic_companion -d islamic_companion -v ON_ERROR_STOP=1 -f /tmp/skiplock_setup.sql >/dev/null 2>&1

psql -U islamic_companion -d islamic_companion -t -A -f /tmp/skiplock_session_a.sql > /tmp/a.out 2>&1 &
sleep 1
psql -U islamic_companion -d islamic_companion -t -A -f /tmp/skiplock_session_b.sql > /tmp/b.out 2>&1
wait

echo "SESSION_A_CLAIMED:"; grep -E '^[0-9]+$' /tmp/a.out | tr '\n' ' '; echo
echo "SESSION_B_CLAIMED:"; grep -E '^[0-9]+$' /tmp/b.out | tr '\n' ' '; echo

A=$(grep -E '^[0-9]+$' /tmp/a.out | sort -u)
B=$(grep -E '^[0-9]+$' /tmp/b.out | sort -u)
OVERLAP=$(comm -12 <(echo "$A") <(echo "$B") | grep -c . || true)
COUNT_A=$(echo "$A" | grep -c .)
COUNT_B=$(echo "$B" | grep -c .)
echo "RESULT a_claimed=$COUNT_A b_claimed=$COUNT_B overlap=$OVERLAP"

psql -U islamic_companion -d islamic_companion -f /tmp/skiplock_cleanup.sql >/dev/null 2>&1
