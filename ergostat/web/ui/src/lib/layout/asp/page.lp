% The page as a constraint problem (invariant 14). The facts (lib/layout/model.ts, as atoms by lib/layout/asp/facts.ts)
% say what each panel is and every form it can take; the panels' specifications are the unknowns: which are on the
% page, folded or left out, each one's form and span, its row and its place in the row, and the filter links between
% them. Hard rules are integrity constraints, named by `rule/1` so a "why not" can name them (an unsatisfiable core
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

% grid: the band's spans, at most `most` panels in a row, a row's spans summing to the grid's twelve (a row short of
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
