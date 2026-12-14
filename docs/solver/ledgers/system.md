<!-- The takeaway ledger of /query?q=$system on the aws-sim demo ("chirp"), 1440 x 900, 2026-12-07, written by
scripts/page_review.py --ledger against the demo at 7bfb7d2cd. For the owner to correct: strike a line (~~...~~) that
should not count, move lines to reorder, add "missing: I expected ..." lines. Each correction becomes a fixture (a test
that the page conveys it, or does not) and evidence for an importance FACT in ergostat/layout/takeaways.py, never a
weight tuned to this page. -->

# Takeaway ledger: /query?q=$system

Every proposition the page could say, the most important first. *model* is where the solver put it, *drawn* where the browser actually drew it (first screen, below it, or not shown, and why). Correct it: strike (`~~...~~`) what should not count, move lines to reorder, add `missing: I expected ...` lines. Your corrections become tests that the page conveys them, and evidence for fixing importance facts.

- agreement of predicted and drawn: 0.969 over 97 propositions
- importance drawn on the first screen: 98.6
- first-screen space on panels of little value (best takeaway under 3): 4 %

## First fails: the most important not drawn on the first screen

- **6** closed rising [states series: new, open, pending +2] (trend; model: below; drawn: below)
- **5** most elements: router-budget (13) [scopes: router-budget, router-spend, routed-ticket] (comparison; model: below; drawn: below)
- **5** routed-ticket is wired to nothing in the model [associations graph] (state; model: none; drawn: none, not on the page)
- **4** deploy-feed peaked at 3 [events series: deploy-feed, ebs-feed, ec2-feed +9] (trend; model: below; drawn: below)
- **4** ecs-feed peaked at 3 [events series: deploy-feed, ebs-feed, ec2-feed +9] (trend; model: below; drawn: below)
- **4** helpdesk-feed peaked at 19 [events series: deploy-feed, ebs-feed, ec2-feed +9] (trend; model: below; drawn: below)
- **4** lb-feed peaked at 572 [events series: deploy-feed, ebs-feed, ec2-feed +9] (trend; model: below; drawn: below)
- **4** router-gate peaked at 1 [events series: deploy-feed, ebs-feed, ec2-feed +9] (trend; model: below; drawn: below)
- **4** happened stepped [happened by time series: happened] (trend; model: below; drawn: below)
- **4** routed-ticket peaked at 3 [items by time, materialization series: routed-ticket, ticket] (trend; model: below; drawn: below)

## First-screen space spent on little

- candidate:g-eddc62f11d: 38k px², its best drawn takeaway 0

## The ledger (top 60 of 250)

| # | importance (base + surprise) | kind | says | from | distance | model | drawn |
|---|---|---|---|---|---|---|---|
| 1 | 12 (6 + 6) | state | the loop holding unsolved-held is stuck | Control | – | first | first |
| 2 | 8.5 (5.5 + 3) | value | unsolved-held is 49, holds <= 40 | Control | – | first | first |
| 3 | 7 (4 + 3) | trend | routed-tickets.main rising | sensors series: routed-tickets.main, router-spend.main | – | first | first |
| 4 | 6.7 (2.5 + 4.2) | state | 1 of 5 items off | Items: ergostat.model-change | – | none | none: not on the page |
| 5 | 6.1 (2.5 + 3.6) | state | 2 of 20 runs off | Runs | – | none | none: not on the page |
| 6 | 6 (3 + 3) | trend | closed rising | states series: new, open, pending +2 | – | below | below |
| 7 | 5.5 (5.5 + 0) | structure | the loop holding router-budget | Control | – | first | first |
| 8 | 5.5 (5.5 + 0) | structure | the loop holding unsolved-held | Control | – | first | first |
| 9 | 5.5 (5.5 + 0) | value | router-budget is 0, holds <= 1 | Control | – | first | first |
| 10 | 5 (5 + 0) | comparison | most elements: router-budget (13) | scopes: router-budget, router-spend, routed-ticket | – | below | below |
| 11 | 5 (3.5 + 1.5) | state | routed-ticket is wired to nothing in the model | associations graph | – | none | none: not on the page |
| 12 | 4.5 (1.5 + 3) | state | the loop holding structure-searched is stuck | Control | – | first | first |
| 13 | 4 (3 + 1) | trend | deploy-feed peaked at 3 | events series: deploy-feed, ebs-feed, ec2-feed +9 | – | below | below |
| 14 | 4 (3 + 1) | trend | ecs-feed peaked at 3 | events series: deploy-feed, ebs-feed, ec2-feed +9 | – | below | below |
| 15 | 4 (3 + 1) | trend | helpdesk-feed peaked at 19 | events series: deploy-feed, ebs-feed, ec2-feed +9 | – | below | below |
| 16 | 4 (3 + 1) | trend | lb-feed peaked at 572 | events series: deploy-feed, ebs-feed, ec2-feed +9 | – | below | below |
| 17 | 4 (3 + 1) | trend | router-gate peaked at 1 | events series: deploy-feed, ebs-feed, ec2-feed +9 | – | below | below |
| 18 | 4 (2 + 2) | trend | happened stepped | happened by time series: happened | – | below | below |
| 19 | 4 (3 + 1) | trend | routed-ticket peaked at 3 | items by time, materialization series: routed-ticket, ticket | – | below | below |
| 20 | 4 (4 + 0) | value | routed-tickets.main is 1.93e+03 | forecast: router-budget | – | first | first |
| 21 | 3.5 (3.5 + 0) | comparison | most ahead hi: routed-tickets (1.98e+03) | forecast: router-budget | – | first | first |
| 22 | 3.5 (3.5 + 0) | comparison | most ahead lo: routed-tickets (1.98e+03) | forecast: router-budget | – | first | first |
| 23 | 3.5 (3.5 + 0) | comparison | most ahead: routed-tickets (1.98e+03) | forecast: router-budget | – | first | first |
| 24 | 3.5 (3.5 + 0) | comparison | most band: routed-tickets (1.36) | forecast: router-budget | – | first | first |
| 25 | 3.5 (3.5 + 0) | comparison | most level: routed-tickets (1.93e+03) | forecast: router-budget | – | first | first |
| 26 | 3.5 (3.5 + 0) | comparison | most rate: routed-tickets (49.9) | forecast: router-budget | – | first | first |
| 27 | 3.5 (1.5 + 2) | comparison | most events: None (200) | made: ergostat.ladder, routed-ticket | – | none | none: not on the page |
| 28 | 3.5 (3.5 + 0) | comparison | routed-tickets.main is the largest now | model:router-budget series: router-spend, route-ticket, rout | – | none | none: not on the page |
| 29 | 3.5 (3.5 + 0) | comparison | routed-tickets is the largest now | dynamics:router-spend series: router-spend, tickets-routed,  | – | none | none: not on the page |
| 30 | 3.5 (3.5 + 0) | comparison | routed-tickets.main is the largest now | series: router-spend, deploy-feed, ebs-feed +18 | – | none | none: not on the page |
| 31 | 3.5 (3.5 + 0) | comparison | tickets-routed is the largest now | control:router-budget series: router-spend, route-ticket, ro | – | none | none: not on the page |
| 32 | 3.5 (3.5 + 0) | distribution | most flows' candidate is flow.tickets-routed 1, support, 1 event (126 of 200) | compared | – | none | none: not on the page |
| 33 | 3.5 (3.5 + 0) | value | count: 5 | decisions | – | none | none: not on the page |
| 34 | 3 (3 + 0) | comparison | most age: route-ticket's runs from events stopped: 60 in a minute (the most 60); approve to reset its breaker (127491) | inbox | – | none | none: not on the page |
| 35 | 3 (3 + 0) | comparison | most count: superseded (91) | inbox by state | – | none | none: not on the page |
| 36 | 3 (3 + 0) | comparison | most points: router-spend (120) | forecast: router-budget | – | first | first |
| 37 | 3 (3 + 0) | distribution | age from 124566 to 127491 | inbox | – | none | none: not on the page |
| 38 | 3 (3 + 0) | distribution | most decisions' type is ladder:route-ticket (92 of 95) | inbox | – | none | none: not on the page |
| 39 | 3 (3 + 0) | sequence | latest time: flow.tickets-routed 1, support, 1 event | compared | – | none | none: not on the page |
| 40 | 3 (2 + 1) | trend | compared peaked at 3 | compared by time series: compared | – | none | none: not on the page |
| 41 | 3 (2 + 1) | trend | episodes peaked at 21 | episodes by time series: episodes | – | none | none: not on the page |
| 42 | 3 (2 + 1) | trend | program peaked at 20 | episodes by time, rung series: program, rule | – | none | none: not on the page |
| 43 | 3 (2 + 1) | trend | rule peaked at 1 | episodes by time, rung series: program, rule | – | none | none: not on the page |
| 44 | 3 (2 + 1) | trend | started peaked at 10 | episodes by time, kind series: started, stopped, switched on | – | none | none: not on the page |
| 45 | 3 (2 + 1) | trend | stopped peaked at 10 | episodes by time, kind series: started, stopped, switched on | – | none | none: not on the page |
| 46 | 3 (2 + 1) | trend | switched on peaked at 1 | episodes by time, kind series: started, stopped, switched on | – | none | none: not on the page |
| 47 | 3 (2 + 1) | trend | count peaked at 3 | items by time series: count | – | none | none: not on the page |
| 48 | 3 (3 + 0) | value | deploy-feed is 0 | events series: deploy-feed, ebs-feed, ec2-feed +9 | – | below | below |
| 49 | 3 (3 + 0) | value | ecs-feed is 0 | events series: deploy-feed, ebs-feed, ec2-feed +9 | – | below | below |
| 50 | 3 (3 + 0) | value | helpdesk-feed is 4 | events series: deploy-feed, ebs-feed, ec2-feed +9 | – | below | below |
| 51 | 3 (3 + 0) | value | lb-feed is 93 | events series: deploy-feed, ebs-feed, ec2-feed +9 | – | below | below |
| 52 | 3 (3 + 0) | value | router-gate is 1 | events series: deploy-feed, ebs-feed, ec2-feed +9 | – | below | below |
| 53 | 3 (3 + 0) | value | routed-ticket is 1 | materializations series: routed-ticket | – | first | first |
| 54 | 3 (3 + 0) | value | new is 6 | states series: new, open, pending +2 | – | below | below |
| 55 | 2.75 (1.25 + 1.5) | value | structure-searched is 240, holds <= 60 | Control | – | first | first |
| 56 | 2.5 (2.5 + 0) | comparison | most count: materialization ticket (302) | happened: arrived, moved | – | below | below |
| 57 | 2.5 (2.5 + 0) | comparison | closed is the largest now | states series: new, open, pending +2 | – | none | none: not on the page |
| 58 | 2.5 (2.5 + 0) | comparison | lb-feed is the largest now | events series: deploy-feed, ebs-feed, ec2-feed +9 | – | below | below |
| 59 | 2.5 (1 + 1.5) | sequence | a burst of 25 events | Events | – | none | none: not on the page |
| 60 | 2.5 (1 + 1.5) | sequence | a burst of 70 events | events log | – | none | none: not on the page |

## Missing (add yours)

- missing: 
