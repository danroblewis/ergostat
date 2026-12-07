import{o as Z,l as ee,M as ne,S as U,G as E,a as te,R as se,b as oe,T as re,B as ae,c as ie,s as le}from"./solve.worker-CV8sb0eG.js";const de=new Set(["table","stat","bars","time-chart"]),Y=(n,s,h)=>n==="stat"?s.spark&&h.series>0?["value","trend"]:["value"]:n==="table"?h.rows>1?["value","comparison"]:["value"]:n==="bars"?["comparison"]:n==="time-chart"?h.series>1?["trend","comparison"]:["trend"]:[];function C(n){const s=n.cfg||{},h={...s.spark?{spark:!0}:{},...s.legend&&s.legend!=="below"?{legend:s.legend}:{}},r={kind:n.kind,draw:{},conveys:Y(n.kind,h,n),cfg:n.cfg,stats:n.stats,own:!0};if(!de.has(n.kind)||n.head||n.silent||n.empty||n.family||n.repeated||!n.cfg)return[r];const f=n.series||0,l=n.rows||0,o={...s,columns:void 0,spark:!1,legend:void 0},e=[r],a=(i,w,P,g)=>{const $=Y(i,w,n);r.conveys.every(p=>$.includes(p))&&(i===n.kind&&JSON.stringify(w)===JSON.stringify(h)||e.push({kind:i,draw:w,conveys:$,cfg:P,stats:g,own:!1}))},d={...o,fit:!0};if(f>0){const i=n.stats?.panes??1;a("time-chart",{},{...d},{series:f,panes:i}),f>1&&a("time-chart",{legend:"end"},{...d,legend:"end"},{series:f,panes:i}),f<=6&&(a("stat",{},{...d,label:!0},{tiles:f}),a("stat",{spark:!0},{...d,label:!0,spark:!0},{tiles:f})),a("table",{},{...o,columns:[{name:"series",chars:16},{name:"value",chars:8}]},{rows:f,columns:2})}else if(l>0){const i=n.kind==="table"&&s.columns?.length?s.columns:[{name:"label",chars:16},{name:"value",chars:8}];a("table",{},{...o,columns:i},{rows:l,columns:i.length}),l===1&&a("stat",{},{...d,label:!0},{tiles:Math.max(1,i.length-1)}),(i.length===2||n.kind==="bars")&&a("bars",{},{...o,beside:0},{rows:l,label_chars:Math.max(4,...i.slice(0,1).map(w=>w.chars??8))})}return e}const H=(n,s,h)=>s.own?n:{...n,id:`${n.id}#${h}`,kind:s.kind,cfg:s.cfg,stats:s.stats},D=8,I=n=>Math.ceil(n/D);function he(n){const s={...n,panels:[...n.panels].sort((t,m)=>t.yaml-m.yaml||(t.id<m.id?-1:t.id>m.id?1:0))},h=oe(s.width),r=new Map(s.panels.map(t=>[t.id,t])),f=new se(s,h,r,re),l=Z(s),o=ae[h],e=te[h],a=t=>Math.floor(t/12*(o+e.column)-e.column),d=h==="narrow"?44:24,i=new Map;for(const t of[...l.values()].flat()){const m=i.get(t.link.writer)||new Set;m.add(t.link.dim==="time"?"range":"click"),i.set(t.link.writer,m)}const w={none:{writesRange:!1,writesClick:!1},range:{writesRange:!0,writesClick:!1},click:{writesRange:!1,writesClick:!0}},P=(t,m)=>{const k=[];return m.forEach((G,Q)=>{const L=H(t,G,Q);for(const S of U[h])for(const F of["none",...i.get(t.id)||[]]){const N=new Set;for(const _ of f.formsAt(L,S,w[F])){const W=t.silent?0:I(_.height),T=`${_.fit}:${W}`;if(N.has(T))continue;N.add(T);const x=_.natWidth,V=!(t.silent||t.head||["time-chart","spans","page-query"].includes(L.kind));k.push({span:S,role:F,fit:_.fit,h:W,px:t.silent?0:_.height,hidden:Math.round(_.hidden*10),stretched:V&&x!=null&&a(S)>x*1.15,gestures:_.gestures.filter(q=>Math.min(q.target.w,q.target.h)>=d).map(q=>q.kind),chunks:_.contribution.chunks,alt:Q,timed:L.kind==="time-chart"||L.kind==="spans"})}}}),k},g=s.panels.filter(t=>!t.head&&!t.silent),p=g.length>0&&g.every(t=>t.empty)?[...g].sort((t,m)=>m.importance-t.importance||t.yaml-m.yaml)[0].id:null,c=s.panels.map(t=>{const m=t.origin!=="candidate",k=!t.head&&!t.silent&&t.empty&&t.id!==p,G=k?["out"]:m&&t.folded?["folded"]:t.head||t.silent?["shown"]:["shown","folded","out"],Q=k?[]:C(t);return{id:t.id,title:t.title||t.id,kind:t.kind,group:t.group,family:t.family??null,question:t.view??(m?`panel:${t.id}`:`cand:${t.id}`),importance:Math.round(Math.max(0,t.importance)*10),given:m,head:!!t.head,lead:!!t.lead,silent:t.silent,empty:t.empty,prose:!!t.prose,timed:t.kind==="time-chart"||t.kind==="spans",yaml:t.yaml,prefer:t.prefer??null,sig:t.sig,states:G,alts:Q.map(({kind:L,draw:S,conveys:F,own:N})=>({kind:L,draw:S,conveys:F,own:N})),forms:k?[]:P(t,Q)}}),u=[];for(const t of[...l.values()].flat())u.push({id:ee(t.link),dim:t.link.dim,writer:t.link.writer,readers:t.link.readers,gesture:t.link.gesture,yaml:!1});for(const t of s.fixed||[])u.push({id:`yaml:${t.writer}>${t.readers.join(",")}`,dim:`yaml:${t.names.join(",")}`,writer:t.writer,readers:t.readers,gesture:"click",yaml:!0});const R={};for(const t of l.keys())R[t]=s.panels.filter(m=>!m.silent&&m.splits.some(k=>k.dim===t)).map(m=>m.id);const b=s.last&&(!s.last.band||s.last.band===h)?{order:s.last.order,span:s.last.span}:null;return{band:h,width:s.width,fold:Math.floor(s.fold/D),spans:U[h],mostInRow:ne[h],gap:{row:I(e.row),group:I(e.group),head:I(ie)},glance:Math.floor(E.fixations/E.perPanel),splits:R,panels:c,links:u,last:b}}function fe(n,s,h={}){const r=s.components||{},f=n.panels.map(o=>{const e=r[o.id];if(!e)return o;const a=C(o),d=a.findIndex(i=>!i.own&&i.kind===e.kind&&JSON.stringify(i.draw)===JSON.stringify(e.draw));return d<0?o:{...H(o,a[d],d),id:o.id}}),l=le({...n,panels:f},{budget:0,decision:s,scoring:h.scoring,why:h.why});return Object.keys(r).length&&(l.components=r,l.log=[...l.log,`drawn as another rendering the Bible allows: ${Object.entries(r).map(([o,e])=>`${o} as ${e.kind}${Object.keys(e.draw).length?` (${JSON.stringify(e.draw)})`:""}`).join("; ")}`]),l}const v=["grid","scope","head","purpose","purpose_first","family","filters","axes","once","glance","important"],ce=20,y=n=>JSON.stringify(String(n)),K=n=>n==="time"?"time":y(n);function ue(n,s=ce){const h=[],r=e=>h.push(e);r(`most(${n.mostInRow}). fold(${n.fold}). gap_row(${n.gap.row}). gap_group(${n.gap.group}). gap_head(${n.gap.head}). glance(${n.glance}). threshold(${s}).`);for(const e of v)r(`rulename(${e}).`);const f=new Map;for(const e of n.panels){const a=y(e.id);r(`panel(${a}). imp(${a},${e.importance}). question(${a},${y(e.question)}). yamlpos(${a},${e.yaml}).`);for(const d of e.states)r(`can(${a},${d}).`);for(const d of["given","head","lead","silent","empty"])e[d]&&r(`${d}(${a}).`);e.group&&r(`group(${a},${y(e.group)}).`),e.family&&r(`family(${a},${y(e.family)}).`),e.prefer&&r(`prefer(${a},${e.prefer}).`),f.has(e.sig)||f.set(e.sig,f.size),r(`sig(${a},${f.get(e.sig)}).`),e.forms.forEach((d,i)=>{r(`form(${a},${i},${d.span},${d.role},${d.fit},${d.h},${d.hidden},${d.stretched?1:0}). formrole(${a},${i},${d.role}). hm(${a},${i},${Math.min(d.h,20)}). formalt(${a},${i},${d.alt??0}).${d.timed??e.timed?` formtimed(${a},${i}).`:""}`);for(const w of[...new Set(d.gestures)].sort())r(`keeps(${a},${i},${w}).`)})}for(const e of n.links){const a=y(e.id);r(`link(${a},${K(e.dim)},${y(e.writer)},${e.gesture}).`),e.yaml?r(`yamllink(${a}).`):r(`dim(${K(e.dim)}).`);for(const d of e.readers)r(`reads(${a},${y(d)}).`)}for(const[e,a]of Object.entries(n.splits))for(const d of a)r(`splits(${K(e)},${y(d)}).`);const l=new Set(n.panels.map(e=>e.id)),o=(n.last?n.last.order:[...n.panels].sort((e,a)=>e.yaml-a.yaml).filter(e=>e.given).map(e=>e.id)).filter(e=>l.has(e));for(let e=0;e+1<o.length;e++)r(`pairpref(${y(o[e])},${y(o[e+1])}).`);return h.join(`
`)}const pe=n=>Math.max(1,n.panels.filter(s=>s.states.includes("shown")).length);var we=`% The page as a constraint problem (invariant 14). The facts (lib/layout/model.ts, as atoms by lib/layout/asp/facts.ts)
% say what each panel is and every form it can take; the panels' specifications are the unknowns: which are on the
% page, folded or left out, each one's form and span, its row and its place in the row, and the filter links between
% them. Hard rules are integrity constraints, named by \`rule/1\` so a "why not" can name them (an unsatisfiable core
% over the rules that are on). The preferences are lexicographic (weak constraints at priority levels): the higher
% level is met as far as it can be before a lower one is looked at. Every rule is in docs/solver/proposals/
% constraint-model.md with its source.
%
% Heights are in units (model.ts UNIT px). Importance in tenths.

#const rows = 40.

% ---------------------------------------------------------------------------------------------------------------
% the unknowns

row(1..rows).
slot(1..K) :- most(K).

% each panel: on the page, folded into "More on this page", or left out (the states its facts allow)
1 { shown(P) : can(P,shown); folded(P) : can(P,folded); out(P) : can(P,out) } 1 :- panel(P).
answered(P) :- shown(P).
answered(P) :- folded(P).

% each shown panel: one form (a span and a fit at a height), one row, one place in its row
1 { use(P,F) : form(P,F,_,_,_,_,_,_) } 1 :- shown(P).
1 { in(P,R) : row(R) } 1 :- shown(P).
1 { at(P,K) : slot(K) } 1 :- shown(P).

% the filter links: for each dimension, at most one (one writer per name)
{ on(L) : link(L,D,_,_) } 1 :- dim(D).
on(L) :- yamllink(L), link(L,_,W,_), shown(W), reads(L,Q), shown(Q).

% ---------------------------------------------------------------------------------------------------------------
% what the unknowns make

span(P,S) :- use(P,F), form(P,F,S,_,_,_,_,_).
% the component and options it is drawn with (its form's rendering: alts.ts), and whether that is on a time axis
comp(P,A) :- use(P,F), formalt(P,F,A).
timed(P) :- use(P,F), formtimed(P,F).
#defined formtimed/2.
h(P,H) :- use(P,F), form(P,F,_,_,_,H,_,_).
used(R) :- in(_,R).
filled(R,K) :- in(P,R), at(P,K).
group_of(P,G) :- panel(P), group(P,G).
group_of(P,top) :- panel(P), not group(P,_).
rowscope(R,G) :- in(P,R), group_of(P,G).
reader(L,Q) :- on(L), reads(L,Q), shown(Q).
writes(P,range) :- on(L), link(L,time,P,_).
writes(P,click) :- on(L), link(L,D,P,_), D != time.
role_of(P,R) :- writes(P,R).
role_of(P,none) :- shown(P), not writes(P,_).

% the rows' heights and where each row starts, as far as the first screen
rh(R,H) :- used(R), H = #max { Hp,P : in(P,R), h(P,Hp) }.
runstart(R) :- used(R), R > 1, rowscope(R,G), not rowscope(R-1,G).
headed(R) :- runstart(R), rowscope(R,G), G != top.
gap(R,0) :- R = 1, used(R).
gap(R,G+Hd) :- runstart(R), gap_group(G), gap_head(Hd), headed(R).
gap(R,G) :- runstart(R), gap_group(G), not headed(R).
gap(R,G) :- used(R), R > 1, not runstart(R), gap_row(G).
y(1,0) :- used(1).
y(R+1,Y+H+G) :- y(R,Y), rh(R,H), gap(R+1,G), fold(Fo), Y+H+G <= Fo.
% (a panel is on the first screen when its top and the first of its body, up to 160 px, are above the fold)
h20(P,M) :- use(P,F), hm(P,F,M).
fits(R,M) :- y(R,Y), fold(Fo), M = 0..20, Y + M <= Fo.
first(P) :- in(P,R), h20(P,M), fits(R,M).

% ---------------------------------------------------------------------------------------------------------------
% the hard rules: each one named, and on unless the "why not" leaves it out

#defined off/1.
rule(X) :- rulename(X), not off(X).

% grid: the band's spans, at most \`most\` panels in a row, a row's spans summing to the grid's twelve (a row short of
% it only at the end of its section); rows one after another, places in a row one after another
:- rule(grid), row(R), slot(K), #count { P : in(P,R), at(P,K) } > 1.
:- rule(grid), filled(R,K), K > 1, not filled(R,K-1).
:- rule(grid), used(R), R > 1, not used(R-1).
runend(R) :- used(R), rowscope(R,G), not rowscope(R+1,G).
:- rule(grid), used(R), #sum { S,P : in(P,R), span(P,S) } != 12, not runend(R).
:- rule(grid), used(R), #sum { S,P : in(P,R), span(P,S) } > 12.

% scope: a titled row's panels are one section, their rows its own and one after another
:- rule(scope), rowscope(R,G1), rowscope(R,G2), G1 < G2.
:- rule(scope), group(_,G), #count { R : rowscope(R,G), not rowscope(R-1,G) } > 1.

% the head first, alone; what the page is for read first after it, top left
heads(N) :- N = #count { P : head(P), shown(P) }.
:- rule(head), head(P), in(P,R), heads(N), R > N.
:- rule(head), head(P), in(P,R), in(Q,R), Q != P.
:- rule(purpose), lead(P), shown(P), heads(N), not in(P,N+1).
:- rule(purpose), lead(P), shown(P), not at(P,1).
% what the page is for is answered on the first screen
:- rule(purpose_first), lead(P), shown(P), not first(P).
:- rule(purpose_first), lead(P), not shown(P), can(P,shown).

% quiet and empty: drawn as nothing, alone in its row
:- rule(grid), silent(P), in(P,R), in(Q,R), Q != P.

% nothing to draw is never on the page (its facts allow only "out")

% one figure in parts: shown or folded together, in one row, each part the same width (when a row can hold it)
:- rule(family), family(P,F), family(Q,F), shown(P), not shown(Q).
:- rule(family), family(P,F), family(Q,F), folded(P), not folded(Q).
famsize(F,N) :- family(_,F), N = #count { P : family(P,F) }.
:- rule(family), family(P,F), family(Q,F), famsize(F,N), most(K), N <= K, in(P,R), shown(Q), not in(Q,R).
:- rule(family), family(P,F), family(Q,F), in(P,R), in(Q,R), span(P,S), not span(Q,S).

% filters: a writer is on the page, keeps its gesture in a form big enough to hit, writes at most one click, and is
% read before every panel it narrows (reading order: row, then place in the row); a link reads something
:- rule(filters), on(L), link(L,_,W,_), not shown(W).
:- rule(filters), on(L), not reader(L,_).
:- rule(filters), on(L), link(L,_,W,G), use(W,F), not keeps(W,F,G).
:- rule(filters), shown(P), #count { L : on(L), link(L,D,P,_), D != time } > 1.
:- rule(filters), use(P,F), formrole(P,F,Ro), not role_of(P,Ro).
:- rule(filters), on(L), link(L,_,W,_), reader(L,Q), in(W,R1), in(Q,R2), R1 > R2.
:- rule(filters), on(L), link(L,_,W,_), reader(L,Q), in(W,R), in(Q,R), at(W,K1), at(Q,K2), K1 > K2.
% a panel narrowed by a name the YAML's gesture sets is never on the page without that gesture's panel
:- rule(filters), yamllink(L), link(L,_,W,_), reads(L,Q), shown(Q), not shown(W), not folded(W).

% time axes under one range are aligned: the same left edge and width
startcol(R,1,0) :- used(R).
startcol(R,K+1,C+S) :- startcol(R,K,C), in(Q,R), at(Q,K), span(Q,S), C + S < 12, slot(K+1).
col(P,C) :- in(P,R), at(P,K), timedmember(P), startcol(R,K,C).
timedmember(P) :- link(L,time,P,_), timed(P).
timedmember(P) :- link(L,time,_,_), reads(L,P), timed(P).
:- rule(axes), on(L), link(L,time,W,_), timed(W), reader(L,Q), timed(Q), span(W,S), not span(Q,S).
:- rule(axes), on(L), link(L,time,W,_), timed(W), reader(L,Q), timed(Q), col(W,C), not col(Q,C).

% the same answer is never drawn twice (two panels of one query, neither narrowing the other)
feeds(P,Q) :- on(L), link(L,_,P,_), reader(L,Q).
:- rule(once), shown(P), shown(Q), P < Q, sig(P,S), sig(Q,S), not feeds(P,Q), not feeds(Q,P).

% a panel the page's query offers is taken only for a question no better panel already answers
:- rule(once), answered(P), not given(P), question(P,Qn), answered(P2), P2 != P, question(P2,Qn), imp(P2,I2), imp(P,I), I2 >= I.

% the glance: the first screen holds no more panels than a glance takes in
:- rule(glance), glance(N), #count { P : first(P), not silent(P), not head(P) } > N.

% the important questions are answered on the page, not folded: every panel at or above the threshold
:- rule(important), threshold(T), imp(P,I), I >= T, can(P,shown), not shown(P), not lesser(P).
lesser(P) :- question(P,Qn), question(P2,Qn), P2 != P, shown(P2), imp(P2,I2), imp(P,I), I2 >= I.

% ---------------------------------------------------------------------------------------------------------------
% the preferences, most important first (a higher level is met as far as it can be before a lower one counts)

tier(P,3) :- imp(P,I), I >= 30.
tier(P,2) :- imp(P,I), I >= 20, I < 30.
tier(P,1) :- imp(P,I), I >= 10, I < 20.
tier(P,0) :- imp(P,I), I < 10.
qtier(Qn,T) :- question(_,Qn), T = #max { T2 : question(P,Qn), tier(P,T2), not empty(P) }, T >= 0.
qshown(Qn) :- question(P,Qn), shown(P).
qanswered(Qn) :- question(P,Qn), answered(P).

% (every level is in every answer's costs, so its position names it: asp/solve.ts LEVELS)
level(23;22;21;20;19;13;12;11;10;9;8;7;6;5;4;3;2;1).
:~ level(L). [0@L, level]
% 1. the questions answered on the page, the most important first
:~ qtier(Qn,T), not qshown(Qn). [1@20+T, Qn]
% 2. answered at all (folded is one gesture away) rather than left out
:~ qtier(Qn,T), not qanswered(Qn). [1@19, Qn]
% 3. the most important answers on the first screen
:~ shown(P), tier(P,T), not first(P), not silent(P). [1@10+T, P]
% 4. filters where panels vary: a dimension three or more shown panels split on, narrowed by nothing
narrowed(D) :- on(L), link(L,D,_,_).
:~ dim(D), #count { P : splits(D,P), shown(P) } >= 3, not narrowed(D). [1@9, D]
% 5. nothing left out of a form: fit steps given up (tenths)
:~ use(P,F), form(P,F,_,_,_,_,X,_), X > 0. [X@8, P]
% 6. nothing stretched past what its content needs
:~ use(P,F), form(P,F,_,_,_,_,_,1). [1@7, P]
% 7. no white space inside a row: every panel as tall as its row
cnt(R,C) :- used(R), C = #count { P : in(P,R), not silent(P) }.
:~ rh(R,H), cnt(R,C). [H*C@6, R]
:~ h(P,H), not silent(P). [-H@6, P]
% 8. a filter beside, or right above, what it narrows: no other panel between them
wrow(L,R) :- on(L), link(L,_,W,_), in(W,R).
after(L,R+1) :- wrow(L,R), row(R+1).
after(L,R+1) :- after(L,R), row(R+1).
rrow(L,R) :- reader(L,Q), in(Q,R).
beforelast(L,R-1) :- rrow(L,R), R > 1.
beforelast(L,R-1) :- beforelast(L,R), R > 1.
between(L,X) :- in(X,R), after(L,R), beforelast(L,R), not reads(L,X).
:~ between(L,X). [1@5, L, X]
% 9. a page no longer than it needs to be
:~ rh(R,H). [H@4, R, rh]
:~ gap(R,G). [G@4, R, gap]
% 10. the author's component and options (a panel drawn as its own rendering, not another the Bible allows it)
:~ comp(P,A), A > 0. [1@3, P]
% 11. the author's preferences: the YAML's sizes, and the order this viewer last saw (else the YAML's)
:~ span(P,S), prefer(P,S2), S != S2. [1@2, P]
before(P,Q) :- pairpref(P,Q), in(P,R1), in(Q,R2), R1 < R2.
before(P,Q) :- pairpref(P,Q), in(P,R), in(Q,R), at(P,K1), at(Q,K2), K1 < K2.
:~ pairpref(P,Q), shown(P), shown(Q), not before(P,Q). [1@1, P, Q]

#show shown/1. #show folded/1. #show out/1. #show use/2. #show in/2. #show at/2. #show on/1.

% ---------------------------------------------------------------------------------------------------------------
% where the search starts (clingo's domain heuristic, --heuristic=Domain): each panel on the page, alone in its row at
% the full width, in the YAML's order. A start, never a rule: the solver moves away from it wherever a preference says.
% (one figure in parts starts in one row, its parts sharing the width; a panel the YAML folded or the page cannot show
% takes no row)
famunit(P,F) :- family(P,F), famsize(F,N), most(K), N <= K.
unitof(P,F) :- famunit(P,F).
unitof(P,P) :- panel(P), not famunit(P,_).
unitpos(U,Y) :- unitof(_,U), Y = #min { Y2,P : unitof(P,U), yamlpos(P,Y2) }.
rank(P,N) :- unitof(P,U), unitpos(U,Y), N = #count { U2 : unitpos(U2,Y2), unitof(Q,U2), can(Q,shown), Y2 < Y }.
#heuristic shown(P) : can(P,shown), given(P). [1,true]
#heuristic shown(P) : can(P,shown), not given(P). [1,false]
unitsize(U,N) :- unitof(_,U), N = #count { Q : unitof(Q,U) }.
unitslot(P,K+1) :- unitof(P,U), K = #count { Q : unitof(Q,U), Q < P }.
#heuristic use(P,F) : form(P,F,S,_,_,_,_,_), formalt(P,F,0), unitof(P,U), unitsize(U,N), S * N = 12. [2,true]
#heuristic at(P,K) : unitslot(P,K). [2,true]
% (rows: left to the solver)
`;const O=[{level:23,id:"questions-3",says:"the most important questions (importance 3 and up) answered on the page"},{level:22,id:"questions-2",says:"the questions of importance 2 answered on the page"},{level:21,id:"questions-1",says:"the questions of importance 1 answered on the page"},{level:20,id:"questions-0",says:"the least important questions answered on the page"},{level:19,id:"answered",says:"every question answered, if only folded"},{level:13,id:"first-3",says:"the most important answers on the first screen"},{level:12,id:"first-2",says:"answers of importance 2 on the first screen"},{level:11,id:"first-1",says:"answers of importance 1 on the first screen"},{level:10,id:"first-0",says:"the other answers on the first screen"},{level:9,id:"narrowed",says:"a filter where three or more panels vary"},{level:8,id:"whole",says:"nothing left out of a form (fit steps given up)"},{level:7,id:"stretch",says:"nothing stretched past what its content needs"},{level:6,id:"white",says:"no white space inside a row"},{level:5,id:"beside",says:"a filter right above what it narrows"},{level:4,id:"length",says:"a page no longer than it needs to be"},{level:3,id:"component",says:"each panel drawn as the YAML (or its question) drew it, not another rendering the Bible allows"},{level:2,id:"sizes",says:"the YAML's sizes"},{level:1,id:"order",says:"the order last seen here (else the YAML's)"}],j={grid:"the textbook grid: the band's spans, a few panels a row, each row filling its twelve columns (short only at a section's end)",scope:"a titled row's panels are one section, in rows of their own, one after another",head:"the page's head first, alone",purpose:"what the page is for is read first after the head, top left",purpose_first:"what the page is for is on the first screen",family:"one figure in parts stays together: shown or folded together, in one row, each part the same width",filters:"a filter's panel is on the page, keeps its gesture, sets one name, and is read before what it narrows",axes:"time charts under one range share their left edge and width",once:"the same answer is never drawn twice; a question is answered by its best panel",glance:"the first screen holds no more panels than a glance takes in",important:"every question of importance 2 or more is on the page, not folded"};let A=null;function X(){return A||(A=import("./index.web-1PYlPI3V.js").then(async n=>(await n.init(),n))),A}async function M(n,s,h,r=!0){const f=await X(),l=performance.now();let o=null,e=null;const a=["-c",`rows=${s}`,"--warn=none","--heuristic=Domain",...r?["--opt-strategy=bb","--opt-mode=opt"]:["--opt-mode=ignore"]];let d;const i=new Promise(g=>{d=setTimeout(()=>g(null),h)}),w=await Promise.race([f.run(n,r?0:1,a,g=>{o=g,e==null&&(e=performance.now()-l)}),i]);clearTimeout(d),w||await f.restart();const P=w?.Call?.[(w.Calls??1)-1]?.Witnesses;return w&&P&&P.length&&(o=P[P.length-1]),{result:w?w.Result:"TIMEOUT",best:o,firstMs:e,ms:performance.now()-l,optimal:w?.Result==="OPTIMUM FOUND"}}function z(n){const s=n.indexOf("(");if(s<0)return{name:n,args:[]};const h=[];let r="",f=!1,l=0;for(const o of n.slice(s+1,-1)){if(f){if(o==="\\"){r+=o;continue}o==='"'&&(f=!1),r+=o;continue}if(o==='"'){f=!0,r+=o;continue}if(o==="("&&l++,o===")"&&l--,o===","&&l===0){h.push(r),r="";continue}r+=o}return h.push(r),{name:n.slice(0,s),args:h.map(o=>o.startsWith('"')?JSON.parse(o):/^-?\d+$/.test(o)?+o:o)}}function B(n,s,h="clingo"){const r=new Map(n.panels.map(p=>[p.id,p])),f=[],l=[],o=[],e=[],a=new Map,d=new Map,i=new Map;for(const p of s.Value){const{name:c,args:u}=z(p);c==="shown"?f.push(String(u[0])):c==="folded"?l.push(String(u[0])):c==="out"?o.push(String(u[0])):c==="on"?e.push(String(u[0])):c==="use"?a.set(String(u[0]),Number(u[1])):c==="in"?d.set(String(u[0]),Number(u[1])):c==="at"&&i.set(String(u[0]),Number(u[1]))}const w=[...f].sort((p,c)=>d.get(p)-d.get(c)||i.get(p)-i.get(c)),P={};for(const p of f){const c=r.get(p),u=c.forms[a.get(p)],R=u&&c.alts?.[u.alt??0];R&&!R.own&&(P[p]={kind:R.kind,draw:R.draw})}const g=[];let $=-1;for(const p of w){const c=r.get(p).forms[a.get(p)];d.get(p)!==$&&(g.push({ids:[],spans:[],forms:[]}),$=d.get(p));const u=g[g.length-1];u.ids.push(p),u.spans.push(c.span),u.forms.push({fit:c.fit,height:c.px})}return{shown:f,folded:l,out:o,links:e,order:w,rows:g,solver:h,components:P}}async function me(n,s={}){const h=he(n),r=`${we}
${ue(h)}`,f=pe(h),l=await M(r,f,s.deadlineMs??1e3);if(!l.best)throw new Error(`clingo: no layout (${l.result}${l.result==="UNSATISFIABLE"?": the rules cannot all be kept on this page":""})`);const o=B(h,l.best);o.log=[`clingo: ${l.optimal?"the best layout under the rules (proved)":"the best layout found"} in ${Math.round(l.ms)} ms (first at ${Math.round(l.firstMs??l.ms)} ms); preferences met: ${ge(l.best.Costs)}`];const e=fe(n,o,{scoring:s.scoring,why:s.why});return e.search={...e.search,ms:l.ms+e.search.ms},e.solver={name:"clingo",optimal:l.optimal,ms:Math.round(l.ms),firstMs:l.firstMs&&Math.round(l.firstMs),costs:l.best.Costs??[]},s.why&&e.trace&&(e.trace.conflicts=await J(h,r,f,o,l.best.Costs??[],s)),e}const ge=n=>(n||[]).map((s,h)=>s?`${O[h]?.id??h}: ${s}`:null).filter(Boolean).join(", ")||"all";async function J(n,s,h,r,f,l={}){const o=[],e=new Set(r.shown),a=n.panels.filter(i=>!e.has(i.id)&&i.states.includes("shown")&&!i.silent&&!i.head).sort((i,w)=>w.importance-i.importance||i.yaml-w.yaml).slice(0,l.whyPanels??6),d=l.whyDeadlineMs??400;for(const i of a){const w=r.folded.includes(i.id)?"unfolded, on the page":"on the page",P=`
:- not shown(${JSON.stringify(i.id)}).`,g=p=>`${s}${P}
${v.filter(c=>!p.includes(c)).map(c=>`off(${c}).`).join(`
`)}`,$=await M(g(v),h,d,!1);if($.result==="UNSATISFIABLE"){let p=[...v];for(const c of v){const u=p.filter(b=>b!==c);(await M(g(u),h,d,!1)).result==="UNSATISFIABLE"&&(p=u)}o.push({panel:i.id,what:w,constraints:p.map(c=>({id:c,says:j[c],kind:"hard"}))})}else if($.best){const c=(await M(g(v),h,Math.max(d,600),!0)).best?.Costs??[],u=c.findIndex((R,b)=>R!==(f[b]??0));u>=0&&c[u]>(f[u]??0)&&o.push({panel:i.id,what:w,constraints:[{id:O[u].id,says:`${O[u].says} (${f[u]??0} → ${c[u]})`,kind:"preference"}]})}}return o}var ye=Object.freeze({__proto__:null,LEVELS:O,RULE_SAYS:j,atom:z,clingo:X,decisionOf:B,runOnce:M,solveAsp:me,whyNot:J});export{O as L,j as R,fe as l,he as p,ye as s};
