"""Brain2 CP002 ZERO-LLM deterministic MRS research adapter.

Reconstruction from MRS V1 core/Cognitive R1 and reverse-autocorrect/flow contracts.
NOT a recovered original engine and NOT learned intelligence. All proposed actions
are table/constraint-driven; the verifier uses independent equality and WCAG math.
"""
from __future__ import annotations
import copy
import difflib
import hashlib
import json
import math
import re
from collections import deque
from dataclasses import dataclass, field
from typing import Any
from .simulator_bridge import validate, forward, state_hash

FIELDS = ('title','subtitle','project','active','fps','latency','delta','completed',
          'theme.accent','theme.accent2','theme.glow','theme.hero','theme.surface','theme.ink')
ALIASES = {'headline':'title','heading':'title','titel':'title','subtitel':'subtitle',
           'product':'project','colour':'theme.accent','color':'theme.accent',
           'background':'theme.surface','foreground':'theme.ink'}
PALETTES = (
    {'theme.surface':'#0f1425','theme.ink':'#ffffff','theme.accent':'#a893ff'},
    {'theme.surface':'#081c1d','theme.ink':'#ffffff','theme.accent':'#70ffcf'},
    {'theme.surface':'#211923','theme.ink':'#ffffff','theme.accent':'#ffb47c'},
    {'theme.surface':'#101a2b','theme.ink':'#ffffff','theme.accent':'#83c9ff'},
)


def normal_field(s: str) -> str:
    s = s.strip().lower().replace('_','.').replace(' ','')
    if s in FIELDS: return s
    if s in ALIASES: return ALIASES[s]
    close = difflib.get_close_matches(s, list(FIELDS)+list(ALIASES), n=1, cutoff=.82)
    if close: return ALIASES.get(close[0],close[0])
    raise ValueError('unknown goal field: '+repr(s))


def normalize_goal(goal: dict) -> dict:
    if not isinstance(goal,dict):raise ValueError('goal must be mapping')
    out={}
    for k,v in goal.items():
        if k=='min_contrast':
            v=float(v)
            if not 1 <= v <= 21:raise ValueError('invalid min_contrast')
        else:
            k=normal_field(k)
            if not isinstance(v,str):raise ValueError('goal values must be text')
            if len(v)>200:raise ValueError('goal value too long')
        if k in out and out[k]!=v: raise ValueError('conflicting goal aliases for '+k)
        out[k]=v
    if len(out)>16: raise ValueError('goal too large')
    return out


def field_value(scene, field):
    if field.startswith('theme.'): return scene['theme'][field.split('.')[1]]
    return scene[field]


def linear(c):
    t=int(c,16)/255
    return t/12.92 if t<=0.04045 else ((t+0.055)/1.055)**2.4


def lum(color):
    if not re.fullmatch(r'#[0-9a-fA-F]{6}',color): return None
    return .2126*linear(color[1:3])+.7152*linear(color[3:5])+.0722*linear(color[5:7])


def contrast(a,b):
    x,y=lum(a),lum(b)
    if x is None or y is None:return 0.
    return (max(x,y)+.05)/(min(x,y)+.05)


def residual(scene,goal):
    misses={k:{'expected':v,'observed':field_value(scene,k)} for k,v in goal.items()
            if k!='min_contrast' and field_value(scene,k)!=v}
    if 'min_contrast' in goal:
        ratio=contrast(scene['theme']['surface'],scene['theme']['ink'])
        if ratio+1e-9 < goal['min_contrast']:
            misses['min_contrast']={'expected':goal['min_contrast'],'observed':round(ratio,5)}
    return misses


def goal_fingerprint(goal):
    return hashlib.sha256(json.dumps(goal,sort_keys=True,separators=(',',':')).encode()).hexdigest()


@dataclass
class DeterministicMRS:
    """Predict -> simulate forward/backward/lateral -> residual -> repair.

    The backwards route compiles goal constraints directly to minimal patches;
    the forward route tries one predicted next field; lateral checks palette
    alternatives. Search is bounded. Full repaint is NOT implicitly accepted.
    """
    max_rounds: int=20
    max_candidates: int=64
    memory: dict=field(default_factory=dict)

    def solve(self, base:dict, user_goal:dict) -> dict[str,Any]:
        start=copy.deepcopy(validate(base)); goal=normalize_goal(user_goal)
        locked=set(k for k in goal if k!='min_contrast')
        if 'min_contrast' in goal and ('theme.ink' in locked or 'theme.surface' in locked):
            # A hard target may be incompatible; search must be able to BRAKE.
            pass
        current=copy.deepcopy(start); receipts=[]; attempted=set(); moves=0; history=[]
        saved=[(state_hash(current),copy.deepcopy(current))]
        cache_key=(state_hash(start),goal_fingerprint(goal))
        if cache_key in self.memory:
            candidate=copy.deepcopy(self.memory[cache_key])
            if not residual(candidate,goal):
                return {'scene':candidate,'status':'PASS','goal':goal,'route':'VERIFIED_MACRO_REOPEN',
                        'rounds':0,'simulations':0,'initial_residual':residual(start,goal),'final_residual':{},
                        'receipts':[{'operation':'SEARCH_MEMORY','kind':'verified macro'}], 'start_sha256':state_hash(start),
                        'end_sha256':state_hash(candidate),'no_llm':True}
        initial=residual(start,goal)
        for round_idx in range(self.max_rounds):
            defects=residual(current,goal)
            if not defects:
                self.memory[cache_key]=copy.deepcopy(current)
                return {'scene':current,'status':'PASS','goal':goal,'route':'COMPASS_FORWARD_BACKWARD_LATERAL',
                        'rounds':round_idx,'simulations':moves,'initial_residual':initial,'final_residual':{},
                        'receipts':receipts,'start_sha256':state_hash(start),'end_sha256':state_hash(current),'no_llm':True}
            branches=[]
            # BACKWARD: compile target constraint into a verified local mutation.
            for field_id in sorted(defects):
                if field_id=='min_contrast':continue
                branches.append(('BACKWARD',[{'field':field_id,'value':goal[field_id]}]))
            # FORWARD: predict a valid correction from the current first residual.
            mismatches=[key for key in sorted(defects) if key!='min_contrast']
            if mismatches:
                k=mismatches[0]
                branches.append(('FORWARD_AUTOCORRECT',[{'field':k,'value':goal[k]}]))
            # LATERAL: visit different palette templates for unmet contrast.
            if 'min_contrast' in defects:
                for p in PALETTES:
                    acts=[{'field':k,'value':v} for k,v in p.items() if k not in locked and field_value(current,k)!=v]
                    if acts: branches.append(('LATERAL_PALETTE',acts))
                for v in ('#ffffff','#000000'):
                    if 'theme.ink' not in locked and current['theme']['ink']!=v:
                        branches.append(('REVERSE_CONTRAST',[{'field':'theme.ink','value':v}]))
            # MEET IN THE MIDDLE: apply only residual fields, preserving verified others.
            all_changes=[{'field':k,'value':goal[k]} for k in sorted(defects) if k!='min_contrast']
            if len(all_changes)>1:branches.append(('BIDIRECTIONAL_INTERSECTION',all_changes))
            ranked=[]
            for route,acts in branches:
                sig=tuple((a['field'],a['value']) for a in acts)
                candidate_key=(state_hash(current),sig)
                if candidate_key in attempted:continue
                attempted.add(candidate_key)
                if moves>=self.max_candidates:break
                try:
                    proposal,transitions=forward(current,acts)
                    moves+=1
                    new_defects=residual(proposal,goal)
                    # Compass: minimize failed constraints first; then mutation cost.
                    score=(len(new_defects),len(acts),tuple(sig))
                    ranked.append((score,route,acts,proposal,transitions,new_defects))
                except (ValueError,TypeError,KeyError):
                    moves+=1
                    receipts.append({'operation':'BRAKE','route':route,'reason':'invalid candidate','actions':acts})
            if not ranked:
                break
            ranked.sort(key=lambda x:x[0])
            _,route,acts,proposal,transitions,remaining=ranked[0]
            if len(remaining)>=len(defects):
                receipts.append({'operation':'BRAKE','reason':'no strictly improving candidate','residual':list(defects)})
                break
            # Compiler / referee gate, R1-style exact transaction identity check.
            previous=state_hash(current);current=proposal
            if previous==state_hash(current):raise AssertionError('no-op candidate committed')
            receipts.append({'operation':'CORRECT','route':route,'actions':acts,'before':previous,
                             'after':state_hash(current),'remaining':list(remaining),'transitions':transitions,
                             'verified_local_transition':True})
            saved.append((state_hash(current),copy.deepcopy(current)))
        defects=residual(current,goal)
        # No false PASS; return last validated state with unresolved residual explicit.
        return {'scene':current,'status':'BRAKE_UNRESOLVED' if defects else 'PASS','goal':goal,
                'route':'COMPASS_FORWARD_BACKWARD_LATERAL','rounds':self.max_rounds,'simulations':moves,
                'initial_residual':initial,'final_residual':defects,'receipts':receipts,
                'start_sha256':state_hash(start),'end_sha256':state_hash(current),'no_llm':True}
