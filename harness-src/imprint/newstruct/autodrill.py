"""Model-free bounded CEM with operator labels and mandatory in-flow confirmation."""
from __future__ import annotations
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import time
import uuid
import numpy as np
from .practice import View
from .runtime import segments
from .units import parse_units, rollout_units, num

DEFAULTS = dict(candidates=8, outcomes=4, generations=5, elite=2, sigma0=.02,
                shrink=.8, sigma_min=.004, pool=16, pool_target=13, confirmations=4,
                harvest_tries=6)

class Exhausted(Exception):
    pass


def fingerprint(root):
    h=hashlib.sha256()
    for f in sorted(Path(root).rglob('*')):
        if f.is_file() and '__pycache__' not in f.parts and f.suffix!='.pyc':
            h.update(str(f.relative_to(root)).encode()+b'\0'+f.read_bytes()+b'\0')
    return h.hexdigest()


def parameter_space(table, names, overrides):
    if not isinstance(names,list) or not names or len(names)!=len(set(names)):
        raise ValueError('autodrill parameters must be a nonempty list of distinct declared names')
    sizes=[]; values=[]; lows=[]; highs=[]
    for name in names:
        if name not in table:raise ValueError('undeclared parameter: '+str(name))
        row=table[name]
        base=np.asarray(row['value'],dtype=float)
        value=np.asarray(overrides.get(name,row['value']),dtype=float)
        if value.shape!=base.shape:raise ValueError('parameter shape mismatch: '+name)
        bounds=row.get('range')
        if not isinstance(bounds,list) or len(bounds)!=2 or any(x is None for x in bounds):
            raise ValueError('finite declared range required: '+name)
        low=np.broadcast_to(np.asarray(bounds[0],float),base.shape).ravel()
        high=np.broadcast_to(np.asarray(bounds[1],float),base.shape).ravel()
        v=value.ravel()
        if not (np.isfinite(v).all() and np.isfinite(low).all() and np.isfinite(high).all()
                and (low<high).all() and (low<=v).all() and (v<=high).all()):
            raise ValueError('invalid/out-of-range parameter: '+name)
        sizes.append((name,base.shape,v.size));values.extend(v);lows.extend(low);highs.extend(high)
    if len(values)>32:raise ValueError('at most32 scalar dimensions')
    def unpack(vector):
        out={};at=0
        for name,shape,n in sizes:
            out[name]=np.asarray(vector[at:at+n]).reshape(shape).tolist();at+=n
        return out
    return np.asarray(values),np.asarray(lows),np.asarray(highs),unpack


def search(backend, table, names, start, seed, cfg=None):
    """CEM local shortlist, then target-in-flow confirmation; every attempt charged."""
    cfg={**DEFAULTS,**(cfg or {})}
    mean,lo,hi,unpack=parameter_space(table,names,start)
    sigma=cfg['sigma0'];history=[];pool={}
    result=dict(ready_to_submit=False,reason='local_target_not_reached',params=unpack(mean),
                generations=history,candidate_confirmations=[],local_pass_whole_target_fail_candidates=0)
    def summarize():
        records=result['candidate_confirmations']
        result['local_validations']=[dict(rank=r['rank'],**r['local_validation']) for r in records if 'local_validation' in r]
        rows=[x for r in records for x in r.get('whole_confirmation',{}).get('rows',[])]
        result['confirmation_totals']=dict(n=len(rows),entered=sum(bool(x.get('entered')) for x in rows),
            k=sum(bool(x.get('entered') and x['ok']) for x in rows),task_k=sum(bool(x.get('task_success')) for x in rows))
        result['local_pass_whole_target_fail_candidates']=sum(
            r.get('local_validation',{}).get('k',0)>=cfg['pool_target'] and
            any(x.get('entered') and not x['ok'] for x in r.get('whole_confirmation',{}).get('rows',[])) for r in records)
        return result
    def remember(x,k,n,validation=None):
        key=tuple(float(v) for v in x)
        row=pool.setdefault(key,dict(x=x.copy(),k=0,n=0,order=len(pool)))
        row['k']+=k;row['n']+=n
        if validation is not None:row['validation']=validation
    try:
        backend.harvest()
        for g in range(cfg['generations']):
            z=np.random.default_rng([seed,g]).standard_normal((cfg['candidates']-1,len(mean)))
            candidates=[mean.copy()]+[np.clip(mean+sigma*row,lo,hi) for row in z]
            scores=[]
            for c,x in enumerate(candidates):
                k=sum(bool(backend.local(unpack(x),j,tag=f'g{g}:c{c}:s{j}')['ok']) for j in range(cfg['outcomes']))
                scores.append(k);remember(x,k,cfg['outcomes'])
            elite=sorted((i for i,n in enumerate(scores) if n>0),
                         key=lambda i:(-scores[i],float(np.linalg.norm(candidates[i]-mean)),i))[:cfg['elite']]
            if elite:
                mean=np.mean([candidates[i] for i in elite],axis=0)
                sigma=max(cfg['sigma_min'],sigma*cfg['shrink'])
            row=dict(generation=g,candidates=[x.tolist() for x in candidates],scores=scores,elites=elite,
                     mean=mean.tolist(),sigma=sigma)
            history.append(row);backend.event('generation',**row)
            overrides=unpack(mean);result['params']=overrides
            local=[backend.local(overrides,j,tag=f'g{g}:validate:{j}') for j in range(cfg['pool'])]
            k=sum(bool(r['ok']) for r in local);validation={'k':k,'n':len(local)}
            row['local_validation']=validation;remember(mean,k,len(local),validation)
            backend.event('local_validation',generation=g,**validation)
            if k>=cfg['pool_target']:break
        # Freeze the shortlist before inspecting any in-flow outcomes. Aggregate local rate,
        # then more observations, nearest final mean, then first-seen order resolve ties.
        shortlist=sorted(pool.values(),key=lambda r:(-Fraction(r['k'],r['n']),-r['n'],
                           float(np.linalg.norm(r['x']-mean)),r['order']))[:3]
        backend.event('shortlist',candidates=[dict(params=unpack(r['x']),k=r['k'],n=r['n']) for r in shortlist])
        for rank,candidate in enumerate(shortlist,1):
            overrides=unpack(candidate['x']);record=dict(rank=rank,params=overrides)
            result['candidate_confirmations'].append(record)
            local=candidate.get('validation')
            if local is None:
                local={'k':0,'n':0};record['local_validation']=local
                for j in range(cfg['pool']):
                    trial=backend.local(overrides,j,tag=f'rank{rank}:validate:{j}')
                    local['k']+=bool(trial['ok']);local['n']+=1
            record['local_validation']=local
            if local['k']<cfg['pool_target']:
                record['reason']='local_validation_failed';continue
            rows=[];record['whole_confirmation']={'rows':rows,'n':0,'entered':0,'k':0,'task_k':0}
            whole=record['whole_confirmation']
            while whole['entered']<cfg['confirmations']:
                r=backend.whole(overrides,len(rows),tag=f'rank{rank}:whole:{len(rows)}');rows.append(r)
                whole.update(n=len(rows),entered=sum(bool(x.get('entered')) for x in rows),
                             k=sum(bool(x.get('entered') and x['ok']) for x in rows),
                             task_k=sum(bool(x.get('task_success')) for x in rows))
            whole['passed']=whole['k']>=math.ceil(.75*cfg['confirmations'])
            # Counts candidates with any observed target transfer failure, including 3/4 passes.
            if whole['k']<whole['entered']:result['local_pass_whole_target_fail_candidates']+=1
            backend.event('target_confirmation',rank=rank,**{k:v for k,v in whole.items() if k!='rows'})
            if whole['passed']:
                result.update(ready_to_submit=True,reason='target_confirmed',params=overrides,
                              selected_rank=rank,local_validation=local,whole_confirmation=whole)
                return summarize()
            record['reason']='whole_target_confirmation_failed'
        result['reason']='no_candidate_passed_target_confirmation'
    except Exhausted as e:
        result['reason']=str(e)
    return summarize()


def validate_goal(task, goal, *, harvest=False):
    from . import judge
    if not isinstance(goal,dict):raise ValueError('operator target object required')
    if set(goal)=={'progress_at_least'}:
        judge.refuse(task)
        k=goal['progress_at_least']
        if type(k) is not int or not 0<=k<=judge.n_moves(task):raise ValueError('invalid progress target')
    elif goal=={'task_success':True}:pass
    elif harvest and goal=={'rest':True}:pass
    else:raise ValueError('supported targets: progress_at_least, task_success; harvest alone may use rest')


def operator_judgement(task,sim,rest,goal,*,entered,error,task_success=False):
    """Trusted adapter; returns scalar labels only, never scene geometry."""
    from . import judge
    stationary=bool(rest(sim)['ok'])
    progress=None
    if 'progress_at_least' in goal:
        tr=judge.truth(sim,rest);progress=judge.progress(task,tr)
        achieved=progress is not None and progress>=goal['progress_at_least']
    elif goal.get('task_success'):
        # End-state truth, not a learner check. Official label is separately used for whole confirmation.
        achieved=bool(task_success)
    else:achieved=True
    return dict(ok=bool(entered and not error and stationary and achieved),entered=bool(entered),
                rest=stationary,progress=progress,target=goal,error=error)


class TargetConfirmation:
    """Read-only operator label at the target boundary, before later task phases.

    Observation events do not step physics or alter the program's execution contract.
    An earlier target result survives later errors; a halted prefix never counts as entry.
    """
    def __init__(self, phases, config, evaluate, observer=None):
        self.indices={ph['name']:i for i,ph in enumerate(phases)}
        self.start=config['start'];self.stop=config['stop'];self.evaluate=evaluate
        self.observer=observer;self.entered=False;self.judgement=None
    def emit(self,event):
        if event.get('event')=='phase_start':
            i=self.indices[event['phase']]
            if self.start<=i<self.stop:
                self.entered=True
                # A fresh retry must replace any outcome from the previous attempt.
                self.judgement=None
            elif i>=self.stop and self.entered and self.judgement is None:
                self.judgement=self.evaluate(True,None)
        if self.observer is not None:self.observer.emit(event)
    def phase_event(self,event):
        if (event.get('event')=='phase' and self.indices.get(event.get('phase'))==self.stop-1
                and event.get('dispatched') is not False and self.entered):
            self.judgement=self.evaluate(True,None)
    def finish(self,error):
        return self.judgement if self.judgement is not None else self.evaluate(self.entered,error)


class Autodrill:
    def __init__(self,real):self.real=real

    def options(self,req):
        real=self.real;svc=real.svc
        if svc.units is None:raise ValueError('autodrill requires a rollout-unit budget')
        table=svc._check_program(req['program']);root=svc.path(req['program']);view=View(root,svc._rel(req['program']))
        choices={name:(a,b) for a,b,name in segments(view)}
        if req.get('segment') not in choices:raise ValueError('choose a declared rest segment by its start phase')
        a,b=choices[req['segment']]
        if a==0:raise ValueError('autodrill requires a nonzero rest boundary')
        start=req.get('params') or {};names=req.get('parameters')
        parameter_space(table,names,start)
        if set(start)-set(names):raise ValueError('params may override searched parameters only')
        harvest_params=req.get('harvest_params') or {}
        if harvest_params:parameter_space(table,list(harvest_params),harvest_params)
        target=req.get('target');start_target=req.get('start_target',{'rest':True})
        validate_goal(svc.task,target);validate_goal(svc.task,start_target,harvest=True)
        ids=real.layout_ids({'layouts':req.get('layouts'),'draw':req.get('draw',4),'seed':req.get('seed',0)})
        if len(set(ids))!=len(ids) or len(ids)<4:raise ValueError('at least4 distinct layouts required')
        if len(ids)>16:raise ValueError('at most16 layouts per bounded request')
        schedule=req.get('schedule','cem-v2')
        if schedule not in ('cem-v2','race-v3'):raise ValueError('unknown autodrill schedule')
        restore=req.get('restore_boundary_joints',False)
        if type(restore) is not bool:raise ValueError('restore_boundary_joints must be boolean')
        config=dict(DEFAULTS,schedule=schedule,restore_boundary_joints=restore)
        margins=req.get('check_margins',[])
        if not isinstance(margins,list):raise ValueError('check_margins must be a list')
        for m in margins:
            if not isinstance(m,dict) or m.get('phase') not in {p['name'] for p in view.phases[a:b]}:
                raise ValueError('margin phase must be inside the target segment')
            if not isinstance(m.get('path'),list) or not m['path'] or not math.isfinite(float(m['upper'])):
                raise ValueError('finite program margin upper limit and evidence path required')
        config['check_margins']=margins
        if len(ids)>4:
            config.update(outcomes=len(ids), pool=4*len(ids),
                          pool_target=math.ceil(.8*4*len(ids)), confirmations=len(ids))
        if schedule=='race-v3':config['confirmations']=2
        # Only harvest attempt count varies between the two registered task validations.
        tries=req.get('harvest_tries',config['harvest_tries'])
        if type(tries) is not int or not 1<=tries<=6:raise ValueError('harvest_tries must be1..6')
        config['harvest_tries']=tries
        requested=parse_units(req.get('allowance_units',0))
        if requested<=0:raise ValueError('positive allowance_units required')
        limit=min(requested,max(svc.units.left(),Fraction()))
        return dict(root=root,view=view,table=table,a=a,b=b,n=len(view.phases),ids=ids,target=target,
                    start_target=start_target,params=start,parameters=names,harvest_params=harvest_params,
                    config=config,limit=limit,seed=int(req.get('search_seed',req.get('seed',0))))

    def bound(self,req):
        opts=self.options(req)
        req['_limit_units']=str(opts['limit'])
        # Conservative upper bound: every fraction is >=1/N, each attempt bounded by a full episode.
        return math.ceil(opts['limit']*opts['n'])*(self.real.bound_episode(0,True)+
                (600 if opts['config']['restore_boundary_joints'] else 0))

    def run(self,req,use):
        opts=self.options(req)
        # Service already reserved this call's allowance; don't recompute from remaining availability.
        opts['limit']=Fraction(req['_limit_units'])
        backend=Backend(self.real,opts,use)
        search_fn=search
        if opts['config']['schedule']=='race-v3':
            from .autodrill_race import search as search_fn
        result=search_fn(backend,opts['table'],opts['parameters'],opts['params'],opts['seed'],opts['config'])
        result.update(command='autodrill',program=opts['view'].rel,program_hash=backend.version,
                      request_id=backend.ident,rollouts=backend.count,spent_units=num(use['units']),
                      charged_steps=sum(use[k] for k in ('steps','operator_steps','observe_steps','label_steps')),
                      evidence=backend.public_rows,states=list(backend.states.values()),
                      qualification='Native RAX registration/rehearsal still required; no submission performed')
        backend.event('result',**result)
        return result


class Backend:
    def __init__(self,real,opts,use):
        self.real=real;self.o=opts;self.use=use;self.count=0;self.states={};self.public_rows=[]
        self.version=fingerprint(opts['root']);self.ident=uuid.uuid4().hex[:16]
        self.journal=real.svc.ledger.with_name('autodrill-'+self.ident+'.jsonl')
        self.event('start',program_hash=self.version,segment=[opts['a'],opts['b']],target=opts['target'],
                   start_target=opts['start_target'],layouts=opts['ids'],config=opts['config'],seed=opts['seed'])

    def event(self,event,**data):
        with self.journal.open('a') as f:
            f.write(json.dumps(dict(t=time.time(),event=event,**data),default=str)+'\n');f.flush()

    def execute(self,state,a,b,over,goal,tag,*,whole=False,store=False):
        if (self.real.svc.ledger.parent/'STOP_AUTODRILL').exists():raise Exhausted('operator_stop_before_rollout')
        if fingerprint(self.o['root'])!=self.version:raise Exhausted('program_changed_during_search')
        units=rollout_units(a,b,self.o['n'],self.real.open_end)
        reserve=0 if whole else self.o['config']['confirmations']
        if not whole and self.o['config']['schedule']=='race-v3':reserve*=Fraction(self.o['b'],self.o['n'])
        if self.use['units']+units+reserve>self.o['limit']:raise Exhausted('budget_exhausted_before_confirmation')
        import shutil
        if min(shutil.disk_usage('/').free,shutil.disk_usage(self.real.svc.ledger.parent).free)<30*1024**3:
            raise Exhausted('low_disk_before_rollout')
        start=time.monotonic();self.count+=1
        self.event('admitted',tag=tag,layout=state['layout_id'],start=a,stop=b,units=str(units))
        try:
            res=self.real.episode(self.o['root'],state,a,b,early=False,over=over or None,
                 store_at=b if store else None,label=whole,why='autodrill:'+self.ident+':'+tag,log=True,
                 operator_goal=None if whole else goal,operator_segment=not whole,
                 confirmation=dict(start=self.o['a'],stop=self.o['b'],target=self.o['target']) if whole else None,
                 restore_boundary_joints=self.o['config']['restore_boundary_joints'])
            self.real._charge(self.use,res)
            self.use["restores"] += int(a>0)
        except Exception as e:
            # Unknown execution extent: charge admitted span conservatively, never a free failed attempt.
            self.use['units']+=units;self.use['steps']+=self.real.step_cap-int(state['steps'])
            self.event('worker_error',tag=tag,units=str(units),error=repr(e),charge='conservative full motion remainder')
            raise
        judgement=(res.get('target_confirmation') if whole else res.get('operator_judgement')) or {}
        row=dict(tag=tag,layout=state['layout_id'],start=a,stop=b,steps0=state['steps'],
                 state_reused=a>0,params=over,seconds=time.monotonic()-start,
                 units=num(res['units']),charge=res['charge'],ok=bool(judgement.get('ok')),entered=bool(judgement.get('entered')),
                 task_success=bool(res.get('label')) if whole else None,
                 restoration=res.get('restoration'),judgement=judgement,first_failure=res.get('first_failure'),error=res.get('error'),checks=res['rows'])
        self.event('rollout',**row);self.public_rows.append(row)
        return row,res

    def reusable_whole(self,state):
        c=state.get('created_by',{});goal=self.o['start_target']
        return ((c.get('cmd')=='whole-rest-cache' or c.get('cmd')=='run' and c.get('autodrill_compatible')) and c.get('program_hash')==self.version and
                c.get('rest') is True and ('progress_at_least' not in goal or
                c.get('progress') is not None and c['progress']>=goal['progress_at_least']))

    def harvest(self):
        o=self.o;contract=dict(program_hash=self.version,phase=o['a'],target=o['start_target'])
        for lid in o['ids']:
            for sid,s in self.real.states.items():
                if s['layout_id']==lid and s['phase_index']==o['a'] and (s.get('created_by')==contract or self.reusable_whole(s)) and (not o['config']['restore_boundary_joints'] or s.get('robot_joints')):
                    self.states[lid]=sid;self.event('reuse',layout=lid,state=sid);break
            if lid in self.states:continue
            for attempt in range(o['config']['harvest_tries']):
                st=self.real.state(self.real.initial(lid))
                row,res=self.execute(st,0,o['a'],o['harvest_params'],o['start_target'],f'harvest:{lid}:{attempt}',store=True)
                if row['ok'] and res.get('_objects'):
                    sid=self.real._put_state(lid,o['a'],st['steps']+res['steps'],res['_objects'],[],contract,robot_joints=res.get('_robot_joints'))
                    self.states[lid]=sid;break
            if lid not in self.states:raise Exhausted('harvest_failed:'+lid)

    def local(self,over,slot,tag):
        lid=self.o['ids'][slot%len(self.o['ids'])]
        row,_=self.execute(self.real.state(self.states[lid]),self.o['a'],self.o['b'],over,self.o['target'],tag)
        return row

    def whole(self,over,slot,tag):
        lid=self.o['ids'][slot%len(self.o['ids'])]
        row,_=self.execute(self.real.state(self.real.initial(lid)),0,self.o['b'] if self.o['config']['schedule']=='race-v3' else None,over,None,tag,whole=True)
        return row
