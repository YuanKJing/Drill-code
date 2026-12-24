"""Optional v3: sequential four-layout racing, two prefix confirmations, no model."""
import math
import numpy as np
from .autodrill import DEFAULTS, Exhausted, parameter_space


def margin(row, specs):
    """Only caller-declared program-check evidence; never operator geometry."""
    if not specs:return None
    checks={r[0]:r[4] for r in row.get('checks',[]) if len(r)>4}
    values=[]
    try:
        for s in specs:
            value=checks[s['phase']]
            for key in s['path']:value=value[key]
            if isinstance(value,bool):return None
            value=float(value)
            if s.get('absolute'):value=abs(value)
            result=float(s['upper'])-value
            if not math.isfinite(result):return None
            values.append(result)
    except (KeyError,IndexError,TypeError,ValueError):return None
    return min(values)


def rank_candidates(records):
    # Use margins only if every tied candidate has comparable complete evidence.
    # This group rule avoids a non-transitive pairwise comparator for missing values.
    ordered=[]
    for score in sorted({r['k'] for r in records},reverse=True):
        group=[r for r in records if r['k']==score]
        if all(r['margin'] is not None for r in group):
            group=sorted(group,key=lambda r:-r['margin'])
        ordered.extend(group)
    return ordered


def search(backend,table,names,start,seed,cfg=None):
    cfg={**DEFAULTS,**(cfg or {})}
    mean,lo,hi,unpack=parameter_space(table,names,start)
    sigma=cfg['sigma0'];history=[];confirmed=set()
    result=dict(schedule='race-v3',ready_to_submit=False,reason='local_target_not_reached',
                params=unpack(mean),generations=history,candidate_confirmations=[])
    def finish():
        records=result['candidate_confirmations']
        result['local_validations']=[dict(rank=r['rank'],**r['local_validation']) for r in records]
        rows=[x for r in records for x in r['whole_confirmation']['rows']]
        result['confirmation_totals']=dict(n=len(rows),entered=sum(bool(x.get('entered')) for x in rows),
            k=sum(bool(x.get('entered') and x['ok']) for x in rows),task_k=sum(bool(x.get('task_success')) for x in rows))
        result['local_pass_whole_target_fail_candidates']=sum(any(x.get('entered') and not x['ok']
            for x in r['whole_confirmation']['rows']) for r in records)
        return result
    try:
        backend.harvest()
        for g in range(cfg['generations']):
            z=np.random.default_rng([seed,g]).standard_normal((cfg['candidates']-1,len(mean)))
            xs=[mean.copy()]+[np.clip(mean+sigma*r,lo,hi) for r in z]
            generation=dict(generation=g,candidates=[x.tolist() for x in xs],trials=[])
            history.append(generation)
            scores=[]
            for c,x in enumerate(xs):
                if tuple(x) in confirmed:continue
                over=unpack(x);local=[];margins=[]
                score=dict(index=c,k=0,n=0,margin=None)
                scores.append(score);generation['trials'].append(score)
                for j in range(cfg['outcomes']):
                    r=backend.local(over,j,tag=f'g{g}:c{c}:s{j}');local.append(r)
                    margins.append(margin(r,cfg.get('check_margins')))
                    score.update(k=sum(bool(q['ok']) for q in local),n=len(local),
                        margin=min(margins) if all(v is not None for v in margins) else None)
                    if not r['ok']:break
                backend.event('race_candidate',generation=g,params=over,**score)
                if score['k']!=cfg['outcomes']:continue
                confirmed.add(tuple(x));rank=len(confirmed)
                whole=dict(rows=[],n=0,entered=0,k=0,task_k=0,passed=False)
                record=dict(rank=rank,params=over,local_validation=dict(k=score['k'],n=score['n'],margin=score['margin']),
                            whole_confirmation=whole)
                result['candidate_confirmations'].append(record)
                for j in range(2):
                    r=backend.whole(over,j,tag=f'rank{rank}:whole:{j}');whole['rows'].append(r)
                    whole['n']+=1;whole['entered']+=bool(r.get('entered'))
                    whole['k']+=bool(r.get('entered') and r['ok']);whole['task_k']+=bool(r.get('task_success'))
                    if not r.get('entered') or not r['ok']:break
                whole['passed']=whole['k']==2
                backend.event('target_confirmation',rank=rank,**{k:v for k,v in whole.items() if k!='rows'})
                if whole['passed']:
                    result.update(ready_to_submit=True,reason='target_confirmed',params=over,selected_rank=rank,
                                  local_validation=record['local_validation'],whole_confirmation=whole)
                    return finish()
                record['reason']='whole_target_confirmation_failed'
                if rank>=3:
                    result['reason']='no_candidate_passed_target_confirmation';return finish()
            elite=rank_candidates([s for s in scores if s['k']>0])[:cfg['elite']]
            if elite:
                mean=np.mean([xs[s['index']] for s in elite],axis=0)
                sigma=max(cfg['sigma_min'],sigma*cfg['shrink'])
            generation.update(elites=[s['index'] for s in elite],mean=mean.tolist(),sigma=sigma)
            backend.event('generation',**generation)
        if confirmed:result['reason']='no_candidate_passed_target_confirmation'
    except Exhausted as e:result['reason']=str(e)
    return finish()
