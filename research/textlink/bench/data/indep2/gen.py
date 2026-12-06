import json, os
import os
OUT=os.path.dirname(os.path.abspath(__file__))
def s(text, refs=(), unsure=(), act=None, kind="text"):
    d={"kind":kind,"text":text,"refs":list(refs),"unsure":list(unsure)}
    if act: d["action"]={"tool":act[0],"item":act[1]}
    return d
def t(queue, steps, op=None, opr=None):
    d={"queue":queue}
    if op: d["operator"]=op; d["operator_refs"]=opr or []
    d["steps"]=steps; return d
def F(p): return {"id":"file/"+p,"kind":"file","state":"open","fields":{"path":p}}
def T(n,f): return {"id":"test/"+n,"kind":"test","state":"open","fields":{"name":n,"file":f}}
def D(n,sub): return {"id":"todo/%d"%n,"kind":"todo","state":"open","fields":{"subject":sub}}
def I(n,title): return {"id":"issue/%d"%n,"kind":"issue","state":"open","fields":{"title":title}}
def P(n,title): return {"id":"pr/%d"%n,"kind":"pr","state":"open","fields":{"title":title}}
sessions={}

# ---------- k1 web shop backend
tot="file/src/cart/totals.py"; cu="file/src/cart/utils.py"; ou="file/src/orders/utils.py"
gw="file/src/payments/gateway.py"; tt="file/tests/test_totals.py"; to="file/tests/test_orders.py"
rr="test/test_rounding_half_up"; dd="test/test_totals_with_discount"; om="test/test_order_total_matches_cart"
sessions["k1"]={"scenario":"Web shop backend: a cart total that is off by one cent, traced through rounding helpers into the order total.",
"items":[F("src/cart/totals.py"),F("src/cart/utils.py"),F("src/orders/utils.py"),F("src/payments/gateway.py"),F("tests/test_totals.py"),F("tests/test_orders.py"),
 T("test_rounding_half_up","tests/test_totals.py"),T("test_totals_with_discount","tests/test_totals.py"),T("test_order_total_matches_cart","tests/test_orders.py"),
 D(1,"Reproduce the one-cent difference"),D(2,"Fix rounding in cart totals"),D(3,"Check the order total uses the same rounding"),I(42,"Cart total is one cent off for discounted carts")],
"turns":[
t(["issue/42"],[
 s("I'll start with the issue. Discounted carts show a total one cent higher than the sum of the lines, so the first thing is to see how the cart computes its total.",["issue/42"]),
 s("Let me look at how the totals are computed.",[tot],act=("Read",tot)),
 s("The discount is applied per line and each line is rounded separately, then the lines are summed. That would drift by a cent when several lines round up.",[tot]),
 s("I'll write down the plan before touching anything.",["todo/1","todo/2","todo/3"],act=("TodoWrite","todo/1"),kind="text"),
 s("Next I'll check the tests that already cover this, to see if any of them pin the current behaviour.",[tt],act=("Read",tt))],
 op="Customers are complaining about this one, please take a look at the cart total thing.",opr=["issue/42"]),
t(["issue/42","file/src/cart/totals.py"],[
 s("The existing discount test only uses one line, which is why nobody caught this.",[dd]),
 s("I'll add a failing case with three lines at 33% off so the rounding drift shows up.",[dd,rr],act=("Edit",tt)),
 s("Running it to confirm it fails for the right reason.",[rr],act=("Bash","test/test_rounding_half_up")),
 s("It fails: expected 29.97, got 29.98. That reproduces the report.",[rr,"issue/42"],act=("TodoWrite","todo/1")),
 s("Reproduced.",[ "todo/1"],kind="note")],
 ),
t(["issue/42","file/src/cart/totals.py"],[
 s("Now I'll fix the rounding. Instead of rounding each line, I'll sum the unrounded line amounts and round once at the end, half up.",[tot],act=("Edit",tot)),
 s("That helper in the same package also rounds, though. Let me check it isn't doing a second rounding on top.",[cu],act=("Read",cu)),
 s("It is: it calls round() on already-rounded values, which uses banker's rounding. I'll leave it alone for now since the totals module no longer calls it for this path.",[cu,tot]),
 s("Running the totals tests again.",[tt],act=("Bash","test/test_totals_with_discount")),
 s("Both pass now.",[rr,dd],act=("TodoWrite","todo/2"))]),
t(["issue/42"],[
 s("There's a second place that could disagree. The order total is built when the cart is checked out, so it needs to match.",[to,"todo/3"]),
 s("There are two utils.py files, src/cart and src/orders. The one that matters here is the orders one.",[cu,ou]),
 s("Reading it now.",[ou],act=("Read",ou)),
 s("It recomputes the line totals with its own rounding instead of calling the cart. That is the real source of the mismatch for orders.",[ou,om]),
 s("I'll make it use the cart's total function.",[ou,tot],act=("Edit",ou)),
 s("Running the order test.",[om],act=("Bash","test/test_order_total_matches_cart"))],
 op="Does the checkout flow also use that rounding helper in the payments code?",opr=[gw]),
t(["issue/42"],[
 s("The gateway only receives the final amount in cents, so it doesn't do any rounding of its own. Nothing to change there.",[gw],act=("Read",gw)),
 s("Order matches cart now. Marking the last todo done.",[om,"todo/3"],act=("TodoWrite","todo/3")),
 s("Summary: the one-cent drift came from rounding each discounted line before summing. The cart now sums first and rounds once, and the order module calls the cart's total instead of its own. The new three-line test covers it.",[tot,ou,rr,"issue/42"]),
 s("I left the banker's rounding in the cart helper untouched; it may deserve its own issue.",[cu])]),
]}

# ---------- k2 CLI tool
sessions["k2"]={"scenario":"CLI tool: the --config flag ignores a config file in the home directory, fixed along with a flaky test.",
"items":[F("src/cli/main.py"),F("src/cli/config.py"),F("src/cli/utils.py"),F("src/plugins/utils.py"),F("tests/test_config.py"),F("tests/test_main.py"),F("docs/usage.md"),
 T("test_config_home_fallback","tests/test_config.py"),T("test_config_env_override","tests/test_config.py"),T("test_exit_code_on_bad_flag","tests/test_main.py"),
 D(1,"Find where the config path is resolved"),D(2,"Add home directory fallback"),D(3,"Update usage doc"),P(7,"Config lookup order for the CLI")],
"turns":[
t(["pr/7"],[
 s("The PR is about the order in which the tool looks for a config file. I'll read the resolver first.",["pr/7"]),
 s("Let me open the config module.",["file/src/cli/config.py"],act=("Read","file/src/cli/config.py")),
 s("It checks --config, then the current directory, then gives up. There's no step for ~/.config.",["file/src/cli/config.py"]),
 s("I'll jot down three steps for this.",["todo/1","todo/2","todo/3"],act=("TodoWrite","todo/1"))],
 op="Users say the --config flag is ignored when they have a file in their home dir. Can you look?",opr=[]),
t(["pr/7","file/src/cli/config.py"],[
 s("Checking how main passes the flag through, since that's where it could be dropped.",["file/src/cli/main.py"],act=("Read","file/src/cli/main.py")),
 s("It's passed correctly. The flag is honoured, but when the path doesn't exist the code silently falls through to the cwd search.",["file/src/cli/config.py"]),
 s("That explains the report. An explicit path that is missing should be an error, not a fallback.",[]),
 s("There's a utils.py here too; let me make sure it isn't where the path expansion happens.",["file/src/cli/utils.py","file/src/plugins/utils.py"],act=("Read","file/src/cli/utils.py")),
 s("Only the cli one is relevant; the plugins one is about loading entry points.",["file/src/cli/utils.py","file/src/plugins/utils.py"])]),
t(["pr/7"],[
 s("Time to write the fix. Explicit path first and fail loudly, then the cwd, then ~/.config/tool, then defaults.",["file/src/cli/config.py","todo/2"],act=("Edit","file/src/cli/config.py")),
 s("Now a test that pins the home fallback.",["test/test_config_home_fallback"],act=("Edit","file/tests/test_config.py")),
 s("Running just that one.",["test/test_config_home_fallback"],act=("Bash","test/test_config_home_fallback")),
 s("Passes. It uses a temporary HOME so it can't touch the real one.",["test/test_config_home_fallback"],act=("TodoWrite","todo/2")),
 s("Env var override should still win over everything but the flag; let me run that test too.",["test/test_config_env_override"],act=("Bash","test/test_config_env_override"))]),
t(["pr/7"],[
 s("The env test failed, and the failure is odd: it passed a minute ago in an earlier run.",["test/test_config_env_override"]),
 s("Running it three more times to see whether it is flaky.",["test/test_config_env_override"],act=("Bash","test/test_config_env_override")),
 s("Fails one in three. It reads os.environ and the test before it leaves a variable set, so it depends on ordering.",["test/test_config_env_override","test/test_config_home_fallback"],["file/tests/test_main.py"]),
 s("I'll clean the environment in a fixture rather than relying on order.",["file/tests/test_config.py"],act=("Edit","file/tests/test_config.py")),
 s("Stable over ten runs now.",["test/test_config_env_override"])],
 op="I think the flaky one was already flaky before your change, don't spend long on it.",opr=["test/test_config_env_override"]),
t(["pr/7"],[
 s("Fair, it's done and small. Moving on to the docs.",[]),
 s("The usage page still describes the old lookup order.",["file/docs/usage.md"],act=("Read","file/docs/usage.md")),
 s("Updating it with the four-step order and a note that a missing explicit path is an error.",["file/docs/usage.md","todo/3"],act=("Edit","file/docs/usage.md")),
 s("One more check: the bad-flag exit code test shouldn't be affected, but I'll run it with the rest.",["test/test_exit_code_on_bad_flag"],act=("Bash","test/test_exit_code_on_bad_flag")),
 s("All green. Summary for the PR: the config module has an explicit lookup order, a missing --config path is now an error, the env-var test no longer depends on test order, and the docs match.",["pr/7","file/src/cli/config.py","test/test_config_env_override","file/docs/usage.md"],act=("TodoWrite","todo/3"))]),
]}

# ---------- k3 mobile app
sessions["k3"]={"scenario":"Mobile app: a crash on rotating the login screen while a request is in flight, plus a duplicated string helper.",
"items":[F("app/src/screens/LoginScreen.kt"),F("app/src/screens/ProfileScreen.kt"),F("app/src/net/AuthClient.kt"),F("app/src/util/Strings.kt"),F("app/src/ui/util/Strings.kt"),F("app/src/test/LoginViewModelTest.kt"),F("app/src/viewmodel/LoginViewModel.kt"),
 T("loginSurvivesRotation","app/src/test/LoginViewModelTest.kt"),T("loginShowsErrorOnTimeout","app/src/test/LoginViewModelTest.kt"),T("profileRendersEmptyName","app/src/test/ProfileScreenTest.kt"),
 D(1,"Get the crash stack trace"),D(2,"Move the request out of the screen"),D(3,"Add rotation test"),I(88,"Crash when rotating during login")],
"turns":[
t(["issue/88"],[
 s("Issue 88 says the app crashes if you rotate the phone while the spinner is showing. I'll read the stack trace in the report first.",["issue/88"]),
 s("The trace ends in a NullPointerException in the screen's callback, after the activity was recreated.",["file/app/src/screens/LoginScreen.kt"]),
 s("Let me read the screen.",["file/app/src/screens/LoginScreen.kt"],act=("Read","file/app/src/screens/LoginScreen.kt")),
 s("It starts the network call directly from the screen and keeps a reference to the old view in the callback. Classic.",["file/app/src/screens/LoginScreen.kt"]),
 s("Writing the plan down.",["todo/1","todo/2","todo/3"],act=("TodoWrite","todo/1"))],
 op="It only happens on the old tablet we test with, if that helps.",opr=[]),
t(["issue/88"],[
 s("There is already a view model for this screen, so the request belongs there.",["file/app/src/viewmodel/LoginViewModel.kt"],act=("Read","file/app/src/viewmodel/LoginViewModel.kt")),
 s("It holds the form state but never calls the client. I'll check the client to see how it reports results.",["file/app/src/net/AuthClient.kt"],act=("Read","file/app/src/net/AuthClient.kt")),
 s("It takes a callback. I'll wrap that in a suspend function so the view model can own the call and the result survives rotation.",["file/app/src/net/AuthClient.kt","file/app/src/viewmodel/LoginViewModel.kt"],act=("Edit","file/app/src/net/AuthClient.kt")),
 s("Now the view model gets a login() that stores the result in its state.",["file/app/src/viewmodel/LoginViewModel.kt"],act=("Edit","file/app/src/viewmodel/LoginViewModel.kt"))]),
t(["issue/88"],[
 s("Then the screen only observes state. This removes the stale view reference entirely.",["file/app/src/screens/LoginScreen.kt"],act=("Edit","file/app/src/screens/LoginScreen.kt")),
 s("The first thing to mark done.",["todo/2"],act=("TodoWrite","todo/2")),
 s("Now a test: start a login, recreate the view model owner, assert the state still arrives.",["test/loginSurvivesRotation","todo/3"],act=("Edit","file/app/src/test/LoginViewModelTest.kt")),
 s("Running it.",["test/loginSurvivesRotation"],act=("Bash","test/loginSurvivesRotation")),
 s("Passes. I also want to be sure I didn't change the timeout behaviour.",["test/loginShowsErrorOnTimeout"],act=("Bash","test/loginShowsErrorOnTimeout"))]),
t(["issue/88"],[
 s("While in the screen I saw it imports a string helper to format the error message. There are two Strings.kt files, one in util and one in ui/util.",["file/app/src/util/Strings.kt","file/app/src/ui/util/Strings.kt"],["file/app/src/screens/LoginScreen.kt"]),
 s("Checking which one the screen actually uses.",["file/app/src/screens/LoginScreen.kt"],act=("Read","file/app/src/ui/util/Strings.kt")),
 s("It uses the ui one. They differ in one function: the other trims whitespace and this one doesn't, which affects how the error text wraps.",["file/app/src/ui/util/Strings.kt","file/app/src/util/Strings.kt"]),
 s("That's a cleanup for another day. I'll note it and not widen this change.",[],kind="note")],
 op="Is that profile screen test related? I saw it go red on CI.",opr=["test/profileRendersEmptyName"]),
t(["issue/88"],[
 s("I'll run it to see.",["test/profileRendersEmptyName"],act=("Bash","test/profileRendersEmptyName")),
 s("It fails the same way before my change, on an empty display name. Unrelated to the login work.",["test/profileRendersEmptyName","file/app/src/screens/ProfileScreen.kt"]),
 s("Checking that screen quickly so I can tell you what it is.",["file/app/src/screens/ProfileScreen.kt"],act=("Read","file/app/src/screens/ProfileScreen.kt")),
 s("It takes the first character of the name without checking for an empty string. One-line guard, but separate from this issue, so I'll leave it.",["file/app/src/screens/ProfileScreen.kt"]),
 s("Summary: the login request now lives in the view model, so rotating no longer touches a dead view. The rotation test passes along with the timeout test. The profile failure is a separate bug and the duplicate string helpers are untouched.",["issue/88","file/app/src/viewmodel/LoginViewModel.kt","test/loginSurvivesRotation","test/profileRendersEmptyName"],act=("TodoWrite","todo/3"))]),
]}

# ---------- k4 data library
sessions["k4"]={"scenario":"Data library: a groupby aggregation drops rows with null keys; the assistant fixes it and finds a second bug in the join code.",
"items":[F("lib/frame/groupby.py"),F("lib/frame/join.py"),F("lib/frame/utils.py"),F("lib/io/utils.py"),F("tests/test_groupby.py"),F("tests/test_join.py"),F("CHANGELOG.md"),
 T("test_groupby_null_keys","tests/test_groupby.py"),T("test_groupby_sum_matches_total","tests/test_groupby.py"),T("test_left_join_keeps_unmatched","tests/test_join.py"),T("test_left_join_null_keys","tests/test_join.py"),
 D(1,"Reproduce null key drop"),D(2,"Keep null group as its own group"),D(3,"Check join handles null keys"),I(311,"groupby silently drops rows whose key is null")],
"turns":[
t(["issue/311"],[
 s("The report says the sum of a grouped column is smaller than the sum of the whole column when the key has nulls. Let me reproduce that in a quick script before reading anything.",["issue/311"]),
 s("Confirmed: 5 rows in, 4 rows' worth of sums out. One row went missing.",[]),
 s("Now the grouping code.",["file/lib/frame/groupby.py"],act=("Read","file/lib/frame/groupby.py")),
 s("It builds a dict from key to row indices, and the loop skips a key when `key != key`, the NaN check. That is where the null rows go.",["file/lib/frame/groupby.py"]),
 s("Plan noted.",["todo/1","todo/2","todo/3"],act=("TodoWrite","todo/1"))],
 op="This is the thing from the mailing list, the groupby one.",opr=["issue/311"]),
t(["issue/311"],[
 s("Test first. I want one that groups on a column with a null and checks the null group exists.",["test/test_groupby_null_keys"],act=("Edit","file/tests/test_groupby.py")),
 s("Run it.",["test/test_groupby_null_keys"],act=("Bash","test/test_groupby_null_keys")),
 s("Red, as expected. There are already totals tests next to it; the sum one should catch the same thing.",["test/test_groupby_sum_matches_total"]),
 s("That one passes today because its fixture has no nulls. I'll leave it but add a null row to the fixture later.",["test/test_groupby_sum_matches_total"]),
 s("Marking the reproduction done.",["todo/1"],act=("TodoWrite","todo/1"))]),
t(["issue/311"],[
 s("Fixing it. A null key should be its own group, placed last, with a dropna option that keeps today's behaviour for people who want it.",["file/lib/frame/groupby.py","todo/2"],act=("Edit","file/lib/frame/groupby.py")),
 s("The helper module has an is_null function I should use rather than the NaN trick.",["file/lib/frame/utils.py"],act=("Read","file/lib/frame/utils.py")),
 s("Not the io one, that is file path handling. This one handles None and NaN both.",["file/lib/frame/utils.py","file/lib/io/utils.py"]),
 s("Swapping it in.",["file/lib/frame/groupby.py","file/lib/frame/utils.py"],act=("Edit","file/lib/frame/groupby.py")),
 s("Now the tests.",["test/test_groupby_null_keys","test/test_groupby_sum_matches_total"],act=("Bash","test/test_groupby_null_keys")),
 s("Green. Done with the main fix.",["todo/2"],act=("TodoWrite","todo/2"))]),
t(["issue/311"],[
 s("Since join builds on grouping keys, I should check it for the same trap.",["file/lib/frame/join.py","todo/3"],act=("Read","file/lib/frame/join.py")),
 s("It hashes the right side by key and also uses the NaN check, so null keys never match and, worse, unmatched left rows with null keys get dropped in a left join.",["file/lib/frame/join.py"]),
 s("Two existing tests are relevant: the unmatched one passes, but the null keys one is marked expected-failure.",["test/test_left_join_keeps_unmatched","test/test_left_join_null_keys"]),
 s("I'll remove the xfail on the null keys test and see.",["test/test_left_join_null_keys"],act=("Edit","file/tests/test_join.py")),
 s("It fails. This is a real second bug, though a different one from what the issue describes.",["test/test_left_join_null_keys","issue/311"],act=("Bash","test/test_left_join_null_keys"))],
 op="Fix that too if it's small, otherwise open a new issue.",opr=["file/lib/frame/join.py"]),
t(["issue/311"],[
 s("It's small: the left side should keep null-key rows with nothing matched. Null never equals null, which is standard.",["file/lib/frame/join.py"],act=("Edit","file/lib/frame/join.py")),
 s("Running both join tests.",["test/test_left_join_keeps_unmatched","test/test_left_join_null_keys"],act=("Bash","test/test_left_join_null_keys")),
 s("Passing. Now the changelog entry.",["file/CHANGELOG.md"],act=("Edit","file/CHANGELOG.md")),
 s("Summary: groupby now keeps null keys as their own group (dropna=False by default), join keeps unmatched null-key left rows, and the fixture for the sum test has a null row. Both are in the changelog.",["issue/311","file/lib/frame/groupby.py","file/lib/frame/join.py","test/test_groupby_sum_matches_total","file/CHANGELOG.md"],act=("TodoWrite","todo/3"))]),
t(["issue/311"],[
 s("One loose end: the sum test's fixture. Adding a null row so it would have caught this.",["test/test_groupby_sum_matches_total"],act=("Edit","file/tests/test_groupby.py")),
 s("Running the whole groupby file.",["file/tests/test_groupby.py"],act=("Bash","test/test_groupby_sum_matches_total")),
 s("All of them pass. Nothing else left on the list.",[])]),
]}

# ---------- k5 game server
sessions["k5"]={"scenario":"Game server: players sometimes get duplicate loot drops after a reconnect; a race in the session handler.",
"items":[F("server/session.go"),F("server/loot.go"),F("server/util.go"),F("server/net/util.go"),F("server/session_test.go"),F("server/loot_test.go"),F("config/drops.yaml"),
 T("TestReconnectNoDuplicateDrop","server/session_test.go"),T("TestLootRollDeterministic","server/loot_test.go"),T("TestSessionExpiry","server/session_test.go"),
 D(1,"Write a test that reconnects mid-drop"),D(2,"Make the drop claim idempotent"),D(3,"Run tests with the race detector"),I(129,"Duplicate loot after reconnect")],
"turns":[
t(["issue/129"],[
 s("Duplicate loot after a reconnect sounds like a claim that isn't idempotent. Let me read where the server hands out drops.",["issue/129","file/server/loot.go"],act=("Read","file/server/loot.go")),
 s("A drop is granted by GrantDrop, which appends to the player's inventory and then marks the drop claimed, in that order, with no lock between them.",["file/server/loot.go"]),
 s("And the session handler?",["file/server/session.go"],act=("Read","file/server/session.go")),
 s("On reconnect it replays any unacknowledged messages, including the grant. So the same grant can run twice, once from the old connection and once from the replay.",["file/server/session.go","file/server/loot.go"]),
 s("Plan.",["todo/1","todo/2","todo/3"],act=("TodoWrite","todo/1"))],
 op="Players are reporting it mostly on the mobile network, where drops come in bursts.",opr=[]),
t(["issue/129"],[
 s("I'll write the test that shows it: grant, drop the connection before the ack, reconnect, expect one item.",["test/TestReconnectNoDuplicateDrop","todo/1"],act=("Edit","file/server/session_test.go")),
 s("Running it with the race detector on, since I suspect that also complains.",["test/TestReconnectNoDuplicateDrop"],act=("Bash","test/TestReconnectNoDuplicateDrop")),
 s("It fails with two items, and the race detector flags the claimed flag as well.",["test/TestReconnectNoDuplicateDrop","file/server/loot.go"]),
 s("Good. A failing test that shows exactly the report.",[],act=("TodoWrite","todo/1"))]),
t(["issue/129"],[
 s("The fix: check and set the claimed flag under a lock before appending, and make GrantDrop return early if it was already claimed.",["file/server/loot.go","todo/2"],act=("Edit","file/server/loot.go")),
 s("The drop id also needs to be stable across the replay. It is generated from a counter in util, which resets with the session.",["file/server/util.go"],act=("Read","file/server/util.go")),
 s("Careful, there's another util.go under net that has a nonce helper with a similar name. That one is only for packets.",["file/server/util.go","file/server/net/util.go"]),
 s("I'll derive the drop id from the player and the drop table roll instead of the counter.",["file/server/util.go","file/server/loot.go"],act=("Edit","file/server/util.go")),
 s("Run the reconnect test again.",["test/TestReconnectNoDuplicateDrop"],act=("Bash","test/TestReconnectNoDuplicateDrop")),
 s("One item, and no race report.",["test/TestReconnectNoDuplicateDrop"],act=("TodoWrite","todo/2"))]),
t(["issue/129"],[
 s("Changing the id scheme could break the deterministic roll, since that depends on the seed.",["test/TestLootRollDeterministic"],act=("Bash","test/TestLootRollDeterministic")),
 s("It fails now. The roll test hardcodes the old ids in its expectations.",["test/TestLootRollDeterministic","file/server/loot_test.go"]),
 s("The rolls themselves are the same; only the ids changed. I'll update the expected ids and keep the seed assertions.",["file/server/loot_test.go"],act=("Edit","file/server/loot_test.go")),
 s("And the expiry test, since the session code changed around it.",["test/TestSessionExpiry"],act=("Bash","test/TestSessionExpiry")),
 s("Both pass.",["test/TestLootRollDeterministic","test/TestSessionExpiry"])],
 op="Did you touch the drop rates? Design reads that yaml and will shout.",opr=["file/config/drops.yaml"]),
t(["issue/129"],[
 s("No. I only read the drop table to know what a roll produces; it hasn't been edited.",["file/config/drops.yaml"],act=("Read","file/config/drops.yaml")),
 s("Final step is the whole package with the race detector.",["todo/3"],act=("Bash","test/TestReconnectNoDuplicateDrop")),
 s("Clean. Summary: the grant is now idempotent under a lock, the drop id is stable across replays, the roll test expectations use the new ids, and the drop rates are unchanged.",["issue/129","file/server/loot.go","file/server/util.go","test/TestLootRollDeterministic","file/config/drops.yaml"],act=("TodoWrite","todo/3")),
 s("I'd suggest the mobile bursts get a load test later, but that's outside this issue.",[],kind="note")]),
]}

# ---------- k6 docs site
sessions["k6"]={"scenario":"Docs site: broken internal links after a page was moved, a link checker test, and a navigation file.",
"items":[F("docs/guide/install.md"),F("docs/guide/setup/install.md"),F("docs/index.md"),F("site/nav.yaml"),F("tools/check_links.py"),F("tools/utils.py"),F("site/utils.py"),F("tests/test_links.py"),
 T("test_no_broken_internal_links","tests/test_links.py"),T("test_nav_entries_exist","tests/test_links.py"),
 D(1,"List the broken links"),D(2,"Fix the links to the moved install page"),D(3,"Add a redirect note"),P(54,"Move install guide under setup")],
"turns":[
t(["pr/54"],[
 s("The PR moves the install guide under setup, and the build now warns about broken links. Let me run the checker to get the list.",["pr/54","file/tools/check_links.py"],act=("Bash","test/test_no_broken_internal_links")),
 s("Seven broken links, all pointing at guide/install.md, which no longer exists at that path.",["file/docs/guide/install.md"]),
 s("I'll record the steps.",["todo/1","todo/2","todo/3"],act=("TodoWrite","todo/1")),
 s("Where are they? Let me search.",[],act=("Bash","file/docs/index.md"))],
 op="Can you sort out the broken links before I merge? Thanks.",opr=["pr/54"]),
t(["pr/54"],[
 s("Most are in the front page and in other guide pages. Starting with the front page.",["file/docs/index.md"],act=("Read","file/docs/index.md")),
 s("It has the install link twice, one in the intro and one in the quick start. I'll fix both.",["file/docs/index.md"],act=("Edit","file/docs/index.md")),
 s("The moved file itself has relative links that were fine at the old depth. Let me open it.",["file/docs/guide/setup/install.md"],act=("Read","file/docs/guide/setup/install.md")),
 s("Two images and a link to the troubleshooting page now need one more ../ in front.",["file/docs/guide/setup/install.md"],act=("Edit","file/docs/guide/setup/install.md")),
 s("Hm, there's still a file at the old path too?",["file/docs/guide/install.md"],["file/docs/guide/setup/install.md"])]),
t(["pr/54"],[
 s("Yes, the old file is still there as a one-line stub. That seems intentional from the PR description, as a pointer, so I'll keep it but check its link.",["file/docs/guide/install.md","pr/54"],act=("Read","file/docs/guide/install.md")),
 s("It points at the right place. Good, that is the redirect note from the plan.",["file/docs/guide/install.md","todo/3"],act=("TodoWrite","todo/3")),
 s("Now the navigation, since a wrong entry there breaks every page.",["file/site/nav.yaml"],act=("Read","file/site/nav.yaml")),
 s("It still lists guide/install.md under Getting started. Changing it to the new path.",["file/site/nav.yaml"],act=("Edit","file/site/nav.yaml")),
 s("Now that entry is checked by the nav test, so I'll run it.",["test/test_nav_entries_exist"],act=("Bash","test/test_nav_entries_exist"))]),
t(["pr/54"],[
 s("The nav test passes. Running the link test again.",["test/test_no_broken_internal_links"],act=("Bash","test/test_no_broken_internal_links")),
 s("Two links remain, and they look odd: they point to an anchor, #windows, that exists in the page.",["test/test_no_broken_internal_links"]),
 s("The checker lowercases anchors but the page heading renders as 'Windows' with a different slug rule. Let me read the checker.",["file/tools/check_links.py"],act=("Read","file/tools/check_links.py")),
 s("It imports slugify from utils. There are two utils.py, tools and site; the checker uses the tools one, and the site build uses the other with different handling of spaces.",["file/tools/utils.py","file/site/utils.py"],["file/tools/check_links.py"]),
 s("So the checker and the build disagree on slugs. That is why the anchor looks broken to the test and fine in the browser.",["file/tools/utils.py","file/site/utils.py"])],
 op="Oh, that slug thing again. Just make the checker use whatever the site build does.",opr=["file/tools/check_links.py"]),
t(["pr/54"],[
 s("I'll have the checker import the site's slugify directly, so there's one rule.",["file/tools/check_links.py","file/site/utils.py"],act=("Edit","file/tools/check_links.py")),
 s("The tools utils slugify is now unused, so I'll remove it and leave the other helpers there.",["file/tools/utils.py"],act=("Edit","file/tools/utils.py")),
 s("Rerunning the link check.",["test/test_no_broken_internal_links"],act=("Bash","test/test_no_broken_internal_links")),
 s("Zero broken links. Updating the list.",["todo/2"],act=("TodoWrite","todo/2")),
 s("Summary: the moved install page's relative links and the front page are fixed, the nav points at the new path, the old path stays as a stub, and the checker now uses the site build's slug rule. Both link tests pass, so the PR is ready.",["pr/54","file/docs/guide/setup/install.md","file/docs/index.md","file/site/nav.yaml","file/tools/check_links.py","test/test_no_broken_internal_links","test/test_nav_entries_exist"])]),
]}

tot_t=tot_s=0; c=[0,0,0]
for k,v in sessions.items():
    ids={i["id"] for i in v["items"]}
    assert 10<=len(ids)<=16,(k,len(ids))
    assert 5<=len(v["turns"])<=7,(k,len(v["turns"]))
    for tu in v["turns"]:
        assert 3<=len(tu["steps"])<=7,(k,tu)
        for r in tu["queue"]+tu.get("operator_refs",[]): assert r in ids,(k,r)
        tot_t+=1
        for st in tu["steps"]:
            assert len(st["text"])<400,(k,st["text"])
            for r in st["refs"]+st["unsure"]: assert r in ids,(k,r)
            if "action" in st: assert st["action"]["item"] in ids,(k,st)
            assert not set(st["refs"])&set(st["unsure"])
            tot_s+=1; c[min(len(st["refs"]),2)]+=1
    json.dump(v,open(os.path.join(OUT,k.replace("k","k")+".json"),"w"),indent=1)
print(len(sessions),tot_t,tot_s,c)
