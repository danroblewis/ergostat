import json,os
D=os.path.dirname(os.path.abspath(__file__)) + "/"
def S(text,refs=(),unsure=(),act=None,kind="text"):
    s={"kind":kind,"text":text,"refs":list(refs),"unsure":list(unsure)}
    if act: s["action"]={"tool":act[0],"item":act[1]}
    return s
def N(text,refs=(),unsure=(),act=None): return S(text,refs,unsure,act,"note")
def Tn(queue,steps,op=None,oprefs=()):
    t={"queue":queue}
    if op: t["operator"]=op; t["operator_refs"]=list(oprefs)
    t["steps"]=steps; return t
def items(kind,rows):
    return [{"id":f"{kind}/{i+1}","kind":kind,"state":"new","fields":f} for i,f in enumerate(rows)]
def save(n,scen,its,turns):
    json.dump({"scenario":scen,"items":its,"turns":turns},open(D+f"c{n}.json","w"),indent=1)

# ---------- c1 bug tracker
I="issue/"
r=[{"title":"Date picker shows wrong month on Dec 31","by":"ana","topic":"calendar","service":"web"},
{"title":"Date picker closes when scrolling on mobile","by":"ben","topic":"calendar","service":"web"},
{"title":"PDF export clips the right margin","by":"carla","topic":"export","service":"reports"},
{"title":"Login fails with plus sign in email","by":"dev","topic":"auth","service":"api"},
{"title":"Crash on empty cart checkout","by":"ana","topic":"checkout","service":"web"},
{"title":"Dark mode logo unreadable","by":"eli","topic":"theme","service":"web"},
{"title":"Crash when exporting empty report","by":"fay","topic":"export","service":"reports"},
{"title":"Search ignores accented letters","by":"gus","topic":"search","service":"api"},
{"title":"Typo in welcome email subject","by":"ben","topic":"email","service":"mailer"},
{"title":"Report export to PDF is slow for large tables","by":"carla","topic":"export","service":"reports"}]
t=[
Tn([I+"1",I+"2",I+"3"],[
S("Starting with the queue head. issue/1 says the date picker shows January when you open it on Dec 31.",[I+"1"]),
S("I can reproduce it. The picker adds a month before it checks the year rollover. Labelling it a bug in calendar and moving on.",[I+"1"],act=("label",I+"1")),
S("The second report is the same widget but a different fault, so it is not a dup of the first.",[I+"2",I+"1"]),
S("Assigning that one to the mobile team.",[I+"2"],act=("assign",I+"2"))]),
Tn([I+"3",I+"4",I+"10"],[
N("Three export-ish and auth reports in this batch. Keep the PDF ones apart: clipping is layout, slowness is rendering.",[I+"3",I+"10"],kind="note") if False else N("Keep the PDF ones apart: clipping is layout, slowness is rendering.",[I+"3",I+"10"]),
S("Confirmed the PDF clipping issue on a 12-column table. Fixing the page width constant is a one-line change.",[I+"3"],act=("label",I+"3")),
S("The plus-sign login failure comes from the email regex in the api. Needs an owner.",[I+"4"],act=("assign",I+"4")),
S("Nothing to do for the slow PDF report yet, it needs profiling data first.",[I+"10"])],
op="Can you look at the Dec 31 thing again later? Carla keeps asking about her export reports.",oprefs=[I+"1",I+"3",I+"10"]),
Tn([I+"5",I+"7",I+"9"],[
S("Declining this one, it's a dup of the earlier report about empty exports.",[I+"7",],unsure=[I+"5"],act=("decline",I+"7")),
S("The checkout crash is a different path: the cart total divides by item count. Marking it urgent.",[I+"5"],act=("label",I+"5")),
S("Typo in the mailer subject: fixed in the template, closing.",[I+"9"],act=("close",I+"9")),
S("Quiet round otherwise. Nothing about the login bug moved.",[I+"4"])]),
Tn([I+"6",I+"8"],[
S("Dark mode logo: the SVG has a hardcoded black fill. Assigning to Eli since it is his theme work.",[I+"6"],act=("assign",I+"6")),
S("Accent search is harder. It probably needs a normalisation step in the index, not a query tweak.",[I+"8"]),
S("Leaving it for now, I want to see how the tokenizer is configured first.",[I+"8"],act=("label",I+"8")),
S("Reminder to self: the weekend deploy freeze starts at 6pm.")],
op="That billing thing from Ana, is it in here?",oprefs=[]),
Tn([I+"1",I+"2",I+"6"],[
S("Answering Ana: no billing issue in the queue. The only two of hers are the Dec 31 picker bug and the checkout crash.",[I+"1",I+"5"]),
S("Re-checked the first picker bug with the fix branch. Passing, closing it.",[I+"1"],act=("close",I+"1")),
S("Round summary: closed the date bug and the typo, declined one dup, assigned three. Open: the mobile picker, login, accents, slow PDF.",[I+"1",I+"9",I+"7",I+"2",I+"4",I+"8",I+"10"]),
S("That is all for this round.")])]
save(1,"Assistant triages a bug tracker queue of web, api and reports issues for its operator.",items("issue",r),t)

# ---------- c2 support desk
K="ticket/"
r=[{"title":"Cannot log in after password reset","by":"maria","product":"app","topic":"login"},
{"title":"Login loop on the mobile app","by":"nils","product":"app","topic":"login"},
{"title":"Refund not received for November order","by":"olga","product":"billing","topic":"refund"},
{"title":"Invoice shows wrong VAT number","by":"pavel","product":"billing","topic":"invoice"},
{"title":"How do I export my contacts?","by":"quinn","product":"app","topic":"export"},
{"title":"Charged twice for annual plan","by":"rosa","product":"billing","topic":"charge"},
{"title":"Dark theme request","by":"sam","product":"app","topic":"feature"},
{"title":"Account deletion request","by":"tess","product":"app","topic":"privacy"},
{"title":"Webhook retries not firing","by":"umar","product":"api","topic":"webhook"},
{"title":"Cancel my subscription","by":"vera","product":"billing","topic":"cancel"}]
t=[
Tn([K+"1",K+"2",K+"5"],[
S("Opening the queue. Maria's reset email arrived but the new password is rejected.",[K+"1"]),
S("Replying with the cache-clearing steps and asking her to retry.",[K+"1"],act=("reply",K+"1")),
S("Nils has the login loop on mobile. Similar symptom, but his is the app, hers is the web form. Not merging them.",[K+"2",K+"1"]),
S("Quinn just needs the how-to link for contact export.",[K+"5"],act=("reply",K+"5"))]),
Tn([K+"3",K+"6",K+"4"],[
N("Two billing money problems, likely related to the November payment run. Check whether the double charge and the missing refund share a batch.",[K+"6",K+"3"]),
S("Rosa's double charge is confirmed in the ledger. Refunding one of the two payments.",[K+"6"],act=("refund",K+"6")),
S("Olga's refund was issued on the 28th, so it should land within five days. Telling her that.",[K+"3"],act=("reply",K+"3")),
S("The VAT invoice needs finance to reissue. Escalating.",[K+"4"],act=("escalate",K+"4"))],
op="Did the Pavel one go to finance? Also what about that refund thing from Rosa?",oprefs=[K+"4",K+"6"]),
Tn([K+"8",K+"10",K+"7"],[
S("Account deletion is a privacy request, so it needs the identity check before anything else.",[K+"8"]),
S("Sent the verification form.",[K+"8"],act=("reply",K+"8")),
S("Vera wants to cancel. Offering the pause option first, as the playbook says, but processing it if she says no.",[K+"10"],act=("reply",K+"10")),
S("Sam's dark theme request is a feature ask, logging it for product and closing.",[K+"7"],act=("close",K+"7"))]),
Tn([K+"9",K+"2"],[
S("Webhook retries: engineering says the retry worker was paused during maintenance. Waiting on their confirmation.",[K+"9"]),
S("Umar needs an update anyway, so I told him it is a known cause.",[K+"9"],act=("reply",K+"9")),
S("Back to the login loop. Logs show the token refresh failing on app version 4.2 only.",[K+"2"],act=("escalate",K+"2")),
S("It might also explain Maria's case, but her ticket says web, so I will leave that alone.",[],unsure=[K+"1"])]),
Tn([K+"1",K+"6",K+"8"],[
S("End of day. Maria replied that it works now, closing.",[K+"1"],act=("close",K+"1")),
S("Summary: two refunds handled, one escalation each to finance and engineering, one feature request closed.",[K+"6",K+"3",K+"4",K+"2",K+"7"]),
S("Tess has not returned the verification form, so the deletion stays on hold.",[K+"8"]),
S("Handing over to the night shift with no urgent items.")])]
save(2,"Assistant works a customer support desk queue of app, billing and API tickets.",items("ticket",r),t)

# ---------- c3 code review
C="change/"
r=[{"title":"Add retry to payment client","by":"wen","repo":"payments","topic":"retry"},
{"title":"Refactor date parsing helpers","by":"xavi","repo":"core","topic":"dates"},
{"title":"Fix date parsing for leap days","by":"yara","repo":"core","topic":"dates"},
{"title":"Bump http library to 3.2","by":"zed","repo":"deps","topic":"upgrade"},
{"title":"Remove deprecated v1 endpoints","by":"wen","repo":"api","topic":"cleanup"},
{"title":"Add rate limiter middleware","by":"xavi","repo":"api","topic":"limits"},
{"title":"Rename config keys for cache","by":"yara","repo":"core","topic":"config"},
{"title":"Add unit tests for invoice totals","by":"zed","repo":"payments","topic":"tests"},
{"title":"Update README install steps","by":"wen","repo":"docs","topic":"docs"},
{"title":"Speed up startup by lazy loading plugins","by":"xavi","repo":"core","topic":"perf"},
{"title":"Log request ids in errors","by":"yara","repo":"api","topic":"logging"}]
t=[
Tn([C+"1",C+"4",C+"9"],[
S("Reviewing the payment retry first. It retries on every error, including 4xx, which would double-charge in a bad case.",[C+"1"]),
S("Requesting changes: retry only on timeouts and 5xx.",[C+"1"],act=("request_changes",C+"1")),
S("The http bump looks mechanical. Tests pass, changelog shows no breaking changes.",[C+"4"],act=("approve",C+"4")),
S("README steps are fine, just one stale path. Approving with a comment.",[C+"9"],act=("approve",C+"9"))]),
Tn([C+"2",C+"3",C+"7"],[
N("Both date changes touch parse_date in core. Merge order matters: the refactor will conflict with the leap day fix.",[C+"2",C+"3"]),
S("Leap day fix is small and has a test. Approving this one first.",[C+"3"],act=("approve",C+"3")),
S("The refactor should rebase onto it. Asking Xavi to do that.",[C+"2"],act=("request_changes",C+"2")),
S("Config rename touches cache keys used in two other services. I would like a migration note before approving.",[C+"7"],act=("request_changes",C+"7"))],
op="Is the date thing from Yara merged yet? Wen was asking about it.",oprefs=[C+"3"]),
Tn([C+"5",C+"6",C+"11"],[
S("Removing v1 endpoints: grep shows two internal callers still use them. Holding until those move.",[C+"5"],act=("request_changes",C+"5")),
S("The limiter looks right but the default of 10 requests per second seems low for the batch client.",[C+"6"]),
S("Commenting rather than blocking, since it is configurable.",[C+"6"],act=("comment",C+"6")),
S("Request id logging is a nice small change. Approved.",[C+"11"],act=("approve",C+"11")),
S("Note the two earlier requests are still waiting on authors.",[C+"1",C+"2"])]),
Tn([C+"8",C+"10"],[
S("Invoice total tests cover the rounding cases I was worried about. Approving.",[C+"8"],act=("approve",C+"8")),
S("Lazy loading plugins is a good idea but it changes import order, and one plugin registers a hook at import.",[C+"10"]),
S("Asking for a test that proves the hook still registers.",[C+"10"],act=("request_changes",C+"10")),
S("Nothing else needs review today.")]),
Tn([C+"1",C+"2",C+"7"],[
S("Wen pushed the narrower retry. It now ignores 4xx. Approving.",[C+"1"],act=("approve",C+"1")),
S("Xavi rebased the parsing refactor on the leap fix, and the tests are green.",[C+"2",C+"3"],act=("approve",C+"2")),
S("Still no migration note on the cache keys, so that one stays blocked.",[C+"7"]),
S("Round summary: five approved, four waiting on authors. Oldest waiting is the v1 removal.",[C+"5"],unsure=[C+"7",C+"10",C+"6"])])]
save(3,"Assistant reviews a queue of code changes across several repositories.",items("change",r),t)

# ---------- c4 docs team
P="page/"
r=[{"title":"Getting started guide","by":"ines","section":"basics","state_note":"stale"},
{"title":"API authentication overview","by":"jo","section":"api","state_note":"draft"},
{"title":"API authentication troubleshooting","by":"jo","section":"api","state_note":"draft"},
{"title":"Release notes 4.2","by":"kai","section":"releases","state_note":"ready"},
{"title":"Release notes 4.1","by":"kai","section":"releases","state_note":"published"},
{"title":"Billing FAQ","by":"lena","section":"billing","state_note":"stale"},
{"title":"Glossary of terms","by":"ines","section":"basics","state_note":"ok"},
{"title":"Webhook setup walkthrough","by":"mo","section":"api","state_note":"broken screenshots"},
{"title":"Migration guide from v1","by":"jo","section":"api","state_note":"incomplete"}]
t=[
Tn([P+"1",P+"7",P+"4"],[
S("The getting started guide still shows the old signup screen. Flagging it for a screenshot refresh.",[P+"1"],act=("flag",P+"1")),
S("Glossary is fine, only two terms missing and they are minor.",[P+"7"]),
S("Release notes for 4.2 are ready. Publishing them now.",[P+"4"],act=("publish",P+"4")),
S("I linked back to the previous release's notes while I was there.",[P+"5"])]),
Tn([P+"2",P+"3",P+"9"],[
N("The two auth pages overlap a lot. Overview should say what, troubleshooting should say what goes wrong. Check for duplicated token examples.",[P+"2",P+"3"]),
S("Overview reads well. Needs a link to the troubleshooting page, adding that.",[P+"2"],act=("edit",P+"2")),
S("The troubleshooting one copies the token example from the overview word for word. Trimming it to a link.",[P+"3",P+"2"],act=("edit",P+"3")),
S("Jo's v1 migration guide has the headings but nothing under half of them. Not ready for review.",[P+"9"])],
op="Ask Jo about the auth pages, and do not forget the release one from Kai.",oprefs=[P+"2",P+"3",P+"4"]),
Tn([P+"6",P+"8"],[
S("Billing FAQ still quotes last year's prices. Marking it stale and notifying Lena.",[P+"6"],act=("flag",P+"6")),
S("The webhook walkthrough has three broken screenshots. Mo uploaded new ones last week but they were never linked.",[P+"8"]),
S("Relinking them now.",[P+"8"],act=("edit",P+"8")),
S("Nothing here about releases.")]),
Tn([P+"9",P+"1",P+"4"],[
S("Migration guide: filling in the missing sections would take a day, so it goes to Jo as a request, not an edit.",[P+"9"],act=("assign",P+"9")),
S("The new signup screenshots arrived. Updating the first page in the basics section.",[P+"1"],act=("edit",P+"1")),
S("Checked that the 4.2 notes are live and the changelog index lists them.",[P+"4"]),
S("Everything the operator asked about is done except the Jo conversation.",[],unsure=[P+"2",P+"3"])]),
Tn([P+"2",P+"6"],[
S("Jo confirmed the authentication pages can go out together next week.",[P+"2",P+"3"]),
S("Billing FAQ still waiting on Lena's pricing table.",[P+"6"]),
S("Round summary: published one release page, refreshed two guides, flagged the billing page, assigned the migration work.",[P+"4",P+"1",P+"8",P+"6",P+"9"])])]
save(4,"Assistant tends a documentation team's page queue: edits, flags and publishes pages.",items("page",P and [dict(x) for x in r]),t)

# ---------- c5 on-call
A="alert/"
r=[{"title":"High CPU on db-primary","by":"pager","service":"database","severity":"high"},
{"title":"Disk 85% full on logs-2","by":"pager","service":"logging","severity":"medium"},
{"title":"Checkout latency over 2s","by":"pager","service":"web","severity":"high"},
{"title":"Checkout error rate spike","by":"pager","service":"web","severity":"high"},
{"title":"Certificate expires in 7 days","by":"cron","service":"edge","severity":"low"},
{"title":"Queue depth growing on emails","by":"pager","service":"mailer","severity":"medium"},
{"title":"Replica lag on db-replica-2","by":"pager","service":"database","severity":"medium"},
{"title":"Failed backup job overnight","by":"cron","service":"database","severity":"high"},
{"title":"Synthetic login probe failing in eu","by":"probe","service":"auth","severity":"high"},
{"title":"Noisy test alert from staging","by":"probe","service":"staging","severity":"low"}]
t=[
Tn([A+"3",A+"4",A+"1"],[
S("Two checkout alerts at once, latency and errors. They are probably one incident.",[A+"3",A+"4"]),
S("Acknowledging the latency alert and opening an incident.",[A+"3"],act=("ack",A+"3")),
S("The error spike has the same start time, so I am merging it into the incident, not paging separately.",[A+"4",A+"3"],act=("merge",A+"4")),
S("Database CPU is high too, which fits. Acking it as related.",[A+"1"],act=("ack",A+"1"))]),
Tn([A+"7",A+"8",A+"1"],[
N("If the backup ran at the same time as the CPU burst, the backup is the likely cause and the replica lag a symptom.",[A+"8",A+"1",A+"7"]),
S("The overnight backup failed at 02:10 with a lock timeout. That lines up with the CPU burst.",[A+"8"],act=("ack",A+"8")),
S("Replica lag is at 40 seconds and falling. Watching it, no action.",[A+"7"]),
S("CPU is back to normal now, resolving it.",[A+"1"],act=("resolve",A+"1"))],
op="What was that disk thing? And is the cert one urgent?",oprefs=[A+"2",A+"5"]),
Tn([A+"2",A+"5",A+"6"],[
S("Answering you: the disk alert is logs-2 at 85 percent, rotating the oldest archives frees plenty.",[A+"2"],act=("ack",A+"2")),
S("The certificate has a week left, so not urgent. Creating a reminder for Thursday.",[A+"5"],act=("snooze",A+"5")),
S("Email queue is growing slowly, from the retry storm earlier. Checking the worker count.",[A+"6"]),
S("Scaled mailer workers up by two.",[A+"6"],act=("ack",A+"6"))]),
Tn([A+"9",A+"10",A+"3"],[
S("The eu login probe is failing from one region only. That smells like an edge or DNS fault, not our service.",[A+"9"]),
S("Escalating to the network on-call.",[A+"9"],act=("escalate",A+"9")),
S("The staging one is the usual flaky test alert. Silencing it again.",[A+"10"],act=("silence",A+"10")),
S("Checkout is back under a second, so resolving the incident.",[A+"3",A+"4"],act=("resolve",A+"3"))]),
Tn([A+"8",A+"9"],[
S("Re-ran the backup manually and it finished cleanly.",[A+"8"],act=("resolve",A+"8")),
S("Network on-call says a peering change caused the eu probe failures. It has been reverted.",[A+"9"]),
S("Handoff summary: checkout incident resolved, backup and CPU resolved, disk and mailer acked, cert snoozed, one staging alert silenced.",[A+"3",A+"4",A+"8",A+"1",A+"2",A+"6",A+"5",A+"10"],unsure=[A+"7"]),
S("Quiet night otherwise.")])]
save(5,"Assistant carries the on-call rota, triaging a queue of alerts for the operator.",items("alert",r),t)

# ---------- c6 data pipeline
J="job/"
r=[{"title":"Nightly orders load","by":"ops","dataset":"orders","schedule":"daily"},
{"title":"Nightly orders aggregate","by":"ops","dataset":"orders","schedule":"daily"},
{"title":"Weekly customer churn model","by":"dara","dataset":"customers","schedule":"weekly"},
{"title":"Hourly clickstream ingest","by":"ops","dataset":"events","schedule":"hourly"},
{"title":"Monthly revenue report","by":"emil","dataset":"finance","schedule":"monthly"},
{"title":"December invoice backfill","by":"emil","dataset":"finance","schedule":"once"},
{"title":"Dedupe customer records","by":"dara","dataset":"customers","schedule":"daily"},
{"title":"Export warehouse snapshot to archive","by":"ops","dataset":"warehouse","schedule":"weekly"},
{"title":"Refresh product catalogue","by":"fran","dataset":"catalogue","schedule":"daily"},
{"title":"Clickstream sessionisation","by":"ops","dataset":"events","schedule":"hourly"}]
t=[
Tn([J+"1",J+"2",J+"4"],[
S("Starting with the orders pair. The load finished at 01:12, so the aggregate can run right behind it.",[J+"1",J+"2"]),
S("Kicking off the aggregate.",[J+"2"],act=("run",J+"2")),
S("The clickstream ingest was late by twelve minutes because the source throttled. It is caught up now, no action.",[J+"4"]),
S("Sessionisation waits on it, and it is already queued.",[J+"10"],unsure=[J+"4"])]),
Tn([J+"7",J+"3",J+"9"],[
N("Dedupe has to finish before the churn model reads customers, or the model double counts. Check the order.",[J+"7",J+"3"]),
S("Running the dedupe first.",[J+"7"],act=("run",J+"7")),
S("Churn model next, scheduled for after the dedupe finishes.",[J+"3"],act=("schedule",J+"3")),
S("The catalogue refresh failed on a schema change. Retrying with the new column mapping.",[J+"9"],act=("retry",J+"9"))],
op="Did that December thing from Emil run? And hold the churn model until Dara says so.",oprefs=[J+"6",J+"3"]),
Tn([J+"6",J+"5"],[
S("The December backfill has not run, it was waiting for approval from Emil. He approved this morning.",[J+"6"]),
S("Starting it now. It will take about forty minutes.",[J+"6"],act=("run",J+"6")),
S("Monthly revenue should wait until the backfill completes, otherwise December is short.",[J+"5",J+"6"],act=("hold",J+"5")),
S("Holding the churn model too, per your note.",[J+"3"],act=("hold",J+"3"))]),
Tn([J+"8",J+"4",J+"10"],[
S("The weekly warehouse snapshot export is due. Disk on the archive is fine.",[J+"8"],act=("run",J+"8")),
S("Hourly runs are healthy again. Checking the lag on the ingest versus the sessions.",[J+"4",J+"10"]),
S("Sessionisation is two runs behind. Triggering a catch-up.",[J+"10"],act=("run",J+"10")),
S("No item needs attention besides those.")]),
Tn([J+"6",J+"5",J+"9"],[
S("Backfill done, 1.2 million rows added. Releasing the revenue report.",[J+"6"],act=("release",J+"5")),
S("Catalogue refresh succeeded on retry.",[J+"9"]),
S("Dara has not answered about the churn model, so it stays held.",[J+"3"]),
S("Round summary: orders pair done, dedupe done, backfill and revenue done, snapshot exported. Held: churn.",[J+"1",J+"2",J+"7",J+"6",J+"5",J+"8",J+"3"])])]
save(6,"Assistant operates a queue of scheduled data pipeline jobs for its operator.",items("job",r),t)

# stats
tot=[0,0,0];nt=ns=0
for n in range(1,7):
    d=json.load(open(D+f"c{n}.json"))
    nt+=len(d["turns"])
    for tr in d["turns"]:
        assert 5<=len(d["turns"])<=7 and 2<=len(tr["steps"])<=6,(n,)
        for s in tr["steps"]:
            ns+=1;assert len(s["text"])<400;tot[min(len(s["refs"]),2)]+=1
            assert not set(s["refs"])&set(s["unsure"])
    print(n,len(d["items"]))
print(nt,ns,tot)
