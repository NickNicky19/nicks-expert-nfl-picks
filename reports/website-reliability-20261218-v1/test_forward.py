from forward import *
from assess import reopen
s=reopen()[-1]
b,p,_=source(DATA,14)
trial=derive(b,p)
for a in (*CONTROLS,'peers'):assert trial['orders'][a]==s['ranks']['orders'][a]
for sd in SIDES:assert trial['signals'][sd]==[s['quality'][sd][i]['peers']for i in trial['orders']['full'][sd]]
try:window(p,weekly.live_now())
except AssertionError:pass
else:raise AssertionError('Wrong week accepted')
print('W14 full board and peer scores reproduced, out-of-window issue refused')
# Exercise clocks without fabricating a W16 board, forecasts or any receipt.
start='2026-12-23T14:06:00Z'
cut='2026-12-23T14:30:00Z'
end='2026-12-23T16:00:00Z'
clocks=dict(preparation_start_utc=start,input_cutoff_utc=cut,issuance_deadline_utc=end,
            earliest_kickoff_utc='2026-12-24T23:00:00Z')
case=dict(week=16,season=2026,origin=clocks,lane='PENDING_PRIMARY_SERVER_PROOF',
          input_available_not_after=cut,comparison_packet_issued_at=cut)
window(case,weekly.instant(cut))
for delta,now in [({},start),({},'2026-12-23T16:00:01Z'),(dict(lane='LATE_ORIGIN_SHADOW'),end),
                  (dict(input_available_not_after='2026-12-23T14:30:01Z'),end),
                  (dict(origin=dict(clocks,earliest_kickoff_utc=end)),end)]:
    try:window(dict(case,**delta),weekly.instant(now))
    except AssertionError:continue
    raise AssertionError('Ineligible clock or lane accepted')
print('Clock boundary and five additional rejection checks passed')
